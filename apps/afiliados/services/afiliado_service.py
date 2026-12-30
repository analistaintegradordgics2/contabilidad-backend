from apps.afiliados.models.afiliado import Afiliado
from apps.afiliados.models.causacion import AfiliadoConceptoCausacion
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Lower
from apps.afiliados.models.causacion import FacturacionAfiliados
from apps.personas.models.persona import Persona
from apps.utils.render import Render
import pdb

class AfiliadoService:
    def __init__(self, usuario=None):
        self._usuario = usuario
    
    def create_afiliado(self, data:dict) -> Afiliado:
        conceptos_data = data.pop('conceptos_causacion', [])

        if not conceptos_data:
            raise ValueError('No se han proporcionado conceptos de causación')

        data['uc'] = self._usuario

        persona_id = data.get('persona')
        if persona_id and Afiliado.objects.filter(persona_id=persona_id).exists():
            raise Exception('Ya existe un afiliado para la persona')

        with transaction.atomic():
            afiliado = Afiliado(**data)
            afiliado.save()

            for conc in conceptos_data:
                AfiliadoConceptoCausacion.objects.create(
                    afiliado=afiliado,
                    concepto_id=conc['concepto'],
                    valor=conc.get('valor', 0),
                    detalle=conc.get('detalle'),
                    uc=self._usuario,
                    facturar=conc.get('facturar', False),
                    iva=conc.get('iva'),
                    porcentaje=conc.get('porcentaje')
                )

            return afiliado
    
    def update_afiliado(self, id:int, data:dict) -> Afiliado:
        actualizar_conceptos = 'conceptos_causacion' in data
        conceptos_data = data.pop('conceptos_causacion', [])
        data['um'] = self._usuario
        afiliado = Afiliado.objects.get(pk=id)

        sin_conceptos = not conceptos_data if actualizar_conceptos else not afiliado.afiliado_concepto_causacion.exists()
        if data.get('activo') is True and sin_conceptos:
            raise ValueError('Debe parametrizar al menos un concepto de causación antes de activar el afiliado.')

        with transaction.atomic():
            for campo, valor in data.items():
                if campo == 'id':
                    continue
                setattr(afiliado, campo, valor)
            
            afiliado.save(update_fields=data.keys())

            if actualizar_conceptos:
                ids_conceptos_enviados = []

                for conc in conceptos_data:
                    id_conc_causacion = conc.get('id')

                    if id_conc_causacion:
                        # Viene con ID -> Se actualiza el registro existente llamando .save() para disparar señales de historial
                        obj = AfiliadoConceptoCausacion.objects.filter(
                            pk=id_conc_causacion,
                            afiliado=afiliado
                        ).first()
                        if obj:
                            concepto_id = conc.get('concepto', obj.concepto_id)
                            porcentaje = obj.porcentaje if concepto_id == obj.concepto_id else None
                            iva = obj.iva if concepto_id == obj.concepto_id else None
                            obj.concepto_id = concepto_id
                            obj.valor = conc.get('valor', obj.valor)
                            obj.detalle = conc.get('detalle', obj.detalle)
                            obj.porcentaje = conc.get('porcentaje', porcentaje)
                            obj.um = self._usuario
                            obj.facturar = conc.get('facturar', obj.facturar)
                            obj.iva = conc.get('iva', iva)
                            obj.save()
                            ids_conceptos_enviados.append(id_conc_causacion)

                    else:
                        # No viene ID -> Es uno nuevo, se crea
                        nuevo_concepto = AfiliadoConceptoCausacion.objects.create(
                            afiliado=afiliado,
                            concepto_id=conc['concepto'],
                            valor=conc.get('valor', 0),
                            detalle=conc.get('detalle'),
                            porcentaje=conc.get('porcentaje', None),
                            uc=self._usuario, # Guardamos quién creó esta fila
                            facturar=conc.get('facturar', False),
                            iva=conc.get('iva')
                        )
                        ids_conceptos_enviados.append(nuevo_concepto.id)

                conceptos_a_eliminar = AfiliadoConceptoCausacion.objects.filter(
                    afiliado=afiliado
                ).exclude(pk__in=ids_conceptos_enviados)

                # Evitar el borrado en cascada de los detalles de facturación.
                if conceptos_a_eliminar.filter(afiliado_concepto_causacion__isnull=False).exists():
                    raise ValueError('No se pueden eliminar conceptos de causación que ya tienen facturación asociada.')

                conceptos_a_eliminar.delete()

        return afiliado
    
    def afiliados_facturacion(self, params:dict, sin_facturar=False):
        mes = params.get('mes')
        anio = params.get('año')

        if sin_facturar:
            # Filtrar los afiliados que no se han facturado en el mes y anio indicados
            queryset = Afiliado.objects.filter(activo=True).exclude(
                afiliado_facturacion__mes=mes, afiliado_facturacion__anio=anio
            ).order_by(Lower('persona__n_completo').asc(nulls_last=True), 'id')
        else:
            # Filtrar los afiliados que se han facturado en el mes y anio indicados
            queryset = FacturacionAfiliados.objects.filter(mes=mes, anio=anio, afiliado__activo=True)

        return queryset

    @staticmethod
    def exportar(request_data=None):
        params = request_data or {}
        estado = params.get('estado')
        search = (params.get('search') or '').strip()

        queryset = (
            Persona.objects.filter(
                personas_tipos_personas_persona__tipo_persona__nombre__iexact='Afiliado'
            )
            .distinct()
            .order_by(Lower('n_completo').asc(nulls_last=True), 'id')
            .prefetch_related(
                'afiliado_persona__tipo_contrato',
                'afiliado_persona__aplicativo',
                'afiliado_persona__afiliado_concepto_causacion__concepto',
            )
        )

        if search:
            queryset = queryset.filter(
                Q(documento__icontains=search)
                | Q(n_completo__icontains=search)
                | Q(email__icontains=search)
            )

        model = []

        for persona in queryset:
            afiliado = persona.afiliado_persona.first()

            if estado == 1 and (not afiliado or not afiliado.activo):
                continue
            if estado == 2 and (not afiliado or afiliado.activo):
                continue

            if afiliado:
                estado_texto = 'ACTIVO' if afiliado.activo else 'INACTIVO'
                tipo_contrato = afiliado.tipo_contrato.nombre if afiliado.tipo_contrato else ''
                aplicativo = afiliado.aplicativo.nombre if afiliado.aplicativo else ''
                fecha_inicio = afiliado.fecha_inicio.strftime('%Y-%m-%d') if afiliado.fecha_inicio else ''
                fecha_fin = afiliado.fecha_fin.strftime('%Y-%m-%d') if afiliado.fecha_fin else ''
                porc_reajuste = float(afiliado.porc_reajuste) if afiliado.porc_reajuste is not None else 0
                fecha_reajuste = afiliado.fecha_reajuste.strftime('%Y-%m-%d') if afiliado.fecha_reajuste else ''
                conceptos = list(afiliado.afiliado_concepto_causacion.all())
            else:
                estado_texto = 'INACTIVO'
                tipo_contrato = ''
                aplicativo = ''
                fecha_inicio = ''
                fecha_fin = ''
                porc_reajuste = ''
                fecha_reajuste = ''
                conceptos = []

            conceptos_list = []
            for conc in conceptos:
                valor = float(conc.valor) if conc.valor is not None else 0
                if conc.concepto and conc.concepto.es_retencion:
                    valor = -abs(valor)
                conceptos_list.append({
                    'concepto': conc.concepto.nombre if conc.concepto else '',
                    'detalle': conc.detalle or '',
                    'porcentaje': float(conc.porcentaje) if conc.porcentaje is not None else 0,
                    'valor': valor,
                    'facturar': 'SI' if conc.facturar else 'NO',
                })

            row = {
                'documento': persona.documento or '',
                'nombre': persona.n_completo or '',
                'correo': persona.email or '',
                'estado': estado_texto,
                'tipo_contrato': tipo_contrato,
                'aplicativo': aplicativo,
                'fecha_inicio': fecha_inicio,
                'fecha_fin': fecha_fin,
                'porcentaje_reajuste': porc_reajuste,
                'fecha_reajuste': fecha_reajuste,
            }

            if conceptos_list:
                row['conceptos'] = conceptos_list

            model.append(row)

        if not model:
            model.append({
                'documento': '',
                'nombre': '',
                'correo': '',
                'estado': '',
                'tipo_contrato': '',
                'aplicativo': '',
                'fecha_inicio': '',
                'fecha_fin': '',
                'porcentaje_reajuste': '',
                'fecha_reajuste': '',
            })

        return Render.export_excel(model, 'Listado de afiliados')
