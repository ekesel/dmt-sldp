# AI GENERATED CODE START
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('data', '0022_workitem_ai_exception'),
    ]

    operations = [
        migrations.AlterField(
            model_name='developermetrics',
            name='dmt_compliance_rate',
            field=models.FloatField(blank=True, null=True),
        ),
    ]
# AI GENERATED CODE END
