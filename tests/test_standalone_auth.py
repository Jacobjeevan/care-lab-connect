"""Exercise local sessions with Django's real authentication backend and CSRF middleware."""

import io
import uuid
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase, override_settings

from standalone.operators import operator_scope, permissions

AUTH = "/api/labconnect/v1/auth/"
FACILITY = uuid.UUID("7bb5c587-e722-4e26-967f-49b63bfa5120")


@override_settings(LABCONNECT_TENANT="local-test", LABCONNECT_FACILITY_ID=str(FACILITY))
class StandaloneAuthTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.username = "bench.operator"
        self.password = uuid.uuid4().hex
        self.provision(roles=["review"], password=self.password)

    def provision(self, roles=None, password=None, **options):
        if roles:
            options["roles"] = roles
        if password:
            with patch("sys.stdin", io.StringIO(password + "\n")):
                call_command(
                    "labconnect_operator",
                    self.username,
                    password_stdin=True,
                    stdout=io.StringIO(),
                    **options,
                )
        else:
            call_command(
                "labconnect_operator", self.username, stdout=io.StringIO(), **options
            )

    def login(self):
        bootstrap = self.client.get(AUTH + "session/").json()
        response = self.client.post(
            AUTH + "login/",
            {"username": self.username, "password": self.password},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=bootstrap["csrf_token"],
        )
        return response

    def test_login_requires_csrf_and_returns_scoped_session(self):
        bootstrap = self.client.get(AUTH + "session/").json()
        self.assertFalse(bootstrap["authenticated"])
        self.assertIsNone(bootstrap["facility_id"])
        payload = {"username": self.username, "password": self.password}
        self.assertEqual(
            self.client.post(
                AUTH + "login/", payload, content_type="application/json"
            ).status_code,
            403,
        )
        logged_in = self.client.post(
            AUTH + "login/",
            payload,
            content_type="application/json",
            HTTP_X_CSRFTOKEN=bootstrap["csrf_token"],
        )
        self.assertEqual(logged_in.status_code, 200)
        data = logged_in.json()
        self.assertEqual(data["facility_id"], str(FACILITY))
        self.assertEqual(
            data["permissions"],
            {"read": True, "review": True, "approve": False, "manage": False},
        )
        self.assertIsNotNone(uuid.UUID(data["operator_id"]))
        self.assertEqual(
            self.client.post(
                AUTH + "logout/",
                {},
                content_type="application/json",
                HTTP_X_CSRFTOKEN=bootstrap["csrf_token"],
            ).status_code,
            403,
        )
        end = self.client.post(
            AUTH + "logout/",
            {},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=data["csrf_token"],
        )
        self.assertFalse(end.json()["authenticated"])
        self.assertFalse(self.client.get(AUTH + "session/").json()["authenticated"])

    def test_repeat_provisioning_preserves_session_until_password_change(self):
        signed_in = self.login().json()
        session_key = self.client.session.session_key
        self.provision(roles=["review"], password=self.password)
        refreshed = self.client.get(AUTH + "session/").json()
        self.assertTrue(refreshed["authenticated"])
        self.assertEqual(refreshed["permissions"], signed_in["permissions"])
        self.assertEqual(self.client.session.session_key, session_key)
        new_password = uuid.uuid4().hex
        self.provision(roles=["review"], password=new_password)
        self.assertFalse(self.client.get(AUTH + "session/").json()["authenticated"])
        self.assertEqual(self.login().status_code, 401)
        self.password = new_password
        self.assertTrue(self.login().json()["authenticated"])

    def test_role_changes_apply_to_existing_session(self):
        self.assertEqual(self.login().status_code, 200)
        self.provision(roles=["approve"])
        self.assertEqual(
            self.client.get(AUTH + "session/").json()["permissions"],
            {"read": True, "review": False, "approve": True, "manage": False},
        )

    def test_local_identity_cannot_access_a_different_scope(self):
        login_response = self.login()
        user = get_user_model().objects.get(username=self.username)
        self.assertFalse(any(permissions(user, uuid.uuid4()).values()))
        self.assertEqual(
            operator_scope(login_response.wsgi_request, FACILITY, "review"), FACILITY
        )
        with override_settings(LABCONNECT_TENANT="different-site"):
            self.assertFalse(any(permissions(user, FACILITY).values()))
        with override_settings(LABCONNECT_FACILITY_ID=str(uuid.uuid4())):
            self.assertFalse(self.client.get(AUTH + "session/").json()["authenticated"])

    def test_disabling_and_reenabling_cannot_restore_previous_session(self):
        self.assertEqual(self.login().status_code, 200)
        self.provision(disabled=True)
        with self.assertRaises(CommandError):
            self.provision(enabled=True)
        self.password = uuid.uuid4().hex
        self.provision(password=self.password, enabled=True)
        self.assertFalse(self.client.get(AUTH + "session/").json()["authenticated"])
        self.assertTrue(self.login().json()["authenticated"])
