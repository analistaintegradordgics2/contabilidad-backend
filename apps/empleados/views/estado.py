from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.empleados.services import EmpleadoPortalService


class EstadoConexionPortalView(APIView):
    """
    GET /api/empleados/estado/
    Verifica la validez del token compartido de Contabilidad y reporta el empleado
    identificado en el contexto de la solicitud.
    """

    permission_classes = (IsAuthenticated,)

    def get(self, request):
        documento, persona = EmpleadoPortalService.resolver_persona_empleado(
            request, obligatorio=False
        )
        return Response(
            {
                'conectado': True,
                'usuario_servicio': request.user.username,
                'documento_empleado': documento,
                'persona_encontrada': persona is not None,
                'nombre_empleado': persona.n_completo if persona else None,
            },
            status=status.HTTP_200_OK,
        )
