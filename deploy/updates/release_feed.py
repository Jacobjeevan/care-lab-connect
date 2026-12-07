"""Discover patch releases and verify the selected asset from the Lab Connect repository."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import tempfile
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

API = "https://api.github.com/repos/ohcnetwork/care-lab-connect/releases"
CDN_HOSTS = {
    "release-assets.githubusercontent.com",
    "objects.githubusercontent.com",
    "github-releases.githubusercontent.com",
}
MAX_PAGE_BYTES = 32 * 1024 * 1024
TIMEOUT_SECONDS = 30


class ReleaseError(RuntimeError):
    """The update feed or the selected asset could not be verified."""


def parse_version(text: str) -> tuple[int, int, int]:
    """Accept a stable numeric SemVer, optionally prefixed with v as a Git tag."""
    pattern = r"v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    match = (
        re.fullmatch(pattern, text)
        if isinstance(text, str) and len(text) < 256
        else None
    )
    if not match:
        raise ReleaseError("Expected a stable major.minor.patch version.")
    return int(match[1]), int(match[2]), int(match[3])


def asset_name(component: str) -> str:
    system = platform.system()
    if platform.machine().lower() in {"amd64", "x86_64"}:
        if component == "server" and system == "Linux":
            return "care-labconnect-server-linux-amd64.tar.gz"
        if component == "gateway" and system in {"Linux", "Windows"}:
            suffix = "-windows-amd64.exe" if system == "Windows" else "-linux-amd64"
            return "labconnect-agent" + suffix
    raise ReleaseError("No release asset for this component and host platform.")


def _token(path: Path | None) -> str | None:
    if path is None:
        return None
    try:
        with path.open("rb") as file:
            value = file.read(4097)
    except OSError:
        raise ReleaseError("Cannot read the configured GitHub token file.") from None
    token = value.rstrip(b"\r\n")
    if len(value) > 4096 or not re.fullmatch(rb"[A-Za-z0-9._~-]+", token):
        raise ReleaseError("The GitHub token file must contain one bearer token.")
    return token.decode("ascii")


class _NoRedirect(HTTPRedirectHandler):
    # Each asset redirect gets a new unauthenticated request after host validation.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = build_opener(_NoRedirect())


def _cdn_url(location: str) -> bool:
    if (
        not location
        or not location.isascii()
        or "\\" in location
        or re.search(r"[\x00-\x20\x7f]", location)
    ):
        return False
    try:
        url = urlsplit(location)
        return (
            url.scheme == "https"
            and url.netloc.lower() in CDN_HOSTS
            and url.path.startswith("/")
            and not url.fragment
        )
    except ValueError:
        return False


def _open(url: str, token: str | None, *, binary: bool = False):
    headers = {
        "User-Agent": "care-lab-connect-updater",
        "Accept": "application/octet-stream"
        if binary
        else "application/vnd.github+json",
        "Accept-Encoding": "identity",
        "Cache-Control": "no-cache",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    for _ in range(5):
        request = Request(url, headers=headers)
        try:
            response = _OPENER.open(request, timeout=TIMEOUT_SECONDS)
        except HTTPError as exc:
            with exc:
                if binary and exc.code in {301, 302, 303, 307, 308}:
                    location = exc.headers.get("Location", "")
                    if not _cdn_url(location):
                        raise ReleaseError(
                            "Untrusted release asset redirect."
                        ) from None
                    url = location
                    headers = {
                        "User-Agent": headers["User-Agent"],
                        "Accept-Encoding": "identity",
                    }
                    continue
                raise ReleaseError(
                    f"GitHub release request failed (HTTP {exc.code})."
                ) from None
        except (OSError, URLError, HTTPException):
            raise ReleaseError("GitHub release request failed.") from None
        if response.status == 200:
            return response
        response.close()
        raise ReleaseError("GitHub returned an incomplete release response.")
    raise ReleaseError("Too many redirects while downloading the release asset.")


def _more_pages(link: str, page: int, count: int) -> bool:
    # Validate pagination supplied by GitHub, but construct every authenticated URL locally.
    next_links = []
    for entry in link.split(",") if link else ():
        pair = re.fullmatch(
            r'\s*<([^<>\s]+)>\s*;\s*rel=(?:"([a-z]+)"|([a-z]+))\s*', entry
        )
        if not pair:
            raise ReleaseError(
                "Malformed pagination header in the GitHub release feed."
            )
        if (pair[2] or pair[3]) == "next":
            next_links.append(pair[1])
    if not next_links:
        return count == 100
    try:
        target = urlsplit(next_links[0])
    except ValueError:
        raise ReleaseError("Invalid pagination in the GitHub release feed.") from None
    if (
        len(next_links) != 1
        or target.scheme != "https"
        or target.netloc != "api.github.com"
        or target.fragment
        or not (
            target.path == urlsplit(API).path
            or re.fullmatch(r"/repositories/[1-9][0-9]*/releases", target.path)
        )
        or sorted(parse_qsl(target.query, keep_blank_values=True))
        != [("page", str(page + 1)), ("per_page", "100")]
    ):
        raise ReleaseError("Invalid pagination in the GitHub release feed.")
    return True


def _page(page: int, token: str | None) -> tuple[list, bool]:
    with _open(f"{API}?per_page=100&page={page}", token) as response:
        try:
            body = response.read(MAX_PAGE_BYTES + 1)
            if len(body) > MAX_PAGE_BYTES or (
                "Content-Length" in response.headers
                and int(response.headers["Content-Length"]) != len(body)
            ):
                raise ReleaseError("Incomplete or oversized GitHub release page.")
            rows = json.loads(body)
        except (ValueError, OSError, HTTPException):
            raise ReleaseError("Cannot read the GitHub release page.") from None
        if not isinstance(rows, list) or len(rows) > 100:
            raise ReleaseError("Invalid GitHub release list.")
        return rows, _more_pages(response.headers.get("Link", ""), page, len(rows))


def _validate_asset(raw: dict, component: str) -> dict:
    if not isinstance(raw, dict):
        raise ReleaseError("Missing release asset metadata.")
    asset_id, size, digest = raw.get("id"), raw.get("size"), raw.get("digest")
    if (
        type(asset_id) is not int
        or asset_id <= 0
        or raw.get("url") != f"{API}/assets/{asset_id}"
        or raw.get("name") != asset_name(component)
        or raw.get("state") != "uploaded"
        or type(size) is not int
        or not 0 < size <= 2**31
        or not isinstance(digest, str)
        or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
    ):
        raise ReleaseError(
            "Release asset identity, size, state or GitHub SHA-256 is invalid."
        )
    return {
        key: raw[key] for key in ("id", "name", "url", "size", "digest", "state")
    } | {"component": component}


def discover(
    installed: str, component: str, token_file: Path | None = None
) -> tuple[str, dict] | None:
    current = parse_version(installed)
    name, token = asset_name(component), _token(token_file)
    best_version, best = current, None
    page = 1
    while True:
        rows, more = _page(page, token)
        for release in rows:
            if (
                not isinstance(release, dict)
                or type(release.get("draft")) is not bool
                or type(release.get("prerelease")) is not bool
            ):
                raise ReleaseError("Incomplete GitHub release metadata.")
            if release["draft"] or release["prerelease"]:
                continue
            try:
                version = parse_version(release.get("tag_name", ""))
            except ReleaseError:
                continue
            if version[:2] != current[:2] or version <= current:
                continue
            if version == best_version and release != best:
                raise ReleaseError("Conflicting release entries for the same patch.")
            if version > best_version:
                best_version, best = version, release
        if not more:
            break
        page += 1
    if best is None:
        return None
    assets = best.get("assets")
    if not isinstance(assets, list) or any(not isinstance(row, dict) for row in assets):
        raise ReleaseError("Incomplete patch release asset list.")
    matches = [row for row in assets if row.get("name") == name]
    if len(matches) != 1:
        raise ReleaseError(
            "The newest patch must contain exactly one matching release asset."
        )
    return ".".join(map(str, best_version)), _validate_asset(matches[0], component)


def download(asset: dict, dest: Path, token_file: Path | None = None) -> None:
    """Publish the verified file atomically in the destination's own directory."""
    asset = _validate_asset(
        asset, asset.get("component", "") if isinstance(asset, dict) else ""
    )
    token = _token(token_file)
    temporary = None
    try:
        with _open(asset["url"], token, binary=True) as response:
            length = response.headers.get("Content-Length")
            if length is not None and length != str(asset["size"]):
                raise ReleaseError(
                    "Release asset length differs from its published size."
                )
            with tempfile.NamedTemporaryFile(
                dir=dest.parent, prefix=".lc-download-", delete=False
            ) as output:
                temporary = Path(output.name)
                digest, size = hashlib.sha256(), 0
                while chunk := response.read(1024 * 1024):
                    size += len(chunk)
                    if size > asset["size"]:
                        raise ReleaseError("Release asset exceeded its published size.")
                    digest.update(chunk)
                    output.write(chunk)
                if (
                    size != asset["size"]
                    or "sha256:" + digest.hexdigest() != asset["digest"]
                ):
                    raise ReleaseError(
                        "Release asset failed size or SHA-256 verification."
                    )
                output.flush()
                os.fsync(output.fileno())
        os.replace(temporary, dest)
    except (OSError, HTTPException):
        raise ReleaseError(
            "Could not finish downloading and storing the release asset."
        ) from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
