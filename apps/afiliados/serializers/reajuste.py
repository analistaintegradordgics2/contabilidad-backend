from rest_framework import serializers

from apps.afiliados.models.afiliado import Afiliado


class FiltroReajusteSerializer(serializers.Serializer):
    fecha_desde = serializers.DateField()
    fecha_hasta = serializers.DateField()
    reajustados = serializers.BooleanField(default=False)

    def validate(self, attrs):
        if attrs['fecha_desde'] > attrs['fecha_hasta']:
            raise serializers.ValidationError({
                'fecha_hasta': 'La fecha final debe ser igual o posterior a la fecha inicial.'
            })
        return attrs


class FilaReporteReajusteSerializer(serializers.Serializer):
    documento = serializers.CharField(max_length=50, allow_null=True, allow_blank=True)
    afiliado = serializers.CharField(max_length=100)
    fecha_fin = serializers.DateField()
    ultimo_reajuste = serializers.DateField(required=False, allow_null=True)
    fecha_reajuste = serializers.DateField(required=False, allow_null=True)
    valor = serializers.DecimalField(max_digits=18, decimal_places=2)
    porcentaje = serializers.DecimalField(max_digits=19, decimal_places=2, allow_null=True)
    nuevo_valor = serializers.DecimalField(max_digits=18, decimal_places=2)


class TotalesReajusteSerializer(serializers.Serializer):
    total_afiliados = serializers.IntegerField(min_value=1)
    total_valor_actual = serializers.DecimalField(max_digits=28, decimal_places=2)
    total_valor_nuevo = serializers.DecimalField(max_digits=28, decimal_places=2)
    diferencia = serializers.DecimalField(max_digits=28, decimal_places=2)


class ReporteReajusteSerializer(FiltroReajusteSerializer):
    afiliados = FilaReporteReajusteSerializer(many=True, allow_empty=False)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if attrs['reajustados'] and any(not fila.get('fecha_reajuste') for fila in attrs['afiliados']):
            raise serializers.ValidationError({'afiliados': 'Falta la fecha de aplicación del reajuste.'})
        return attrs


class ImprimirReajusteSerializer(ReporteReajusteSerializer):
    totales = TotalesReajusteSerializer()


class ReajusteAfiliadoSerializer(serializers.Serializer):
    id = serializers.IntegerField(min_value=1)
    fecha_fin = serializers.DateField()
    porc_reajuste = serializers.DecimalField(max_digits=18, decimal_places=2, required=False, allow_null=True)
    puntos_ipc = serializers.DecimalField(max_digits=18, decimal_places=2, required=False, allow_null=True)
    valor_reajuste = serializers.DecimalField(max_digits=18, decimal_places=2, required=False, allow_null=True)


class AplicarReajustesSerializer(serializers.Serializer):
    afiliados = ReajusteAfiliadoSerializer(many=True, allow_empty=False)

    def validate_afiliados(self, afiliados):
        if len({item['id'] for item in afiliados}) != len(afiliados):
            raise serializers.ValidationError('No se puede repetir un afiliado en el mismo reajuste.')
        return afiliados


class ReajusteSerializer(serializers.ModelSerializer):
    afiliado = serializers.CharField(source='nombre', read_only=True)
    documento = serializers.CharField(source='persona.documento', read_only=True, allow_null=True)
    valor = serializers.DecimalField(max_digits=28, decimal_places=2, read_only=True)
    porcentaje = serializers.DecimalField(max_digits=19, decimal_places=2, read_only=True)
    nuevo_valor = serializers.DecimalField(max_digits=28, decimal_places=2, read_only=True)

    class Meta:
        model = Afiliado
        fields = (
            'id', 'documento', 'afiliado', 'fecha_fin', 'fecha_reajuste', 'tipo_reajuste', 'modalidad_reajuste',
            'valor', 'porc_reajuste', 'puntos_ipc', 'valor_reajuste',
            'porcentaje', 'nuevo_valor',
        )


class ReajusteAplicadoSerializer(serializers.Serializer):
    id = serializers.IntegerField(source='afiliado_id')
    documento = serializers.CharField(source='afiliado.persona.documento', allow_null=True)
    afiliado = serializers.CharField(source='afiliado.nombre')
    fecha_fin = serializers.DateField(source='afiliado.fecha_fin')
    fecha_reajuste = serializers.DateField(source='afiliado.fecha_reajuste')
    tipo_reajuste = serializers.CharField(source='afiliado.tipo_reajuste')
    modalidad_reajuste = serializers.CharField(source='afiliado.modalidad_reajuste', allow_null=True)
    valor = serializers.DecimalField(source='valor_ant', max_digits=18, decimal_places=2)
    porcentaje = serializers.DecimalField(
        source='porcentaje_reajuste', max_digits=19, decimal_places=2, allow_null=True
    )
    incremento = serializers.SerializerMethodField()
    nuevo_valor = serializers.DecimalField(source='valor', max_digits=18, decimal_places=2)

    def get_incremento(self, concepto):
        return format(concepto.valor - concepto.valor_ant, '.2f')
