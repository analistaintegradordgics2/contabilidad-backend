from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from apps.afiliados.serializers.cupon import (
    CuponGeneradoModelSerializer, CuponImprimirModelSerializer,
    detalle_con_periodo, periodo_cupon,
)


class DetalleCuponTest(SimpleTestCase):
    def test_periodo_sin_duplicar(self):
        periodo = periodo_cupon('01', 2027)
        self.assertEqual(periodo, 'ENERO 2027')
        self.assertEqual(detalle_con_periodo('ALQUILER', periodo), 'ALQUILER - ENERO 2027')
        self.assertEqual(detalle_con_periodo('ALQUILER - ENERO 2027', periodo), 'ALQUILER - ENERO 2027')
        self.assertEqual(periodo_cupon(13, 2027), '')

    @patch('apps.afiliados.serializers.cupon.DetalleCuponModelSerializer')
    def test_iva_generado_solo_se_agrega_a_la_consulta(self, detalle_serializer):
        detalle = SimpleNamespace(concepto_id=1, concepto_causacion_id=1,
                                  concepto_causacion=SimpleNamespace(nombre='ALQUILER'), detalle='ALQUILER')
        manager = MagicMock()
        manager.select_related.return_value.annotate.return_value.order_by.return_value = [detalle]
        manager.annotate.return_value.order_by.return_value = [detalle]
        cupon = SimpleNamespace(detalle_cupones=manager, mes_id=1, mes=SimpleNamespace(numero='01'),
                                anio_id=1, anio=SimpleNamespace(nombre=2027), iva=19)
        detalle_serializer.return_value.data = [{'id': 1, 'detalle': 'ALQUILER', 'valor': 100}]

        consulta = CuponGeneradoModelSerializer().get_detalle_cupones(cupon)
        self.assertEqual(consulta[0]['detalle'], 'ALQUILER - ENERO 2027')
        self.assertEqual(consulta[1]['detalle'], 'IVA - ENERO 2027')
        self.assertEqual(consulta[1]['valor'], 19.0)

        detalle_serializer.return_value.data = [{'id': 1, 'detalle': 'ALQUILER', 'valor': 100}]
        impresion = CuponImprimirModelSerializer().get_detalle_cupones(cupon)
        self.assertEqual(impresion, [{'id': 1, 'detalle': 'ALQUILER', 'valor': 100}])

    @patch('apps.afiliados.serializers.cupon.DetalleCuponModelSerializer')
    def test_no_se_duplica_iva_ya_detallado(self, detalle_serializer):
        detalle = SimpleNamespace(concepto_id=None, concepto_causacion_id=None, detalle='IVA')
        manager = MagicMock()
        manager.select_related.return_value.annotate.return_value.order_by.return_value = [detalle]
        cupon = SimpleNamespace(detalle_cupones=manager, mes_id=None, anio_id=None, iva=19)
        detalle_serializer.return_value.data = [{'id': 2, 'detalle': 'IVA', 'valor': 19}]
        consulta = CuponGeneradoModelSerializer().get_detalle_cupones(cupon)
        self.assertEqual(len(consulta), 1)
