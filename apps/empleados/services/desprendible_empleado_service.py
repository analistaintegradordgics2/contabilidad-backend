import json
from datetime import date
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.nomina.models.contratos import ContratoNomina, DatosAportes, DatosPago
from apps.nomina.models.liquidacion import DetalleLiquidacionNomina, LiquidacionNomina
from apps.nomina.models.parametrizacion import NominaParametros
from apps.parametros.models.parametrizacion import Anio
from apps.parametros.services.empresa_service import EmpresaService
from apps.utils.render import Render


class DesprendibleEmpleadoService:
    """
    Servicio de negocio en `apps.empleados` para consultar liquidaciones de nómina
    liquidadas y generar desprendibles de pago en PDF para el Portal de Empleados.
    """

    MESES_CORTOS = {
        1: 'ene',
        2: 'feb',
        3: 'mar',
        4: 'abr',
        5: 'may',
        6: 'jun',
        7: 'jul',
        8: 'ago',
        9: 'sep',
        10: 'oct',
        11: 'nov',
        12: 'dic',
    }

    MESES_LARGOS = {
        1: 'Enero',
        2: 'Febrero',
        3: 'Marzo',
        4: 'Abril',
        5: 'Mayo',
        6: 'Junio',
        7: 'Julio',
        8: 'Agosto',
        9: 'Septiembre',
        10: 'Octubre',
        11: 'Noviembre',
        12: 'Diciembre',
    }

    @classmethod
    def _obtener_parametros_nomina(cls):
        registros = NominaParametros.objects.filter(
            parametro__in=[
                'licencias_no_remuneradas',
                'sueldo',
                'aux_transporte',
                'salud',
                'pension',
                'forma_liquidacion',
            ]
        ).values('parametro', 'valor')

        mapa = {item['parametro']: item['valor'] for item in registros}

        licencias_no_remuneradas = []
        raw_licencias = mapa.get('licencias_no_remuneradas')
        if raw_licencias:
            try:
                parsed = json.loads(raw_licencias)
                if isinstance(parsed, list):
                    licencias_no_remuneradas = [int(x) for x in parsed if str(x).isdigit()]
            except (ValueError, TypeError):
                licencias_no_remuneradas = []

        def _a_entero(clave):
            valor = str(mapa.get(clave) or '').strip()
            return int(valor) if valor.isdigit() else 0

        return {
            'licencias_no_remuneradas': set(licencias_no_remuneradas),
            'licencias_no_remuneradas_lista': licencias_no_remuneradas,
            'novedad_sueldo': _a_entero('sueldo'),
            'novedad_aux_transporte': _a_entero('aux_transporte'),
            'novedad_salud': _a_entero('salud'),
            'novedad_pension': _a_entero('pension'),
            'forma_liquidacion': str(mapa.get('forma_liquidacion') or 'quincenal').lower(),
        }

    @classmethod
    def _formatear_porcentaje(cls, valor_decimal):
        if valor_decimal is None:
            return ''
        numero = Decimal(str(valor_decimal))
        if numero == numero.to_integral():
            return f'{int(numero)}%'
        return f'{numero.normalize()}%'

    @classmethod
    def _formatear_banco_pago(cls, datos_pago):
        if not datos_pago:
            return {
                'banco': '',
                'tipo_cuenta': '',
                'numero_cuenta_enmascarado': '',
                'forma_pago': '',
                'resumen': 'Pago directo de nómina',
            }

        banco_nombre = (datos_pago.banco.nombre if datos_pago.banco_id and datos_pago.banco else '').strip()
        tipo_cuenta_nombre = (
            datos_pago.tipo_cuenta.nombre if datos_pago.tipo_cuenta_id and datos_pago.tipo_cuenta else ''
        ).strip()
        forma_pago_nombre = (
            datos_pago.forma_pago.nombre if datos_pago.forma_pago_id and datos_pago.forma_pago else ''
        ).strip()

        cuenta_limpia = str(datos_pago.numero_cuenta or '').strip()
        ultimos_digitos = cuenta_limpia[-4:] if len(cuenta_limpia) >= 4 else cuenta_limpia
        cuenta_enmascarada = f'****{ultimos_digitos}' if ultimos_digitos else ''

        partes = [p for p in [banco_nombre, tipo_cuenta_nombre, cuenta_enmascarada] if p]
        resumen = ' · '.join(partes[:2])
        if len(partes) == 3:
            resumen = f'{banco_nombre} · {tipo_cuenta_nombre} {cuenta_enmascarada}'
        elif not resumen:
            resumen = forma_pago_nombre or 'Pago directo de nómina'

        return {
            'banco': banco_nombre,
            'tipo_cuenta': tipo_cuenta_nombre,
            'numero_cuenta_enmascarado': cuenta_enmascarada,
            'forma_pago': forma_pago_nombre,
            'resumen': resumen,
        }

    @classmethod
    def _construir_etiquetas_periodo(cls, liquidacion):
        anio_num = int(liquidacion.anio.nombre or liquidacion.fecha_inicial.year)
        mes_num = int(liquidacion.mes.numero or liquidacion.fecha_inicial.month)
        mes_corto = cls.MESES_CORTOS.get(mes_num, '')
        mes_largo = cls.MESES_LARGOS.get(mes_num, liquidacion.mes.nombre or '')

        dia_ini = f'{liquidacion.fecha_inicial.day:02d}'
        dia_fin = f'{liquidacion.fecha_final.day:02d}'
        rango_liquidado = f'{dia_ini} {mes_corto} – {dia_fin} {mes_corto} {anio_num}'

        periodo_id = int(liquidacion.periodo_id or 1)
        if periodo_id == 1:
            etiqueta_periodo = 'Quincena 1'
            periodo_codigo = f'{anio_num}-{mes_num:02d}-Q1'
            periodo_titulo = f'1ª quincena {mes_corto} {anio_num}'
            descripcion_pdf = (
                f'Quincena del {dia_ini} de {mes_largo} al {dia_fin} de {mes_largo} de {anio_num}'
            )
        elif periodo_id == 2:
            etiqueta_periodo = 'Quincena 2'
            periodo_codigo = f'{anio_num}-{mes_num:02d}-Q2'
            periodo_titulo = f'2ª quincena {mes_corto} {anio_num}'
            descripcion_pdf = (
                f'Quincena del {dia_ini} de {mes_largo} al {dia_fin} de {mes_largo} de {anio_num}'
            )
        else:
            nombre_per = (liquidacion.periodo.nombre if liquidacion.periodo_id else 'Mensual').strip()
            etiqueta_periodo = nombre_per or 'Mensual'
            periodo_codigo = f'{anio_num}-{mes_num:02d}-M1'
            periodo_titulo = f'{etiqueta_periodo} {mes_corto} {anio_num}'
            descripcion_pdf = (
                f'{etiqueta_periodo} del {dia_ini} de {mes_largo} al {dia_fin} de {mes_largo} de {anio_num}'
            )

        return {
            'anio': anio_num,
            'mes': mes_num,
            'mes_nombre': mes_largo,
            'periodo_id': periodo_id,
            'quincena': periodo_id,
            'etiqueta_periodo': etiqueta_periodo,
            'periodo_codigo': periodo_codigo,
            'periodo_titulo': periodo_titulo,
            'rango_liquidado': rango_liquidado,
            'descripcion_periodo_pdf': descripcion_pdf,
        }

    @classmethod
    def _formatear_cantidad_concepto(cls, cantidad, tipo_valor_id, tipo_valor_nombre=''):
        cantidad_num = int(cantidad or 0)
        if tipo_valor_id == 1:
            return f'{cantidad_num} día' if cantidad_num == 1 else f'{cantidad_num} días'
        if tipo_valor_id == 2:
            return f'{cantidad_num} hora' if cantidad_num == 1 else f'{cantidad_num} horas'
        if tipo_valor_id == 3:
            return 'Valor fijo'
        if tipo_valor_nombre:
            return f'{cantidad_num} {tipo_valor_nombre.lower()}'
        return f'{cantidad_num}' if cantidad_num else 'Concepto'

    @classmethod
    def _resolver_sueldo_contrato(cls, contrato, anio_obj=None):
        if not contrato:
            return 0
        if getattr(contrato, 'salario_minimo', False) and anio_obj and anio_obj.salario_minimo:
            return int(round(Decimal(str(anio_obj.salario_minimo))))
        return int(round(Decimal(str(contrato.sueldo or 0))))

    @classmethod
    def _serializar_liquidacion(
        cls,
        liquidacion,
        detalles_liquidacion,
        parametros_nomina,
        datos_pago=None,
        datos_aportes=None,
    ):
        contrato = liquidacion.contrato
        licencias_no_rem = parametros_nomina['licencias_no_remuneradas']
        novedad_sueldo = parametros_nomina['novedad_sueldo']
        novedad_aux_transporte = parametros_nomina['novedad_aux_transporte']
        novedad_salud = parametros_nomina['novedad_salud']
        novedad_pension = parametros_nomina['novedad_pension']

        etiquetas = cls._construir_etiquetas_periodo(liquidacion)
        info_pago = cls._formatear_banco_pago(datos_pago)

        porcentaje_salud_txt = (
            cls._formatear_porcentaje(datos_aportes.porcentaje_salud) if datos_aportes else ''
        )
        porcentaje_pension_txt = (
            cls._formatear_porcentaje(datos_aportes.porcentaje_pension) if datos_aportes else ''
        )

        lista_devengados = []
        lista_deducciones = []
        descuento_licencias_devengado = Decimal('0.00')

        for det in detalles_liquidacion:
            valor_emp = Decimal(str(det.valor_empleado or 0))
            valor_pat = Decimal(str(det.valor_patrono or 0))

            # Excluir registros exclusivos de apropiaciones/aportes patronales
            if valor_pat > 0 and valor_emp <= 0:
                continue

            tipo_novedad_id = det.novedad.tipo_novedad_id if det.novedad_id else None
            tipo_valor_id = det.novedad.tipo_valor_novedad_id if det.novedad_id else None
            tipo_valor_nombre = (
                det.novedad.tipo_valor_novedad.nombre
                if det.novedad_id and det.novedad.tipo_valor_novedad_id
                else ''
            )

            concepto_base = str(det.descripcion or (det.novedad.nombre if det.novedad_id else '') or '').strip()
            es_licencia_no_rem = det.novedad_id in licencias_no_rem

            # 1. DEVENGADOS (tipo_novedad_id == 3 en Contabilidad)
            if tipo_novedad_id == 3 and (valor_emp > 0 or es_licencia_no_rem):
                if det.novedad_id == novedad_sueldo and contrato.tipo_contrato_id in (5, 6):
                    concepto_mostrar = 'APOYO Y SOSTENIMIENTO'
                else:
                    concepto_mostrar = concepto_base or 'Concepto devengado'

                if es_licencia_no_rem and valor_emp > 0:
                    descuento_licencias_devengado += valor_emp

                orden_dev = (
                    0
                    if det.novedad_id == novedad_sueldo
                    else (1 if det.novedad_id == novedad_aux_transporte else 2)
                )

                lista_devengados.append(
                    {
                        '_orden': (orden_dev, det.id),
                        'id_detalle': det.id,
                        'novedad_id': det.novedad_id,
                        'codigo': f'{int(det.novedad_id or 0):03d}',
                        'concepto': concepto_mostrar,
                        'cantidad_numero': int(det.cantidad or 0),
                        'cantidad': cls._formatear_cantidad_concepto(
                            det.cantidad, tipo_valor_id, tipo_valor_nombre
                        ),
                        'tipo_valor_id': tipo_valor_id,
                        'tipo_valor_nombre': tipo_valor_nombre,
                        'valor': int(round(valor_emp)),
                        'es_descuento_licencia': es_licencia_no_rem and valor_emp > 0,
                    }
                )

            # 2. DEDUCCIONES DEL EMPLEADO (tipo_novedad_id in (1, 2) y valor_empleado > 0)
            elif tipo_novedad_id in (1, 2) and valor_emp > 0:
                cantidad_txt = cls._formatear_cantidad_concepto(
                    det.cantidad, tipo_valor_id, tipo_valor_nombre
                )

                if det.novedad_id == novedad_salud and porcentaje_salud_txt:
                    detalle_deduccion = f'{porcentaje_salud_txt} · {cantidad_txt}'
                    tarifa_corta = porcentaje_salud_txt
                elif det.novedad_id == novedad_pension and porcentaje_pension_txt:
                    detalle_deduccion = f'{porcentaje_pension_txt} · {cantidad_txt}'
                    tarifa_corta = porcentaje_pension_txt
                elif tipo_valor_id in (1, 2):
                    detalle_deduccion = cantidad_txt
                    tarifa_corta = cantidad_txt
                else:
                    detalle_deduccion = 'Descuento del periodo'
                    tarifa_corta = 'Fijo'

                orden_ded = (
                    0
                    if det.novedad_id == novedad_salud
                    else (1 if det.novedad_id == novedad_pension else 2)
                )

                lista_deducciones.append(
                    {
                        '_orden': (orden_ded, det.id),
                        'id_detalle': det.id,
                        'novedad_id': det.novedad_id,
                        'codigo': f'{int(det.novedad_id or 0):03d}',
                        'concepto': concepto_base or 'Concepto deducido',
                        'cantidad_numero': int(det.cantidad or 0),
                        'detalle_base': detalle_deduccion,
                        'porcentaje': tarifa_corta,
                        'tipo_valor_id': tipo_valor_id,
                        'tipo_valor_nombre': tipo_valor_nombre,
                        'valor': int(round(valor_emp)),
                    }
                )

        lista_devengados.sort(key=lambda x: x['_orden'])
        lista_deducciones.sort(key=lambda x: x['_orden'])
        for item in lista_devengados:
            item.pop('_orden', None)
        for item in lista_deducciones:
            item.pop('_orden', None)

        # Totales alineados con `get_nominas_por_liquidar` y `get_pago_empleados`
        total_dev_cabecera = (
            Decimal(str(liquidacion.sueldo_trabajado or 0))
            + Decimal(str(liquidacion.auxilio_transporte or 0))
            + Decimal(str(liquidacion.otros_devengados or 0))
            - descuento_licencias_devengado
        )
        suma_dev_detalle = sum(
            (-item['valor'] if item.get('es_descuento_licencia') else item['valor'])
            for item in lista_devengados
        )
        total_devengado = int(round(total_dev_cabecera)) if total_dev_cabecera > 0 else max(0, suma_dev_detalle)

        total_ded_cabecera = (
            Decimal(str(liquidacion.salud or 0))
            + Decimal(str(liquidacion.pension or 0))
            + Decimal(str(liquidacion.otros_deducidos or 0))
        )
        suma_ded_detalle = sum(item['valor'] for item in lista_deducciones)
        total_deducciones = int(round(total_ded_cabecera)) if total_ded_cabecera > 0 else suma_ded_detalle

        neto_liquidacion = (
            int(round(Decimal(str(liquidacion.total))))
            if liquidacion.total is not None
            else max(0, total_devengado - total_deducciones)
        )

        fecha_pago_formateada = ''
        if liquidacion.fecha_pago:
            fecha_local = (
                timezone.localtime(liquidacion.fecha_pago)
                if timezone.is_aware(liquidacion.fecha_pago)
                else liquidacion.fecha_pago
            )
            fecha_pago_formateada = fecha_local.strftime('%Y-%m-%d')

        return {
            'id_liquidacion': liquidacion.id,
            'id_desprendible': f"NOM-{etiquetas['periodo_codigo']}-{liquidacion.id}",
            'anio': etiquetas['anio'],
            'mes': etiquetas['mes'],
            'mes_nombre': etiquetas['mes_nombre'],
            'periodo_id': etiquetas['periodo_id'],
            'quincena': etiquetas['quincena'],
            'etiqueta_periodo': etiquetas['etiqueta_periodo'],
            'periodo_codigo': etiquetas['periodo_codigo'],
            'periodo_titulo': etiquetas['periodo_titulo'],
            'descripcion_periodo_pdf': etiquetas['descripcion_periodo_pdf'],
            'rango_liquidado': etiquetas['rango_liquidado'],
            'fecha_inicial': liquidacion.fecha_inicial.isoformat() if liquidacion.fecha_inicial else '',
            'fecha_final': liquidacion.fecha_final.isoformat() if liquidacion.fecha_final else '',
            'dias_trabajados': int(liquidacion.dias_laborados or 0),
            'pagado': bool(liquidacion.pago),
            'estado_pago': 'Pagado' if liquidacion.pago else 'Liquidado',
            'fecha_pago': fecha_pago_formateada,
            'banco_pago': info_pago['resumen'],
            'forma_pago_detalle': info_pago,
            'cargo_liquidado': (contrato.cargo.nombre if contrato and contrato.cargo_id else '') or '',
            'tipo_contrato_liquidado': (
                contrato.tipo_contrato.nombre if contrato and contrato.tipo_contrato_id else ''
            ) or '',
            'sueldo_mensual_contrato': cls._resolver_sueldo_contrato(contrato, liquidacion.anio),
            'lista_devengados': lista_devengados,
            'lista_deducciones': lista_deducciones,
            'total_devengado': total_devengado,
            'total_deducciones': total_deducciones,
            'neto_pagado': neto_liquidacion,
        }

    @classmethod
    def _obtener_resumen_empleado(cls, persona):
        contrato_activo = (
            ContratoNomina.objects.select_related('cargo', 'tipo_contrato', 'centro_costo')
            .filter(persona=persona)
            .order_by('-estado', '-id')
            .first()
        )
        anio_reciente = Anio.objects.order_by('-nombre').first()

        return {
            'persona_id': persona.id,
            'documento': persona.documento,
            'nombre_completo': persona.n_completo,
            'correo': persona.email or '',
            'contrato_id': contrato_activo.id if contrato_activo else None,
            'cargo': (contrato_activo.cargo.nombre if contrato_activo and contrato_activo.cargo_id else '') or '',
            'departamento': (
                contrato_activo.centro_costo.nombre
                if contrato_activo and contrato_activo.centro_costo_id
                else ''
            ) or '',
            'tipo_contrato': (
                contrato_activo.tipo_contrato.nombre
                if contrato_activo and contrato_activo.tipo_contrato_id
                else ''
            ) or '',
            'sueldo_mensual': cls._resolver_sueldo_contrato(contrato_activo, anio_reciente),
            'fecha_ingreso': (
                contrato_activo.fecha_ingreso.strftime('%Y-%m-%d')
                if contrato_activo and contrato_activo.fecha_ingreso
                else ''
            ),
        }

    @classmethod
    def _obtener_anios_disponibles(cls, persona):
        anios_parametrizados = set(
            Anio.objects.exclude(nombre__isnull=True).values_list('nombre', flat=True)
        )
        anios_liquidados = set(
            LiquidacionNomina.objects.filter(
                contrato__persona=persona,
                estado=True,
                anio__nombre__isnull=False,
            ).values_list('anio__nombre', flat=True)
        )
        todos = {int(a) for a in (anios_parametrizados | anios_liquidados) if a}
        todos.add(date.today().year)
        return sorted(todos, reverse=True)

    @classmethod
    def _obtener_ultimo_desprendible_resumen(cls, persona):
        ultima_liq = (
            LiquidacionNomina.objects.select_related('periodo', 'mes', 'anio')
            .filter(contrato__persona=persona, estado=True)
            .order_by('-anio__nombre', '-mes__numero', '-periodo_id', '-id')
            .first()
        )
        if not ultima_liq:
            return None

        etiquetas = cls._construir_etiquetas_periodo(ultima_liq)
        return {
            'id_liquidacion': ultima_liq.id,
            'anio': etiquetas['anio'],
            'mes': etiquetas['mes'],
            'mes_nombre': etiquetas['mes_nombre'],
            'etiqueta_mes_anio': f"{etiquetas['mes_nombre']} {etiquetas['anio']}",
            'periodo_id': etiquetas['periodo_id'],
            'etiqueta_periodo': etiquetas['etiqueta_periodo'],
            'periodo_titulo': etiquetas['periodo_titulo'],
            'neto_pagado': int(round(Decimal(str(ultima_liq.total or 0)))),
            'pagado': bool(ultima_liq.pago),
        }

    @classmethod
    def consultar_desprendibles_periodo(cls, persona, anio, mes):
        """
        Retorna las liquidaciones activas (`estado=True`) del colaborador para el año y mes
        indicados (ambos periodos si están liquidados, solo Quincena 1 si falta la 2, o lista vacía).
        """
        anio_num = int(anio)
        mes_num = int(mes)
        mes_str_dos_digitos = f'{mes_num:02d}'

        liquidaciones = list(
            LiquidacionNomina.objects.select_related(
                'periodo',
                'mes',
                'anio',
                'contrato',
                'contrato__persona',
                'contrato__cargo',
                'contrato__tipo_contrato',
                'contrato__centro_costo',
                'documento',
                'usuario_pago',
            )
            .filter(
                contrato__persona=persona,
                anio__nombre=anio_num,
                estado=True,
            )
            .filter(Q(mes__numero=mes_str_dos_digitos) | Q(mes__numero=str(mes_num)))
            .order_by('periodo_id', 'fecha_inicial', 'id')
        )

        parametros_nomina = cls._obtener_parametros_nomina()
        desprendibles_serializados = []

        if liquidaciones:
            liquidacion_ids = [liq.id for liq in liquidaciones]
            contrato_ids = list({liq.contrato_id for liq in liquidaciones if liq.contrato_id})

            detalles_por_liquidacion = {liq_id: [] for liq_id in liquidacion_ids}
            for det in (
                DetalleLiquidacionNomina.objects.select_related(
                    'novedad',
                    'novedad__tipo_novedad',
                    'novedad__tipo_valor_novedad',
                )
                .filter(liquidacion_id__in=liquidacion_ids)
                .order_by('id')
            ):
                detalles_por_liquidacion.setdefault(det.liquidacion_id, []).append(det)

            mapa_datos_pago = {
                dp.contrato_id: dp
                for dp in DatosPago.objects.select_related(
                    'banco', 'tipo_cuenta', 'forma_pago', 'medio_pago'
                ).filter(contrato_id__in=contrato_ids)
            }
            mapa_datos_aportes = {
                da.contrato_id: da
                for da in DatosAportes.objects.select_related(
                    'entidad_salud', 'entidad_pension'
                ).filter(contrato_id__in=contrato_ids)
            }

            for liq in liquidaciones:
                desprendibles_serializados.append(
                    cls._serializar_liquidacion(
                        liquidacion=liq,
                        detalles_liquidacion=detalles_por_liquidacion.get(liq.id, []),
                        parametros_nomina=parametros_nomina,
                        datos_pago=mapa_datos_pago.get(liq.contrato_id),
                        datos_aportes=mapa_datos_aportes.get(liq.contrato_id),
                    )
                )

        return {
            'anio': anio_num,
            'mes': mes_num,
            'mes_nombre': cls.MESES_LARGOS.get(mes_num, ''),
            'forma_liquidacion': parametros_nomina['forma_liquidacion'],
            'total_periodos_liquidados': len(desprendibles_serializados),
            'anios_disponibles': cls._obtener_anios_disponibles(persona),
            'empleado': cls._obtener_resumen_empleado(persona),
            'ultimo_desprendible_resumen': cls._obtener_ultimo_desprendible_resumen(persona),
            'desprendibles': desprendibles_serializados,
        }

    @classmethod
    def generar_pdf_desprendible_empleado(cls, persona, liquidacion_id):
        """
        Genera el PDF oficial del desprendible de pago reutilizando la plantilla corporativa
        `pdf/nomina/desprendibles.html` de Contabilidad, validando que la liquidación
        pertenezca estrictamente al documento del empleado autenticado.
        """
        liquidacion = (
            LiquidacionNomina.objects.select_related(
                'periodo',
                'mes',
                'anio',
                'contrato',
                'contrato__persona',
                'contrato__cargo',
                'contrato__tipo_contrato',
            )
            .filter(id=liquidacion_id, contrato__persona=persona, estado=True)
            .first()
        )

        if not liquidacion:
            raise NotFound(
                'No se encontró el desprendible solicitado para el empleado autenticado.'
            )

        parametros_nomina = cls._obtener_parametros_nomina()
        licencias_no_rem = parametros_nomina['licencias_no_remuneradas']
        etiquetas = cls._construir_etiquetas_periodo(liquidacion)
        contrato = liquidacion.contrato

        detalles_qs = (
            DetalleLiquidacionNomina.objects.select_related(
                'novedad',
                'novedad__tipo_novedad',
                'novedad__tipo_valor_novedad',
            )
            .filter(liquidacion_id=liquidacion.id)
            .order_by('id')
        )

        items_empleado_pdf = []
        descuento_licencias_devengado = Decimal('0.00')

        for det in detalles_qs:
            valor_emp = Decimal(str(det.valor_empleado or 0))
            valor_pat = Decimal(str(det.valor_patrono or 0))
            if valor_pat > 0 and valor_emp <= 0:
                continue

            if det.novedad_id in licencias_no_rem and valor_emp > 0:
                descuento_licencias_devengado += valor_emp

            items_empleado_pdf.append(
                {
                    'id': det.id,
                    'novedad_id': det.novedad_id,
                    'descripcion': det.descripcion or (det.novedad.nombre if det.novedad_id else ''),
                    'cantidad': int(det.cantidad or 0),
                    'valor': int(round(valor_emp)),
                    'tipo_novedad': det.novedad.tipo_novedad_id if det.novedad_id else None,
                    'tipo_valor_novedad_id': (
                        det.novedad.tipo_valor_novedad_id if det.novedad_id else None
                    ),
                    'tipo_valor_novedad': (
                        det.novedad.tipo_valor_novedad.nombre
                        if det.novedad_id and det.novedad.tipo_valor_novedad_id
                        else ''
                    ),
                }
            )

        total_devengados = int(
            round(
                Decimal(str(liquidacion.sueldo_trabajado or 0))
                + Decimal(str(liquidacion.auxilio_transporte or 0))
                + Decimal(str(liquidacion.otros_devengados or 0))
                - descuento_licencias_devengado
            )
        )
        total_deducidos = int(
            round(
                Decimal(str(liquidacion.salud or 0))
                + Decimal(str(liquidacion.pension or 0))
                + Decimal(str(liquidacion.otros_deducidos or 0))
            )
        )
        total_neto = int(round(Decimal(str(liquidacion.total or 0))))

        item_liquidacion_pdf = {
            'id': liquidacion.id,
            'documento': persona.documento,
            'nombre': (persona.n_completo or '').upper(),
            'cargo': (contrato.cargo.nombre if contrato and contrato.cargo_id else '') or '',
            'sueldo': cls._resolver_sueldo_contrato(contrato, liquidacion.anio),
            'tipo_contrato': contrato.tipo_contrato_id if contrato else None,
            'tipo_contrato_nombre': (
                contrato.tipo_contrato.nombre if contrato and contrato.tipo_contrato_id else ''
            ) or '',
            'empleado': items_empleado_pdf,
            'total_devengados': total_devengados,
            'total_deducidos': total_deducidos,
            'total': total_neto,
        }

        empresa = EmpresaService.obtener_datos_empresa()
        parametros_plantilla = {
            'empresa': empresa,
            'liquidaciones': [item_liquidacion_pdf],
            'periodo': etiquetas['descripcion_periodo_pdf'],
            'licencias_no_remuneradas': parametros_nomina['licencias_no_remuneradas_lista'],
            'novedad_sueldo': parametros_nomina['novedad_sueldo'],
        }

        nombre_pdf = f"Desprendible_{persona.documento}_{etiquetas['periodo_codigo']}"
        return Render.render_pdfkit(
            'pdf/nomina/desprendible_empleado.html',
            parametros_plantilla,
            nombre_pdf,
        )
