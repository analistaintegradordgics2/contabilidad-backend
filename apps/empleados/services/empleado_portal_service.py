import re

from rest_framework import serializers

from apps.personas.models.persona import Persona


class EmpleadoPortalService:
    """
    Servicio transversal para identificar siempre al colaborador objetivo en Contabilidad
    cuando las peticiones se ejecutan mediante el usuario único de plataforma.
    """

    HEADER_DOCUMENTO_EMPLEADO = 'HTTP_X_EMPLEADO_DOCUMENTO'

    @classmethod
    def limpiar_documento(cls, valor_documento):
        texto = str(valor_documento or '').strip()
        if not texto:
            return ''
        texto_sin_prefijo = re.sub(r'^(cc|ce|ti|nit|pep|ppt)\s*', '', texto, flags=re.IGNORECASE).strip()
        return texto_sin_prefijo

    @classmethod
    def extraer_documento_peticion(cls, request, obligatorio=True):
        """
        Obtiene el documento del empleado desde parámetros GET (`documento_empleado`),
        cuerpo JSON (`documento_empleado`) o cabecera `X-Empleado-Documento`.
        """
        documento = (
            request.query_params.get('documento_empleado')
            or (
                request.data.get('documento_empleado')
                if hasattr(request, 'data') and isinstance(request.data, dict)
                else None
            )
            or request.META.get(cls.HEADER_DOCUMENTO_EMPLEADO)
        )
        documento_limpio = cls.limpiar_documento(documento)

        if obligatorio and not documento_limpio:
            raise serializers.ValidationError(
                {
                    'documento_empleado': (
                        'Se requiere identificar el número de documento del empleado para ejecutar esta operación.'
                    )
                }
            )

        return documento_limpio or None

    @classmethod
    def resolver_persona_empleado(cls, request, obligatorio=True):
        """
        Resuelve el registro de `Persona` correspondiente al documento del empleado.
        """
        documento = cls.extraer_documento_peticion(request, obligatorio=obligatorio)
        if not documento:
            return None, None

        persona = Persona.objects.filter(documento=documento).first()
        if not persona:
            solo_digitos = re.sub(r'[^0-9A-Za-z]', '', documento)
            if solo_digitos and solo_digitos != documento:
                persona = Persona.objects.filter(documento=solo_digitos).first()
                if persona:
                    documento = persona.documento

        if obligatorio and not persona:
            raise serializers.ValidationError(
                {
                    'documento_empleado': (
                        f'No se encontró un empleado registrado con el documento {documento} en Contabilidad.'
                    )
                }
            )

        return documento, persona
