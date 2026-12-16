from django.db import models
from simple_history.models import HistoricalRecords
from apps.utils.models import BaseModel
from apps.contabilidad.models.cuenta import *

class Fuentes(models.Model):
    nombre = models.CharField(max_length=255, blank=True, null=True)

    def __str__(self):
        try:
            return self.nombre
        except:
            return ''


class CentroCostos(BaseModel):
    history = HistoricalRecords()
    codigo          = models.CharField(max_length=5, blank=True, null=True)
    nombre          = models.CharField(max_length=45, blank=True, null=True)
    estado          = models.BooleanField(default=True)
    tipo            = models.CharField(max_length=1, blank=True, null=True)
    cod_sucursal    = models.CharField(max_length=10, blank=True, null=True)

class EstadoFactElectro(models.Model):
    codigo = models.IntegerField(blank=True, null=True)
    nombre = models.CharField(max_length=80)
    color = models.CharField(max_length=20,blank=True,null=True)

class EstadoDocumento(models.Model):
    estado = models.CharField(max_length=100)

    class Meta:
        db_table = 'contabilidad_estados'

class TipoRetencion(models.Model):
    nombre = models.CharField(max_length=100)
    porcentaje_defecto = models.DecimalField(
        max_digits=8, decimal_places=4, default=0,
        help_text="Porcentaje por defecto al asignar a un afiliado (ej: 3.5 para 3.5%)"
    )
    base_sobre = models.CharField(
        max_length=20,
        choices=[
            ('SUBTOTAL', 'Sobre el subtotal'),
            ('IVA', 'Sobre el IVA'),
            ('RETENCION', 'Sobre otra retención'),
        ],
        default='SUBTOTAL',
        help_text="Indica la base usada para calcular la retención"
    )
    tipo_retencion_base = models.ForeignKey(
        'self', on_delete=models.PROTECT, null=True, blank=True,
        related_name='retenciones_dependientes',
        help_text="Retención que se toma como base cuando base_sobre es RETENCION"
    )
    cuenta_contable = models.ForeignKey(
        'contabilidad.Mayor', on_delete=models.PROTECT,
        null=True, blank=True,
        help_text="Cuenta contable de la retención (ej: 2365 ReteFuente)"
    )
    activo = models.BooleanField(default=True)

    class Meta:
        db_table = 'contabilidad_tipos_retenciones'

    def clean(self):
        super().clean()
        if self.tipo_retencion_base_id and self.tipo_retencion_base_id == self.id:
            from django.core.exceptions import ValidationError
            raise ValidationError({
                'tipo_retencion_base': 'Una retención no puede calcularse sobre sí misma.'
            })

class TipoElectronica(models.IntegerChoices):
    FACTURA = 1, 'Factura electrónica'
    NOTA_DEBITO = 2, 'Nota débito'
    NOTA_CREDITO = 3, 'Nota crédito'
    DOCUMENTO_SOPORTE = 4, 'Documento soporte'
    NOTA_AJUSTE = 5, 'Nota ajuste'

