CREATE OR REPLACE FUNCTION public.calcular_valor_retencion_afiliado(
    in_afiliado_id integer,
    in_tipo_retencion_id integer,
    in_porcentaje numeric,
    in_iva_general numeric,
    in_visitados integer[] DEFAULT ARRAY[]::integer[]
)
RETURNS numeric
LANGUAGE plpgsql
AS $$
DECLARE
    v_base_sobre text;
    v_tipo_base integer;
    v_base numeric := 0;
BEGIN
    IF in_tipo_retencion_id IS NULL OR in_tipo_retencion_id = ANY(in_visitados) THEN
        RETURN 0;
    END IF;

    SELECT COALESCE(base_sobre, 'SUBTOTAL'), tipo_retencion_base_id
    INTO v_base_sobre, v_tipo_base
    FROM contabilidad_tipos_retenciones
    WHERE id = in_tipo_retencion_id;

    IF v_base_sobre = 'RETENCION' THEN
        SELECT COALESCE(SUM(calcular_valor_retencion_afiliado(
            in_afiliado_id,
            cc_base.tipo_retencion_id::integer,
            acc_base.porcentaje,
            in_iva_general,
            in_visitados || in_tipo_retencion_id
        )), 0)
        INTO v_base
        FROM afiliados_afiliado_concepto_causacion acc_base
        JOIN afiliados_concepto_causacion cc_base ON cc_base.id = acc_base.concepto_id
        WHERE acc_base.afiliado_id = in_afiliado_id
          AND cc_base.activo = true
          AND cc_base.es_retencion = true
          AND cc_base.tipo_retencion_id = v_tipo_base;
    ELSE
        SELECT COALESCE(SUM(
            CASE WHEN v_base_sobre = 'IVA' THEN
                CASE
                    WHEN acc_base.iva = false THEN 0
                    WHEN cc_base.iva_incluido THEN
                        acc_base.valor - (acc_base.valor / (1 + (in_iva_general / 100)))
                    WHEN COALESCE(acc_base.iva, cc_base.iva) THEN acc_base.valor * (in_iva_general / 100)
                    ELSE 0
                END
            ELSE acc_base.valor
            END
        ), 0)
        INTO v_base
        FROM afiliados_afiliado_concepto_causacion acc_base
        JOIN afiliados_concepto_causacion cc_base ON cc_base.id = acc_base.concepto_id
        JOIN afiliados_concepto_causacion_retenciones m2m
            ON m2m.conceptocausacion_id = cc_base.id
        WHERE acc_base.afiliado_id = in_afiliado_id
          AND cc_base.activo = true
          AND NOT cc_base.es_retencion
          AND m2m.tiporetencion_id = in_tipo_retencion_id;
    END IF;

    RETURN ROUND((COALESCE(in_porcentaje, 0) / 100) * v_base, 2);
END;
$$;
