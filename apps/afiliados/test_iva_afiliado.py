from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.afiliados.serializers.causacion import AfiliadoConceptoCausacionEntradaSerializer
from apps.afiliados.serializers.afiliado import AfiliadoModelSerializer
from decimal import Decimal


class IvaAfiliadoSerializerTest(SimpleTestCase):
    def test_porcentaje_retencion_con_cuatro_decimales(self):
        serializer = AfiliadoConceptoCausacionEntradaSerializer(data={'concepto': 1, 'porcentaje': '0.966'})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data['porcentaje'], Decimal('0.9660'))
        serializer = AfiliadoConceptoCausacionEntradaSerializer(data={'concepto': 1, 'porcentaje': '0.12345'})
        self.assertFalse(serializer.is_valid())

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

    @patch('apps.afiliados.serializers.afiliado.AfiliadoConceptoCausacionSerializer')
    @patch('apps.afiliados.serializers.afiliado.AfiliadoResumenSerializer.to_representation')
    def test_iva_cupon_respeta_marca_del_afiliado_y_valor_del_cupon(self, resumen, detalle):
        class Conceptos(list):
            def exists(self):
                return bool(self)

            def all(self):
                return self

        concepto = SimpleNamespace(activo=True, es_retencion=False, iva=True,
                                   iva_incluido=True, nombre='Canon')
        items = Conceptos([
            SimpleNamespace(pk=1, concepto=concepto, iva=True, valor=Decimal('100'), detalle='Canon'),
            SimpleNamespace(pk=2, concepto=concepto, iva=False, valor=Decimal('100'), detalle='Sin IVA'),
        ])
        afiliado = SimpleNamespace(afiliado_concepto_causacion=items)
        resumen.return_value = {}
        detalle.return_value.data = []
        serializer = AfiliadoModelSerializer(context={'iva_general': Decimal('19'), 'iva_cupon': True})
        resultado = serializer.to_representation(afiliado)
        self.assertEqual(len(resultado['conceptos_causacion']), 1)
        self.assertEqual(resultado['conceptos_causacion'][0]['valor'], 19.0)
