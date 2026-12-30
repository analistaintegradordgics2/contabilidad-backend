from apps.afiliados.serializers.afiliado import *
from apps.personas.models.persona import Persona
from rest_framework import viewsets
from rest_framework.response import Response
from rest_framework import status
from apps.afiliados.services.afiliado_service import AfiliadoService
from apps.afiliados.models.afiliado import Afiliado
from rest_framework.decorators import action
from apps.afiliados.serializers.facturacion import FacturacionAfiliadosSerializer
from apps.utils.history import getCombinedHistory
from apps.afiliados.models.causacion import AfiliadoConceptoCausacion
from django.core.management.base import CommandError
from django.db.models.functions import Lower
from rest_framework.parsers import MultiPartParser, FormParser
from zipfile import BadZipFile, ZipFile
from xml.etree.ElementTree import ParseError
from decimal import Decimal, InvalidOperation
from apps.parametros.models.parametrizacion import Parametros
import logging

logger = logging.getLogger(__name__)


def abrir_excel_migracion(archivo):
    if not archivo or not archivo.name.lower().endswith('.xlsx'):
        raise ValueError('Seleccione un archivo Excel .xlsx válido.')
    if archivo.size > 5 * 1024 * 1024:
        raise ValueError('El archivo no puede superar 5 MB.')
    from openpyxl import load_workbook
    with ZipFile(archivo) as paquete:
        if sum(item.file_size for item in paquete.infolist()) > 50 * 1024 * 1024:
            raise ValueError('El contenido del Excel supera el tamaño permitido.')
    archivo.seek(0)
    return load_workbook(archivo, read_only=True, data_only=True)

class AfiliadoViewSet(viewsets.ModelViewSet):
    queryset = Afiliado.objects.filter(activo=True)
    serializer_class = AfiliadoModelSerializer
    pagination_class = None

    @action(detail=False, methods=['post'], url_path='validar-migracion',
            parser_classes=[MultiPartParser, FormParser])
    def validar_migracion(self, request):
        if not request.user.has_perm('public.view_menu_afiliados_editar'):
            return Response({'msg': 'No tiene permiso para validar la migración de afiliados.'},
                            status=status.HTTP_403_FORBIDDEN)

        archivo = request.FILES.get('archivo')
        try:
            from openpyxl.utils.exceptions import InvalidFileException
            from apps.afiliados.management.commands.validar_migracion_afiliados import Command
            from apps.afiliados.services.migracion_afiliados import crear_comprobante
            libro = abrir_excel_migracion(archivo)
            try:
                informe = Command().validar(libro.active)
            finally:
                libro.close()
            informe['comprobante'] = crear_comprobante(archivo, informe, request.user)
        except ImportError:
            return Response({'msg': 'Falta instalar openpyxl en el backend.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except CommandError as exc:
            return Response({'msg': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except ValueError as exc:
            return Response({'msg': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except (BadZipFile, InvalidFileException, ParseError, KeyError, OSError):
            return Response({'msg': 'No se pudo leer el archivo Excel. Verifique que sea un .xlsx válido.'},
                            status=status.HTTP_400_BAD_REQUEST)

        return Response(informe, status=status.HTTP_200_OK)

    @action(detail=False, methods=['post'], url_path='cargar-migracion',
            parser_classes=[MultiPartParser, FormParser])
    def cargar_migracion(self, request):
        if not request.user.has_perm('public.view_menu_afiliados_editar'):
            return Response({'msg': 'No tiene permiso para cargar afiliados.'}, status=status.HTTP_403_FORBIDDEN)
        archivo = request.FILES.get('archivo')
        token = request.data.get('comprobante')
        if not token:
            return Response({'msg': 'Primero valide el archivo.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            from openpyxl.utils.exceptions import InvalidFileException
            from apps.afiliados.services.migracion_afiliados import cargar_filas_validadas
            libro = abrir_excel_migracion(archivo)
            try:
                resultado = cargar_filas_validadas(libro.active, archivo, token, request.user)
            finally:
                libro.close()
        except ImportError:
            return Response({'msg': 'Falta instalar openpyxl en el backend.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except (CommandError, ValueError) as exc:
            return Response({'msg': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except (BadZipFile, InvalidFileException, ParseError, KeyError, OSError):
            return Response({'msg': 'No se pudo leer el archivo Excel.'}, status=status.HTTP_400_BAD_REQUEST)
        except Exception:
            logger.exception('Error al cargar migración de afiliados')
            return Response({'msg': 'No se realizó la carga por un error. Revise el registro del servidor.'},
                            status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response(resultado, status=status.HTTP_200_OK)

    def get_serializer_class(self):
        if not self.request.GET.get('sin_facturar'):
            return AfiliadoModelSerializer

        sin_facturar = (
            self.request.GET.get('sin_facturar', '').lower() == 'true'
        )

        if sin_facturar:
            return AfiliadoModelSerializer

        return FacturacionAfiliadosSerializer

    def list(self, request, *args, **kwargs):
        sin_facturar = request.GET.get('sin_facturar', '').lower() == 'true'
        
        service = AfiliadoService()
        afiliados = service.afiliados_facturacion(request.GET, sin_facturar)
        
        context = {'conceptos_facturar': True}
        if sin_facturar:
            parametro = Parametros.objects.filter(parametro='iva_general').values_list('valor', flat=True).first()
            try:
                tasa = Decimal(str(parametro))
                if not tasa.is_finite() or tasa < 0:
                    raise InvalidOperation
            except (InvalidOperation, TypeError, ValueError):
                return Response({'msg': 'Configure el parámetro de IVA general antes de consultar los afiliados sin facturar.'},
                                status=status.HTTP_400_BAD_REQUEST)
            context['iva_general'] = tasa
        serializer = self.get_serializer(afiliados, many=True, context=context)
        return Response(serializer.data)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        if serializer.is_valid():
            service = AfiliadoService(request.user)
            try:
                afiliado = service.create_afiliado(serializer.validated_data)
            except Exception as e:
                return Response({'msg': f"Error inesperado: {str(e)}"}, status=status.HTTP_400_BAD_REQUEST)
            return Response(self.get_serializer(afiliado).data, status=status.HTTP_201_CREATED)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    
    def update(self, request, *args, **kwargs):
        # pdb.set_trace()
        # request.data['aplicativo'] = request.data['aplicativo']['id']
        # request.data['persona'] = request.data['persona']['id']
        # request.data['tipo_contrato'] = request.data['tipo_contrato']['id']
        partial = kwargs.pop('partial', False)
        afiliado = Afiliado.objects.get(pk=kwargs['pk'])
        serializer = self.get_serializer(afiliado, data=request.data, partial=partial)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        service = AfiliadoService(request.user)
        try:
            afiliado = service.update_afiliado(kwargs['pk'], data=serializer.validated_data)
        except ValueError as e:
            return Response({'msg': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Afiliado.DoesNotExist:
            return Response({'msg': 'Afiliado no encontrado'}, status=status.HTTP_404_NOT_FOUND)
        return Response(self.get_serializer(afiliado).data, status=status.HTTP_200_OK)
    
    @action(detail=False, methods=['get'], url_path='personas')
    def personas(self, request, *args, **kwargs):
        queryset = Persona.objects.filter(
            personas_tipos_personas_persona__tipo_persona__nombre__iexact='Afiliado'
        ).order_by(Lower('n_completo').asc(nulls_last=True), 'id')
        serializer = AfiliadoListSerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(methods=['POST'], detail=False, url_path='exportar')
    def exportar(self, request, *args, **kwargs):
        return AfiliadoService.exportar(request.data)

    @action(methods=['get'], detail=False, url_path='history/(?P<id>[^/.]+)')
    def history(self, request, id=None):
       
        afiliado = Afiliado.objects.filter(pk=id).first()
        if not afiliado:
            return Response({'history': []}, status=status.HTTP_200_OK)

        campos_afiliado = [
            {'db': 'nombre',           'label': 'Nombre'},
            {'db': 'tipo_contrato_id', 'label': 'Tipo Contrato', 'nombre_relacion': 'nombre'},
            {'db': 'aplicativo_id',    'label': 'Aplicativo', 'nombre_relacion': 'nombre'},
            {'db': 'fecha_inicio',     'label': 'Fecha Inicio'},
            {'db': 'fecha_fin',        'label': 'Fecha Fin'},
            {'db': 'tipo_reajuste',    'label': 'Tipo de reajuste'},
            {'db': 'modalidad_reajuste', 'label': 'Modalidad de reajuste'},
            {'db': 'porc_reajuste',    'label': '% Reajuste'},
            {'db': 'puntos_ipc',       'label': 'Puntos IPC'},
            {'db': 'valor_reajuste',   'label': 'Valor de reajuste'},
            {'db': 'fecha_reajuste',   'label': 'Fecha Reajuste'},
            {'db': 'activo',           'label': 'Estado'},
            {'db': 'history_date',     'label': 'fecha_bitacora'},
            {'db': 'history_user_id',  'label': 'usuario_bitacora', 'nombre_relacion': 'username'},
        ]

        related_models = [
            {
                'history_manager': AfiliadoConceptoCausacion.history,
                'fk_field': 'afiliado_id',
                'tipo': 'Concepto de Causación',
                'campos': [
                    {'db': 'concepto_id', 'label': 'Concepto', 'nombre_relacion': 'nombre'},
                    {'db': 'valor',       'label': 'Valor'},
                    {'db': 'valor_ant', 'label': 'Valor anterior'},
                    {'db': 'porcentaje_reajuste', 'label': '% Reajuste aplicado'},
                    {'db': 'detalle',     'label': 'Detalle'},
                    {'db': 'porcentaje',  'label': 'Porcentaje'},
                    {'db': 'facturar',    'label': 'Facturar'},
                    {'db': 'iva',         'label': 'Aplica IVA'},
                ]
            }
        ]

        history_data = getCombinedHistory(
            obj=afiliado,
            campos_principal=campos_afiliado,
            tipo='Afiliación',
            related_models=related_models
        )

        return Response({'history': history_data}, status=status.HTTP_200_OK)

