from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.empleados.serializers import (
    ActualizarIncapacidadPortalSerializer,
    AnularIncapacidadPortalSerializer,
    RegistrarIncapacidadPortalSerializer,
)
from apps.empleados.services import (
    EmpleadoPortalService,
    IncapacidadEmpleadoNominaService,
)


class IncapacidadesEmpleadoNominaView(APIView):
    """
    POST /api/empleados/incapacidades/
    PUT  /api/empleados/incapacidades/
    Registra o edita de forma automática una incapacidad o licencia del empleado
    en `nomina_contratonominanovedades` y `nomina_contratonovedadesperiodos`.
    """

    permission_classes = (IsAuthenticated,)

    def post(self, request):
        _, persona = EmpleadoPortalService.resolver_persona_empleado(
            request, obligatorio=True
        )
        serializer = RegistrarIncapacidadPortalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        resultado = IncapacidadEmpleadoNominaService.crear_incapacidad_nomina(
            persona=persona,
            datos_validados=serializer.validated_data,
            user=request.user,
        )
        return Response(resultado, status=status.HTTP_201_CREATED)

    def put(self, request):
        _, persona = EmpleadoPortalService.resolver_persona_empleado(
            request, obligatorio=True
        )
        serializer = ActualizarIncapacidadPortalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        resultado = IncapacidadEmpleadoNominaService.actualizar_incapacidad_nomina(
            persona=persona,
            datos_validados=serializer.validated_data,
            user=request.user,
        )
        return Response(resultado, status=status.HTTP_200_OK)


class AnularIncapacidadEmpleadoNominaView(APIView):
    """
    POST /api/empleados/incapacidades/anular/
    Anula lógicamente (`eliminado=True`) la novedad en Contabilidad y limpia sus periodos.
    """

    permission_classes = (IsAuthenticated,)

    def post(self, request):
        _, persona = EmpleadoPortalService.resolver_persona_empleado(
            request, obligatorio=True
        )
        serializer = AnularIncapacidadPortalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        resultado = IncapacidadEmpleadoNominaService.anular_incapacidad_nomina(
            persona=persona,
            datos_validados=serializer.validated_data,
            user=request.user,
        )
        return Response(resultado, status=status.HTTP_200_OK)
