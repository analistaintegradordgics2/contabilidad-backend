CREATE OR REPLACE FUNCTION public.facturar_afiliados(
    in_afiliado_id integer,
    in_mes         integer,
    in_anio        integer,
    in_usuario_id  integer
)
RETURNS TABLE (
    out_documento_id   integer,
    out_numero         character varying,
    out_tipo_factura   integer
)
LANGUAGE plpgsql
AS $function$
DECLARE
    rec             record;
    v_persona_id    integer;
    v_fecha         date;
    v_cta_clientes  integer;
    v_iva_general   numeric;
    v_preconta      json;
    v_detalle_fac   json;
    v_subtotal      numeric;
    v_iva_total     numeric;
    v_out_id        integer;
    v_out_doc       character varying;
    v_facturacion_id integer;
    v_periodo       varchar(7);
    v_detalle_facturacion text;
BEGIN

    -- Parametros globales
    SELECT valor::integer INTO v_cta_clientes
    FROM parametros_parametros WHERE parametro = 'cuenta_clientes';

    SELECT valor::numeric INTO v_iva_general
    FROM parametros_parametros WHERE parametro = 'iva_general';


    -- Datos del Afiliado
    SELECT persona_id INTO v_persona_id
    FROM afiliados_afiliado
    WHERE id = in_afiliado_id AND activo = true;

    IF v_persona_id IS NULL THEN
        RAISE EXCEPTION 'Afiliado % no existe o no esta activo', in_afiliado_id;
    END IF;

    v_fecha := MAKE_DATE(in_anio, in_mes, 1);
    v_periodo := LPAD(in_mes::text, 2, '0') || '/' || in_anio::text;

    -- For principal - una fila por cada grupo a facturar
    -- Agrupados:    GROUP BY tipo_factura_id (agrupar=true)
    -- Individuales: GROUP BY acc.id          (agrupar=false)
    FOR rec IN (

        -- Agrupados: una fila por tipo_factura
        SELECT
            'agrupado'              AS modo,
            cc.tipo_factura_id,
            NULL::integer           AS acc_id_individual,
            json_agg(json_build_object(
                'acc_id',               acc.id,
                'cc_id',                cc.id,
                'valor',                acc.valor,
                'detalle',              acc.detalle,
                'concepto_id',          cc.concepto_id,
                'nombre',               cc.nombre,
                'mayor_id',             COALESCE(tr.cuenta_contable_id, cc.mayor_id),
                'iva',                  cc.iva,
                'cta_iva_id',           cc.cta_iva_id,
                'iva_incluido',         cc.iva_incluido,
                'es_retencion',         cc.es_retencion,
                'tipo_retencion_id',    cc.tipo_retencion_id,
                'porcentaje',           COALESCE(acc.porcentaje, tr.porcentaje_defecto, 0),
                'base_sobre',           COALESCE(tr.base_sobre, 'SUBTOTAL')
            )) AS conceptos
        FROM afiliados_afiliado_concepto_causacion acc
        JOIN afiliados_concepto_causacion cc ON cc.id = acc.concepto_id
        JOIN afiliados_afiliado a            ON a.id  = acc.afiliado_id
        LEFT JOIN contabilidad_tipos_retenciones tr ON tr.id = cc.tipo_retencion_id
        WHERE acc.afiliado_id = in_afiliado_id
        AND cc.activo  = true
        AND cc.agrupar = true
        AND (
            cc.es_retencion = false
            OR
            aplica_retencion(
                v_persona_id,
                cc.tipo_retencion_id::integer
            )
        )
        GROUP BY cc.tipo_factura_id

        UNION ALL

        -- Individuales: una fila por concepto
        SELECT
            'individual'            AS modo,
            cc.tipo_factura_id,
            acc.id                  AS acc_id_individual,
            json_build_array(json_build_object(
                'acc_id',               acc.id,
                'cc_id',                cc.id,
                'valor',                acc.valor,
                'detalle',              acc.detalle,
                'concepto_id',          cc.concepto_id,
                'nombre',               cc.nombre,
                'mayor_id',             COALESCE(tr.cuenta_contable_id, cc.mayor_id),
                'iva',                  cc.iva,
                'cta_iva_id',           cc.cta_iva_id,
                'iva_incluido',         cc.iva_incluido,
                'es_retencion',         cc.es_retencion,
                'tipo_retencion_id',    cc.tipo_retencion_id,
                'porcentaje',           COALESCE(acc.porcentaje, tr.porcentaje_defecto, 0),
                'base_sobre',           COALESCE(tr.base_sobre, 'SUBTOTAL')
            )) AS conceptos
        FROM afiliados_afiliado_concepto_causacion acc
        JOIN afiliados_concepto_causacion cc ON cc.id = acc.concepto_id
        JOIN afiliados_afiliado a            ON a.id  = acc.afiliado_id
        LEFT JOIN contabilidad_tipos_retenciones tr ON tr.id = cc.tipo_retencion_id
        WHERE acc.afiliado_id = in_afiliado_id
        AND cc.activo  = true
        AND cc.agrupar = false
        AND (
            cc.es_retencion = false
            OR
            aplica_retencion(
                v_persona_id,
                cc.tipo_retencion_id::integer
            )
        )

    ) LOOP

        -- Descripción común para la cartera y el encabezado. Cada movimiento
        -- por concepto conserva su propio detalle más el mismo período.
        SELECT STRING_AGG(
            COALESCE(NULLIF(c->>'detalle', ''), c->>'nombre'),
            ' / ' ORDER BY ordinality
        )
        INTO v_detalle_facturacion
        FROM json_array_elements(rec.conceptos) WITH ORDINALITY AS t(c, ordinality);

        -- Construir detalle_fac y calcular totales
        SELECT
            json_agg(json_build_object(
                'concepto', (c->>'concepto_id')::integer,
                'cantidad', 1,
                'detalle',  (c->>'nombre') || COALESCE(': ' || (c->>'detalle'), ''),
                'piva',     CASE WHEN (c->>'iva')::boolean THEN v_iva_general::numeric ELSE 0 END,
                'valor',    CASE WHEN (c->>'es_retencion')::boolean THEN
                                -1 * ROUND(
                                    ((c->>'porcentaje')::numeric / 100.0) * (
                                        SELECT COALESCE(SUM(
                                            CASE WHEN (cb->>'base_sobre') = 'IVA' THEN
                                                CASE
                                                    WHEN (cb->>'iva_incluido')::boolean THEN
                                                        (cb->>'valor')::numeric - ((cb->>'valor')::numeric / (1 + (v_iva_general::numeric/100)))
                                                    WHEN (cb->>'iva')::boolean THEN
                                                        (cb->>'valor')::numeric * (v_iva_general::numeric/100)
                                                    ELSE 0
                                                END
                                            ELSE
                                                (cb->>'valor')::numeric
                                            END
                                        ), 0)
                                        FROM json_array_elements(rec.conceptos) AS cb
                                        WHERE NOT (cb->>'es_retencion')::boolean
                                        AND EXISTS (
                                            SELECT 1 FROM afiliados_concepto_causacion_retenciones m2m
                                            WHERE m2m.conceptocausacion_id = (cb->>'cc_id')::integer
                                            AND m2m.tiporetencion_id = (c->>'tipo_retencion_id')::integer
                                        )
                                    ), 2
                                )
                            ELSE (c->>'valor')::numeric END,
                'orden',    ordinality
            ) ORDER BY ordinality),
            COALESCE(SUM(
                CASE WHEN (c->>'es_retencion')::boolean THEN
                    -1 * ROUND(
                        ((c->>'porcentaje')::numeric / 100.0) * (
                            SELECT COALESCE(SUM(
                                CASE WHEN (cb->>'base_sobre') = 'IVA' THEN
                                    CASE
                                        WHEN (cb->>'iva_incluido')::boolean THEN
                                            (cb->>'valor')::numeric - ((cb->>'valor')::numeric / (1 + (v_iva_general::numeric/100)))
                                        WHEN (cb->>'iva')::boolean THEN
                                            (cb->>'valor')::numeric * (v_iva_general::numeric/100)
                                        ELSE 0
                                    END
                                ELSE
                                    (cb->>'valor')::numeric
                                END
                            ), 0)
                            FROM json_array_elements(rec.conceptos) AS cb
                            WHERE NOT (cb->>'es_retencion')::boolean
                            AND EXISTS (
                                SELECT 1 FROM afiliados_concepto_causacion_retenciones m2m
                                WHERE m2m.conceptocausacion_id = (cb->>'cc_id')::integer
                                AND m2m.tiporetencion_id = (c->>'tipo_retencion_id')::integer
                            )
                        ), 2
                    )
                ELSE (c->>'valor')::numeric END
            ), 0),
            COALESCE(
            SUM(
                CASE
                    WHEN (c->>'es_retencion')::boolean THEN
                        0

                    WHEN NOT (c->>'iva')::boolean THEN
                        0

                    WHEN (c->>'iva_incluido')::boolean THEN
                        (c->>'valor')::numeric
                        -
                        (
                            (c->>'valor')::numeric /
                            (1 + (v_iva_general::numeric/100))
                        )

                    ELSE
                        (c->>'valor')::numeric * (v_iva_general::numeric/100)
                END
            ),0)
        INTO v_detalle_fac, v_subtotal, v_iva_total
        FROM json_array_elements(rec.conceptos) WITH ORDINALITY AS t(c, ordinality);

        -- Construir preconta (movimientos contables)
        SELECT json_agg(mov) INTO v_preconta
        FROM (

             -- Debito unico a cartera por el total neto
            SELECT json_build_object(
                'mov_id',        0,
                'mayor_id',      v_cta_clientes::integer,
                'persona_id',    v_persona_id,
                'concepto_id',   1,
                'detalle',       COALESCE(v_detalle_facturacion, 'Facturacion') || ' - Periodo ' || v_periodo,
                'valor_db',      v_subtotal + v_iva_total,
                'valor_cr',      0,
                'cc_id', null, 'base', 0, 'docref', ''
            ) AS mov

            UNION ALL

            -- Credito/debito por cada concepto segun es_retencion
            SELECT json_build_object(
                'mov_id',        0,
                'mayor_id',      (c->>'mayor_id')::integer,
                'persona_id',    v_persona_id,
                'concepto_id',   (c->>'concepto_id')::integer,
                'detalle',       COALESCE(NULLIF(c->>'detalle', ''), c->>'nombre') || ' - Periodo ' || v_periodo,
                'valor_db',      CASE WHEN (c->>'es_retencion')::boolean THEN
                                    ROUND(
                                        ((c->>'porcentaje')::numeric / 100.0) * (
                                            SELECT COALESCE(SUM(
                                                CASE WHEN (cb->>'base_sobre') = 'IVA' THEN
                                                    CASE
                                                        WHEN (cb->>'iva_incluido')::boolean THEN
                                                            (cb->>'valor')::numeric - ((cb->>'valor')::numeric / (1 + (v_iva_general::numeric/100)))
                                                        WHEN (cb->>'iva')::boolean THEN
                                                            (cb->>'valor')::numeric * (v_iva_general::numeric/100)
                                                        ELSE 0
                                                    END
                                                ELSE
                                                    (cb->>'valor')::numeric
                                                END
                                            ), 0)
                                            FROM json_array_elements(rec.conceptos) AS cb
                                            WHERE NOT (cb->>'es_retencion')::boolean
                                            AND EXISTS (
                                                SELECT 1 FROM afiliados_concepto_causacion_retenciones m2m
                                                WHERE m2m.conceptocausacion_id = (cb->>'cc_id')::integer
                                                AND m2m.tiporetencion_id = (c->>'tipo_retencion_id')::integer
                                            )
                                        ), 2
                                    )
                                 ELSE 0 END,
                'valor_cr',      CASE WHEN (c->>'es_retencion')::boolean THEN 0 ELSE (c->>'valor')::numeric END,
                'cc_id', null, 'base', 0, 'docref', ''
            ) AS mov
            FROM json_array_elements(rec.conceptos) AS c

            UNION ALL

            -- Credito IVA por concepto que lo tenga
            SELECT json_build_object(
                'mov_id',        0,
                'mayor_id',      (c->>'cta_iva_id')::integer,
                'persona_id',    v_persona_id,
                'concepto_id',   (c->>'concepto_id')::integer,
                'detalle',       'IVA ' || COALESCE(NULLIF(c->>'detalle', ''), c->>'nombre') || ' - Periodo ' || v_periodo,
                'valor_db',      0,
                'valor_cr',      CASE
                                    WHEN (c->>'iva_incluido')::boolean
                                    THEN (c->>'valor')::numeric - ((c->>'valor')::numeric / (1 + v_iva_general::numeric/100))
                                    ELSE (c->>'valor')::numeric * (v_iva_general::numeric/100)
                                 END,
                'cc_id', null, 'base', 0, 'docref', ''
            ) AS mov
            FROM json_array_elements(rec.conceptos) AS c
            WHERE (c->>'iva')::boolean = true
            AND   (c->>'es_retencion')::boolean = false          

        ) sub;

        -- Llamar add_factura
        SELECT af.out_id, af.out_documento
        INTO v_out_id, v_out_doc
        FROM addfacturas(
            0::integer,
            rec.tipo_factura_id::integer,
            v_fecha::date,
            v_fecha::date,
            v_persona_id::integer,
            ''::varchar,
            v_subtotal::numeric,
            0::numeric,
            0::numeric,
            v_subtotal::numeric,
            v_iva_total::numeric,
            (v_subtotal + v_iva_total)::numeric,
            0::numeric,
            0::numeric,
            0::numeric,
            0::numeric,
            0::numeric,
            0::numeric,
            0::numeric,
            COALESCE(v_detalle_facturacion, 'Facturacion') || ' - Periodo ' || v_periodo,
            in_usuario_id::integer,
            NULL::integer,
            NULL::integer,
            v_preconta::json,
            v_detalle_fac::json,
            false::boolean
        ) af;

        RAISE NOTICE 'REC TIPOFACTURA: %', rec.tipo_factura_id;

        -- Insertar en pagodocumentos
        INSERT INTO contabilidad_pagodocumento (
            created,
            modified,
            documento_id,
            forma_pago_id,
            medio_pago_id,
            forma_pago_electro_id
        ) VALUES (
            now(),
            now(),
            v_out_id,
            1,            
            (select me.id from contabilidad_mediopagoelectro me where me.id = (select td.medio_pago_id from contabilidad_tipos_documentos td where td.id = rec.tipo_factura_id) ),
            (select cf.id from contabilidad_formapagoelectro cf where cf.id = (select td.forma_pago_id from contabilidad_tipos_documentos td where td.id = rec.tipo_factura_id) )            
        );

        -- Insertar en la tabla de facturados

        INSERT INTO afiliados_facturacionafiliados (
            created,
            modified,
            afiliado_id,
            documento_id,
            mes,
            anio,
            fecha
        )
        VALUES (
            NOW(),
            NOW(),
            in_afiliado_id,
            v_out_id,
            in_mes,
            in_anio,
            v_fecha
        )
        RETURNING id
        INTO v_facturacion_id;

        INSERT INTO afiliados_facturaciondetalleafiliados (
            created,
            modified,
            facturacion_id,
            concepto_causacion_afiliado_id,
            valor
        )
        SELECT
            NOW(),
            NOW(),
            v_facturacion_id,
            (c->>'acc_id')::integer,
            CASE WHEN (c->>'es_retencion')::boolean THEN
                ROUND(
                    ((c->>'porcentaje')::numeric / 100.0) * (
                        SELECT COALESCE(SUM(
                            CASE WHEN (cb->>'base_sobre') = 'IVA' THEN
                                CASE
                                    WHEN (cb->>'iva_incluido')::boolean THEN
                                        (cb->>'valor')::numeric - ((cb->>'valor')::numeric / (1 + (v_iva_general::numeric/100)))
                                    WHEN (cb->>'iva')::boolean THEN
                                        (cb->>'valor')::numeric * (v_iva_general::numeric/100)
                                    ELSE 0
                                END
                            ELSE
                                (cb->>'valor')::numeric
                            END
                        ), 0)
                        FROM json_array_elements(rec.conceptos) AS cb
                        WHERE NOT (cb->>'es_retencion')::boolean
                        AND EXISTS (
                            SELECT 1 FROM afiliados_concepto_causacion_retenciones m2m
                            WHERE m2m.conceptocausacion_id = (cb->>'cc_id')::integer
                            AND m2m.tiporetencion_id = (c->>'tipo_retencion_id')::integer
                        )
                    ), 2
                )
            ELSE (c->>'valor')::numeric END
        FROM json_array_elements(rec.conceptos) c;


        out_documento_id := v_out_id;
        out_numero       := v_out_doc;
        out_tipo_factura := rec.tipo_factura_id;
        RETURN NEXT;

    END LOOP;

END;
$function$;
