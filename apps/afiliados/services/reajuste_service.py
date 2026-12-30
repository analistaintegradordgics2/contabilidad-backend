from datetime import date
from decimal import Decimal, ROUND_CEILING, localcontext

from dateutil.relativedelta import relativedelta
from django.db import transaction
from django.db.models import OuterRef, Subquery

from apps.afiliados.models.afiliado import Afiliado, ModalidadReajuste, TipoReajuste
from apps.afiliados.models.causacion import AfiliadoConceptoCausacion


class ReajusteService:
    @staticmethod
    def _conceptos(afiliado_id):
        return AfiliadoConceptoCausacion.objects.filter(
            afiliado_id=afiliado_id,
            concepto__reajustar=True,
            concepto__es_retencion=False,
        ).order_by('id')

    @staticmethod
    def _calcular(afiliado, valor, datos=None):
        if afiliado.tipo_reajuste == TipoReajuste.IPC:
            campos = ('porc_reajuste', 'puntos_ipc')
        elif afiliado.modalidad_reajuste == ModalidadReajuste.VALOR:
            campos = ('valor_reajuste',)
        else:
            campos = ('porc_reajuste',)

        datos = datos or {}
        for campo in ('porc_reajuste', 'puntos_ipc', 'valor_reajuste'):
            if campo not in campos and datos.get(campo) is not None:
                raise ValueError(f'Afiliado {afiliado.pk}: {campo} no aplica a su modalidad.')

        parametros = {campo: datos.get(campo, getattr(afiliado, campo)) for campo in campos}
        if afiliado.tipo_reajuste == TipoReajuste.IPC and datos.get('porc_reajuste') is None:
            parametros['porc_reajuste'] = afiliado.porc_reajuste
        if None in parametros.values():
            raise ValueError(f'Afiliado {afiliado.pk}: faltan parámetros de reajuste.')

        # Conservar la precisión del producto hasta redondear el valor final.
        with localcontext() as contexto:
            contexto.prec = 40
            if 'valor_reajuste' in parametros:
                porcentaje = None
                incremento = parametros['valor_reajuste']
            else:
                porcentaje = parametros['porc_reajuste'] + parametros.get('puntos_ipc', 0)
                incremento = valor * porcentaje / 100

            nuevo_valor = (valor + incremento).quantize(Decimal('1E2'), rounding=ROUND_CEILING)
            if abs(nuevo_valor) >= 10**16:
                raise ValueError(f'Afiliado {afiliado.pk}: el reajuste excede la precisión permitida.')
            return porcentaje, nuevo_valor.quantize(Decimal('0.01'))

    @classmethod
    def listar(cls, fecha_desde, fecha_hasta):
        primero = cls._conceptos(OuterRef('pk')).values('valor')[:1]
        afiliados = Afiliado.objects.filter(
            activo=True, fecha_fin__range=(fecha_desde, fecha_hasta),
        ).select_related('persona').annotate(valor=Subquery(primero)).filter(valor__isnull=False).order_by('nombre', 'id')

        for afiliado in afiliados:
            afiliado.porcentaje, afiliado.nuevo_valor = cls._calcular(afiliado, afiliado.valor)
            yield afiliado

    @classmethod
    def listar_reajustados(cls, fecha_desde, fecha_hasta):
        primero = cls._conceptos(OuterRef('afiliado_id')).values('pk')[:1]
        return AfiliadoConceptoCausacion.objects.filter(
            pk=Subquery(primero),
            afiliado__activo=True,
            valor_ant__isnull=False,
            afiliado__fecha_reajuste__range=(fecha_desde, fecha_hasta),
        ).select_related('afiliado__persona').order_by('afiliado__nombre', 'afiliado_id')

    @classmethod
    @transaction.atomic
    def aplicar(cls, afiliados, usuario):
        solicitudes = {item['id']: item for item in afiliados}
        # Bloquear en orden estable aunque dos lotes lleguen en distinto orden.
        registros = Afiliado.objects.select_for_update().filter(
            pk__in=solicitudes, activo=True
        ).order_by('pk')
        resultados = []
        fecha = date.today()
        for afiliado in registros:
            datos = solicitudes[afiliado.pk]
            if afiliado.fecha_fin != datos['fecha_fin']:
                raise ValueError(f'Afiliado {afiliado.pk}: cambió el vencimiento. Consulte de nuevo.')

            concepto = cls._conceptos(afiliado.pk).select_for_update().first()
            if concepto is None:
                raise ValueError(f'Afiliado {afiliado.pk}: no tiene un concepto para reajustar.')

            porcentaje, nuevo_valor = cls._calcular(afiliado, concepto.valor, datos)
            concepto.valor_ant = concepto.valor
            concepto.porcentaje_reajuste = porcentaje
            concepto.valor = nuevo_valor
            concepto.um = usuario
            concepto.save(update_fields=[
                'valor_ant', 'porcentaje_reajuste', 'valor', 'um', 'modified',
            ])

            afiliado.fecha_fin += relativedelta(months=12)
            afiliado.fecha_reajuste = fecha
            afiliado.um = usuario
            afiliado.save(update_fields=['fecha_fin', 'fecha_reajuste', 'um', 'modified'])
            resultados.append({
                'id': afiliado.pk,
                'fecha_fin': afiliado.fecha_fin,
                'fecha_reajuste': fecha,
                'valor_ant': concepto.valor_ant,
                'porcentaje': porcentaje,
                'nuevo_valor': nuevo_valor,
            })

        if len(resultados) != len(solicitudes):
            raise ValueError('Uno o más afiliados no existen o están inactivos.')
        return resultados
