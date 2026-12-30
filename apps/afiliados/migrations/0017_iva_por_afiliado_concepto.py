from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('afiliados', '0016_historial_reajuste_concepto')]

    operations = [
        migrations.AddField(
            model_name='afiliadoconceptocausacion',
            name='iva',
            field=models.BooleanField(blank=True, default=None, null=True,
                help_text='IVA para este afiliado; vacío conserva el IVA del concepto.'),
        ),
        migrations.AddField(
            model_name='historicalafiliadoconceptocausacion',
            name='iva',
            field=models.BooleanField(blank=True, default=None, null=True,
                help_text='IVA para este afiliado; vacío conserva el IVA del concepto.'),
        ),
    ]
