from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('afiliados', '0017_datos_reajuste_aplicado'),
        ('afiliados', '0017_iva_por_afiliado_concepto'),
    ]

    operations = [
        migrations.AlterField(
            model_name='afiliadoconceptocausacion',
            name='porcentaje',
            field=models.DecimalField(blank=True, decimal_places=4, max_digits=20, null=True),
        ),
        migrations.AlterField(
            model_name='historicalafiliadoconceptocausacion',
            name='porcentaje',
            field=models.DecimalField(blank=True, decimal_places=4, max_digits=20, null=True),
        ),
    ]
