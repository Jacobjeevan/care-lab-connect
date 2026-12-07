import hashlib
import io
import json
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.request import BaseHandler, build_opener
from urllib.response import addinfourl

from deploy.updates import release_feed as feed

FIRST = f"{feed.API}?per_page=100&page=1"
SECOND = f"{feed.API}?per_page=100&page=2"
NAME = "labconnect-agent-linux-amd64"
IMAGE = b"synthetic release bytes"
ASSET = {
    "id": 913,
    "name": NAME,
    "url": f"{feed.API}/assets/913",
    "state": "uploaded",
    "size": len(IMAGE),
    "digest": "sha256:" + hashlib.sha256(IMAGE).hexdigest(),
}
CDN = "https://release-assets.githubusercontent.com/github-production-release-asset/1/abc?sig=synthetic"


def release(tag, assets=None, **fields):
    return (
        dict(
            tag_name=tag,
            draft=False,
            prerelease=False,
            assets=[ASSET] if assets is None else assets,
        )
        | fields
    )


class Transport(BaseHandler):
    """Run the actual urllib opener/redirect processing against scripted HTTPS responses."""

    handler_order = 100

    def __init__(self):
        self.responses = []
        self.requests = []

    def append(self, url, body=b"", status=200, **headers):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.responses.append((url, body, status, headers))

    def https_open(self, req):
        expected, data, status, headers = self.responses.pop(0)
        if req.full_url != expected:
            raise AssertionError((req.full_url, expected))
        self.requests.append(req)
        response_headers = Message()
        for name, value in headers.items():
            response_headers[name] = value
        result = addinfourl(io.BytesIO(data), response_headers, req.full_url, status)
        result.msg = str(status)
        return result


class ReleaseFeedTests(unittest.TestCase):
    def setUp(self):
        self.transport = Transport()
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.token = self.directory / "token"
        self.token.write_text("example_local_test_token\n")
        self.enterContext(
            patch.object(
                feed, "_OPENER", build_opener(self.transport, feed._NoRedirect())
            )
        )
        self.enterContext(patch.object(feed.platform, "system", return_value="Linux"))
        self.enterContext(patch.object(feed.platform, "machine", return_value="x86_64"))

    def test_highest_numeric_patch_across_paginated_releases(self):
        self.transport.append(
            FIRST,
            [
                release("v1.8.0"),
                release("v1.7.999", prerelease=True),
                release("v1.7.9"),
                release("v1.7.11", draft=True),
            ],
            Link='<https://api.github.com/repositories/1234/releases?page=2&per_page=100>; rel="next"',
        )
        self.transport.append(
            SECOND,
            [
                release("1.7.10"),
                release("v1.7.12-rc.1"),
                release("v1.7.099"),
                release("v2.0.0"),
                release("bogus"),
            ],
        )
        version, asset = feed.discover("1.7.8", "gateway", self.token)
        self.assertEqual(version, "1.7.10")
        self.assertEqual(asset, ASSET | {"component": "gateway"})
        self.assertEqual(
            [r.get_header("Authorization") for r in self.transport.requests],
            ["Bearer example_local_test_token"] * 2,
        )
        self.transport.append(
            FIRST, [release("v1.8.0"), release("v1.7.9"), release("v1.7.10")]
        )
        self.assertIsNone(feed.discover("v1.7.10", "gateway", None))
        self.assertIsNone(self.transport.requests[-1].get_header("Authorization"))

    def test_platform_and_component_selection(self):
        self.assertEqual(
            feed.asset_name("server"), "care-labconnect-server-linux-amd64.tar.gz"
        )
        with (
            patch.object(feed.platform, "system", return_value="Windows"),
            patch.object(feed.platform, "machine", return_value="AMD64"),
        ):
            self.assertEqual(
                feed.asset_name("gateway"), NAME.replace("linux", "windows") + ".exe"
            )
            with self.assertRaises(feed.ReleaseError):
                feed.asset_name("server")
        with (
            patch.object(feed.platform, "machine", return_value="aarch64"),
            self.assertRaises(feed.ReleaseError),
        ):
            feed.asset_name("gateway")

    def test_incomplete_feed_never_selects_earlier_patch(self):
        for bad_assets in [
            [],
            [ASSET, ASSET],
            [ASSET | {"digest": None}],
            [ASSET | {"state": "new"}],
            [
                ASSET
                | {
                    "url": "https://api.github.com/repos/another/repo/releases/assets/913"
                }
            ],
        ]:
            self.transport.append(
                FIRST, [release("v1.2.2"), release("v1.2.3", bad_assets)]
            )
            with self.subTest(assets=bad_assets), self.assertRaises(feed.ReleaseError):
                feed.discover("1.2.1", "gateway", None)
        self.transport.append(FIRST, [release("1.2.1")], Link=f'<{SECOND}>; rel="next"')
        self.transport.append(SECOND, b"gateway busy", 503)
        with self.assertRaisesRegex(feed.ReleaseError, "503"):
            feed.discover("1.2.0", "gateway", None)
        self.transport.append(FIRST, [{"tag_name": "v1.2.9"}])
        with self.assertRaises(feed.ReleaseError):
            feed.discover("1.2.0", "gateway", None)
        self.transport.append(FIRST, b"[]", **{"Content-Length": "5"})
        with self.assertRaises(feed.ReleaseError):
            feed.discover("1.2.0", "gateway", None)

    def test_pagination_never_sends_credentials_outside_the_release_endpoint(self):
        self.transport.append(
            FIRST, [], Link='<https://example.invalid/?page=2&per_page=100>; rel="next"'
        )
        with self.assertRaises(feed.ReleaseError):
            feed.discover("1.0.0", "gateway", self.token)
        self.transport.append(FIRST, status=302, Location=CDN)
        with self.assertRaises(feed.ReleaseError):
            feed.discover("1.0.0", "gateway", self.token)
        self.assertEqual(
            [req.full_url for req in self.transport.requests], [FIRST, FIRST]
        )

    def test_authenticated_download_strips_token_across_asset_redirects(self):
        self.transport.append(ASSET["url"], status=302, Location=CDN)
        again = CDN.replace("release-assets", "objects")
        self.transport.append(CDN, status=307, Location=again)
        self.transport.append(again, IMAGE, **{"Content-Length": str(len(IMAGE))})
        dest = self.directory / "candidate"
        dest.write_bytes(b"prior")
        feed.download(ASSET | {"component": "gateway"}, dest, self.token)
        self.assertEqual(dest.read_bytes(), IMAGE)
        self.assertEqual(
            [r.get_header("Authorization") for r in self.transport.requests],
            ["Bearer example_local_test_token", None, None],
        )

    def test_direct_chunked_asset_and_sanitized_cdn_failure(self):
        body = IMAGE * 90_000
        asset = ASSET | {
            "component": "gateway",
            "size": len(body),
            "digest": "sha256:" + hashlib.sha256(body).hexdigest(),
        }
        dest = self.directory / "downloaded"
        self.transport.append(ASSET["url"], body)
        feed.download(asset, dest, None)
        self.assertEqual(dest.read_bytes(), body)
        self.transport.append(ASSET["url"], status=302, Location=CDN)
        self.transport.append(CDN, status=403)
        with self.assertRaises(feed.ReleaseError) as failure:
            feed.download(asset, dest, self.token)
        message = str(failure.exception)
        self.assertIn("403", message)
        self.assertNotIn("sig=", message)
        self.assertNotIn(self.token.read_text().strip(), message)
        self.assertEqual(dest.read_bytes(), body)

    def test_untrusted_redirects_and_tampered_assets_preserve_destination(self):
        dest = self.directory / "candidate"
        dest.write_bytes(b"prior")
        for location in [
            "http://release-assets.githubusercontent.com/file",
            "https://example.invalid/file",
            "https://release-assets.githubusercontent.com:8443/file",
            "https://user@objects.githubusercontent.com/file",
        ]:
            self.transport.append(ASSET["url"], status=302, Location=location)
            with self.subTest(location=location), self.assertRaises(feed.ReleaseError):
                feed.download(ASSET | {"component": "gateway"}, dest, self.token)
        for body in [IMAGE[:-1], IMAGE + b"!", IMAGE.swapcase()]:
            self.transport.append(ASSET["url"], body)
            with self.subTest(body=body), self.assertRaises(feed.ReleaseError):
                feed.download(ASSET | {"component": "gateway"}, dest, self.token)
            self.assertEqual(dest.read_bytes(), b"prior")
        for changes in [
            {"id": 1},
            {"name": "other"},
            {"digest": "sha1:xxx"},
            {"url": CDN},
        ]:
            with self.subTest(changes=changes), self.assertRaises(feed.ReleaseError):
                feed.download(
                    ASSET | {"component": "gateway"} | changes, dest, self.token
                )
        self.assertEqual(list(self.directory.glob(".lc-download-*")), [])
