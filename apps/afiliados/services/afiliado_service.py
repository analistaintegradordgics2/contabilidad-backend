from apps.afiliados.models.afiliado import Afiliado
from apps.afiliados.models.causacion import AfiliadoConceptoCausacion
from django.db import transaction
from apps.afiliados.models.causacion import FacturacionAfiliados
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
                            obj.concepto_id = concepto_id
                            obj.valor = conc.get('valor', obj.valor)
                            obj.detalle = conc.get('detalle', obj.detalle)
                            obj.porcentaje = conc.get('porcentaje', porcentaje)
                            obj.um = self._usuario
                            obj.facturar = conc.get('facturar', obj.facturar)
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
                            facturar=conc.get('facturar', False)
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
            queryset = Afiliado.objects.filter(activo=True).exclude(afiliado_facturacion__mes=mes, afiliado_facturacion__anio=anio)
        else:
            # Filtrar los afiliados que se han facturado en el mes y anio indicados
            queryset = FacturacionAfiliados.objects.filter(mes=mes, anio=anio, afiliado__activo=True)

        return queryset
