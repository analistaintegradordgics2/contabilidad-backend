-- Propuesta de inserción basada en ARCHIVO_MIGRAR_AFILIADOS actualizado 3.xlsx.
-- 15 = servicios: 3.5, 4 y 6 %; 16 = honorarios: 11 %; 13 = ReteICA.
-- Se usan los porcentajes tal como aparecen en el Excel (0.966 significa 0.966 %).
-- No modifica retenciones existentes, conceptos generales ni datos tributarios.
-- No crea histórico de Django. Pruebe con respaldo y revise la auditoría requerida.
-- POR DEFECTO TERMINA EN ROLLBACK.
BEGIN;

CREATE TEMP TABLE migracion_retenciones (
    fila_excel integer NOT NULL,
    documento text NOT NULL,
    concepto_id bigint NOT NULL,
    porcentaje numeric(20,4) NOT NULL,
    PRIMARY KEY (documento, concepto_id)
) ON COMMIT DROP;

INSERT INTO migracion_retenciones (fila_excel, documento, concepto_id, porcentaje) VALUES
    (2, '6741764', 15, 4),
    (2, '6741764', 13, 0.966),
    (3, '16248849', 15, 4),
    (20, '63308891', 15, 3.5),
    (25, '800028790', 15, 4),
    (26, '800032603', 16, 11),
    (27, '800041095', 15, 4),
    (28, '800049636', 15, 4),
    (29, '800056732', 15, 4),
    (31, '800090677', 15, 3.5),
    (32, '800096441', 15, 4),
    (33, '800118368', 16, 11),
    (34, '800118974', 15, 4),
    (35, '800119763', 15, 4),
    (36, '800131276', 15, 4),
    (37, '800131767', 15, 4),
    (38, '800132368', 15, 4),
    (39, '800134696', 15, 4),
    (40, '800135187', 15, 4),
    (41, '800146739', 15, 4),
    (41, '800146739', 13, 0.966),
    (43, '800162393', 15, 3.5),
    (43, '800162393', 13, 1),
    (44, '800171529', 15, 4),
    (45, '800182058', 16, 11),
    (46, '800207363', 15, 4),
    (48, '800211787', 15, 4),
    (49, '800217551', 16, 11),
    (50, '800219065', 16, 11),
    (51, '800235252', 15, 4),
    (52, '800250720', 16, 11),
    (53, '800256436', 15, 4),
    (54, '804001007', 16, 11),
    (55, '804001357', 15, 4),
    (57, '804003283', 16, 11),
    (57, '804003283', 13, 0.9),
    (58, '804005780', 15, 4),
    (59, '804006172', 15, 4),
    (60, '804006298', 16, 11),
    (61, '804010990', 15, 4),
    (62, '804013099', 15, 4),
    (63, '804017926', 15, 3.5),
    (64, '805005898', 16, 11),
    (65, '805013122', 15, 4),
    (66, '805022366', 15, 4),
    (68, '810002272', 15, 4),
    (70, '816003192', 15, 3.5),
    (71, '816008196', 15, 3.5),
    (71, '816008196', 13, 1),
    (73, '830064264', 13, 0.966),
    (74, '830109939', 15, 4),
    (75, '830128759', 15, 4),
    (76, '830144918', 15, 4),
    (78, '830504950', 15, 4),
    (78, '830504950', 13, 0.966),
    (79, '860000076', 15, 3.5),
    (80, '860000910', 15, 3.5),
    (81, '860008313', 15, 4),
    (81, '860008313', 13, 0.966),
    (82, '860014043', 15, 4),
    (83, '860053845', 15, 3.5),
    (84, '860060524', 15, 4),
    (85, '860061283', 15, 4),
    (86, '860351035', 15, 3.5),
    (87, '860402395', 15, 4),
    (88, '860451688', 16, 11),
    (89, '890112204', 15, 4),
    (90, '890200737', 16, 11),
    (91, '890201692', 16, 11),
    (92, '890204593', 15, 3.5),
    (93, '890205613', 15, 3.5),
    (93, '890205613', 13, 0.9),
    (94, '890206917', 16, 11),
    (94, '890206917', 13, 0.9),
    (95, '890208815', 15, 4),
    (96, '890208997', 15, 4),
    (97, '890209550', 15, 4),
    (97, '890209550', 13, 0.9),
    (98, '890209732', 15, 4),
    (98, '890209732', 13, 0.72),
    (99, '890211049', 16, 11),
    (99, '890211049', 13, 0.99),
    (101, '890500316', 15, 4),
    (101, '890500316', 13, 0.58),
    (102, '890500672', 15, 4),
    (103, '890501388', 15, 4),
    (104, '890503383', 15, 3.5),
    (105, '900012798', 16, 11),
    (106, '900015939', 15, 3.5),
    (107, '900040957', 16, 11),
    (108, '900042595', 15, 4),
    (109, '900067874', 15, 3.5),
    (110, '900069373', 15, 4),
    (110, '900069373', 13, 0.8),
    (111, '900073656', 15, 4),
    (112, '900108649', 15, 4),
    (113, '900126199', 15, 3.5),
    (114, '900127342', 15, 4),
    (115, '900127488', 15, 3.5),
    (115, '900127488', 13, 0.966),
    (116, '900132571', 15, 4),
    (116, '900132571', 13, 0.9),
    (117, '900174945', 15, 4),
    (118, '900192444', 15, 3.5),
    (119, '900199440', 15, 3.5),
    (120, '900202510', 15, 3.5),
    (121, '900206797', 15, 3.5),
    (122, '900211708', 15, 4),
    (124, '900232889', 13, 0.66),
    (125, '900316064', 15, 4),
    (126, '900345434', 15, 4),
    (127, '900347589', 15, 4),
    (128, '900352228', 15, 4),
    (129, '900357535', 15, 4),
    (130, '900364258', 15, 4),
    (134, '900409977', 15, 4),
    (136, '900422085', 16, 11),
    (137, '900424190', 15, 4),
    (138, '900427324', 15, 4),
    (138, '900427324', 13, 1),
    (139, '900448070', 15, 4),
    (139, '900448070', 13, 0.966),
    (140, '900449768', 15, 4),
    (142, '900461611', 15, 3.5),
    (143, '900471240', 15, 4),
    (145, '900475914', 15, 4),
    (147, '900479822', 16, 11),
    (149, '900506940', 15, 4),
    (150, '900513315', 16, 11),
    (151, '900530163', 16, 11),
    (152, '900530860', 15, 4),
    (153, '900535635', 15, 4),
    (154, '900541111', 16, 11),
    (155, '900559686', 15, 4),
    (159, '900600080', 15, 4),
    (161, '900641898', 15, 3.5),
    (162, '900643331', 15, 3.5),
    (164, '900655444', 15, 4),
    (167, '900738573', 15, 4),
    (168, '900741866', 15, 3.5),
    (169, '900744589', 15, 3.5),
    (170, '900748615', 15, 3.5),
    (171, '900774047', 15, 3.5),
    (172, '900776217', 15, 3.5),
    (173, '900781196', 15, 4),
    (175, '900817053', 15, 3.5),
    (176, '900819506', 15, 4),
    (178, '900846925', 16, 11),
    (179, '900856653', 15, 3.5),
    (181, '900924197', 15, 4),
    (182, '900936828', 15, 4),
    (183, '900941454', 15, 4),
    (184, '900941818', 15, 3.5),
    (186, '900952005', 15, 4),
    (187, '900964591', 15, 3.5),
    (188, '900965496', 15, 3.5),
    (189, '900968626', 15, 3.5),
    (191, '900978592', 15, 4),
    (192, '900989969', 15, 4),
    (192, '900989969', 13, 0.966),
    (193, '900995622', 15, 4),
    (194, '901008281', 15, 3.5),
    (195, '901035015', 15, 4),
    (195, '901035015', 13, 0.9),
    (196, '901056857', 15, 4),
    (198, '901080935', 15, 3.5),
    (199, '901098938', 15, 4),
    (200, '901136817', 15, 4),
    (201, '901149623', 15, 3.5),
    (203, '901192204', 15, 3.5),
    (204, '901200401', 15, 3.5),
    (206, '901216785', 16, 11),
    (211, '901404009', 15, 3.5),
    (212, '901456516', 15, 4),
    (214, '901488499', 15, 4),
    (215, '901493007', 15, 4),
    (216, '901514804', 15, 3.5),
    (216, '901514804', 13, 0.9),
    (217, '901543738', 15, 3.5),
    (219, '901568566', 15, 3.5),
    (220, '901590501', 15, 4),
    (221, '901594900', 16, 11),
    (222, '901603041', 15, 4),
    (224, '901724202', 15, 3.5),
    (225, '901731598', 15, 3.5),
    (227, '901765569', 15, 3.5),
    (229, '901778406', 15, 3.5),
    (229, '901778406', 13, 0.9),
    (230, '901867740', 15, 3.5),
    (231, '901891587', 15, 4),
    (231, '901891587', 13, 0.9),
    (232, '901927084', 15, 4),
    (238, '830118812', 16, 11),
    (239, '890203235', 15, 3.5),
    (241, '900025793', 15, 4),
    (247, '901260283', 15, 4),
    (249, '901390112', 15, 3.5),
    (251, '901524797', 15, 4),
    (253, '901591218', 15, 4),
    (254, '901780895', 15, 3.5),
    (255, '901852647', 15, 3.5),
    (256, '901892259', 15, 3.5),
    (256, '901892259', 13, 0.966),
    (257, '901900793', 16, 11),
    (259, '901910836', 15, 3.5),
    (260, '901976857', 15, 4);

CREATE TEMP TABLE retenciones_fuente_sin_homologar (
    fila_excel integer, documento text, porcentaje numeric(20,4)
) ON COMMIT DROP;
INSERT INTO retenciones_fuente_sin_homologar (fila_excel, documento, porcentaje) VALUES
    (69, '811025871', 2),
    (73, '830064264', 15),
    (124, '900232889', 10),
    (141, '900455660', 0.04);

-- Estas tarifas NO se insertan porque aún no tienen concepto confirmado.
SELECT * FROM retenciones_fuente_sin_homologar ORDER BY fila_excel;

-- Revise la parametrización real de los tres conceptos antes de continuar.
SELECT cc.id, cc.nombre, cc.activo, cc.es_retencion, cc.agrupar,
       cc.tipo_factura_id, cc.tipo_retencion_id, tr.nombre AS tipo_retencion,
       tr.base_sobre, tr.tipo_retencion_base_id
FROM afiliados_concepto_causacion cc
LEFT JOIN contabilidad_tipos_retenciones tr ON tr.id = cc.tipo_retencion_id
WHERE cc.id IN (13, 15, 16)
ORDER BY cc.id;

-- Validar modelo y catálogo. La migración 0018 debe estar aplicada.
DO $$
DECLARE v_escala integer;
BEGIN
    SELECT numeric_scale INTO v_escala
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = 'afiliados_afiliado_concepto_causacion'
      AND column_name = 'porcentaje';
    IF v_escala IS NULL OR v_escala < 4 THEN
        RAISE EXCEPTION 'El campo porcentaje requiere al menos 4 decimales; aplique la migración 0018.';
    END IF;
    IF (SELECT COUNT(*) FROM afiliados_concepto_causacion
        WHERE id IN (13, 15, 16) AND activo = true AND es_retencion = true
          AND tipo_retencion_id IS NOT NULL) <> 3 THEN
        RAISE EXCEPTION 'Los conceptos 13, 15 y 16 deben existir, estar activos y tener tipo de retención.';
    END IF;
    IF to_regprocedure('public.calcular_valor_retencion_afiliado(integer,integer,numeric,numeric,integer[])') IS NULL THEN
        RAISE EXCEPTION 'Falta instalar la función calcular_valor_retencion_afiliado.';
    END IF;
    IF (SELECT COUNT(*) FROM parametros_parametros WHERE parametro = 'iva_general' AND NULLIF(valor, '') IS NOT NULL) <> 1 THEN
        RAISE EXCEPTION 'Debe existir exactamente un parámetro iva_general con valor.';
    END IF;
END;
$$;

-- Advertencia para facturas: la retención y su concepto gravable deben
-- compartir tipo de factura y estar agrupados para coincidir en la misma factura.
SELECT m.fila_excel, m.documento, m.concepto_id, cc.nombre AS retencion,
       'Revisar agrupación y tipo de factura' AS advertencia
FROM migracion_retenciones m
JOIN personas_persona p ON p.documento = m.documento
JOIN afiliados_afiliado a ON a.persona_id = p.id
JOIN afiliados_concepto_causacion cc ON cc.id = m.concepto_id
WHERE NOT cc.agrupar OR NOT EXISTS (
    SELECT 1
    FROM afiliados_afiliado_concepto_causacion base
    JOIN afiliados_concepto_causacion cb ON cb.id = base.concepto_id
    JOIN afiliados_concepto_causacion_retenciones enlace ON enlace.conceptocausacion_id = cb.id
    WHERE base.afiliado_id = a.id AND cb.activo = true AND cb.es_retencion = false
      AND cb.agrupar = true AND cb.tipo_factura_id = cc.tipo_factura_id
      AND enlace.tiporetencion_id = cc.tipo_retencion_id
)
ORDER BY m.fila_excel, m.concepto_id;

-- Documentos con cero o varios afiliados; estos deben revisarse.
SELECT m.fila_excel, m.documento, COUNT(a.id) AS afiliados_encontrados
FROM (SELECT DISTINCT fila_excel, documento FROM migracion_retenciones) m
LEFT JOIN personas_persona p ON p.documento = m.documento
LEFT JOIN afiliados_afiliado a ON a.persona_id = p.id
GROUP BY m.fila_excel, m.documento
HAVING COUNT(a.id) <> 1
ORDER BY m.fila_excel;

DO $$
BEGIN
    IF EXISTS (
        SELECT m.documento
        FROM (SELECT DISTINCT documento FROM migracion_retenciones) m
        LEFT JOIN personas_persona p ON p.documento = m.documento
        LEFT JOIN afiliados_afiliado a ON a.persona_id = p.id
        GROUP BY m.documento
        HAVING COUNT(a.id) <> 1
    ) THEN
        RAISE EXCEPTION 'Hay documentos sin afiliado o con afiliados duplicados. Revise la consulta anterior.';
    END IF;
END;
$$;

-- Un concepto gravable debe tener relacionado el tipo de retención.
-- Sin esa relación la función calcularía una base de cero.
SELECT m.fila_excel, m.documento, m.concepto_id, cc.nombre AS retencion
FROM migracion_retenciones m
JOIN personas_persona p ON p.documento = m.documento
JOIN afiliados_afiliado a ON a.persona_id = p.id
JOIN afiliados_concepto_causacion cc ON cc.id = m.concepto_id
WHERE NOT EXISTS (
    SELECT 1
    FROM afiliados_afiliado_concepto_causacion base
    JOIN afiliados_concepto_causacion cb ON cb.id = base.concepto_id
    JOIN afiliados_concepto_causacion_retenciones enlace ON enlace.conceptocausacion_id = cb.id
    WHERE base.afiliado_id = a.id AND cb.activo = true AND cb.es_retencion = false
      AND enlace.tiporetencion_id = cc.tipo_retencion_id
)
ORDER BY m.fila_excel, m.concepto_id;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM migracion_retenciones m
        JOIN personas_persona p ON p.documento = m.documento
        JOIN afiliados_afiliado a ON a.persona_id = p.id
        JOIN afiliados_concepto_causacion cc ON cc.id = m.concepto_id
        WHERE NOT EXISTS (
            SELECT 1
            FROM afiliados_afiliado_concepto_causacion base
            JOIN afiliados_concepto_causacion cb ON cb.id = base.concepto_id
            JOIN afiliados_concepto_causacion_retenciones enlace ON enlace.conceptocausacion_id = cb.id
            WHERE base.afiliado_id = a.id AND cb.activo = true AND cb.es_retencion = false
              AND enlace.tiporetencion_id = cc.tipo_retencion_id
        )
    ) THEN
        RAISE EXCEPTION 'Hay retenciones sin un concepto gravable relacionado. Revise la consulta anterior.';
    END IF;
END;
$$;

-- Muestra los registros que se insertarían o que ya existen. La marca tributaria
-- se consulta, pero NO se modifica. Si es false, el proceso puede no aplicar la retención.
SELECT m.fila_excel, m.documento, a.id AS afiliado_id, m.concepto_id,
       cc.nombre, m.porcentaje,
       aplica_retencion(p.id::integer, cc.tipo_retencion_id::integer) AS persona_aplica,
       EXISTS (SELECT 1 FROM afiliados_afiliado_concepto_causacion actual
               WHERE actual.afiliado_id = a.id AND actual.concepto_id = m.concepto_id) AS ya_existe
FROM migracion_retenciones m
JOIN personas_persona p ON p.documento = m.documento
JOIN afiliados_afiliado a ON a.persona_id = p.id
JOIN afiliados_concepto_causacion cc ON cc.id = m.concepto_id
ORDER BY m.fila_excel, m.concepto_id;

-- No reemplaza porcentajes ya existentes ni elimina otras parametrizaciones.
-- La tabla se bloquea durante la transacción para evitar inserciones simultáneas.
LOCK TABLE afiliados_afiliado_concepto_causacion IN SHARE ROW EXCLUSIVE MODE;

INSERT INTO afiliados_afiliado_concepto_causacion
    (created, modified, afiliado_id, concepto_id, valor, detalle, porcentaje, facturar)
SELECT NOW(), NOW(), a.id, cc.id,
       calcular_valor_retencion_afiliado(
           a.id::integer, cc.tipo_retencion_id::integer, m.porcentaje,
           (SELECT valor::numeric FROM parametros_parametros WHERE parametro = 'iva_general' LIMIT 1)
       ),
       cc.nombre, m.porcentaje, true
FROM migracion_retenciones m
JOIN personas_persona p ON p.documento = m.documento
JOIN afiliados_afiliado a ON a.persona_id = p.id
JOIN afiliados_concepto_causacion cc ON cc.id = m.concepto_id
WHERE NOT EXISTS (
    SELECT 1 FROM afiliados_afiliado_concepto_causacion actual
    WHERE actual.afiliado_id = a.id AND actual.concepto_id = cc.id
)
RETURNING afiliado_id, concepto_id, porcentaje, valor;

-- Por seguridad no guarda los cambios. Tras revisar las consultas, las tarifas
-- omitidas y con respaldo, sustituya ROLLBACK por COMMIT si desea aplicarlo.
ROLLBACK;

