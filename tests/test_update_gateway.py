"""Exercise gateway transactions without changing the workstation's installed service."""

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from deploy.updates import gateway as gw


class GatewayUpdates(unittest.TestCase):
    def setUp(self):
        self.directory = self.enterContext(tempfile.TemporaryDirectory())
        self.work = Path(self.directory)
        self.previous = b"0.4.1"
        self.next = b"0.4.2"
        self.installed = self.work / "program" / "labconnect-agent.exe"
        self.installed.parent.mkdir()
        self.installed.write_bytes(self.previous)
        self.installed.chmod(0o755)
        self.binary = self.work / "release"
        self.binary.write_bytes(self.next)
        self.queue = self.work / "gateway-state.db"
        self.queue.write_bytes(b"pending-custody-and-service-identity")
        self.state = self.work / "updater"
        self.state.mkdir()
        self.state_now = gw.Status("running", True, 7)
        self.controls = []
        self.enterContext(patch.object(gw, "_installed", return_value=self.installed))
        self.enterContext(patch.object(gw, "_verify_process"))
        self.enterContext(
            patch.object(gw, "_status", side_effect=lambda: self.state_now)
        )
        self.enterContext(patch.object(gw, "_control", side_effect=self.control))
        self.enterContext(patch.object(gw, "SETTLE_SECONDS", 0))
        self.enterContext(
            patch.object(gw, "_version", side_effect=lambda path: path.read_text())
        )

    def control(self, action):
        self.controls.append(action)
        running = action == "start"
        self.state_now = gw.Status(
            "running" if running else "stopped",
            self.state_now.enabled,
            8 if running else 0,
        )

    def apply(self):
        gw.apply(self.binary, self.next.decode(), {}, self.state)

    def test_success_and_replay_preserve_queue(self):
        self.apply()
        self.assertEqual(self.installed.read_bytes(), self.next)
        self.assertEqual((self.state / gw.BACKUP).read_bytes(), self.previous)
        self.apply()
        self.assertEqual(self.controls, ["stop", "start"])
        self.assertEqual(
            self.queue.read_bytes(), b"pending-custody-and-service-identity"
        )
        self.assertFalse((self.state / gw.PENDING).exists())

    def test_failed_start_restores_previous_binary_and_retries(self):
        with patch.object(gw, "_healthy", side_effect=[RuntimeError("exited"), None]):
            with self.assertRaisesRegex(RuntimeError, "restored"):
                self.apply()
        self.assertEqual(self.installed.read_bytes(), self.previous)
        self.assertEqual(self.controls, ["stop", "start", "stop", "start"])
        self.assertFalse((self.state / gw.PENDING).exists())
        self.apply()
        self.assertEqual(self.installed.read_bytes(), self.next)

    def test_interruption_after_stopping_or_switching_is_recoverable_offline(self):
        for step in ("before", "after"):

            def interrupt(candidate, installed):
                if step == "after":
                    candidate.replace(installed)
                raise KeyboardInterrupt()

            with (
                self.subTest(step=step),
                patch.object(gw, "_replace_binary", side_effect=interrupt),
            ):
                with self.assertRaises(KeyboardInterrupt):
                    self.apply()
            self.assertTrue((self.state / gw.PENDING).exists())
            gw.recover({}, self.state)
            self.assertEqual(self.installed.read_bytes(), self.previous)
            self.assertEqual(self.state_now.state, "running")
            self.assertFalse((self.state / gw.PENDING).exists())

    def test_stopped_or_disabled_is_left_alone(self):
        for status in (gw.Status("stopped", True, 0), gw.Status("running", False, 7)):
            with self.subTest(status=status):
                self.state_now = status
                with self.assertRaisesRegex(RuntimeError, "deferred"):
                    self.apply()
                self.assertEqual(self.installed.read_bytes(), self.previous)
                self.assertEqual(self.controls, [])

    def test_disabled_during_interruption_stays_stopped(self):
        self.apply()
        gw._pending(
            self.state, gw._digest(self.state / gw.BACKUP), gw._digest(self.installed)
        )
        self.state_now = gw.Status("stopped", False, 0)
        self.controls.clear()
        gw.recover({}, self.state)
        self.assertEqual(self.installed.read_bytes(), self.previous)
        self.assertEqual(self.controls, [])

    def test_fails_closed_on_unrecoverable_backup(self):
        self.apply()
        gw._pending(
            self.state, gw._digest(self.state / gw.BACKUP), gw._digest(self.installed)
        )
        (self.state / gw.BACKUP).write_bytes(b"unexpected")
        with self.assertRaisesRegex(RuntimeError, "reconciliation"):
            gw.recover({}, self.state)
        self.assertTrue((self.state / gw.PENDING).exists())
        self.assertEqual(self.installed.read_bytes(), self.next)

    def test_stop_error_prevents_replacement_and_recovers_old_service(self):
        def stop_or_start(action):
            self.control(action)
            if action == "stop":
                self.state_now = gw.Status("stopped", True, 0, clean_exit=False)

        with (
            patch.object(gw, "_control", side_effect=stop_or_start),
            patch.object(gw, "_replace_binary") as replace,
            self.assertRaisesRegex(RuntimeError, "restored"),
        ):
            self.apply()
        replace.assert_not_called()
        self.assertEqual(self.installed.read_bytes(), self.previous)
        self.assertEqual(self.controls, ["stop", "start"])
        self.assertFalse((self.state / gw.PENDING).exists())

    def test_running_a_different_program_defers_replacement(self):
        with (
            patch.object(
                gw, "_verify_process", side_effect=RuntimeError("different executable")
            ),
            self.assertRaisesRegex(RuntimeError, "different executable"),
        ):
            self.apply()
        self.assertEqual(self.controls, [])

    def test_health_rejects_restarts_during_grace_period(self):
        states = [gw.Status("running", True, n) for n in [7, 8]]
        with (
            patch.object(gw, "_status", side_effect=states),
            patch.object(gw, "SETTLE_SECONDS", 6),
            patch.object(gw.time, "sleep"),
            self.assertRaisesRegex(RuntimeError, "restarted"),
        ):
            gw._healthy(self.installed)

    def test_wrong_staged_version_never_stops_service(self):
        self.binary.write_bytes(b"0.5.0")
        with self.assertRaisesRegex(RuntimeError, "version"):
            self.apply()
        self.assertFalse((self.state / gw.PENDING).exists())
        self.assertEqual(self.controls, [])


@unittest.skipUnless(sys.platform.startswith("linux"), "requires Linux /proc")
class GatewayProcessIdentity(unittest.TestCase):
    def test_waits_for_exec_in_same_pid(self):
        installed = Path(shutil.which("sleep") or "/bin/sleep").resolve()
        script = "import os,sys; sys.stdin.buffer.read(1); os.execl(sys.argv[1], 'sleep', '30')"
        child = subprocess.Popen(
            [sys.executable, "-c", script, installed], stdin=subprocess.PIPE
        )
        try:
            verify = gw._verify_process
            observations: list[bool] = []

            def observe(pid, path):
                try:
                    verify(pid, path)
                except gw.UnexpectedExecutable:
                    if not observations:
                        assert child.stdin is not None
                        child.stdin.write(b"x")
                        child.stdin.flush()
                    observations.append(False)
                    raise
                observations.append(True)

            with (
                patch.object(
                    gw, "_status", return_value=gw.Status("running", True, child.pid)
                ),
                patch.object(gw, "_verify_process", side_effect=observe),
                patch.object(gw, "SETTLE_SECONDS", 0.02),
            ):
                gw._healthy(installed)
            self.assertFalse(observations[0])
            self.assertEqual(observations[-2:], [True, True])
        finally:
            assert child.stdin is not None
            child.stdin.close()
            child.terminate()
            child.wait(timeout=5)

    def test_persistent_wrong_executable_never_becomes_healthy(self):
        installed = Path(shutil.which("sleep") or "/bin/sleep").resolve()
        with (
            patch.object(
                gw, "_status", return_value=gw.Status("running", True, os.getpid())
            ),
            patch.object(gw, "START_TIMEOUT", 0.2),
            patch.object(gw, "SETTLE_SECONDS", 0),
            self.assertRaises(gw.UnexpectedExecutable),
        ):
            gw._healthy(installed)


class GatewayVersion(unittest.TestCase):
    def test_historic_alias_requires_exact_known_binary(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "gateway"
            path.write_bytes(b"known synthetic fixture")
            proc = subprocess.CompletedProcess(
                [], 0, "labconnect-agent 1.0.0 contract 1\n"
            )
            with patch.object(gw.subprocess, "run", return_value=proc):
                with self.assertRaises(RuntimeError):
                    gw._version(path)
                with patch.dict(
                    gw.LEGACY_040,
                    {platform.system(): hashlib.sha256(path.read_bytes()).hexdigest()},
                ):
                    self.assertEqual(gw._version(path), "0.4.0")
                proc.stdout = "labconnect-agent release 1.0.0 contract 1"
                self.assertEqual(gw._version(path), "1.0.0")
                proc.stdout = "labconnect-agent release dev contract 1"
                with self.assertRaises(RuntimeError):
                    gw._version(path)


if __name__ == "__main__":
    unittest.main()
