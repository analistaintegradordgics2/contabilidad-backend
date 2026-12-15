from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.empleados.services import (
    CertificadoEmpleadoService,
    EmpleadoPortalService,
)


class DatosCertificadoEmpleadoView(APIView):
    """
    GET /api/empleados/datos-certificado/?documento_empleado=<cedula>
    Entrega los datos contractuales, de expedición de cédula y desglose salarial
    reales desde Contabilidad para generar certificados laborales.
    """

    permission_classes = (IsAuthenticated,)

    def get(self, request):
        _, persona = EmpleadoPortalService.resolver_persona_empleado(
            request, obligatorio=True
        )
        datos = CertificadoEmpleadoService.obtener_datos_certificado(persona)
        return Response(datos, status=status.HTTP_200_OK)
