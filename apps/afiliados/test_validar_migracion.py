from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase
from django.utils import timezone

from apps.afiliados.management.commands.validar_migracion_afiliados import (
    contiene_ciudad, fecha_excel, identificador, importe, normalizar,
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
