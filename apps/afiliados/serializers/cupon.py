from apps.afiliados.serializers.afiliado import AfiliadoModelSerializer, AfiliadoResumenSerializer
from rest_framework import serializers
from django.db.models import Case, When, Value, IntegerField
from apps.afiliados.models.cupon import Cupon, DetalleCupones
from apps.contabilidad.serializers.concepto import ConceptosSerializer
import pdb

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
        detalles = obj.detalle_cupones.annotate(
            orden_saldo=Case(
                When(concepto__isnull=True, concepto_causacion__isnull=True,
                     detalle='SALDO ANTERIOR', then=Value(0)),
                default=Value(1), output_field=IntegerField(),
            )
        ).order_by('orden_saldo', 'id')
        return DetalleCuponModelSerializer(detalles, many=True, context=self.context).data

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
