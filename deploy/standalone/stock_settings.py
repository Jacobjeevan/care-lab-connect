"""Synthetic stock CARE with its normal production JWT authentication class."""

from copy import deepcopy

from config.settings.local import *  # noqa: F403
from config.settings.local import REST_FRAMEWORK as STOCK_REST_FRAMEWORK

REST_FRAMEWORK = deepcopy(STOCK_REST_FRAMEWORK)
REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"] = (
    "config.authentication.CustomJWTAuthentication",
)

# Synthetic API-only server has no collected static manifest for its 404 template.
from config.settings.local import STORAGES as STOCK_STORAGES  # noqa: E402

STORAGES = {
    **STOCK_STORAGES,
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
