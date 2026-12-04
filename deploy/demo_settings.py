"""Loopback-only synthetic CARE deployment, with normal CARE authentication."""

import os

from config.settings.local import *  # noqa: F403
from config.settings.local import CACHES

LABCONNECT_TENANT = os.environ["LABCONNECT_TENANT"]
LABCONNECT_DEMO = True
CELERY_TASK_ALWAYS_EAGER = False
# Use a shared Redis namespace across CARE, Celery, and the demo operator.
CACHES["default"]["KEY_PREFIX"] = "labconnect_demo"

CELERY_BEAT_SCHEDULE = {
    "labconnect-reconcile": {"task": "labconnect.reconcile", "schedule": 5.0},
}
# The demo UI has its own production assets. Keep Django error pages independent
# of collectstatic's manifest when rendering an API dependency failure.
from config.settings.local import STORAGES as CARE_STORAGES  # noqa: E402

STORAGES = {
    **CARE_STORAGES,
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
