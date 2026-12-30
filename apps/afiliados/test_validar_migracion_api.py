from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from openpyxl import Workbook
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.afiliados.views.afiliado import AfiliadoViewSet


class ValidarMigracionApiTest(SimpleTestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.view = AfiliadoViewSet.as_view({'post': 'validar_migracion'})

    def solicitud(self, archivo, permitido=True):
        request = self.factory.post('/validar-migracion/', {'archivo': archivo}, format='multipart')
        usuario = SimpleNamespace(pk=1, is_authenticated=True, has_perm=lambda permiso: permitido)
        force_authenticate(request, user=usuario)
        return self.view(request)

    def test_no_autorizado(self):
        archivo = SimpleUploadedFile('afiliados.xlsx', b'contenido')
        self.assertEqual(self.solicitud(archivo, permitido=False).status_code, 403)

    def test_rechaza_archivo_invalido(self):
        archivo = SimpleUploadedFile('afiliados.xlsx', b'no es un excel')
        self.assertEqual(self.solicitud(archivo).status_code, 400)

    @patch('apps.afiliados.management.commands.validar_migracion_afiliados.Command.validar')
    def test_devuelve_informe_sin_cargar_datos(self, validar):
        validar.return_value = {
            'resumen': {'filas': 1}, 'advertencias_generales': [], 'filas': []
        }
        libro = Workbook()
        memoria = BytesIO()
        libro.save(memoria)
        archivo = SimpleUploadedFile('afiliados.xlsx', memoria.getvalue())
        respuesta = self.solicitud(archivo)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.data['resumen']['filas'], 1)
        self.assertTrue(respuesta.data['comprobante'])
        validar.assert_called_once()

    def test_carga_exige_validacion(self):
        vista = AfiliadoViewSet.as_view({'post': 'cargar_migracion'})
        request = self.factory.post('/cargar-migracion/', {}, format='multipart')
        force_authenticate(request, user=SimpleNamespace(pk=1, is_authenticated=True, has_perm=lambda permiso: True))
        self.assertEqual(vista(request).status_code, 400)
