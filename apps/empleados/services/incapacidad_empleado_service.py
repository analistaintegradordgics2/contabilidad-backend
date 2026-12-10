import calendar
import json
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import NotFound

from apps.nomina.models.contratos import (
    ContratoNomina,
    ContratoNominaNovedades,
    ContratoNovedadesPeriodos,
)
from apps.nomina.models.liquidacion import LiquidacionNomina
from apps.nomina.models.novedades import Novedad, NovedadesCentroCosto
from apps.nomina.models.parametrizacion import NominaParametros, Periodo


class IncapacidadEmpleadoNominaService:
    """
    Servicio de negocio en `apps.empleados` (Contabilidad) para registrar, editar y anular
    incapacidades y licencias de colaboradores directamente en las tablas de nómina:
    - `nomina_contratonominanovedades` (`ContratoNominaNovedades`)
    - `nomina_contratonovedadesperiodos` (`ContratoNovedadesPeriodos`)
    """

    # Tabla de homologación quemada en código: tipo en Portal -> ID de nomina_novedades
    NOVEDAD_ID_INCAPACIDAD_EPS = 1
    NOVEDAD_ID_INCAPACIDAD_EMPRESA = 2
    NOVEDAD_ID_LICENCIA_MATERNIDAD_PATERNIDAD = 3
    NOVEDAD_ID_LICENCIA_NO_REMUNERADA = 4
    NOVEDAD_ID_LICENCIA_REMUNERADA = 5
    NOVEDAD_ID_INCAPACIDAD_ARL = 50

    ETIQUETAS_TIPO_PORTAL = {
        'medica_general': 'Incapacidad médica general',
        'accidente_laboral': 'Accidente o enfermedad laboral',
        'licencia_luto': 'Licencia por luto',
        'licencia_maternidad': 'Licencia de maternidad',
        'licencia_paternidad': 'Licencia de paternidad',
        'calamidad_domestica': 'Calamidad doméstica',
    }

    MESES_CORTOS = {
        1: 'Ene',
        2: 'Feb',
        3: 'Mar',
        4: 'Abr',
        5: 'May',
        6: 'Jun',
        7: 'Jul',
        8: 'Ago',
        9: 'Sep',
        10: 'Oct',
        11: 'Nov',
        12: 'Dic',
    }

    @classmethod
    def resolver_homologacion_novedad(cls, tipo_incapacidad, dias_reales_nomina, es_prorroga=False):
        """
        Determina el ID de `nomina_novedades` y el porcentaje de liquidación aplicable
        según las políticas contables de DGi CS:
        - `medica_general`:
            * 1 o 2 días (sin prórroga) -> ID 2 (INCAPACIDAD EMPRESA) al 100%
            * 3 a 90 días (o prórroga)  -> ID 1 (INCAPACIDAD EPS) al 66.66%
            * 91+ días                  -> ID 1 (INCAPACIDAD EPS) al 50%
        - `accidente_laboral`           -> ID 50 (INCAPACIDAD ARL) al 100%
        - `licencia_maternidad`         -> ID 3 (LICENCIA DE MATERNIDAD / PATERNIDAD) al 100%
        - `licencia_paternidad`         -> ID 3 (LICENCIA DE MATERNIDAD / PATERNIDAD) al 100%
        - `licencia_luto`               -> ID 5 (LICENCIA REMUNERADA) al 100%
        - `calamidad_domestica`         -> ID 5 (LICENCIA REMUNERADA) al 100%
        """
        if tipo_incapacidad == 'medica_general':
            if not es_prorroga and dias_reales_nomina <= 2:
                return cls.NOVEDAD_ID_INCAPACIDAD_EMPRESA, Decimal('100.00')
            if dias_reales_nomina >= 91:
                return cls.NOVEDAD_ID_INCAPACIDAD_EPS, Decimal('50.00')
            return cls.NOVEDAD_ID_INCAPACIDAD_EPS, Decimal('66.66')

        if tipo_incapacidad == 'accidente_laboral':
            return cls.NOVEDAD_ID_INCAPACIDAD_ARL, Decimal('100.00')

        if tipo_incapacidad in ('licencia_maternidad', 'licencia_paternidad'):
            return cls.NOVEDAD_ID_LICENCIA_MATERNIDAD_PATERNIDAD, Decimal('100.00')

        if tipo_incapacidad in ('licencia_luto', 'calamidad_domestica'):
            return cls.NOVEDAD_ID_LICENCIA_REMUNERADA, Decimal('100.00')

        raise serializers.ValidationError(
            {'tipo_incapacidad': f'Tipo de incapacidad o licencia no soportado: {tipo_incapacidad}'}
        )

    @classmethod
    def _obtener_contrato_activo(cls, persona):
        contrato = (
            ContratoNomina.objects.select_related('centro_costo', 'cargo')
            .filter(persona=persona, estado=True)
            .order_by('-id')
            .first()
        )
        if not contrato:
            raise NotFound(
                'El colaborador no cuenta con un contrato de nómina activo en Contabilidad.'
            )
        return contrato

    @classmethod
    def _obtener_forma_liquidacion(cls):
        param = NominaParametros.objects.filter(parametro__iexact='forma_liquidacion').first()
        valor = str(param.valor if param and param.valor else 'quincenal').strip().lower()
        return 'mensual' if valor == 'mensual' else 'quincenal'

    @classmethod
    def _obtener_y_asegurar_ausentismos(cls, novedad_id):
        """
        Obtiene la lista de IDs del parámetro `ausentismo` y asegura de forma idempotente
        que la novedad homologada (ej. ID 50 INCAPACIDAD ARL) esté incluida para que
        el procedimiento `get_nominas_por_liquidar` descuente los días y liquide por valor_dia.
        """
        param = NominaParametros.objects.filter(parametro__iexact='ausentismo').first()
        lista_ids = [1, 2, 3, 4, 5, 16, 50]
        if param and param.valor:
            try:
                actuales = json.loads(param.valor)
                if isinstance(actuales, list):
                    lista_ids = [int(x) for x in actuales if str(x).strip().isdigit()]
            except (ValueError, TypeError):
                pass

        if novedad_id not in lista_ids:
            lista_ids.append(int(novedad_id))
            if param:
                param.valor = json.dumps(lista_ids)
                param.save(update_fields=['valor'])

        return set(lista_ids)

    @classmethod
    def _asegurar_novedad_centro_costo(cls, novedad, centro_costo_id, user=None):
        """
        Resuelve el registro `NovedadesCentroCosto` para la novedad y centro de costo del contrato.
        Si la novedad (ej. ID 3 o ID 50) aún no tenía fila en `nomina_novedadescentrocosto`,
        la crea automáticamente reutilizando las cuentas débito/crédito configuradas para
        las novedades de incapacidad/licencia (1, 2, 5) en ese mismo centro de costo.
        """
        existente = (
            NovedadesCentroCosto.objects.filter(
                novedades=novedad,
                centro_costos_id=centro_costo_id,
                eliminado=False,
            )
            .order_by('id')
            .first()
        )
        if existente:
            return existente

        existente_general = (
            NovedadesCentroCosto.objects.filter(novedades=novedad, eliminado=False)
            .order_by('id')
            .first()
        )
        if existente_general:
            return existente_general

        plantilla_cuentas = (
            NovedadesCentroCosto.objects.filter(
                novedades_id__in=[
                    cls.NOVEDAD_ID_INCAPACIDAD_EPS,
                    cls.NOVEDAD_ID_INCAPACIDAD_EMPRESA,
                    cls.NOVEDAD_ID_LICENCIA_REMUNERADA,
                ],
                centro_costos_id=centro_costo_id,
                eliminado=False,
            )
            .order_by('id')
            .first()
        )
        if not plantilla_cuentas:
            plantilla_cuentas = (
                NovedadesCentroCosto.objects.filter(
                    novedades_id__in=[
                        cls.NOVEDAD_ID_INCAPACIDAD_EPS,
                        cls.NOVEDAD_ID_INCAPACIDAD_EMPRESA,
                        cls.NOVEDAD_ID_LICENCIA_REMUNERADA,
                    ],
                    eliminado=False,
                )
                .order_by('id')
                .first()
            )

        if not plantilla_cuentas:
            raise serializers.ValidationError(
                f'La novedad "{novedad.nombre}" no tiene parametrización contable de centro de costo.'
            )

        return NovedadesCentroCosto.objects.create(
            novedades=novedad,
            centro_costos_id=centro_costo_id or plantilla_cuentas.centro_costos_id,
            entidades_centro_costos_id=plantilla_cuentas.entidades_centro_costos_id,
            mayor_cta_debito_id=plantilla_cuentas.mayor_cta_debito_id,
            mayor_cta_credito_id=plantilla_cuentas.mayor_cta_credito_id,
            eliminado=False,
            uc_id=getattr(user, 'id', None),
        )

    @classmethod
    def calcular_periodos_rango(cls, fecha_inicio, fecha_fin, forma_liquidacion='quincenal'):
        """
        Divide el rango `[fecha_inicio, fecha_fin]` por periodos de nómina para insertar en
        `nomina_contratonovedadesperiodos`:
        - Quincenal:
            * Periodo 1 (Quincena 1): días 01 al 15 del mes (máx. 15 días comerciales).
            * Periodo 2 (Quincena 2): días 16 al último día del mes (máx. 15 días comerciales;
              si cubre del 16 al último día de febrero [28 o 29], ajusta a 15 días comerciales).
        - Mensual:
            * Periodo 3 (Mensual): días 01 al último día del mes (máx. 30 días comerciales;
              si cubre todo febrero [01 al 28/29], ajusta a 30 días comerciales).
        """
        grupos = []
        indice_por_clave = {}

        cursor = fecha_inicio
        while cursor <= fecha_fin:
            anio_str = f'{cursor.year:04d}'
            mes_str = f'{cursor.month:02d}'
            if forma_liquidacion == 'mensual':
                periodo_id = 3
            else:
                periodo_id = 1 if cursor.day <= 15 else 2

            clave = (anio_str, mes_str, periodo_id)
            if clave not in indice_por_clave:
                indice_por_clave[clave] = len(grupos)
                grupos.append(
                    {
                        'anio': anio_str,
                        'mes': mes_str,
                        'periodo_id': periodo_id,
                        'fecha_ini': cursor,
                        'fecha_fin': cursor,
                        'dias_calendario': 1,
                        'valor': 1,
                    }
                )
            else:
                grupo = grupos[indice_por_clave[clave]]
                grupo['fecha_fin'] = cursor
                grupo['dias_calendario'] += 1
                grupo['valor'] = grupo['dias_calendario']

            cursor += timedelta(days=1)

        # Ajustes de nómina comercial colombiana de 30 días (tope 15/30 en meses de 31 días y febrero completo)
        for grupo in grupos:
            anio_num = int(grupo['anio'])
            mes_num = int(grupo['mes'])
            ultimo_dia_mes = calendar.monthrange(anio_num, mes_num)[1]

            if forma_liquidacion == 'quincenal':
                if grupo['valor'] > 15:
                    grupo['valor'] = 15
                elif (
                    mes_num == 2
                    and grupo['periodo_id'] == 2
                    and grupo['fecha_ini'].day == 16
                    and grupo['fecha_fin'].day == ultimo_dia_mes
                ):
                    grupo['valor'] = 15
            else:
                if grupo['valor'] > 30:
                    grupo['valor'] = 30
                elif (
                    mes_num == 2
                    and grupo['fecha_ini'].day == 1
                    and grupo['fecha_fin'].day == ultimo_dia_mes
                ):
                    grupo['valor'] = 30

            etiqueta_per = (
                'Mensual'
                if grupo['periodo_id'] == 3
                else f"Quincena {grupo['periodo_id']}"
            )
            mes_corto = cls.MESES_CORTOS.get(mes_num, grupo['mes'])
            grupo['etiqueta'] = (
                f"{etiqueta_per} {mes_corto} {grupo['anio']} ({grupo['valor']} "
                f"{'día' if grupo['valor'] == 1 else 'días'})"
            )

        return grupos

    @classmethod
    def _validar_periodos_no_liquidados(cls, contrato, lista_periodos):
        """
        Impide insertar, editar o anular una novedad si alguno de los periodos afectados
        ya tiene una liquidación de nómina activa (`estado=True`).
        """
        for item_per in lista_periodos:
            anio_num = int(item_per['anio'])
            mes_num = int(item_per['mes'])
            mes_str_2 = f'{mes_num:02d}'
            mes_str_1 = str(mes_num)
            periodo_id = int(item_per['periodo_id'])

            ya_liquidada = LiquidacionNomina.objects.filter(
                contrato=contrato,
                estado=True,
                anio__nombre=anio_num,
                mes__numero__in=[mes_str_2, mes_str_1],
                periodo_id=periodo_id,
            ).exists()

            if ya_liquidada:
                etiqueta_per = 'Mensual' if periodo_id == 3 else f'Quincena {periodo_id}'
                mes_corto = cls.MESES_CORTOS.get(mes_num, mes_str_2)
                raise serializers.ValidationError(
                    f'No es posible afectar la nómina de {etiqueta_per} de {mes_corto} {anio_num} '
                    'porque ese periodo ya fue liquidado en Contabilidad.'
                )

    @classmethod
    def _validar_sin_traslape_ausentismos(
        cls,
        contrato,
        fecha_inicio,
        fecha_fin,
        ids_ausentismos,
        excluir_novedad_ids=None,
    ):
        qs = ContratoNominaNovedades.objects.select_related('novedad').filter(
            contrato=contrato,
            eliminado=False,
        )
        if excluir_novedad_ids:
            qs = qs.exclude(id__in=excluir_novedad_ids)

        for existente in qs:
            es_ausentismo_o_vac = (
                existente.vacaciones or existente.novedad_id in ids_ausentismos
            )
            if not es_ausentismo_o_vac or not existente.fecha_inicial:
                continue

            ini_ex = existente.fecha_inicial.date()
            fin_ex = (
                existente.fecha_final.date()
                if existente.fecha_final
                else ini_ex
            )
            if fecha_inicio <= fin_ex and fecha_fin >= ini_ex:
                raise serializers.ValidationError(
                    f'Ya existe un ausentismo o vacación registrada en Contabilidad '
                    f'({existente.novedad.nombre}) entre {ini_ex.isoformat()} y {fin_ex.isoformat()}.'
                )

    @classmethod
    def _construir_descripcion_novedad(cls, novedad, tipo_incapacidad, nombre_entidad, es_prorroga):
        partes = [novedad.nombre]
        etiqueta_tipo = cls.ETIQUETAS_TIPO_PORTAL.get(tipo_incapacidad, '')
        if tipo_incapacidad in ('licencia_luto', 'calamidad_domestica', 'licencia_maternidad', 'licencia_paternidad'):
            if etiqueta_tipo:
                partes.append(etiqueta_tipo)
        if nombre_entidad:
            partes.append(nombre_entidad)
        if es_prorroga and tipo_incapacidad == 'medica_general':
            partes.append('Prórroga')
        return ' - '.join(partes)

    @classmethod
    def _serializar_periodos_respuesta(cls, lista_periodos):
        return [
            {
                'anio': p['anio'],
                'mes': p['mes'],
                'periodo_id': p['periodo_id'],
                'fecha_ini': p['fecha_ini'].isoformat(),
                'fecha_fin': p['fecha_fin'].isoformat(),
                'valor': p['valor'],
                'etiqueta': p['etiqueta'],
            }
            for p in lista_periodos
        ]

    @classmethod
    def _guardar_periodos_bd(cls, contrato, contrato_novedad, lista_periodos):
        ContratoNovedadesPeriodos.objects.filter(
            contrato_novedades=contrato_novedad
        ).delete()

        periodos_validos = set(
            Periodo.objects.filter(id__in=[1, 2, 3]).values_list('id', flat=True)
        )
        for item_p in lista_periodos:
            if item_p['periodo_id'] not in periodos_validos:
                raise serializers.ValidationError(
                    f"El periodo de nómina ID {item_p['periodo_id']} no existe en Contabilidad."
                )
            ContratoNovedadesPeriodos.objects.create(
                valor=item_p['valor'],
                mes=item_p['mes'],
                anio=item_p['anio'],
                fecha_ini=item_p['fecha_ini'],
                fecha_fin=item_p['fecha_fin'],
                contrato_novedades=contrato_novedad,
                periodo_id=item_p['periodo_id'],
                contrato=contrato,
                vacaciones=False,
            )

    @classmethod
    @transaction.atomic
    def crear_incapacidad_nomina(cls, persona, datos_validados, user):
        contrato = cls._obtener_contrato_activo(persona)
        fecha_inicio = datos_validados['fecha_inicio']
        fecha_fin = datos_validados['fecha_fin']
        tipo_incapacidad = datos_validados['tipo_incapacidad']
        es_prorroga = bool(datos_validados.get('es_prorroga', False))
        nombre_entidad = datos_validados['nombre_entidad']

        # Días reales calendario que estuvo en incapacidad o licencia (ej. 6 días si luto atraviesa domingo)
        dias_reales_nomina = (fecha_fin - fecha_inicio).days + 1
        novedad_id, porcentaje_liq = cls.resolver_homologacion_novedad(
            tipo_incapacidad,
            dias_reales_nomina,
            es_prorroga=es_prorroga,
        )

        novedad = Novedad.objects.filter(pk=novedad_id, estado=True).first()
        if not novedad:
            raise serializers.ValidationError(
                f'No se encontró activa la novedad homologada (ID {novedad_id}) en Contabilidad.'
            )

        ids_ausentismos = cls._obtener_y_asegurar_ausentismos(novedad.id)
        novedad_cc = cls._asegurar_novedad_centro_costo(
            novedad, contrato.centro_costo_id, user=user
        )
        forma_liquidacion = cls._obtener_forma_liquidacion()

        cls._validar_sin_traslape_ausentismos(
            contrato,
            fecha_inicio,
            fecha_fin,
            ids_ausentismos,
        )

        periodos_calculados = cls.calcular_periodos_rango(
            fecha_inicio,
            fecha_fin,
            forma_liquidacion=forma_liquidacion,
        )
        cls._validar_periodos_no_liquidados(contrato, periodos_calculados)

        fecha_ini_dt = datetime(
            fecha_inicio.year,
            fecha_inicio.month,
            fecha_inicio.day,
            0,
            0,
            tzinfo=dt_timezone.utc,
        )
        fecha_fin_dt = datetime(
            fecha_fin.year,
            fecha_fin.month,
            fecha_fin.day,
            23,
            59,
            tzinfo=dt_timezone.utc,
        )
        descripcion = cls._construir_descripcion_novedad(
            novedad, tipo_incapacidad, nombre_entidad, es_prorroga
        )

        contrato_novedad = ContratoNominaNovedades.objects.create(
            contrato=contrato,
            descripcion=descripcion,
            centro_costos_novedades=novedad_cc,
            fecha_inicial=fecha_ini_dt,
            fecha_final=fecha_fin_dt,
            valor=dias_reales_nomina,
            eliminado=False,
            novedad=novedad,
            porcentaje_liquidacion=porcentaje_liq,
            vacaciones=False,
            vacaciones_liquidadas=False,
            uc_id=getattr(user, 'id', None),
        )

        cls._guardar_periodos_bd(contrato, contrato_novedad, periodos_calculados)

        return {
            'sincronizado': True,
            'contrato_id': contrato.id,
            'cargo': contrato.cargo.nombre if contrato.cargo_id and contrato.cargo else '',
            'contabilidad_novedad_id': contrato_novedad.id,
            'contabilidad_novedad_ids': [contrato_novedad.id],
            'novedad_homologada_id': novedad.id,
            'novedad_homologada_nombre': novedad.nombre,
            'descripcion_nomina': descripcion,
            'porcentaje_liquidacion': float(porcentaje_liq),
            'dias_nomina': dias_reales_nomina,
            'forma_liquidacion': forma_liquidacion,
            'periodos': cls._serializar_periodos_respuesta(periodos_calculados),
        }

    @classmethod
    def _extraer_ids_novedad_payload(cls, datos_validados):
        ids = []
        principal = datos_validados.get('contabilidad_novedad_id')
        if principal:
            ids.append(int(principal))
        for item in datos_validados.get('contabilidad_novedad_ids') or []:
            if item and int(item) not in ids:
                ids.append(int(item))
        return ids

    @classmethod
    @transaction.atomic
    def actualizar_incapacidad_nomina(cls, persona, datos_validados, user):
        contrato = cls._obtener_contrato_activo(persona)
        ids_previos = cls._extraer_ids_novedad_payload(datos_validados)

        registros_previos = list(
            ContratoNominaNovedades.objects.filter(
                contrato=contrato,
                id__in=ids_previos,
            ).order_by('id')
        )

        # Si el registro previo aún no existía en Contabilidad, crearlo limpiamente
        if not registros_previos:
            return cls.crear_incapacidad_nomina(persona, datos_validados, user)

        # Validar que los periodos anteriores tampoco hayan sido ya liquidados
        periodos_anteriores_bd = list(
            ContratoNovedadesPeriodos.objects.filter(
                contrato_novedades__in=registros_previos
            ).values('anio', 'mes', 'periodo_id')
        )
        if periodos_anteriores_bd:
            cls._validar_periodos_no_liquidados(contrato, periodos_anteriores_bd)

        fecha_inicio = datos_validados['fecha_inicio']
        fecha_fin = datos_validados['fecha_fin']
        tipo_incapacidad = datos_validados['tipo_incapacidad']
        es_prorroga = bool(datos_validados.get('es_prorroga', False))
        nombre_entidad = datos_validados['nombre_entidad']

        dias_reales_nomina = (fecha_fin - fecha_inicio).days + 1
        novedad_id, porcentaje_liq = cls.resolver_homologacion_novedad(
            tipo_incapacidad,
            dias_reales_nomina,
            es_prorroga=es_prorroga,
        )

        novedad = Novedad.objects.filter(pk=novedad_id, estado=True).first()
        if not novedad:
            raise serializers.ValidationError(
                f'No se encontró activa la novedad homologada (ID {novedad_id}) en Contabilidad.'
            )

        ids_ausentismos = cls._obtener_y_asegurar_ausentismos(novedad.id)
        novedad_cc = cls._asegurar_novedad_centro_costo(
            novedad, contrato.centro_costo_id, user=user
        )
        forma_liquidacion = cls._obtener_forma_liquidacion()

        cls._validar_sin_traslape_ausentismos(
            contrato,
            fecha_inicio,
            fecha_fin,
            ids_ausentismos,
            excluir_novedad_ids=[r.id for r in registros_previos],
        )

        periodos_nuevos = cls.calcular_periodos_rango(
            fecha_inicio,
            fecha_fin,
            forma_liquidacion=forma_liquidacion,
        )
        cls._validar_periodos_no_liquidados(contrato, periodos_nuevos)

        fecha_ini_dt = datetime(
            fecha_inicio.year,
            fecha_inicio.month,
            fecha_inicio.day,
            0,
            0,
            tzinfo=dt_timezone.utc,
        )
        fecha_fin_dt = datetime(
            fecha_fin.year,
            fecha_fin.month,
            fecha_fin.day,
            23,
            59,
            tzinfo=dt_timezone.utc,
        )
        descripcion = cls._construir_descripcion_novedad(
            novedad, tipo_incapacidad, nombre_entidad, es_prorroga
        )

        principal = registros_previos[0]
        principal.descripcion = descripcion
        principal.centro_costos_novedades = novedad_cc
        principal.fecha_inicial = fecha_ini_dt
        principal.fecha_final = fecha_fin_dt
        principal.valor = dias_reales_nomina
        principal.eliminado = False
        principal.novedad = novedad
        principal.porcentaje_liquidacion = porcentaje_liq
        principal.vacaciones = False
        principal.vacaciones_liquidadas = False
        principal.um_id = getattr(user, 'id', None)
        principal.save()

        # Si existían registros secundarios adicionales, anularlos y limpiar sus periodos
        if len(registros_previos) > 1:
            secundarios = registros_previos[1:]
            ContratoNovedadesPeriodos.objects.filter(
                contrato_novedades__in=secundarios
            ).delete()
            for sec in secundarios:
                sec.eliminado = True
                sec.um_id = getattr(user, 'id', None)
                sec.save()

        cls._guardar_periodos_bd(contrato, principal, periodos_nuevos)

        return {
            'sincronizado': True,
            'contrato_id': contrato.id,
            'cargo': contrato.cargo.nombre if contrato.cargo_id and contrato.cargo else '',
            'contabilidad_novedad_id': principal.id,
            'contabilidad_novedad_ids': [principal.id],
            'novedad_homologada_id': novedad.id,
            'novedad_homologada_nombre': novedad.nombre,
            'descripcion_nomina': descripcion,
            'porcentaje_liquidacion': float(porcentaje_liq),
            'dias_nomina': dias_reales_nomina,
            'forma_liquidacion': forma_liquidacion,
            'periodos': cls._serializar_periodos_respuesta(periodos_nuevos),
        }

    @classmethod
    @transaction.atomic
    def anular_incapacidad_nomina(cls, persona, datos_validados, user):
        contrato = cls._obtener_contrato_activo(persona)
        ids_objetivo = cls._extraer_ids_novedad_payload(datos_validados)
        if not ids_objetivo:
            return {'anulado': False, 'ids_anulados': []}

        registros = list(
            ContratoNominaNovedades.objects.filter(
                contrato=contrato,
                id__in=ids_objetivo,
                eliminado=False,
            )
        )
        if not registros:
            return {'anulado': True, 'ids_anulados': []}

        periodos_bd = list(
            ContratoNovedadesPeriodos.objects.filter(
                contrato_novedades__in=registros
            ).values('anio', 'mes', 'periodo_id')
        )
        if periodos_bd:
            cls._validar_periodos_no_liquidados(contrato, periodos_bd)

        ContratoNovedadesPeriodos.objects.filter(
            contrato_novedades__in=registros
        ).delete()

        ids_anulados = []
        for reg in registros:
            reg.eliminado = True
            reg.um_id = getattr(user, 'id', None)
            reg.save()
            ids_anulados.append(reg.id)

        return {
            'anulado': True,
            'ids_anulados': ids_anulados,
        }
