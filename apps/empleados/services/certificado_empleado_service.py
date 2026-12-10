from decimal import Decimal

from django.db.models import Sum
from rest_framework.exceptions import NotFound

from apps.nomina.models.contratos import ContratoNomina
from apps.nomina.models.liquidacion import LiquidacionNomina
from apps.parametros.models.parametrizacion import Anio
from apps.parametros.services.empresa_service import EmpresaService


class CertificadoEmpleadoService:
    """
    Servicio en `apps.empleados` (Contabilidad) que provee la información contractual,
    de identificación y desglose salarial real del colaborador para emitir certificados laborales.
    """

    @classmethod
    def _resolver_sueldo_contrato(cls, contrato, anio_obj=None):
        if getattr(contrato, 'salario_minimo', False) and anio_obj and anio_obj.salario_minimo:
            return int(round(Decimal(str(anio_obj.salario_minimo))))
        return int(round(Decimal(str(contrato.sueldo or 0))))

    @classmethod
    def _resolver_auxilio_transporte(cls, contrato, anio_obj=None):
        if not getattr(contrato, 'auxilio_transporte', False):
            return 0
        if not anio_obj or not anio_obj.aux_transporte:
            return 0
        valor_auxilio = Decimal(str(anio_obj.aux_transporte))
        if getattr(contrato, 'medio_auxilio_transporte', False):
            valor_auxilio = valor_auxilio / Decimal('2')
        return int(round(valor_auxilio))

    @classmethod
    def _obtener_totales_ultimo_mes_liquidado(cls, contrato, sueldo_basico_mensual):
        ultima_liq = (
            LiquidacionNomina.objects.select_related('anio', 'mes')
            .filter(contrato=contrato, estado=True)
            .order_by('-anio__nombre', '-mes__numero', '-periodo_id', '-id')
            .first()
        )

        if ultima_liq:
            agregados = LiquidacionNomina.objects.filter(
                contrato=contrato,
                estado=True,
                anio_id=ultima_liq.anio_id,
                mes_id=ultima_liq.mes_id,
            ).aggregate(
                otros_devengados=Sum('otros_devengados'),
                salud=Sum('salud'),
                pension=Sum('pension'),
                otros_deducidos=Sum('otros_deducidos'),
            )
            ingresos_extras = int(round(Decimal(str(agregados.get('otros_devengados') or 0))))
            deducciones_salud = int(round(Decimal(str(agregados.get('salud') or 0))))
            deducciones_pension = int(round(Decimal(str(agregados.get('pension') or 0))))
            deducciones_otras = int(round(Decimal(str(agregados.get('otros_deducidos') or 0))))
        else:
            ingresos_extras = 0
            deducciones_salud = int(round(Decimal(sueldo_basico_mensual) * Decimal('0.04')))
            deducciones_pension = int(round(Decimal(sueldo_basico_mensual) * Decimal('0.04')))
            deducciones_otras = 0

        total_deducciones = deducciones_salud + deducciones_pension + deducciones_otras
        return {
            'ingresos_extras': ingresos_extras,
            'deducciones_salud': deducciones_salud,
            'deducciones_pension': deducciones_pension,
            'deducciones_otras': deducciones_otras,
            'total_deducciones': total_deducciones,
        }

    @classmethod
    def obtener_datos_certificado(cls, persona):
        contrato = (
            ContratoNomina.objects.select_related(
                'cargo',
                'tipo_contrato',
                'centro_costo',
            )
            .filter(persona=persona)
            .order_by('-estado', '-id')
            .first()
        )

        if not contrato:
            raise NotFound(
                'No se encontró un contrato de nómina registrado para generar el certificado.'
            )

        anio_reciente = Anio.objects.order_by('-nombre').first()
        sueldo_basico_mensual = cls._resolver_sueldo_contrato(contrato, anio_reciente)
        auxilio_transporte = cls._resolver_auxilio_transporte(contrato, anio_reciente)
        resumen_mes = cls._obtener_totales_ultimo_mes_liquidado(
            contrato, sueldo_basico_mensual
        )

        total_devengado = (
            sueldo_basico_mensual
            + auxilio_transporte
            + resumen_mes['ingresos_extras']
        )
        salario_neto = max(0, total_devengado - resumen_mes['total_deducciones'])

        ciudad_expedicion = (
            persona.ciudad_expedicion.nombre
            if getattr(persona, 'ciudad_expedicion_id', None) and persona.ciudad_expedicion
            else ''
        )
        genero = (
            persona.genero.nombre
            if getattr(persona, 'genero_id', None) and persona.genero
            else ''
        )
        tipo_documento = (
            persona.tipo_documento.codigo or persona.tipo_documento.nombre
            if getattr(persona, 'tipo_documento_id', None) and persona.tipo_documento
            else 'CC'
        )

        return {
            'persona_id': persona.id,
            'documento': persona.documento or '',
            'tipo_documento': tipo_documento,
            'ciudad_expedicion': ciudad_expedicion,
            'genero': genero,
            'nombre_completo': (persona.n_completo or '').strip(),
            'correo': persona.email or '',
            'contrato_id': contrato.id,
            'contrato_activo': bool(contrato.estado),
            'cargo': (contrato.cargo.nombre if contrato.cargo_id and contrato.cargo else '') or '',
            'departamento': (
                contrato.centro_costo.nombre
                if contrato.centro_costo_id and contrato.centro_costo
                else ''
            ) or '',
            'tipo_contrato': (
                contrato.tipo_contrato.nombre
                if contrato.tipo_contrato_id and contrato.tipo_contrato
                else ''
            ) or '',
            'fecha_ingreso': (
                contrato.fecha_ingreso.strftime('%Y-%m-%d')
                if contrato.fecha_ingreso
                else ''
            ),
            'sueldo_basico_mensual': sueldo_basico_mensual,
            'auxilio_transporte': auxilio_transporte,
            'ingresos_extras': resumen_mes['ingresos_extras'],
            'deducciones_salud': resumen_mes['deducciones_salud'],
            'deducciones_pension': resumen_mes['deducciones_pension'],
            'deducciones_otras': resumen_mes['deducciones_otras'],
            'total_deducciones': resumen_mes['total_deducciones'],
            'total_devengado': total_devengado,
            'salario_neto': salario_neto,
            'empresa': EmpresaService.obtener_datos_empresa(),
        }
