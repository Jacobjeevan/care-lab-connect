"""Exercise draft recovery and the published-release boundary without a GitHub token."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import publish_stable as publisher


class GitHub:
    repo = "example/lab-connect"

    def __init__(self):
        self.release = None
        self.files = {}
        self.mutations = []
        self.fail_after_upload = False
        self.corrupt = False

    def pages(self, path):
        assert path == ""
        return [self.release] if self.release else []

    def assets(self, release_id):
        assert release_id == 1
        return self.files.copy()

    def request(self, method, path, *, data=None, upload=None):
        if method == "GET":
            assert path == "/1"
            return self.release.copy()
        self.mutations.append((method, path))
        if method == "POST" and path == "":
            self.release = {"id": 1, "html_url": "https://example.test/v1.2.3", **data}
        elif method == "DELETE":
            asset_id = int(path.rsplit("/", 1)[-1])
            name = next(
                key for key, item in self.files.items() if item["id"] == asset_id
            )
            del self.files[name]
        elif upload:
            self.assert_draft()
            size, digest = publisher.fingerprint(upload)
            self.files[upload.name] = {
                "id": 1 + max((item["id"] for item in self.files.values()), default=0),
                "name": upload.name,
                "size": size,
                "state": "uploaded",
                "digest": "sha256:" + "9" * 64 if self.corrupt else digest,
            }
            if self.fail_after_upload:
                self.fail_after_upload = False
                raise ConnectionError("Lost acknowledgment after upload")
        elif method == "PATCH":
            self.assert_draft()
            self.release.update(data)
        else:
            raise AssertionError((method, path))
        return self.release.copy()

    def assert_draft(self):
        assert self.release and self.release["draft"]


class PublisherTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.api = GitHub()
        for name in publisher.ASSETS:
            (self.folder / name).write_bytes(name.encode())

    def publish(self):
        publisher.publish(
            self.api, "v1.2.3", "f" * 40, self.folder, check_tag=lambda tag: "f" * 40
        )

    def test_retry_incomplete_draft_and_never_edit_published_release(self):
        self.api.fail_after_upload = True
        with self.assertRaises(ConnectionError):
            self.publish()
        self.assertTrue(self.api.release["draft"])
        first = next(iter(self.api.files))
        (self.folder / first).write_bytes(b"new build of failed draft")
        self.publish()
        self.assertFalse(self.api.release["draft"])
        self.assertEqual(
            self.api.files[first]["digest"],
            publisher.fingerprint(self.folder / first)[1],
        )
        self.api.mutations.clear()
        self.publish()
        self.assertEqual(self.api.mutations, [])
        del self.api.files[first]
        with self.assertRaisesRegex(ValueError, "public with an incomplete asset set"):
            self.publish()
        self.assertEqual(self.api.mutations, [])

    def test_mismatched_upload_stays_draft_and_unrelated_draft_is_untouched(self):
        self.api.corrupt = True
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.publish()
        self.assertTrue(self.api.release["draft"])
        self.api.release["body"] = "Created by another operator"
        self.api.mutations.clear()
        with self.assertRaisesRegex(ValueError, "different publisher metadata"):
            self.publish()
        self.assertEqual(self.api.mutations, [])

    def test_a_moved_tag_never_publishes_its_draft(self):
        with self.assertRaisesRegex(ValueError, "tag changed"):
            publisher.publish(
                self.api,
                "v1.2.3",
                "f" * 40,
                self.folder,
                check_tag=lambda tag: "e" * 40,
            )
        self.assertTrue(self.api.release["draft"])
        self.assertTrue(publisher.published_assets_valid(self.api.files))

    def test_tag_version_main_and_remote_commit(self):
        repo = self.folder / "repo"
        origin = self.folder / "origin.git"

        def git(*args):
            return subprocess.run(
                ["git", *args],
                cwd=repo,
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

        repo.mkdir()
        git("init", "-b", "main")
        git("config", "user.name", "Release test")
        git("config", "user.email", "release@example.test")
        (repo / "pyproject.toml").write_text('[project]\nversion="1.2.3"\n')
        git("add", ".")
        git("commit", "-m", "Release")
        git("init", "--bare", str(origin))
        git("remote", "add", "origin", str(origin))
        git("tag", "-a", "v1.2.3", "-m", "Stable")
        git("push", "origin", "main", "v1.2.3")
        with patch.object(publisher, "ROOT", repo):
            self.assertEqual(
                publisher.verify_tag("v1.2.3"), publisher.git("rev-parse", "HEAD")
            )
            for invalid in ("1.2.3", "v01.2.3", "v1.2.4", "v1.2.3-rc1"):
                with self.subTest(tag=invalid), self.assertRaises(ValueError):
                    publisher.verify_tag(invalid)
            git("checkout", "-b", "unreviewed")
            git("commit", "--allow-empty", "-m", "Not on main")
            git("tag", "-f", "v1.2.3")
            with self.assertRaises(subprocess.CalledProcessError):
                publisher.verify_tag("v1.2.3")
            git("push", "origin", "HEAD:main")
            with self.assertRaisesRegex(ValueError, "tag on origin"):
                publisher.verify_tag("v1.2.3")
