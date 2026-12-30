from apps.afiliados.models.afiliado import Afiliado
from apps.afiliados.models.causacion import AfiliadoConceptoCausacion
from apps.parametros.models.parametrizacion import Parametros
from apps.contabilidad.services.tipodocumento_service import TipoDocumentoService
from apps.parametros.services.parametrizacion_service import ParametrizacionService
from apps.common_db.db import execute_procedure
from django.db import transaction
from apps.afiliados.models.cupon import Cupon
from apps.parametros.services.empresa_service import EmpresaService
from apps.utils.render import Render
from apps.afiliados.serializers.cupon import CuponImprimirModelSerializer
from django.utils import timezone
from django.db.models import OuterRef, Subquery, Sum, Value, DecimalField
from django.db.models.functions import Coalesce, Lower
from apps.contabilidad.models.saldo import SaldosNits
import pdb, requests

class CuponService:

    @staticmethod
    def listar(params:dict, sin_generar=False):

        if sin_generar:
            mes = int(params.get('mes'))
            if not 1 <= mes <= 12:
                raise ValueError('El mes debe estar entre 1 y 12.')
            columna_saldo = 'sali' if mes == 1 else f'sal{mes - 1:02d}'
            primera_cuenta = AfiliadoConceptoCausacion.objects.filter(
                afiliado_id=OuterRef('pk'),
            ).order_by('id').values('concepto__mayor_id')[:1]
            saldos = (SaldosNits.objects.filter(
                personas_id=OuterRef('persona_id'), mayor_id=OuterRef('cuenta_primer_concepto'),
                anio=params.get('año'),
            ).order_by().values('personas_id').annotate(
                total=Sum(columna_saldo)
            ).values('total')[:1])
            # Filtrar los cupones que no se han generado en el mes y anio indicados
            queryset = Afiliado.objects.filter(activo=True).exclude(
                id__in=Cupon.objects.filter(
                    mes=params.get('mes'),
                    anio__nombre=params.get('año'),
                    estado=True
                ).values('afiliado_id')
            ).annotate(cuenta_primer_concepto=Subquery(primera_cuenta)).annotate(saldo_anterior=Coalesce(
                Subquery(saldos), Value(0),
                output_field=DecimalField(max_digits=18, decimal_places=2),
            )).order_by(Lower('persona__n_completo').asc(nulls_last=True), 'id')

        else:
            # Filtrar los cupones que se han generado en el mes y anio indicados
            mes = params.get('mes')
            anio = params.get('año')
            queryset = Cupon.objects.filter(mes=mes, anio__nombre=anio, estado=True)
            pass

        return queryset
    
    @staticmethod
    def parametros():
        tipo_fuente_cupones = Parametros.objects.get(parametro="tipo_fuente_cupones")
        parametros = Parametros.objects.filter(cupon=True).order_by("orden")
        tipos_documento = TipoDocumentoService.filtro({"id": tipo_fuente_cupones.valor})
        return parametros, tipos_documento
    
    @staticmethod
    def GuardarParametros(request_data, user=None):
        ParametrizacionService.GuardarParametros(request_data['parametros'], user)
        for item in request_data.get('tipos_documento', []):
            TipoDocumentoService.crear_o_actualizar(item, item.get('id'))

    @staticmethod
    def generar(request_data, user=None):
        
        sql = "select * from generar_cupon(array[%s], %s, %s, %s);"
        params = [request_data['afiliado_id'], user.id, request_data['mes'], request_data['año']]

        with transaction.atomic():
            resultado = execute_procedure(sql=sql, params=params)

            CuponService._crear_historico_cupones([item[0] for item in resultado], user)
        
        if resultado is not None and len(resultado) > 0:
            return list(map(lambda x: {
                'id': x[0],
                'numero': x[1],
            }, resultado))
        return []
    
    @staticmethod
    def imprimir(cupones_ids):

        empresa = EmpresaService.obtener_datos_empresa()

        cupones = Cupon.objects.filter(id__in=cupones_ids)
        serializer = CuponImprimirModelSerializer(cupones, many=True)

        observacion = Parametros.objects.get(parametro="observacion_cupones").valor

        nombre = "cupones"
        params = {
            'cupones': serializer.data,
            'empresa': empresa,
            'observacion': observacion
        }

        return Render.render_pdfkit('pdf/afiliados/cupon.html', params, nombre)
    
    @staticmethod
    def boton_pago(cupones_ids):

        url = "https://pagodgi.webdgi.site/api/restful/add/"

        payload = []

        for cupon_id in cupones_ids:
            cupon = Cupon.objects.get(id=cupon_id)
            cupon_payload = {
                "mes" : cupon.mes.numero,
                "anio" : cupon.anio.nombre,
                "descripcion": cupon.detalle_cupones.first().detalle if cupon.detalle_cupones.count() > 0 else "",
                "ref_1": cupon.numero,
                "ref_2": None,
                "usuario": 1, # TODO: Pendiente
                "valor_1": int(cupon.valor1),
                "fecha_1": cupon.fecha1.strftime("%Y-%m-%d"),
                "valor_2": int(cupon.valor2) if cupon.valor2 else 0,
                "fecha_2": cupon.fecha2.strftime("%Y-%m-%d") if cupon.fecha2 else None,
                "fecha_licencia_alquiler": cupon.afiliado.fecha_inicio.strftime("%Y-%m-%d") if cupon.afiliado.fecha_inicio else None,
                "fecha_licencia_cmcp": cupon.afiliado.fecha_inicio.strftime("%Y-%m-%d") if cupon.afiliado.fecha_inicio else None, # TODO: Pendiente
                "eliminar": False,
                "observacion": None,
                "detalle": list(map(lambda x: {
                    "concepto": x.concepto.id if x.concepto else None,
                    "detalle": x.detalle,
                    "valor": int(x.valor),
                    "sancion": False
                }, cupon.detalle_cupones.all()))
            }

            payload.append(cupon_payload)

        response = requests.post(url, json=payload)
        # pdb.set_trace()

        return response.json()

    @staticmethod
    def _crear_historico_cupones(ids_cupones, usuario):
        cupones = Cupon.objects.filter(id__in=ids_cupones)

        historical_model = Cupon.history.model
        historicos = []

        for cupon in cupones:
            history = historical_model(
                **{
                    field.attname: getattr(cupon, field.attname)
                    for field in cupon._meta.fields
                },
                history_date=timezone.now(),
                history_type='+',
                history_user=usuario,
                history_change_reason='Cupon Generado'
            )

            historicos.append(history)

        historical_model.objects.bulk_create(historicos)

    @staticmethod
    def partial_update(cupon, data, user=None):
        campos_permitidos = [
            'estado'
        ]

        for campo, valor in data.items():
            if campo in campos_permitidos:
                setattr(cupon, campo, valor)

        cupon._history_user = user

        cupon.save()

    @staticmethod
    def _obtener_ciudad_y_telefono(persona):
        if not persona:
            return '', ''
        telefono_obj = persona.telefonos_personas.exclude(eliminado=True).first()
        direccion_obj = persona.direcciones_personas.exclude(eliminado=True).first()
        telefono = telefono_obj.valor if telefono_obj else ''
        ciudad = direccion_obj.ciudad.nombre if direccion_obj and direccion_obj.ciudad else ''
        return ciudad, telefono

    @classmethod
    def exportar(cls, request_data=None):
        params = request_data or {}
        mes = params.get('mes')
        anio = params.get('año') or params.get('anio')
        sin_generar = params.get('sin_generar', False)
        if isinstance(sin_generar, str):
            sin_generar = sin_generar.lower() == 'true'

        model = []

        if sin_generar:
            queryset = (
                Afiliado.objects.filter(activo=True)
                .exclude(
                    id__in=Cupon.objects.filter(
                        mes=mes,
                        anio__nombre=anio,
                        estado=True
                    ).values('afiliado_id')
                )
                .select_related('persona', 'tipo_contrato')
                .prefetch_related(
                    'persona__telefonos_personas',
                    'persona__direcciones_personas__ciudad',
                    'afiliado_concepto_causacion__concepto',
                )
            )
            for afiliado in queryset:
                persona = afiliado.persona
                ciudad, telefono = cls._obtener_ciudad_y_telefono(persona)
                conceptos = afiliado.afiliado_concepto_causacion.all()
                conceptos_list = []
                total = 0.0
                for conc in conceptos:
                    valor = float(conc.valor) if conc.valor is not None else 0.0
                    if conc.concepto and conc.concepto.es_retencion:
                        valor = -abs(valor)
                    total += valor
                    # conceptos_list.append({
                    #     'concepto': conc.concepto.nombre if conc.concepto else '',
                    #     'detalle': conc.detalle or '',
                    #     'valor': valor,
                    # })

                row = {
                    'documento': persona.documento if persona and persona.documento else '',
                    'afiliado': persona.n_completo if persona and persona.n_completo else '',
                    'tipo_contrato': afiliado.tipo_contrato.nombre if afiliado.tipo_contrato else '',
                    'ciudad': ciudad,
                    'telefono': telefono,
                    'total': total,
                }
                if conceptos_list:
                    row['conceptos'] = conceptos_list
                model.append(row)

            if not model:
                model.append({
                    'documento': '',
                    'afiliado': '',
                    'tipo_contrato': '',
                    'ciudad': '',
                    'telefono': '',
                    'total': 0.0,
                })
            nombre = f'Cupones sin generar {mes}-{anio}'
        else:
            queryset = (
                Cupon.objects.filter(mes=mes, anio__nombre=anio, estado=True)
                .prefetch_related(
                    'detalle_cupones__concepto',
                    'detalle_cupones__concepto_causacion',
                )
            )
            for cupon in queryset:
                detalles = cupon.detalle_cupones.all()
                conceptos_list = []
                for det in detalles:
                    valor = float(det.valor) if det.valor is not None else 0.0
                    if (det.concepto_causacion and det.concepto_causacion.es_retencion) or valor < 0:
                        valor = -abs(valor)
                    # conceptos_list.append({
                    #     'concepto': det.concepto.nombre if det.concepto else '',
                    #     'detalle': det.detalle or '',
                    #     'valor': valor,
                    # })

                row = {
                    'numero_cupon': cupon.numero or '',
                    'afiliado': cupon.nombre or '',
                    'direccion': cupon.direccion or '',
                    'ciudad': cupon.ciudad or '',
                    'fecha': cupon.fecha.strftime('%Y-%m-%d') if cupon.fecha else '',
                    'telefono': cupon.telefono or '',
                    'total': float(cupon.gran_total) if cupon.gran_total is not None else 0.0,
                }
                if conceptos_list:
                    row['conceptos'] = conceptos_list
                model.append(row)

            if not model:
                model.append({
                    'numero_cupon': '',
                    'afiliado': '',
                    'direccion': '',
                    'ciudad': '',
                    'fecha': '',
                    'telefono': '',
                    'total': 0.0,
                })
            nombre = f'Cupones de afiliados {mes}-{anio}'

        return Render.export_excel(model, nombre)

    
