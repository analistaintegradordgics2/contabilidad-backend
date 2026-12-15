import calendar
from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import NotFound

from apps.empleados.services.certificado_empleado_service import CertificadoEmpleadoService
from apps.empleados.services.incapacidad_empleado_service import (
    IncapacidadEmpleadoNominaService,
)
from apps.nomina.models.contratos import (
    ContratoNomina,
    ContratoNominaNovedades,
    ContratoNovedadesPeriodos,
)
from apps.nomina.models.novedades import Novedad, NovedadesCentroCosto
from apps.nomina.models.vacaciones import Vacaciones
from apps.nomina.serializers.vacaciones import VacacionesSerializer
from apps.parametros.models.parametrizacion import Anio
from apps.parametros.services.empresa_service import EmpresaService
from apps.utils.render import Render


MESES_CORTOS_ES = {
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


class VacacionEmpleadoService:
    """
    Servicio en `apps.empleados` (Contabilidad) para el módulo de Vacaciones:
    1. Consulta periodos causados (desde 2026-2027 en adelante) y datos salariales reales.
    2. Registra, edita y anula novedades de vacaciones en `nomina_contratonominanovedades`
       con `vacaciones=True` y `vacaciones_liquidadas=False` (pendiente de liquidación)
       junto con sus periodos en `nomina_contratonovedadesperiodos`.
    3. Consulta liquidaciones emitidas en `nomina_vacaciones` + proyección de 2 quincenas
       y genera el PDF oficial usando `pdf/nomina/vacaciones.html`.
    """

    ANIO_INICIO_CONTROL_VACACIONES = 2026
    NOVEDAD_ID_VACACIONES_DISFRUTADAS = 16

    @staticmethod
    def _a_fecha(valor):
        if valor is None:
            return None
        if isinstance(valor, str):
            texto = valor.strip()[:10]
            if not texto:
                return None
            return datetime.strptime(texto, '%Y-%m-%d').date()
        if hasattr(valor, 'date') and callable(valor.date):
            return valor.date()
        return valor

    @staticmethod
    def _sumar_anios(fecha_base, anios):
        anio_destino = fecha_base.year + anios
        ultimo_dia = calendar.monthrange(anio_destino, fecha_base.month)[1]
        return date(anio_destino, fecha_base.month, min(fecha_base.day, ultimo_dia))

    @classmethod
    def _formatear_fecha_corta(cls, fecha_val):
        f = cls._a_fecha(fecha_val)
        if not f:
            return ''
        return f'{f.day:02d} {MESES_CORTOS_ES.get(f.month, "")} {f.year}'

    @classmethod
    def _resolver_contrato_empleado(cls, persona, solo_activo=False):
        qs = ContratoNomina.objects.select_related(
            'cargo',
            'tipo_contrato',
            'centro_costo',
        ).filter(persona=persona)
        if solo_activo:
            qs = qs.filter(estado=True)
        return qs.order_by('-estado', '-id').first()

    @classmethod
    def _construir_resumen_contrato(cls, contrato):
        if not contrato:
            return None
        anio_reciente = Anio.objects.order_by('-nombre').first()
        sueldo_mensual = CertificadoEmpleadoService._resolver_sueldo_contrato(
            contrato, anio_reciente
        )
        auxilio_transporte = CertificadoEmpleadoService._resolver_auxilio_transporte(
            contrato, anio_reciente
        )
        fecha_ingreso = cls._a_fecha(contrato.fecha_ingreso)
        return {
            'contrato_id': contrato.id,
            'cargo': contrato.cargo.nombre if contrato.cargo_id and contrato.cargo else '',
            'departamento': (
                contrato.centro_costo.nombre
                if contrato.centro_costo_id and contrato.centro_costo
                else ''
            ),
            'tipo_contrato': (
                contrato.tipo_contrato.nombre
                if contrato.tipo_contrato_id and contrato.tipo_contrato
                else ''
            ),
            'fecha_ingreso': fecha_ingreso.strftime('%Y-%m-%d') if fecha_ingreso else '',
            'sueldo_mensual': sueldo_mensual,
            'auxilio_transporte': auxilio_transporte,
        }

    @classmethod
    def _es_novedad_vacaciones_dinero(cls, novedad_contrato):
        nombre_nov = ''
        if novedad_contrato.novedad_id and novedad_contrato.novedad:
            nombre_nov = str(getattr(novedad_contrato.novedad, 'nombre', '') or '').upper()
        desc = str(novedad_contrato.descripcion or '').upper()
        texto = f'{nombre_nov} {desc}'
        return 'COMPENSAD' in texto or 'DINERO' in texto

    @classmethod
    def _asegurar_novedad_vacaciones(cls, centro_costo_id, user=None):
        novedad = Novedad.objects.filter(id=cls.NOVEDAD_ID_VACACIONES_DISFRUTADAS).first()
        if not novedad:
            novedad = Novedad.objects.filter(nombre__icontains='VACACIONES DISFRUTADAS').first()
        if not novedad:
            raise serializers.ValidationError(
                'No existe la novedad "VACACIONES DISFRUTADAS" parametrizada en Contabilidad.'
            )

        novedad_ccosto = (
            NovedadesCentroCosto.objects.filter(
                novedades=novedad,
                centro_costos_id=centro_costo_id,
                eliminado=False,
            )
            .order_by('id')
            .first()
        )
        if not novedad_ccosto:
            novedad_ccosto = (
                NovedadesCentroCosto.objects.filter(
                    novedades=novedad,
                    eliminado=False,
                )
                .order_by('id')
                .first()
            )
        if not novedad_ccosto:
            novedad_ccosto = IncapacidadEmpleadoNominaService._asegurar_novedad_centro_costo(
                novedad, centro_costo_id, user=user
            )

        return novedad, novedad_ccosto

    @classmethod
    def _validar_sin_traslape_vacaciones(
        cls, contrato, fecha_inicio, fecha_fin, excluir_novedad_id=None
    ):
        qs = ContratoNominaNovedades.objects.filter(
            contrato=contrato,
            vacaciones=True,
            eliminado=False,
        )
        if excluir_novedad_id:
            qs = qs.exclude(id=excluir_novedad_id)

        for existente in qs:
            ex_ini = cls._a_fecha(existente.fecha_inicial)
            ex_fin = cls._a_fecha(existente.fecha_final) or ex_ini
            if not ex_ini or not ex_fin:
                continue
            if fecha_inicio <= ex_fin and fecha_fin >= ex_ini:
                raise serializers.ValidationError(
                    f'Ya existe un registro de vacaciones en Contabilidad del {ex_ini} al {ex_fin} '
                    'que se cruza con las fechas solicitadas.'
                )

    @classmethod
    def _construir_descripcion_vacaciones(cls, datos_validados):
        partes = ['Vacaciones solicitadas desde Portal de Empleados']
        periodo_afectado = str(datos_validados.get('periodo_afectado') or '').strip()
        if periodo_afectado:
            partes.append(f'({periodo_afectado})')
        dias_cruce = float(datos_validados.get('dias_cruce_permisos') or 0)
        if dias_cruce > 0:
            partes.append(f'- Cruce permisos: {dias_cruce:g}d')
        dias_dinero = float(datos_validados.get('dias_compensados_dinero') or 0)
        if dias_dinero > 0:
            partes.append(f'- {dias_dinero:g}d en dinero')
        obs = str(datos_validados.get('observacion') or '').strip()
        if obs:
            partes.append(f'- {obs}')
        return ' '.join(partes)

    @classmethod
    def _resolver_fechas_periodo_causacion(cls, persona, datos_validados):
        per_ini = cls._a_fecha(datos_validados.get('periodo_ini_vacaciones'))
        per_fin = cls._a_fecha(datos_validados.get('periodo_fin_vacaciones'))
        if per_ini and per_fin:
            return per_ini, per_fin

        resumen = cls.consultar_periodos_vacaciones(persona)
        periodos = resumen.get('periodos') or []
        if periodos:
            primer_periodo = periodos[0]
            return (
                cls._a_fecha(primer_periodo.get('fecha_inicio_periodo')),
                cls._a_fecha(primer_periodo.get('fecha_fin_periodo')),
            )

        fecha_ini = cls._a_fecha(datos_validados['fecha_inicio'])
        return date(fecha_ini.year - 1, fecha_ini.month, min(fecha_ini.day, 28)), fecha_ini

    @classmethod
    @transaction.atomic
    def registrar_vacaciones_nomina(cls, persona, datos_validados, user=None):
        contrato = cls._resolver_contrato_empleado(persona, solo_activo=True)
        if not contrato:
            raise NotFound(
                'El colaborador no cuenta con un contrato de nómina activo en Contabilidad.'
            )

        fecha_inicio = cls._a_fecha(datos_validados['fecha_inicio'])
        fecha_fin = cls._a_fecha(datos_validados['fecha_fin'])
        fecha_regreso = cls._a_fecha(datos_validados.get('fecha_regreso')) or (
            fecha_fin + timedelta(days=1)
        )
        if fecha_fin < fecha_inicio:
            raise serializers.ValidationError(
                {'fecha_fin': 'La fecha fin debe ser igual o posterior a la fecha de inicio.'}
            )

        cls._validar_sin_traslape_vacaciones(contrato, fecha_inicio, fecha_fin)

        forma_liquidacion = IncapacidadEmpleadoNominaService._obtener_forma_liquidacion()
        periodos_rango = IncapacidadEmpleadoNominaService.calcular_periodos_rango(
            fecha_inicio, fecha_fin, forma_liquidacion=forma_liquidacion
        )
        IncapacidadEmpleadoNominaService._validar_periodos_no_liquidados(contrato, periodos_rango)

        novedad, novedad_ccosto = cls._asegurar_novedad_vacaciones(
            contrato.centro_costo_id, user=user
        )
        per_ini, per_fin = cls._resolver_fechas_periodo_causacion(persona, datos_validados)

        dias_periodos = sum(int(p['valor']) for p in periodos_rango)
        dias_calendario = int(datos_validados.get('dias_calendario_totales') or 0)
        dias_dinero = int(round(float(datos_validados.get('dias_compensados_dinero') or 0)))
        valor_total_dias = max(1, (dias_periodos or dias_calendario) + dias_dinero)

        dt_inicial = datetime(
            fecha_inicio.year, fecha_inicio.month, fecha_inicio.day, 0, 0, 0, tzinfo=dt_timezone.utc
        )
        dt_final = datetime(
            fecha_fin.year, fecha_fin.month, fecha_fin.day, 23, 59, 0, tzinfo=dt_timezone.utc
        )

        novedad_creada = ContratoNominaNovedades.objects.create(
            contrato=contrato,
            descripcion=cls._construir_descripcion_vacaciones(datos_validados),
            centro_costos_novedades=novedad_ccosto,
            fecha_inicial=dt_inicial,
            fecha_final=dt_final,
            valor=valor_total_dias,
            eliminado=False,
            novedad=novedad,
            porcentaje_liquidacion=Decimal('100.00'),
            vacaciones=True,
            periodo_ini_vacaciones=per_ini,
            periodo_fin_vacaciones=per_fin,
            fecha_reintegro=fecha_regreso,
            vacaciones_liquidadas=False,
            uc_id=getattr(user, 'id', None),
        )

        for grupo in periodos_rango:
            ContratoNovedadesPeriodos.objects.create(
                valor=int(grupo['valor']),
                mes=grupo['mes'],
                anio=grupo['anio'],
                fecha_ini=grupo['fecha_ini'],
                fecha_fin=grupo['fecha_fin'],
                contrato_novedades=novedad_creada,
                periodo_id=int(grupo['periodo_id']),
                contrato=contrato,
                vacaciones=True,
            )

        return {
            'sincronizado': True,
            'contrato_id': contrato.id,
            'cargo': contrato.cargo.nombre if contrato.cargo_id and contrato.cargo else '',
            'contabilidad_novedad_id': novedad_creada.id,
            'novedad_homologada_id': novedad.id,
            'novedad_homologada_nombre': novedad.nombre,
            'vacaciones_liquidadas': False,
            'dias_nomina': valor_total_dias,
            'periodos': [
                {
                    'anio': g['anio'],
                    'mes': g['mes'],
                    'periodo_id': g['periodo_id'],
                    'valor': g['valor'],
                    'etiqueta': g['etiqueta'],
                }
                for g in periodos_rango
            ],
        }

    @classmethod
    @transaction.atomic
    def actualizar_vacaciones_nomina(cls, persona, datos_validados, user=None):
        novedad_id = datos_validados.get('contabilidad_novedad_id')
        if not novedad_id:
            return cls.registrar_vacaciones_nomina(persona, datos_validados, user=user)

        contrato = cls._resolver_contrato_empleado(persona, solo_activo=True)
        if not contrato:
            raise NotFound(
                'El colaborador no cuenta con un contrato de nómina activo en Contabilidad.'
            )

        instancia = (
            ContratoNominaNovedades.objects.select_related('novedad')
            .filter(id=novedad_id, contrato=contrato, vacaciones=True, eliminado=False)
            .first()
        )
        if not instancia:
            return cls.registrar_vacaciones_nomina(persona, datos_validados, user=user)

        if instancia.vacaciones_liquidadas:
            raise serializers.ValidationError(
                'Estas vacaciones ya fueron liquidadas en Contabilidad y no pueden modificarse.'
            )

        fecha_inicio = cls._a_fecha(datos_validados['fecha_inicio'])
        fecha_fin = cls._a_fecha(datos_validados['fecha_fin'])
        fecha_regreso = cls._a_fecha(datos_validados.get('fecha_regreso')) or (
            fecha_fin + timedelta(days=1)
        )
        if fecha_fin < fecha_inicio:
            raise serializers.ValidationError(
                {'fecha_fin': 'La fecha fin debe ser igual o posterior a la fecha de inicio.'}
            )

        cls._validar_sin_traslape_vacaciones(
            contrato, fecha_inicio, fecha_fin, excluir_novedad_id=instancia.id
        )

        forma_liquidacion = IncapacidadEmpleadoNominaService._obtener_forma_liquidacion()
        periodos_rango = IncapacidadEmpleadoNominaService.calcular_periodos_rango(
            fecha_inicio, fecha_fin, forma_liquidacion=forma_liquidacion
        )
        IncapacidadEmpleadoNominaService._validar_periodos_no_liquidados(contrato, periodos_rango)

        per_ini, per_fin = cls._resolver_fechas_periodo_causacion(persona, datos_validados)
        dias_periodos = sum(int(p['valor']) for p in periodos_rango)
        dias_calendario = int(datos_validados.get('dias_calendario_totales') or 0)
        dias_dinero = int(round(float(datos_validados.get('dias_compensados_dinero') or 0)))
        valor_total_dias = max(1, (dias_periodos or dias_calendario) + dias_dinero)

        instancia.descripcion = cls._construir_descripcion_vacaciones(datos_validados)
        instancia.fecha_inicial = datetime(
            fecha_inicio.year, fecha_inicio.month, fecha_inicio.day, 0, 0, 0, tzinfo=dt_timezone.utc
        )
        instancia.fecha_final = datetime(
            fecha_fin.year, fecha_fin.month, fecha_fin.day, 23, 59, 0, tzinfo=dt_timezone.utc
        )
        instancia.valor = valor_total_dias
        instancia.periodo_ini_vacaciones = per_ini
        instancia.periodo_fin_vacaciones = per_fin
        instancia.fecha_reintegro = fecha_regreso
        instancia.um_id = getattr(user, 'id', None)
        instancia.save()

        ContratoNovedadesPeriodos.objects.filter(contrato_novedades=instancia).delete()
        for grupo in periodos_rango:
            ContratoNovedadesPeriodos.objects.create(
                valor=int(grupo['valor']),
                mes=grupo['mes'],
                anio=grupo['anio'],
                fecha_ini=grupo['fecha_ini'],
                fecha_fin=grupo['fecha_fin'],
                contrato_novedades=instancia,
                periodo_id=int(grupo['periodo_id']),
                contrato=contrato,
                vacaciones=True,
            )

        return {
            'sincronizado': True,
            'contrato_id': contrato.id,
            'cargo': contrato.cargo.nombre if contrato.cargo_id and contrato.cargo else '',
            'contabilidad_novedad_id': instancia.id,
            'novedad_homologada_id': instancia.novedad_id,
            'novedad_homologada_nombre': (
                instancia.novedad.nombre if instancia.novedad_id and instancia.novedad else ''
            ),
            'vacaciones_liquidadas': False,
            'dias_nomina': valor_total_dias,
            'periodos': [
                {
                    'anio': g['anio'],
                    'mes': g['mes'],
                    'periodo_id': g['periodo_id'],
                    'valor': g['valor'],
                    'etiqueta': g['etiqueta'],
                }
                for g in periodos_rango
            ],
        }

    @classmethod
    @transaction.atomic
    def anular_vacaciones_nomina(cls, persona, contabilidad_novedad_id, user=None):
        if not contabilidad_novedad_id:
            return {'anulado': True}

        instancia = (
            ContratoNominaNovedades.objects.filter(
                id=contabilidad_novedad_id,
                contrato__persona=persona,
                vacaciones=True,
            )
            .first()
        )
        if not instancia or instancia.eliminado:
            return {'anulado': True}

        if instancia.vacaciones_liquidadas:
            raise serializers.ValidationError(
                'Estas vacaciones ya fueron liquidadas en Contabilidad y no pueden cancelarse.'
            )

        ContratoNovedadesPeriodos.objects.filter(contrato_novedades=instancia).delete()
        instancia.eliminado = True
        instancia.um_id = getattr(user, 'id', None)
        instancia.save(update_fields=['eliminado', 'um_id', 'modified'])
        return {'anulado': True, 'contabilidad_novedad_id': instancia.id}

    @classmethod
    def consultar_periodos_vacaciones(cls, persona):
        contrato = cls._resolver_contrato_empleado(persona)
        if not contrato:
            return {
                'periodos': [],
                'empleado': None,
            }

        datos_contrato = cls._construir_resumen_contrato(contrato)
        fecha_ingreso = cls._a_fecha(contrato.fecha_ingreso)
        hoy = date.today()
        fecha_corte = cls._a_fecha(contrato.fecha_retiro) or hoy

        if not fecha_ingreso or fecha_ingreso > fecha_corte:
            return {
                'periodos': [],
                'empleado': datos_contrato,
            }

        # Construir periodos anuales (15 días hábiles completos por periodo desde 2026-2027 en adelante)
        periodos_raw = []
        indice = 0
        while True:
            ini = cls._sumar_anios(fecha_ingreso, indice)
            fin = cls._sumar_anios(fecha_ingreso, indice + 1) - timedelta(days=1)
            if ini > fecha_corte:
                break

            es_completo = fin <= fecha_corte
            dias_causados = 15.0

            if ini.year >= cls.ANIO_INICIO_CONTROL_VACACIONES:
                periodos_raw.append(
                    {
                        'id_periodo': f'PER-VAC-{contrato.id}-{ini.year}-{fin.year}',
                        'nombre_periodo': f'Periodo {ini.year} – {fin.year}',
                        'rango_causacion': (
                            f'{cls._formatear_fecha_corta(ini)} – {cls._formatear_fecha_corta(fin)}'
                        ),
                        'fecha_inicio_periodo': ini.strftime('%Y-%m-%d'),
                        'fecha_fin_periodo': fin.strftime('%Y-%m-%d'),
                        'ini_date': ini,
                        'fin_date': fin,
                        'es_completo': es_completo,
                        'dias_causados_ley': dias_causados,
                        'dias_disfrutados_previos': 0.0,
                        'dias_pagados_dinero_previos': 0.0,
                        'dias_cruzados_permisos': 0.0,
                    }
                )
            indice += 1
            if not es_completo:
                break

        if not periodos_raw:
            return {
                'periodos': [],
                'empleado': datos_contrato,
            }

        fecha_minima_control = periodos_raw[0]['ini_date']

        # Aplicar novedades reales de vacaciones registradas en Contabilidad desde el corte 2026-2027
        novedades_vac = (
            ContratoNominaNovedades.objects.select_related('novedad')
            .filter(contrato=contrato, vacaciones=True, eliminado=False)
            .order_by('periodo_ini_vacaciones', 'fecha_inicial', 'id')
        )

        for nov in novedades_vac:
            dias_nov = float(nov.valor or 0)
            if dias_nov <= 0:
                continue

            per_ini = cls._a_fecha(nov.periodo_ini_vacaciones)
            fecha_nov_ini = cls._a_fecha(nov.fecha_inicial)
            fecha_referencia = per_ini or fecha_nov_ini
            if fecha_referencia and fecha_referencia < fecha_minima_control:
                continue

            es_dinero = cls._es_novedad_vacaciones_dinero(nov)
            campo_destino = (
                'dias_pagados_dinero_previos' if es_dinero else 'dias_disfrutados_previos'
            )

            # Intentar asignar al periodo exacto si la novedad tiene periodo_ini_vacaciones
            if per_ini:
                for p in periodos_raw:
                    if p['ini_date'] <= per_ini <= p['fin_date']:
                        usado_actual = (
                            p['dias_disfrutados_previos']
                            + p['dias_pagados_dinero_previos']
                            + p['dias_cruzados_permisos']
                        )
                        cupo = max(0.0, p['dias_causados_ley'] - usado_actual)
                        tomar = min(dias_nov, cupo) if cupo > 0 else dias_nov
                        p[campo_destino] = round(p[campo_destino] + tomar, 1)
                        dias_nov = round(dias_nov - tomar, 1)
                        break

            # Remanente o novedades sin periodo específico -> consumo FIFO del más antiguo al más reciente
            if dias_nov > 0:
                for p in periodos_raw:
                    if dias_nov <= 0:
                        break
                    usado_actual = (
                        p['dias_disfrutados_previos']
                        + p['dias_pagados_dinero_previos']
                        + p['dias_cruzados_permisos']
                    )
                    cupo = max(0.0, p['dias_causados_ley'] - usado_actual)
                    if cupo <= 0:
                        continue
                    tomar = min(dias_nov, cupo)
                    p[campo_destino] = round(p[campo_destino] + tomar, 1)
                    dias_nov = round(dias_nov - tomar, 1)

        # Filtrar periodos con saldo disponible (o dejar el más reciente si todos están en 0)
        periodos_con_saldo = []
        for idx, p in enumerate(periodos_raw):
            usado = (
                p['dias_disfrutados_previos']
                + p['dias_pagados_dinero_previos']
                + p['dias_cruzados_permisos']
            )
            disponibles = round(max(0.0, p['dias_causados_ley'] - usado), 1)
            es_ultimo = idx == len(periodos_raw) - 1
            if disponibles > 0 or es_ultimo:
                periodos_con_saldo.append(
                    {
                        'id_periodo': p['id_periodo'],
                        'nombre_periodo': p['nombre_periodo'],
                        'rango_causacion': p['rango_causacion'],
                        'fecha_inicio_periodo': p['fecha_inicio_periodo'],
                        'fecha_fin_periodo': p['fecha_fin_periodo'],
                        'es_periodo_acumulado': not es_ultimo,
                        'dias_causados_ley': p['dias_causados_ley'],
                        'dias_disfrutados_previos': p['dias_disfrutados_previos'],
                        'dias_pagados_dinero_previos': p['dias_pagados_dinero_previos'],
                        'dias_cruzados_permisos': p['dias_cruzados_permisos'],
                        'dias_disponibles': disponibles,
                        'tope_maximo_dinero_periodo': 7.0,
                    }
                )

        return {
            'periodos': periodos_con_saldo,
            'empleado': datos_contrato,
        }

    @classmethod
    def _construir_proyeccion_quincenas(cls, vacacion, contrato, auxilio_mensual=0):
        sueldo_mensual = int(round(Decimal(str(vacacion.sueldo or contrato.sueldo or 0))))
        salario_dia = int(round(Decimal(sueldo_mensual) / Decimal('30')))
        auxilio_dia = int(round(Decimal(auxilio_mensual) / Decimal('30')))

        periodos_nov = list(
            ContratoNovedadesPeriodos.objects.select_related('periodo')
            .filter(contrato_novedades_id=vacacion.contrato_novedades_id)
            .order_by('anio', 'mes', 'periodo_id', 'id')
        )

        extractos = []
        if periodos_nov:
            for idx, p_nov in enumerate(periodos_nov[:2]):
                dias_vac = min(15, max(0, int(p_nov.valor or 0)))
                dias_trab = max(0, 15 - dias_vac)
                devengado = dias_trab * (salario_dia + auxilio_dia)
                deducciones = int(round(Decimal(dias_trab * salario_dia) * Decimal('0.08')))
                neto = max(0, devengado - deducciones)
                nombre_periodo = (
                    p_nov.periodo.nombre
                    if p_nov.periodo_id and p_nov.periodo
                    else (
                        'Primera quincena siguiente'
                        if idx == 0
                        else 'Segunda quincena siguiente'
                    )
                )
                rango = ''
                if p_nov.fecha_ini and p_nov.fecha_fin:
                    rango = (
                        f'{cls._formatear_fecha_corta(p_nov.fecha_ini)} – '
                        f'{cls._formatear_fecha_corta(p_nov.fecha_fin)}'
                    )
                extractos.append(
                    {
                        'titulo_quincena': f'{nombre_periodo} ({p_nov.mes}/{p_nov.anio})',
                        'rango_quincena': rango,
                        'dias_en_vacaciones_ya_pagados': dias_vac,
                        'dias_ordinarios_trabajados': dias_trab,
                        'valor_devengado_ordinario': devengado,
                        'valor_deducciones_quincena': deducciones,
                        'neto_a_recibir_quincena': neto,
                    }
                )

        dias_totales = int(vacacion.dias or 0)
        while len(extractos) < 2:
            idx = len(extractos)
            dias_ya_cubiertos = sum(e['dias_en_vacaciones_ya_pagados'] for e in extractos)
            dias_restantes = max(0, dias_totales - dias_ya_cubiertos)
            dias_vac = min(15, dias_restantes)
            dias_trab = max(0, 15 - dias_vac)
            devengado = dias_trab * (salario_dia + auxilio_dia)
            deducciones = int(round(Decimal(dias_trab * salario_dia) * Decimal('0.08')))
            neto = max(0, devengado - deducciones)
            extractos.append(
                {
                    'titulo_quincena': (
                        'Primera quincena siguiente' if idx == 0 else 'Segunda quincena siguiente'
                    ),
                    'rango_quincena': 'Proyección estimada',
                    'dias_en_vacaciones_ya_pagados': dias_vac,
                    'dias_ordinarios_trabajados': dias_trab,
                    'valor_devengado_ordinario': devengado,
                    'valor_deducciones_quincena': deducciones,
                    'neto_a_recibir_quincena': neto,
                }
            )

        return extractos[0], extractos[1]

    @classmethod
    def consultar_liquidaciones_vacaciones(cls, persona):
        vacaciones_qs = (
            Vacaciones.objects.select_related(
                'contrato',
                'contrato_novedades',
                'contrato_novedades__novedad',
            )
            .filter(contrato__persona=persona)
            .order_by('-id')
        )

        anio_reciente = Anio.objects.order_by('-nombre').first()
        liquidaciones = []

        for vac in vacaciones_qs:
            nov = vac.contrato_novedades
            fecha_ini = cls._a_fecha(nov.fecha_inicial) if nov else None
            fecha_fin = cls._a_fecha(nov.fecha_final) if nov else None
            fecha_regreso = cls._a_fecha(nov.fecha_reintegro) if nov else None
            per_ini = cls._a_fecha(nov.periodo_ini_vacaciones) if nov else None
            per_fin = cls._a_fecha(nov.periodo_fin_vacaciones) if nov else None

            if per_ini and per_fin:
                periodo_afectado = f'Periodo {per_ini.year} – {per_fin.year}'
            elif fecha_ini:
                periodo_afectado = f'Vacaciones {fecha_ini.year}'
            else:
                periodo_afectado = f'Liquidación #{vac.id}'

            dias_calendario = (
                max(1, (fecha_fin - fecha_ini).days + 1)
                if fecha_ini and fecha_fin and fecha_fin >= fecha_ini
                else int(vac.dias or 0)
            )
            es_dinero = cls._es_novedad_vacaciones_dinero(nov) if nov else False
            subtotal = int(round(Decimal(str(vac.subtotal or 0))))
            salud_pension = int(
                round(Decimal(str(vac.salud_total or 0)) + Decimal(str(vac.pension_total or 0)))
            )
            neto = int(round(Decimal(str(vac.total or 0))))

            auxilio_mensual = CertificadoEmpleadoService._resolver_auxilio_transporte(
                vac.contrato, anio_reciente
            )
            q1, q2 = cls._construir_proyeccion_quincenas(vac, vac.contrato, auxilio_mensual)

            liquidaciones.append(
                {
                    'id_liquidacion_vacaciones': vac.id,
                    'contabilidad_novedad_id': vac.contrato_novedades_id,
                    'codigo_liquidacion': f'LIQ-VAC-{vac.id}',
                    'periodo_afectado': periodo_afectado,
                    'fecha_liquidacion': (
                        vac.created.strftime('%Y-%m-%d') if getattr(vac, 'created', None) else ''
                    ),
                    'fecha_inicio': fecha_ini.strftime('%Y-%m-%d') if fecha_ini else '',
                    'fecha_fin': fecha_fin.strftime('%Y-%m-%d') if fecha_fin else '',
                    'fecha_regreso': fecha_regreso.strftime('%Y-%m-%d') if fecha_regreso else '',
                    'estado_pago': 'Liquidada',
                    'pagado': True,
                    'dias_habiles_disfrutados': 0 if es_dinero else int(vac.dias or 0),
                    'dias_calendario_totales': dias_calendario,
                    'dias_compensados_dinero': int(vac.dias or 0) if es_dinero else 0,
                    'dias_cruce_permisos': 0,
                    'valor_dias_disfrutados': 0 if es_dinero else subtotal,
                    'valor_dias_en_dinero': subtotal if es_dinero else 0,
                    'deduccion_salud_pension_vacaciones': salud_pension,
                    'neto_liquidacion_vacaciones': neto,
                    'extracto_quincena_1': q1,
                    'extracto_quincena_2': q2,
                }
            )

        return {
            'liquidaciones': liquidaciones,
        }

    @classmethod
    def generar_pdf_liquidacion_vacaciones(cls, persona, vacaciones_id):
        vac = (
            Vacaciones.objects.select_related('contrato', 'contrato_novedades')
            .filter(id=vacaciones_id, contrato__persona=persona)
            .first()
        )
        if not vac:
            raise NotFound('No se encontró la liquidación de vacaciones solicitada.')

        data = VacacionesSerializer(vac).data.get('data', {})
        empresa = EmpresaService.obtener_datos_empresa()
        params = {
            'empresa': empresa,
            'data': data,
        }
        return Render.render_pdfkit(
            'pdf/nomina/vacaciones.html',
            params,
            'Liquidación de vacaciones',
        )
