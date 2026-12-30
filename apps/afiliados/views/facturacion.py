from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework import status, serializers

from apps.afiliados.serializers.causacion import ConceptoCausacionSerializer
from apps.afiliados.models.causacion import ConceptoCausacion, AfiliadoConceptoCausacion
from apps.afiliados.services.facturacion_service import AfiliadoFacturacionService
from apps.contabilidad.models.parametros import TipoRetencion

class AfiliadoCausacionViewSet(viewsets.ModelViewSet):
    queryset = ConceptoCausacion.objects.all()
    serializer_class = ConceptoCausacionSerializer
    pagination_class = None

    def perform_create(self, serializer):
        tipo_base = self._obtener_retencion_base(serializer.validated_data)
        concepto = serializer.save(uc=self.request.user)
        self._guardar_retencion_base(concepto, tipo_base)

    def perform_update(self, serializer):
        tipo_base = self._obtener_retencion_base(serializer.validated_data)
        concepto = serializer.save(um=self.request.user)
        self._guardar_retencion_base(concepto, tipo_base)

    def _obtener_retencion_base(self, datos):
        """La base es una propiedad del tipo de retención, no del concepto."""
        base_id = self.request.data.get('tipo_retencion_base_id')
        tipo = datos.get('tipo_retencion')
        if not datos.get('es_retencion') or not tipo:
            return None

        if tipo.base_sobre == 'RETENCION' and not base_id:
            raise serializers.ValidationError({
                'tipo_retencion_base_id': 'Seleccione la retención base para este tipo de retención.'
            })

        if not base_id:
            return None

        try:
            base_id = int(base_id)
            tipo_base = TipoRetencion.objects.get(pk=base_id, activo=True)
        except (TypeError, ValueError, TipoRetencion.DoesNotExist):
            raise serializers.ValidationError({
                'tipo_retencion_base_id': 'Seleccione una retención base válida.'
            })

        if tipo_base.id == tipo.id:
            raise serializers.ValidationError({
                'tipo_retencion_base_id': 'La retención base debe ser diferente.'
            })
        return tipo_base

    def _guardar_retencion_base(self, concepto, tipo_base):
        if not tipo_base:
            return

        tipo = concepto.tipo_retencion
        tipo.base_sobre = 'RETENCION'
        tipo.tipo_retencion_base = tipo_base
        tipo.full_clean()
        tipo.save(update_fields=['base_sobre', 'tipo_retencion_base'])


    @action(methods=['POST'], detail=False, url_path='facturar_afiliados')
    def facturar_afiliados(self, request, *args, **kwargs):
  
        data         = request.data
        afiliado_id  = data.get('afiliado_id')
        mes          = data.get('mes')
        anio         = data.get('anio')


        # Determinar qué tipos de documento (resoluciones) se van a usar
        tipos_factura_ids = list(
            AfiliadoConceptoCausacion.objects
            .filter(
                afiliado_id=afiliado_id[0]
            )
            .values_list('concepto__tipo_factura_id', flat=True)
            .distinct()
        )

        # ─── Facturar ───
        try:
            resultado = AfiliadoFacturacionService.facturar_afiliado(
                afiliado_id[0], mes, anio, request.user.id
            )
        except Exception as e:
            return Response({'error': str(e)},
                            status=status.HTTP_404_NOT_FOUND)

        return Response({'data': resultado, 'status': 200})

    @action(methods=['POST'], detail=False, url_path='exportar')
    def exportar(self, request, *args, **kwargs):
        return AfiliadoFacturacionService.exportar(request.data)

      


