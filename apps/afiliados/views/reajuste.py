from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.afiliados.serializers.reajuste import (
    AplicarReajustesSerializer, FiltroReajusteSerializer, ReajusteSerializer,
)
from apps.afiliados.services.reajuste_service import ReajusteService


class ReajusteViewSet(viewsets.ViewSet):
    def list(self, request):
        filtros = FiltroReajusteSerializer(data=request.query_params)
        filtros.is_valid(raise_exception=True)
        try:
            afiliados = ReajusteService.listar(**filtros.validated_data)
            return Response(ReajusteSerializer(afiliados, many=True).data)
        except ValueError as error:
            return Response({'msg': str(error)}, status=status.HTTP_400_BAD_REQUEST)

    @action(methods=['post'], detail=False)
    def aplicar(self, request):
        serializer = AplicarReajustesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            resultados = ReajusteService.aplicar(serializer.validated_data['afiliados'], request.user)
        except ValueError as error:
            return Response({'msg': str(error)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'afiliados': resultados})
