CREATE OR REPLACE FUNCTION public.calcular_valor_retencion(
    in_retencion json,
    in_conceptos json,
    in_iva_general numeric,
    in_visitados integer[] DEFAULT ARRAY[]::integer[]
)
RETURNS numeric
LANGUAGE plpgsql
AS $$
DECLARE
    v_tipo_retencion integer;
    v_tipo_base integer;
    v_base_sobre text;
    v_base numeric := 0;
    v_retencion_base json;
BEGIN
    v_tipo_retencion := NULLIF(in_retencion->>'tipo_retencion_id', '')::integer;
    v_tipo_base := NULLIF(in_retencion->>'tipo_retencion_base_id', '')::integer;
    v_base_sobre := COALESCE(in_retencion->>'base_sobre', 'SUBTOTAL');

    -- Evita una recursión infinita si se parametriza un ciclo por error.
    IF v_tipo_retencion IS NULL OR v_tipo_retencion = ANY(in_visitados) THEN
        RETURN 0;
    END IF;

    IF v_base_sobre = 'RETENCION' THEN
        SELECT c INTO v_retencion_base
        FROM json_array_elements(in_conceptos) AS c
        WHERE (c->>'es_retencion')::boolean
          AND (c->>'tipo_retencion_id')::integer = v_tipo_base
        LIMIT 1;

        IF v_retencion_base IS NOT NULL THEN
            v_base := calcular_valor_retencion(
                v_retencion_base, in_conceptos, in_iva_general,
                in_visitados || v_tipo_retencion
            );
        END IF;
    ELSE
        SELECT COALESCE(SUM(
            -- Se conserva el cálculo actual para SUBTOTAL e IVA. La nueva
            -- modalidad RETENCION se resuelve exclusivamente en el bloque anterior.
            CASE WHEN (cb->>'base_sobre') = 'IVA' THEN
                CASE
                    WHEN (cb->>'iva_incluido')::boolean THEN
                        (cb->>'valor')::numeric - ((cb->>'valor')::numeric / (1 + (in_iva_general / 100)))
                    WHEN (cb->>'iva')::boolean THEN
                        (cb->>'valor')::numeric * (in_iva_general / 100)
                    ELSE 0
                END
            ELSE (cb->>'valor')::numeric
            END
        ), 0)
        INTO v_base
        FROM json_array_elements(in_conceptos) AS cb
        WHERE NOT (cb->>'es_retencion')::boolean
          AND EXISTS (
              SELECT 1
              FROM afiliados_concepto_causacion_retenciones m2m
              WHERE m2m.conceptocausacion_id = (cb->>'cc_id')::integer
                AND m2m.tiporetencion_id = v_tipo_retencion
          );
    END IF;

    RETURN ROUND((COALESCE(in_retencion->>'porcentaje', '0')::numeric / 100) * v_base, 2);
END;
$$;
