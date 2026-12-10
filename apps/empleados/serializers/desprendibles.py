from rest_framework import serializers


class ConsultaDesprendiblesEmpleadoSerializer(serializers.Serializer):
    """
    Valida los filtros requeridos para consultar los desprendibles liquidados
    de un colaborador por año y mes calendario en Contabilidad.
    """

    anio = serializers.IntegerField(
        required=True,
        min_value=2000,
        max_value=2100,
        error_messages={
            'required': 'Debes indicar el año a consultar.',
            'invalid': 'El año enviado no es válido.',
        },
    )
    mes = serializers.IntegerField(
        required=True,
        min_value=1,
        max_value=12,
        error_messages={
            'required': 'Debes indicar el mes a consultar.',
            'invalid': 'El mes enviado no es válido.',
            'min_value': 'El mes debe estar entre 1 y 12.',
            'max_value': 'El mes debe estar entre 1 y 12.',
        },
    )
