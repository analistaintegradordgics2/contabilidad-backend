from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('afiliados', '0016_historial_reajuste_concepto'),
    ]

    operations = [
        migrations.AddField(
            model_name='afiliadoconceptocausacion',
            name='porcentaje_reajuste',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=19, null=True),
        ),
        migrations.AddField(
            model_name='historicalafiliadoconceptocausacion',
            name='porcentaje_reajuste',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=19, null=True),
        ),
    ]
