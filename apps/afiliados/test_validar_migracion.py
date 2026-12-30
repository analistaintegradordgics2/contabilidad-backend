from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase
from django.utils import timezone
from django.core.files.uploadedfile import SimpleUploadedFile
from types import SimpleNamespace

from apps.afiliados.management.commands.validar_migracion_afiliados import (
    contiene_ciudad, fecha_excel, identificador, importe, normalizar, separar_correos,
)
from apps.afiliados.services.migracion_afiliados import (
    crear_comprobante, huella_informe, verificar_comprobante,
)


class ValidarMigracionAfiliadosTest(SimpleTestCase):
    def test_normaliza_acentos_y_limita_la_ciudad(self):
        self.assertEqual(normalizar('Bucaramanga (San)'), 'BUCARAMANGA SAN')
        self.assertTrue(contiene_ciudad('Canon - Bogotá D.C.', 'BOGOTÁ D.C.'))
        self.assertFalse(contiene_ciudad('CALI', 'CALI NORTE'))
        self.assertFalse(contiene_ciudad('LOCALIDAD', 'CALI'))

    def test_identificadores_y_fechas(self):
        self.assertEqual(identificador(123.0), '123')
        self.assertEqual(identificador('00123'), '00123')
        self.assertEqual(fecha_excel('2021/01/26'), (date(2021, 1, 26), False))
        self.assertEqual(fecha_excel(None), (timezone.localdate(), True))
        with self.assertRaises(ValueError):
            fecha_excel('fecha inválida')

    def test_importes(self):
        self.assertEqual(importe(435000), Decimal('435000'))
        with self.assertRaises(ValueError):
            importe(-1)
        with self.assertRaises(ValueError):
            importe(None)

    def test_separacion_correos(self):
        self.assertEqual(separar_correos('principal@ejemplo.com; otro@ejemplo.com'),
                         ['principal@ejemplo.com', 'otro@ejemplo.com'])
        self.assertEqual(separar_correos(None), [])

    def test_comprobante_verifica_archivo_y_usuario(self):
        usuario = SimpleNamespace(pk=5)
        informe = {'filas': [{'fila': 2, 'errores': []}]}
        original = SimpleUploadedFile('datos.xlsx', b'contenido original')
        token = crear_comprobante(original, informe, usuario)
        self.assertEqual(verificar_comprobante(token, original, usuario)['informe'], huella_informe(informe))
        with self.assertRaises(ValueError):
            verificar_comprobante(token, SimpleUploadedFile('datos.xlsx', b'contenido distinto'), usuario)
        with self.assertRaises(ValueError):
            verificar_comprobante(token, original, SimpleNamespace(pk=6))
        with self.assertRaises(ValueError):
            verificar_comprobante('token-invalido', original, usuario)
