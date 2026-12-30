from apps.utils.ModelViewSetClass import ModelViewSetClass
from apps.afiliados.serializers.cupon import *
from apps.afiliados.services.cupon_service import CuponService
from rest_framework.response import Response
from rest_framework.decorators import action
from rest_framework import status
from apps.afiliados.models.cupon import Cupon
import pdb
from apps.parametros.serializers.parametrizacion import ParametrosModelSerializer
from apps.parametros.models.parametrizacion import Parametros
from decimal import Decimal, InvalidOperation

class CuponViewSet(ModelViewSetClass):
    queryset = Cupon.objects.filter(estado=True)

    def get_serializer_class(self):
        if not self.request.GET.get('sin_generar'):
            return CuponSinGenerarModelSerializer

        sin_generar = (
            self.request.GET.get('sin_generar', '').lower() == 'true'
        )

        if sin_generar:
            return CuponSinGenerarModelSerializer

        return CuponGeneradoModelSerializer
    
    def list(self, request, *args, **kwargs):
        sin_generar = request.GET.get('sin_generar', '').lower() == 'true'
        
        cupones = CuponService.listar(request.GET, sin_generar)
        
        context = self.get_serializer_context()
        if sin_generar:
            parametro = Parametros.objects.filter(parametro='iva_general').values_list('valor', flat=True).first()
            try:
                tasa = Decimal(str(parametro))
                if not tasa.is_finite() or tasa < 0:
                    raise InvalidOperation
            except (InvalidOperation, TypeError, ValueError):
                return Response({'msg': 'Configure el parámetro de IVA general antes de consultar los cupones sin generar.'},
                                status=status.HTTP_400_BAD_REQUEST)
            context.update({
                'iva_general': tasa,
                'iva_cupon': True,
                'periodo_cupon': periodo_cupon(request.GET.get('mes'), request.GET.get('año')),
            })
        serializer = self.get_serializer(cupones, many=True, context=context)
        return Response(serializer.data)
    
    @action(methods=['GET'], detail=False, url_path='parametros')
    def parametros_cupon(self, request, *args, **kwargs):
        parametros, tipos_documento = CuponService.parametros()
        data = {
            "parametros": ParametrosModelSerializer(parametros, many=True).data,
            "tipos_documento": tipos_documento
        }
        return Response(data, status=status.HTTP_200_OK)

    @action(methods=['POST'], detail=False, url_path='parametros/save')
    def parametros_cupon_post(self, request, *args, **kwargs):
        data = request.data
        try:
           CuponService.GuardarParametros(data, request.user.id)
        except Exception as e:
            return Response({'msg': f"Error inesperado: {str(e)}"}, status=status.HTTP_400_BAD_REQUEST)
        return Response("ok", status=status.HTTP_200_OK)
    
    @action(methods=['POST'], detail=False, url_path='generar')
    def generar_cupon(self, request, *args, **kwargs):
        try:
            result = CuponService.generar(request.data, request.user)
        except Exception as e:
            return Response({'msg': f"Error inesperado: {str(e)}"}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result, status=status.HTTP_200_OK)
    
    @action(methods=['POST'], detail=False, url_path='imprimir')
    def imprimir(self, request, *args, **kwargs):
        try:
            result = CuponService.imprimir(request.data.get('cupones', []))
        except Exception as e:
            return Response({'msg': f"Error inesperado: {str(e)}"}, status=status.HTTP_400_BAD_REQUEST)
        return result

    @action(methods=['POST'], detail=False, url_path='exportar')
    def exportar(self, request, *args, **kwargs):
        return CuponService.exportar(request.data)
    
    @action(methods=['POST'], detail=False, url_path='boton-pago')
    def boton_pago(self, request, *args, **kwargs):
        try:
            result = CuponService.boton_pago(request.data.get('cupones', []))
        except Exception as e:
            return Response({'msg': f"Error inesperado: {str(e)}"}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result, status=result["status"])

    def partial_update(self, request, *args, **kwargs):
        try:
            instance = Cupon.objects.get(pk=kwargs['pk'])
            CuponService.partial_update(instance, request.data, request.user)
        except Exception as e:
            return Response({'msg': f"Error inesperado: {str(e)}"}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"msg": "OK"}, status=status.HTTP_200_OK)
