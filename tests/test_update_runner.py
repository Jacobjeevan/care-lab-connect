import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from deploy.updates import update


class UpdateRunnerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        self.config = {
            "component": "gateway",
            "state_dir": str(self.state),
            "installed_version": "0.3.0",
        }
        self.target = Mock()
        self.target.installed_version.return_value = "0.4.0"
        self.discover = Mock(return_value=("0.4.1", {"digest": "sha256:" + "a" * 64}))
        self.download = Mock(
            side_effect=lambda asset, dest, token: dest.write_bytes(b"fixture")
        )
        for context in (
            patch.object(update.importlib, "import_module", return_value=self.target),
            patch.object(update.release_feed, "discover", self.discover),
            patch.object(update.release_feed, "download", self.download),
            redirect_stdout(io.StringIO()),
        ):
            self.enterContext(context)

    def test_opt_in_patch_rechecks_actual_installed_version_and_records_success(self):
        self.target.installed_version.side_effect = ["0.4.0", "0.4.0", "0.4.1"]
        update.run(self.config, check=False)
        self.target.recover.assert_called_once_with(self.config, self.state)
        self.discover.assert_called_once_with("0.4.0", "gateway", None)
        self.target.apply.assert_called_once_with(
            self.state / "update-artifact", "0.4.1", self.config, self.state
        )
        receipt = json.loads((self.state / "last-success.json").read_bytes())
        self.assertEqual(
            (receipt["previous"], receipt["installed"]), ("0.4.0", "0.4.1")
        )
        self.assertFalse((self.state / "update-artifact").exists())

    def test_check_only_does_not_stage_restart_or_recover(self):
        update.run(self.config, check=True)
        self.target.recover.assert_not_called()
        self.download.assert_not_called()
        self.target.apply.assert_not_called()

    def test_failed_apply_cleans_artifact_and_does_not_advance_receipt(self):
        self.target.apply.side_effect = RuntimeError("update failed")
        previous = self.state / "last-success.json"
        previous.write_text("existing receipt")
        with self.assertRaisesRegex(RuntimeError, "update failed"):
            update.run(self.config, check=False)
        self.assertEqual(previous.read_text(), "existing receipt")
        self.assertFalse((self.state / "update-artifact").exists())

    def test_manual_version_change_during_download_is_respected(self):
        self.target.installed_version.side_effect = ["0.4.0", "0.5.0"]
        with self.assertRaisesRegex(RuntimeError, "version changed"):
            update.run(self.config, check=False)
        self.target.apply.assert_not_called()

    def test_interrupted_update_recovers_before_contacting_unavailable_feed(self):
        def unavailable(*args):
            self.target.recover.assert_called_once()
            raise update.release_feed.ReleaseError("offline")

        self.discover.side_effect = unavailable
        with self.assertRaisesRegex(update.release_feed.ReleaseError, "offline"):
            update.run(self.config, check=False)
        self.target.apply.assert_not_called()

    def test_concurrent_update_skips_before_touching_service(self):
        with update.update_lock(self.state), self.assertRaises(update.AlreadyRunning):
            update.run(self.config, check=False)
        self.target.recover.assert_not_called()
        self.discover.assert_not_called()
