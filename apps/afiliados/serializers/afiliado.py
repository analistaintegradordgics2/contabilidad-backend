from rest_framework import serializers
from decimal import Decimal
from apps.personas.models.persona import PersonaTipoPersona, Persona
from apps.afiliados.models import Afiliado
from apps.afiliados.models.afiliado import ModalidadReajuste, TipoReajuste
from apps.parametros.models.parametrizacion import Parametros
from apps.afiliados.serializers.causacion import (
    AfiliadoConceptoCausacionEntradaSerializer, AfiliadoConceptoCausacionSerializer,
)

class AfiliadoResumenSerializer(serializers.ModelSerializer):

    class Meta:
        model = Afiliado
        # fields = '__all__'
        exclude = ('created', 'modified', 'delete', 'uc', 'um')

    def to_representation(self, instance):
        if not instance:
            return {}
        representation = super().to_representation(instance)
        
        if getattr(instance, 'tipo_contrato', None):
            representation['tipo_contrato'] = {
                'id': instance.tipo_contrato.id,
                'nombre': instance.tipo_contrato.nombre
            }
            
        if getattr(instance, 'aplicativo', None):
            representation['aplicativo'] = {
                'id': instance.aplicativo.id,
                'nombre': instance.aplicativo.nombre
            }
        
        if getattr(instance, 'persona', None):
            telefonos = list(instance.persona.telefonos_personas.exclude(eliminado=True).values('id', 'valor'))
            direccion = instance.persona.direcciones_personas.exclude(eliminado=True).first()
            ciudad = None
            if direccion and direccion.ciudad:
                ciudad = direccion.ciudad.nombre
            representation['persona'] = {
                'id': instance.persona.id,
                'documento': instance.persona.documento,
                'n_completo': instance.persona.n_completo,
                'email': instance.persona.email,
                'telefonos': telefonos,
                'ciudad': ciudad
            }
            
        return representation

class AfiliadoModelSerializer(AfiliadoResumenSerializer):
    conceptos_causacion = AfiliadoConceptoCausacionEntradaSerializer(
        many=True, write_only=True, required=False
    )

    def _obtener_ipc_general(self):
        valor = Parametros.objects.filter(
            parametro='ipc_general', activo=True
        ).values_list('valor', flat=True).first()
        try:
            return serializers.DecimalField(max_digits=18, decimal_places=2).run_validation(
                (valor or '').strip().replace(',', '.')
            )
        except serializers.ValidationError:
            raise serializers.ValidationError({
                'porc_reajuste': 'Configure un porcentaje válido en el parámetro ipc_general.'
            })

    def validate(self, attrs):
        actual = self.instance or Afiliado()
        tipo = attrs.get('tipo_reajuste', actual.tipo_reajuste)
        modalidad = attrs.get('modalidad_reajuste', actual.modalidad_reajuste)

        if tipo == TipoReajuste.IPC:
            requeridos = ('puntos_ipc',)
            conservar = self.partial and self.instance is not None and 'porc_reajuste' not in attrs
            if not conservar and not attrs.get('porc_reajuste'):
                attrs['porc_reajuste'] = self._obtener_ipc_general()
            limpiar = ('modalidad_reajuste', 'valor_reajuste')
        elif modalidad == ModalidadReajuste.VALOR:
            requeridos = ('valor_reajuste',)
            limpiar = ('porc_reajuste', 'puntos_ipc')
        elif modalidad == ModalidadReajuste.PORCENTAJE:
            requeridos = ('porc_reajuste',)
            limpiar = ('valor_reajuste', 'puntos_ipc')
        else:
            raise serializers.ValidationError({
                'modalidad_reajuste': 'Seleccione VALOR o PORCENTAJE.'
            })

        errores = {
            campo: 'Este campo es obligatorio para el reajuste seleccionado.'
            for campo in requeridos
            if attrs.get(campo, getattr(actual, campo)) is None
        }
        if errores:
            raise serializers.ValidationError(errores)

        for campo in limpiar:
            if campo in attrs or getattr(actual, campo) is not None:
                attrs[campo] = None
        return attrs

    def to_representation(self, instance):
        if not instance:
            return {}
        representation = super().to_representation(instance)
        
        if self.context.get('conceptos_facturar', False):
            #Incluir solo los conceptos con marca facturar
            conceptos_causacion = instance.afiliado_concepto_causacion.filter(facturar=True)
        else:
            conceptos_causacion = instance.afiliado_concepto_causacion.all()
            
        if conceptos_causacion.exists():
            representation['conceptos_causacion'] = AfiliadoConceptoCausacionSerializer(
                conceptos_causacion, 
                many=True
            ).data
            if self.context.get('iva_general') is not None:
                tasa = self.context['iva_general'] / Decimal('100')
                for item in conceptos_causacion:
                    concepto = item.concepto
                    aplica_iva = item.iva if item.iva is not None else concepto.iva
                    if not concepto.activo or concepto.es_retencion or not aplica_iva:
                        continue
                    importe = item.valor or Decimal('0')
                    # Cupones calcula IVA sobre el valor, incluso cuando el
                    # concepto lo incluye; facturación extrae el IVA incluido.
                    incluido = concepto.iva_incluido and not self.context.get('iva_cupon', False)
                    iva = (importe - importe / (1 + tasa)) if incluido else importe * tasa
                    representation['conceptos_causacion'].append({
                        'id': f'iva-{item.pk}',
                        'nombreConcepto': 'IVA',
                        'detalle': f'IVA {item.detalle or concepto.nombre}',
                        'valor': float(iva),
                    })
        else:
            representation['conceptos_causacion'] = []
            
        return representation

class AfiliadoListSerializer(serializers.ModelSerializer):

    afiliado = serializers.SerializerMethodField('get_afiliado', read_only=True)
    def get_afiliado(self, obj):
        try:
            afiliado_obj = obj.afiliado_persona.first()
            if not afiliado_obj:
                return {}
            return AfiliadoModelSerializer(afiliado_obj, context=self.context).data
        except Exception:
            return {}
    
    tipospersonas = serializers.SerializerMethodField('get_tipos_personas', read_only=True)
    def get_tipos_personas(self, obj):
        try:
            return PersonaTipoPersona.objects.filter(persona_id=obj.id).values('tipo_persona__nombre')
        except Exception:
            return {}

    class Meta:
        model = Persona
        fields = (
            'id',
            'documento',
            'n_completo',
            'email',
            'tipospersonas',
            'afiliado'
        )
