from rest_framework import serializers


TIPOS_INCAPACIDAD_VALIDOS = (
    'medica_general',
    'accidente_laboral',
    'licencia_luto',
    'licencia_maternidad',
    'licencia_paternidad',
    'calamidad_domestica',
)


class RegistrarIncapacidadPortalSerializer(serializers.Serializer):
    documento_empleado = serializers.CharField(required=False, allow_blank=True)
    tipo_incapacidad = serializers.ChoiceField(choices=TIPOS_INCAPACIDAD_VALIDOS)
    es_prorroga = serializers.BooleanField(required=False, default=False)
    es_empresa_directo = serializers.BooleanField(required=False, default=False)
    nombre_entidad = serializers.CharField(max_length=180, required=True)
    fecha_inicio = serializers.DateField(required=True)
    fecha_fin = serializers.DateField(required=True)
    cantidad_dias = serializers.IntegerField(min_value=1, max_value=180, required=True)
    observacion = serializers.CharField(required=False, allow_blank=True, default='')

    def validate_nombre_entidad(self, valor):
        limpio = str(valor or '').strip()
        if not limpio:
            raise serializers.ValidationError('Indica la entidad (EPS, ARL o DGi CS).')
        return limpio

    def validate(self, attrs):
        if attrs['fecha_fin'] < attrs['fecha_inicio']:
            raise serializers.ValidationError(
                {'fecha_fin': 'La fecha final no puede ser anterior a la fecha inicial.'}
            )
        dias_rango = (attrs['fecha_fin'] - attrs['fecha_inicio']).days + 1
        if dias_rango < 1 or dias_rango > 200:
            raise serializers.ValidationError(
                {'fecha_fin': 'El rango de fechas supera el límite permitido de días.'}
            )
        if attrs.get('es_empresa_directo'):
            attrs['nombre_entidad'] = 'DGi CS'
        return attrs


class ActualizarIncapacidadPortalSerializer(RegistrarIncapacidadPortalSerializer):
    contabilidad_novedad_id = serializers.IntegerField(required=False, allow_null=True)
    contabilidad_novedad_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        allow_empty=True,
    )


class AnularIncapacidadPortalSerializer(serializers.Serializer):
    documento_empleado = serializers.CharField(required=False, allow_blank=True)
    contabilidad_novedad_id = serializers.IntegerField(required=False, allow_null=True)
    contabilidad_novedad_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        allow_empty=True,
    )
