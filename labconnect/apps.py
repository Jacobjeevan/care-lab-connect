from django.apps import AppConfig


class LabConnectConfig(AppConfig):
    name = "labconnect"
    verbose_name = "Lab Connect"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from django.conf import settings

        # CARE's optional generic model-diff logger emits full values on DELETE.
        # Lab Connect keeps its own durable audit records and restricted wire evidence.
        excluded = settings.AUDIT_LOG["globals"]["exclude"]["applications"]
        if "plain:labconnect" not in excluded:
            excluded.append("plain:labconnect")
