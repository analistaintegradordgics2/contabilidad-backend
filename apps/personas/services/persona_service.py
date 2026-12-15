
import pdb

from django.db import transaction
from django.shortcuts import get_object_or_404

from apps.personas.models.persona import Persona, PersonaTipoPersona, PersonaTributario
from apps.personas.models.contacto import Telefono, Direccion

from apps.personas.serializers.persona import PersonaModelSerializer, PersonaTributarioSerializer
from apps.personas.serializers.contacto import (
    TelefonoModelSerializer,
    DirecionModelSerializer
)


class PersonaService:

    @staticmethod
    @transaction.atomic
    def crear_o_actualizar(data, user_id=None):
        import pdb
        persona_data = data.get('persona')
        # pdb.set_trace()
        telefonos = persona_data['telefonos']
        direcciones = persona_data['direcciones']
        tributario = persona_data['tributario']
        tipos = persona_data.get('tipos_persona', persona_data.get('tipo_persona', []))

        persona = PersonaService._guardar_persona(persona_data)

        PersonaService._sync_relaciones(
            persona,
            telefonos,
            Telefono,
            TelefonoModelSerializer,
            campo_validacion="valor"
        )

        PersonaService._sync_relaciones(
            persona,
            direcciones,
            Direccion,
            DirecionModelSerializer,
            campo_validacion="descripcion"
        )
        PersonaService._guardar_tipos(persona, tipos)

        PersonaService._guardar_tributario(
            persona,
            tributario
        )

        return persona


    # ==============================
    # PERSONA
    # ==============================

    @staticmethod
    def _guardar_persona(persona_data):

        if persona_data.get('id'):
            persona = get_object_or_404(Persona, pk=persona_data['id'])
            serializer = PersonaModelSerializer(persona, data=persona_data)
        else:
            serializer = PersonaModelSerializer(data=persona_data)

        serializer.is_valid(raise_exception=True)
        return serializer.save()


    # ==============================
    # RELACIONES GENERICAS 
    # ==============================

    @staticmethod
    def _sync_relaciones(persona, items, model, serializer_class, campo_validacion):

        ids_enviados = []

        for item in items:
            if item['tipo'] and isinstance(item['tipo'], dict):
                item['tipo'] = item.get('tipo').get('id') if item.get('tipo') else None
            if not item.get(campo_validacion):
                continue

            item['persona'] = persona.id
            obj = None

            if item.get('id'):
                obj = model.objects.filter(pk=item['id']).first()
                ids_enviados.append(item['id'])

            serializer = serializer_class(obj, data=item) if obj else serializer_class(data=item)
            # pdb.set_trace()
            serializer.is_valid(raise_exception=True)
            instance = serializer.save()

            ids_enviados.append(instance.id)

        for item_del in model.objects.filter(persona=persona).exclude(id__in=ids_enviados):
            item_del.delete()



    # ==============================
    # TIPOS PERSONA
    # ==============================

    @staticmethod
    def _guardar_tipos(persona, tipos):
        tipos = {
            tipo.get('id') or tipo.get('tipo_persona')
            if isinstance(tipo, dict) else tipo
            for tipo in (tipos or [])
        }
        tipos.discard(None)

        for ptp in PersonaTipoPersona.objects.filter(persona=persona).exclude(tipo_persona__in=tipos):
            # BaseModel define un campo llamado ``delete``; usar el queryset
            # evita que dicho campo oculte el método delete() de la instancia.
            PersonaTipoPersona.objects.filter(pk=ptp.pk).delete()

        existentes = set(
            PersonaTipoPersona.objects.filter(persona=persona)
            .values_list('tipo_persona_id', flat=True)
        )

        for tipo in tipos:
            if tipo not in existentes:
                PersonaTipoPersona.objects.create(persona=persona, tipo_persona_id=tipo)


    
    @staticmethod
    def _guardar_tributario(persona, tributario_data):
        if not tributario_data:
            return

        tributario_data['persona'] = persona.id
        # tributario_data['tipo_actividad'] = tributario_data['contribuyente']
        # pdb.set_trace()
        tributario = PersonaTributario.objects.filter(
            persona=persona
        ).first()

        serializer = PersonaTributarioSerializer(
            tributario,
            data=tributario_data
        ) if tributario else PersonaTributarioSerializer(
            data=tributario_data
        )

        serializer.is_valid(raise_exception=True)

        serializer.save()
class PersonaFormatter:

    @staticmethod
    def _get_data_persona_pago(obj_persona:Persona):
        direccion = obj_persona.direcciones_personas.first()
        telefono = obj_persona.telefonos_personas.filter(eliminado=False).first()

        persona = {
            "id": obj_persona.id,
            "nombre": obj_persona.n_completo,
            "documento": obj_persona.documento,
            "email": obj_persona.email,
            "ciudad": direccion.ciudad.nombre if direccion and direccion.ciudad_id else None,
            "telefono": telefono.valor if telefono != None else None,
            "datos_pago": {
                "forma_pago": obj_persona.forma_pago.nombre if obj_persona.forma_pago_id != None else "NO REGISTRA",
                "num_cuenta": obj_persona.fp_numero if obj_persona.fp_numero != None and obj_persona.fp_numero.strip() != '' else "NO REGISTRA",
                "banco": obj_persona.fp_banco.nombre if obj_persona.fp_banco_id != None else "NO REGISTRA",
                "tipo_cuenta": obj_persona.fp_tipo_cuenta if obj_persona.fp_tipo_cuenta != None and obj_persona.fp_tipo_cuenta != '0' else "NO REGISTRA",
                "titular": obj_persona.n_completo
            }
        }
    
        return persona
