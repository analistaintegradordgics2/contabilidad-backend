from rest_framework import serializers

from apps.afiliados.models.afiliado import Afiliado


class FiltroReajusteSerializer(serializers.Serializer):
    fecha_desde = serializers.DateField()
    fecha_hasta = serializers.DateField()

    def validate(self, attrs):
        if attrs['fecha_desde'] > attrs['fecha_hasta']:
            raise serializers.ValidationError({
                'fecha_hasta': 'La fecha final debe ser igual o posterior a la fecha inicial.'
            })
        return attrs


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
    valor = serializers.DecimalField(max_digits=28, decimal_places=2, read_only=True)
    porcentaje = serializers.DecimalField(max_digits=19, decimal_places=2, read_only=True)
    nuevo_valor = serializers.DecimalField(max_digits=28, decimal_places=2, read_only=True)

    class Meta:
        model = Afiliado
        fields = (
            'id', 'afiliado', 'fecha_fin', 'tipo_reajuste', 'modalidad_reajuste',
            'valor', 'porc_reajuste', 'puntos_ipc', 'valor_reajuste',
            'porcentaje', 'nuevo_valor',
        )
