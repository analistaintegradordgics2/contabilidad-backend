from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.empleados.serializers.desprendibles import ConsultaDesprendiblesEmpleadoSerializer
from apps.empleados.services.desprendible_empleado_service import DesprendibleEmpleadoService
from apps.empleados.services.empleado_portal_service import EmpleadoPortalService


class DesprendiblesEmpleadoView(APIView):
    """
    GET /api/empleados/desprendibles/?documento_empleado=<cedula>&anio=<YYYY>&mes=<1..12>
    Consulta las liquidaciones de nómina activas del empleado para el año y mes indicados,
    incluyendo el desglose real de devengados y deducidos por periodo.
    """

    permission_classes = (IsAuthenticated,)

    def get(self, request):
        _, persona = EmpleadoPortalService.resolver_persona_empleado(
            request, obligatorio=True
        )
        serializer = ConsultaDesprendiblesEmpleadoSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)

        datos_validados = serializer.validated_data
        resultado = DesprendibleEmpleadoService.consultar_desprendibles_periodo(
            persona=persona,
            anio=datos_validados['anio'],
            mes=datos_validados['mes'],
        )
        return Response(resultado, status=status.HTTP_200_OK)


class DescargarDesprendibleEmpleadoPDFView(APIView):
    """
    GET /api/empleados/desprendibles/<liquidacion_id>/pdf/?documento_empleado=<cedula>
    Descarga en PDF el desprendible oficial de nómina correspondiente a la liquidación
    del colaborador identificado.
    """

    permission_classes = (IsAuthenticated,)

    def get(self, request, liquidacion_id):
        _, persona = EmpleadoPortalService.resolver_persona_empleado(
            request, obligatorio=True
        )
        return DesprendibleEmpleadoService.generar_pdf_desprendible_empleado(
            persona=persona,
            liquidacion_id=liquidacion_id,
        )
