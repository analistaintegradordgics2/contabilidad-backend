from apps.afiliados.serializers.afiliado import AfiliadoModelSerializer, AfiliadoResumenSerializer
from rest_framework import serializers
from django.db.models import Case, When, Value, IntegerField
from apps.afiliados.models.cupon import Cupon, DetalleCupones
from apps.contabilidad.serializers.concepto import ConceptosSerializer
import pdb

MESES = ('ENERO', 'FEBRERO', 'MARZO', 'ABRIL', 'MAYO', 'JUNIO',
         'JULIO', 'AGOSTO', 'SEPTIEMBRE', 'OCTUBRE', 'NOVIEMBRE', 'DICIEMBRE')


def periodo_cupon(mes, anio):
    try:
        numero = int(mes)
        anio = int(anio)
    except (TypeError, ValueError):
        return ''
    return f'{MESES[numero - 1]} {anio}' if 1 <= numero <= 12 and anio > 0 else ''


def detalle_con_periodo(detalle, periodo):
    texto = (detalle or '').strip()
    if not periodo or texto.upper().endswith(periodo.upper()):
        return texto
    return f'{texto} - {periodo}' if texto else periodo


class DetalleCuponModelSerializer(serializers.ModelSerializer):
    concepto = ConceptosSerializer()
    valor = serializers.SerializerMethodField()

    class Meta:
        model = DetalleCupones
        fields = ('id','detalle','valor','cantidad','piva','concepto')

    def get_valor(self, obj):
        if obj.valor is None:
            return 0
        val = float(obj.valor)
        if (obj.concepto_causacion and obj.concepto_causacion.es_retencion) or val < 0:
            return -abs(val)
        return val

class CuponSinGenerarModelSerializer(AfiliadoModelSerializer):
    def to_representation(self, instance):
        representation = super().to_representation(instance)
        periodo = self.context.get('periodo_cupon', '')
        for detalle in representation['conceptos_causacion']:
            detalle['detalle'] = detalle_con_periodo(
                detalle.get('detalle') or detalle.get('nombreConcepto') or '', periodo
            )
        saldo = getattr(instance, 'saldo_anterior', 0) or 0
        if saldo:
            representation['conceptos_causacion'].insert(0, {
                'id': 'saldo-anterior',
                'nombreConcepto': 'SALDO ANTERIOR',
                'detalle': 'SALDO ANTERIOR',
                'valor': float(saldo),
            })
        return representation

class CuponGeneradoModelSerializer(serializers.ModelSerializer):
    retefuente = serializers.SerializerMethodField()
    reteiva = serializers.SerializerMethodField()
    reteica = serializers.SerializerMethodField()
    
    class Meta:
        model = Cupon
        fields = ('id','fecha','numero','nombre','direccion','telefono','ciudad','subtotal','saldo','iva','gran_total','fecha1','fecha2','pfecha2','valor1','valor2','detalle_cupones', 'descuento', 'retefuente', 'reteiva', 'reteica')

    detalle_cupones = serializers.SerializerMethodField()

    def get_detalle_cupones(self, obj):
        detalles = list(obj.detalle_cupones.select_related('concepto', 'concepto_causacion').annotate(
            orden_saldo=Case(
                When(concepto__isnull=True, concepto_causacion__isnull=True,
                     detalle='SALDO ANTERIOR', then=Value(0)),
                default=Value(1), output_field=IntegerField(),
            )
        ).order_by('orden_saldo', 'id'))
        datos = list(DetalleCuponModelSerializer(detalles, many=True, context=self.context).data)
        periodo = periodo_cupon(obj.mes.numero if obj.mes_id else None,
                                 obj.anio.nombre if obj.anio_id else None)
        for detalle, representacion in zip(detalles, datos):
            if detalle.concepto_id or detalle.concepto_causacion_id:
                representacion['detalle'] = detalle_con_periodo(
                    representacion.get('detalle') or (detalle.concepto_causacion.nombre if detalle.concepto_causacion_id else ''),
                    periodo,
                )

        # El IVA ya forma parte de gran_total; esta línea es solo de presentación.
        iva_detallado = any((detalle.detalle or '').strip().upper() == 'IVA' and
                            not detalle.concepto_causacion_id for detalle in detalles)
        if obj.iva and not iva_detallado:
            datos.append({
                'id': 'iva-cupon', 'detalle': detalle_con_periodo('IVA', periodo),
                'valor': float(obj.iva), 'cantidad': '1', 'piva': 0, 'concepto': None,
            })
        return datos

    def get_retefuente(self, obj):
        val = obj.retefuente or 0
        return -abs(float(val)) if val else 0

    def get_reteiva(self, obj):
        val = obj.reteiva or 0
        return -abs(float(val)) if val else 0

    def get_reteica(self, obj):
        val = obj.reteica or 0
        return -abs(float(val)) if val else 0

class CuponImprimirModelSerializer(CuponGeneradoModelSerializer):

    afiliado = serializers.SerializerMethodField('get_afiliado', read_only=True)
    descuento = serializers.SerializerMethodField()

    def get_detalle_cupones(self, obj):
        # La impresión conserva su detalle original, sin la línea virtual de IVA.
        detalles = obj.detalle_cupones.annotate(
            orden_saldo=Case(
                When(concepto__isnull=True, concepto_causacion__isnull=True,
                     detalle='SALDO ANTERIOR', then=Value(0)),
                default=Value(1), output_field=IntegerField(),
            )
        ).order_by('orden_saldo', 'id')
        return DetalleCuponModelSerializer(detalles, many=True, context=self.context).data

    def get_descuento(self, obj):
        return sum(
            abs(float(valor or 0))
            for valor in (obj.retefuente, obj.reteica, obj.reteiva)
        )

    def get_afiliado(self, obj):
        return AfiliadoResumenSerializer(obj.afiliado).data

    class Meta(CuponGeneradoModelSerializer.Meta):
        fields = CuponGeneradoModelSerializer.Meta.fields + (
            'afiliado',
        )
