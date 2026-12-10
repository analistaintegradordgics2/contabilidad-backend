from .desprendibles import ConsultaDesprendiblesEmpleadoSerializer
from .empleado_contexto import ConsultaEmpleadoDocumentoSerializer
from .incapacidades import (
    ActualizarIncapacidadPortalSerializer,
    AnularIncapacidadPortalSerializer,
    RegistrarIncapacidadPortalSerializer,
)

__all__ = [
    'ConsultaEmpleadoDocumentoSerializer',
    'ConsultaDesprendiblesEmpleadoSerializer',
    'RegistrarIncapacidadPortalSerializer',
    'ActualizarIncapacidadPortalSerializer',
    'AnularIncapacidadPortalSerializer',
]
