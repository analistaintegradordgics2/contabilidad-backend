from rest_framework import serializers


class ConsultaEmpleadoDocumentoSerializer(serializers.Serializer):
    """
    Valida la identificación obligatoria del empleado sobre el cual opera
    el usuario único de servicio en Contabilidad.
    """

    documento_empleado = serializers.CharField(
        required=True,
        max_length=25,
        trim_whitespace=True,
    )
