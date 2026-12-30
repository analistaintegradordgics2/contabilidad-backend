from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.afiliados.serializers.causacion import AfiliadoConceptoCausacionEntradaSerializer


class IvaAfiliadoSerializerTest(SimpleTestCase):
    def test_iva_no_es_obligatorio_y_acepta_heredar(self):
        for iva in (False, None):
            serializer = AfiliadoConceptoCausacionEntradaSerializer(data={'concepto': 1, 'iva': iva})
            self.assertTrue(serializer.is_valid(), serializer.errors)
            self.assertEqual(serializer.validated_data['iva'], iva)

        serializer = AfiliadoConceptoCausacionEntradaSerializer(data={'concepto': 1})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertNotIn('iva', serializer.validated_data)

    @patch('apps.afiliados.serializers.causacion.ConceptoCausacion.objects.filter')
    def test_iva_exige_cuenta_en_el_concepto(self, consulta):
        consulta.return_value.first.return_value = SimpleNamespace(es_retencion=False, cta_iva_id=None)
        serializer = AfiliadoConceptoCausacionEntradaSerializer(data={'concepto': 1, 'iva': True})
        self.assertFalse(serializer.is_valid())
        self.assertIn('iva', serializer.errors)

        consulta.return_value.first.return_value = SimpleNamespace(es_retencion=False, cta_iva_id=5)
        serializer = AfiliadoConceptoCausacionEntradaSerializer(data={'concepto': 1, 'iva': True})
        self.assertTrue(serializer.is_valid(), serializer.errors)

        consulta.return_value.first.return_value = SimpleNamespace(es_retencion=True, cta_iva_id=5)
        serializer = AfiliadoConceptoCausacionEntradaSerializer(data={'concepto': 1, 'iva': True})
        self.assertFalse(serializer.is_valid())
