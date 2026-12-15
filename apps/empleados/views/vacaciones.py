from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.empleados.services.empleado_portal_service import EmpleadoPortalService
from apps.empleados.services.vacacion_empleado_service import VacacionEmpleadoService


class VacacionesEmpleadoNominaView(APIView):
    """
    POST /api/empleados/vacaciones/
    PUT  /api/empleados/vacaciones/
    Registra o actualiza una novedad de vacaciones en `nomina_contratonominanovedades`
    con `vacaciones=True` y `vacaciones_liquidadas=False` (pendiente de liquidar)
    junto con sus periodos en `nomina_contratonovedadesperiodos`.
    """

    permission_classes = (IsAuthenticated,)

    def post(self, request):
        _, persona = EmpleadoPortalService.resolver_persona_empleado(
            request, obligatorio=True
        )
        resultado = VacacionEmpleadoService.registrar_vacaciones_nomina(
            persona=persona,
            datos_validados=request.data,
            user=request.user,
        )
        return Response(resultado, status=status.HTTP_201_CREATED)

    def put(self, request):
        _, persona = EmpleadoPortalService.resolver_persona_empleado(
            request, obligatorio=True
        )
        resultado = VacacionEmpleadoService.actualizar_vacaciones_nomina(
            persona=persona,
            datos_validados=request.data,
            user=request.user,
        )
        return Response(resultado, status=status.HTTP_200_OK)


class AnularVacacionesEmpleadoNominaView(APIView):
    """
    POST /api/empleados/vacaciones/anular/
    Anula una novedad de vacaciones pendiente (`vacaciones_liquidadas=False`) cuando el
    colaborador cancela la solicitud o como rollback compensatorio si falló Bita.
    """

    permission_classes = (IsAuthenticated,)

    def post(self, request):
        _, persona = EmpleadoPortalService.resolver_persona_empleado(
            request, obligatorio=True
        )
        contabilidad_novedad_id = (
            request.data.get('contabilidad_novedad_id')
            if isinstance(request.data, dict)
            else None
        )
        resultado = VacacionEmpleadoService.anular_vacaciones_nomina(
            persona=persona,
            contabilidad_novedad_id=contabilidad_novedad_id,
            user=request.user,
        )
        return Response(resultado, status=status.HTTP_200_OK)


class PeriodosVacacionesEmpleadoView(APIView):
    """
    GET /api/empleados/vacaciones/periodos/?documento_empleado=<cedula>
    Consulta los periodos causados de vacaciones (FIFO) y datos contractuales base
    del colaborador identificado en Contabilidad.
    """

    permission_classes = (IsAuthenticated,)

    def get(self, request):
        _, persona = EmpleadoPortalService.resolver_persona_empleado(
            request, obligatorio=True
        )
        resultado = VacacionEmpleadoService.consultar_periodos_vacaciones(persona=persona)
        return Response(resultado, status=status.HTTP_200_OK)


class LiquidacionesVacacionesEmpleadoView(APIView):
    """
    GET /api/empleados/vacaciones/liquidaciones/?documento_empleado=<cedula>
    Consulta las liquidaciones de vacaciones emitidas en nómina junto con la
    proyección de las 2 quincenas siguientes.
    """

    permission_classes = (IsAuthenticated,)

    def get(self, request):
        _, persona = EmpleadoPortalService.resolver_persona_empleado(
            request, obligatorio=True
        )
        resultado = VacacionEmpleadoService.consultar_liquidaciones_vacaciones(persona=persona)
        return Response(resultado, status=status.HTTP_200_OK)


class DescargarLiquidacionVacacionesPDFView(APIView):
    """
    GET /api/empleados/vacaciones/liquidaciones/<vacaciones_id>/pdf/?documento_empleado=<cedula>
    Descarga el PDF oficial de la liquidación de vacaciones.
    """

    permission_classes = (IsAuthenticated,)

    def get(self, request, vacaciones_id):
        _, persona = EmpleadoPortalService.resolver_persona_empleado(
            request, obligatorio=True
        )
        return VacacionEmpleadoService.generar_pdf_liquidacion_vacaciones(
            persona=persona,
            vacaciones_id=vacaciones_id,
        )
