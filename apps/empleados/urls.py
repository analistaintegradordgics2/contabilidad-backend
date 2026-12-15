from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.empleados.views import (
    AnularIncapacidadEmpleadoNominaView,
    AnularVacacionesEmpleadoNominaView,
    DatosCertificadoEmpleadoView,
    DescargarDesprendibleEmpleadoPDFView,
    DescargarLiquidacionVacacionesPDFView,
    DesprendiblesEmpleadoView,
    EstadoConexionPortalView,
    IncapacidadesEmpleadoNominaView,
    LiquidacionesVacacionesEmpleadoView,
    PeriodosVacacionesEmpleadoView,
    VacacionesEmpleadoNominaView,
)

router = DefaultRouter()

urlpatterns = [
    path('', include(router.urls)),
    path('estado/', EstadoConexionPortalView.as_view(), name='estado_portal_empleados'),
    path(
        'datos-certificado/',
        DatosCertificadoEmpleadoView.as_view(),
        name='datos_certificado_empleado_portal',
    ),
    path(
        'desprendibles/',
        DesprendiblesEmpleadoView.as_view(),
        name='desprendibles_empleado_portal',
    ),
    path(
        'desprendibles/<int:liquidacion_id>/pdf/',
        DescargarDesprendibleEmpleadoPDFView.as_view(),
        name='desprendible_empleado_pdf_portal',
    ),
    path(
        'incapacidades/',
        IncapacidadesEmpleadoNominaView.as_view(),
        name='incapacidades_empleado_portal',
    ),
    path(
        'incapacidades/anular/',
        AnularIncapacidadEmpleadoNominaView.as_view(),
        name='anular_incapacidad_empleado_portal',
    ),
    path(
        'vacaciones/',
        VacacionesEmpleadoNominaView.as_view(),
        name='vacaciones_empleado_nomina_portal',
    ),
    path(
        'vacaciones/anular/',
        AnularVacacionesEmpleadoNominaView.as_view(),
        name='anular_vacaciones_empleado_nomina_portal',
    ),
    path(
        'vacaciones/periodos/',
        PeriodosVacacionesEmpleadoView.as_view(),
        name='periodos_vacaciones_empleado_portal',
    ),
    path(
        'vacaciones/liquidaciones/',
        LiquidacionesVacacionesEmpleadoView.as_view(),
        name='liquidaciones_vacaciones_empleado_portal',
    ),
    path(
        'vacaciones/liquidaciones/<int:vacaciones_id>/pdf/',
        DescargarLiquidacionVacacionesPDFView.as_view(),
        name='liquidacion_vacaciones_pdf_portal',
    ),
]
