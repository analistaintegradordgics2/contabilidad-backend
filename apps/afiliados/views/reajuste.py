from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.afiliados.serializers.reajuste import (
    AplicarReajustesSerializer, FiltroReajusteSerializer, ReajusteAplicadoSerializer, ReajusteSerializer,
    ImprimirReajusteSerializer, ReporteReajusteSerializer,
)
from apps.afiliados.services.reporte_reajuste_service import ReporteReajusteService
from apps.afiliados.services.reajuste_service import ReajusteService


class ReajusteViewSet(viewsets.ViewSet):
    def list(self, request):
        filtros = FiltroReajusteSerializer(data=request.query_params)
        filtros.is_valid(raise_exception=True)
        try:
            parametros = filtros.validated_data.copy()
            if parametros.pop('reajustados'):
                conceptos = ReajusteService.listar_reajustados(**parametros)
                return Response(ReajusteAplicadoSerializer(conceptos, many=True).data)

            afiliados = ReajusteService.listar(**parametros)
            return Response(ReajusteSerializer(afiliados, many=True).data)
        except ValueError as error:
            return Response({'msg': str(error)}, status=status.HTTP_400_BAD_REQUEST)

    @action(methods=['post'], detail=False)
    def imprimir(self, request):
        serializer = ImprimirReajusteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return ReporteReajusteService.imprimir(**serializer.validated_data)

    @action(methods=['post'], detail=False)
    def exportar(self, request):
        serializer = ReporteReajusteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return ReporteReajusteService.exportar(**serializer.validated_data)

    @action(methods=['post'], detail=False)
    def aplicar(self, request):
        serializer = AplicarReajustesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            resultados = ReajusteService.aplicar(serializer.validated_data['afiliados'], request.user)
        except ValueError as error:
            return Response({'msg': str(error)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'afiliados': resultados})
