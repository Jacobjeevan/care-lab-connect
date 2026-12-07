"""Bootstrapping a scheduled job must preserve its installed component and credential."""

import json
import os
import stat
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from deploy.updates import setup_schedule as setup


class ScheduleTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.private = self.root / "private"
        self.state = self.root / "state"
        self.source = self.root / "source"
        for directory in (self.private, self.state, self.source):
            directory.mkdir(mode=0o700)
        for filename in setup.RUNTIME:
            (self.source / filename).write_text(
                "0.4.1\n" if filename == "VERSION" else "# fixture\n"
            )
        self.args = Namespace(
            component="gateway",
            private=self.private,
            state=self.state,
            token_file=None,
            env_file=None,
            compose_file=None,
            project_name=None,
        )
        self.config = self.private / "gateway.json"
        self.detect = patch(
            "deploy.updates.gateway.installed_version", return_value="0.4.0"
        )
        self.version = self.detect.start()
        self.addCleanup(self.detect.stop)

    def test_legacy_installed_version_and_idempotent_private_token(self):
        source = self.root / "source.token"
        source.write_bytes(b"synthetic-secret\n")
        source.chmod(0o600)
        self.args.token_file = source
        first = setup.configure(self.args, self.source)
        data = self.config.read_bytes()
        saved = json.loads(data)
        self.assertEqual(saved["installed_version"], "0.4.0")
        self.assertNotIn(b"synthetic-secret", data)
        token = Path(saved["token_file"])
        self.assertEqual(token.read_bytes(), source.read_bytes())
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(token.stat().st_mode), 0o600)
        self.args.token_file = None
        self.version.return_value = "0.4.2"
        self.assertEqual(setup.configure(self.args, self.source), first)
        self.assertEqual(self.config.read_bytes(), data)
        self.assertEqual(token.read_bytes(), b"synthetic-secret\n")

    def test_older_installer_keeps_newer_helpers(self):
        (self.source / "VERSION").write_text("0.4.2")
        first = setup.configure(self.args, self.source)
        (self.source / "VERSION").write_text("0.4.1")
        self.assertEqual(setup.configure(self.args, self.source), first)
        self.assertTrue(first.exists())

    def test_ambiguous_version_cannot_enable(self):
        self.version.side_effect = RuntimeError("unknown release")
        with self.assertRaisesRegex(RuntimeError, "unknown release"):
            setup.configure(self.args, self.source)
        self.assertFalse(self.config.exists())

    @unittest.skipUnless(os.name == "posix", "POSIX mode bits")
    def test_public_token_rejected_without_recording(self):
        self.args.token_file = self.root / "token"
        self.args.token_file.write_text("synthetic")
        self.args.token_file.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "owner-only"):
            setup.configure(self.args, self.source)
        self.assertFalse(self.config.exists())

    def test_server_requires_its_actual_project_and_reuses_binding(self):
        self.args.component = "server"
        with self.assertRaisesRegex(ValueError, "New server schedules"):
            setup.configure(self.args, self.source)
        self.args.compose_file = "/srv/lab/compose.yaml"
        self.args.env_file = "/root/private.env"
        self.args.project_name = "existing"
        with (
            patch.object(setup, "compose_path", side_effect=lambda raw, **_: raw),
            patch("deploy.updates.server.validate_config"),
            patch(
                "deploy.updates.server.installed_version", return_value="0.4.0"
            ) as actual,
        ):
            setup.configure(self.args, self.source)
            self.args.compose_file = self.args.env_file = self.args.project_name = None
            setup.configure(self.args, self.source)
        saved = json.loads((self.private / "server.json").read_bytes())
        self.assertEqual(actual.call_args.args[0], saved)
        self.assertEqual(saved["project_name"], "existing")
        self.assertEqual(saved["env_file"], "/root/private.env")
