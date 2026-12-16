CREATE OR REPLACE FUNCTION aplica_retencion(
    in_persona_id integer,
    in_tipo_retencion integer
)
RETURNS boolean
LANGUAGE plpgsql
AS
$$
DECLARE
    v_aplica boolean := false;
    v_tipo_base integer;
BEGIN

    -- Las retenciones derivadas (por ejemplo Avisos y Tableros sobre ReteICA)
    -- conservan la condición tributaria de su retención base.
    SELECT tipo_retencion_base_id
    INTO v_tipo_base
    FROM contabilidad_tipos_retenciones
    WHERE id = in_tipo_retencion;

    IF v_tipo_base IS NOT NULL THEN
        RETURN aplica_retencion(in_persona_id, v_tipo_base);
    END IF;

    SELECT CASE in_tipo_retencion
        -- 1: ReteFuente, 2: ReteIVA, 3: ReteICA.
        WHEN 1 THEN COALESCE(pt.retefuente, false)
        WHEN 2 THEN COALESCE(pt.reteica, false)
        WHEN 3 THEN COALESCE(pt.reteiva, false)
        WHEN 4 THEN COALESCE(pt.reteiva, false)
        ELSE false
    END
    INTO v_aplica
    FROM personas_personatributario pt
    WHERE pt.persona_id = in_persona_id;

    RETURN COALESCE(v_aplica,false);

END;
$$;
