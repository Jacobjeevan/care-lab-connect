import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("standalone", "0004_mapping_component"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="SpecimenAlias",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("tenant", models.CharField(max_length=160)),
                ("facility_id", models.UUIDField(db_index=True)),
                ("profile", models.CharField(max_length=64)),
                ("specimen", models.CharField(max_length=100)),
                ("care_code", models.CharField(max_length=100)),
                ("changed_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("tenant", "facility_id", "profile", "specimen"), name="ls_specimen_alias")
                ],
            },
        ),
    ]
