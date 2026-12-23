from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("standalone", "0006_order_scope")]

    operations = [
        migrations.AddField(
            model_name="device",
            name="ignored_codes",
            field=models.JSONField(default=list),
        ),
    ]
