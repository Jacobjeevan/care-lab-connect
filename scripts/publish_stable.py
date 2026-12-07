"""Verify a stable release tag and publish its complete, tested GitHub asset set."""

import argparse
import hashlib
import http.client
import json
import os
import re
import subprocess
import tomllib
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
ASSETS = (
    "care-labconnect-server-linux-amd64.tar.gz",
    "labconnect-agent-linux-amd64",
    "labconnect-agent-windows-amd64.exe",
    "labconnect-agent-linux-amd64.zip",
    "labconnect-agent-windows-amd64.zip",
)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def verify_tag(tag):
    if not re.fullmatch(r"v(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", tag):
        raise ValueError(
            "A stable tag must be vMAJOR.MINOR.PATCH with decimal integers."
        )
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    if tag != "v" + version:
        raise ValueError(
            "The release tag must match the Python project version exactly."
        )
    head = git("rev-parse", "HEAD")
    ref = "refs/tags/" + tag
    if head != git("rev-parse", ref + "^{commit}"):
        raise ValueError("The checked-out commit differs from the release tag.")
    git("merge-base", "--is-ancestor", head, "refs/remotes/origin/main")
    remote = {}
    # checkout leaves no credential on disk. GitHub CLI supplies the job token
    # only to git's credential protocol when origin needs authenticated access.
    credentials = (
        [
            "-c",
            "credential.https://github.com.helper=",
            "-c",
            "credential.https://github.com.helper=!gh auth git-credential",
        ]
        if os.environ.get("GH_TOKEN")
        else []
    )
    for line in git(
        *credentials, "ls-remote", "--tags", "origin", ref, ref + "^{}"
    ).splitlines():
        sha, name = line.split()
        remote[name] = sha
    if remote.get(ref + "^{}", remote.get(ref)) != head:
        raise ValueError("The release tag on origin differs from the tested commit.")
    return head


class Releases:
    def __init__(self, repo, token):
        self.repo = repo
        self.token = token

    def request(self, method, path, *, data=None, upload=None):
        headers = {
            "Authorization": "Bearer " + self.token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "care-lab-connect-release",
        }
        host = "uploads.github.com" if upload else "api.github.com"
        conn = http.client.HTTPSConnection(host, timeout=300)
        endpoint = f"/repos/{self.repo}/releases{path}"
        try:
            if upload:
                headers["Content-Type"] = "application/octet-stream"
                headers["Content-Length"] = str(upload.stat().st_size)
                with upload.open("rb") as source:
                    conn.request(method, endpoint, source, headers)
            else:
                headers["Content-Type"] = "application/json"
                body = None if data is None else json.dumps(data).encode()
                conn.request(method, endpoint, body, headers)
            response = conn.getresponse()
            result = response.read()
            if not 200 <= response.status < 300:
                raise RuntimeError(
                    f"GitHub {method} {path} returned HTTP {response.status}."
                )
            return json.loads(result) if result else None
        finally:
            conn.close()

    def pages(self, path):
        page = 1
        while True:
            result = self.request("GET", f"{path}?per_page=100&page={page}")
            yield from result
            if len(result) < 100:
                return
            page += 1

    def assets(self, release_id):
        return {asset["name"]: asset for asset in self.pages(f"/{release_id}/assets")}


def fingerprint(path):
    if not path.is_file() or path.is_symlink() or path.stat().st_size == 0:
        raise ValueError(f"Missing or empty release asset: {path.name}")
    with path.open("rb") as src:
        return path.stat().st_size, "sha256:" + hashlib.file_digest(
            src, "sha256"
        ).hexdigest()


def validate_owner(release, tag, marker):
    # For an existing Git tag, target_commitish is advisory. The marker binds
    # our draft to the commit and verify_tag rechecks the remote Git reference.
    if (
        release["tag_name"] != tag
        or release["prerelease"]
        or marker not in (release["body"] or "").splitlines()
    ):
        raise ValueError(
            f"Release {tag} already exists with different publisher metadata."
        )


def published_assets_valid(assets):
    return set(assets) == set(ASSETS) and all(
        item["state"] == "uploaded"
        and item["size"] > 0
        and re.fullmatch(r"sha256:[0-9a-f]{64}", item.get("digest") or "")
        for item in assets.values()
    )


def publish(api, tag, commit, folder, *, check_tag=verify_tag):
    local = {name: fingerprint(folder / name) for name in ASSETS}
    marker = f"<!-- care-lab-connect stable {tag} {commit} -->"
    matches = [release for release in api.pages("") if release["tag_name"] == tag]
    if len(matches) > 1:
        raise ValueError(f"Multiple GitHub releases claim {tag}.")
    if matches:
        release = matches[0]
    else:
        release = api.request(
            "POST",
            "",
            data={
                "tag_name": tag,
                "name": f"CARE Lab Connect {tag}",
                "target_commitish": commit,
                "draft": True,
                "prerelease": False,
                "body": (
                    "Download the server image for Linux amd64 or the gateway installer for your operating system. "
                    f"Install from the [tagged deployment guide](https://github.com/{api.repo}/blob/{tag}/docs/standalone.md).\n\n{marker}"
                ),
            },
        )
    validate_owner(release, tag, marker)
    release_id = release["id"]
    assets = api.assets(release_id)
    if not release["draft"]:
        if not published_assets_valid(assets):
            raise ValueError(
                "The release is public with an incomplete asset set. Publish a new patch version."
            )
        print(f"{tag} is already published. Verified the public asset inventory.")
        return
    if set(assets) - set(local):
        raise ValueError(
            "The existing draft contains unexpected assets. Review its inventory."
        )

    def require_draft():
        current = api.request("GET", f"/{release_id}")
        validate_owner(current, tag, marker)
        if not current["draft"]:
            raise ValueError("The release became public during publication.")

    for name, (size, digest) in local.items():
        asset = assets.get(name)
        if (
            asset
            and asset["state"] == "uploaded"
            and (asset["size"], asset.get("digest")) == (size, digest)
        ):
            continue
        if asset:
            require_draft()
            api.request("DELETE", f"/assets/{asset['id']}")
        require_draft()
        api.request(
            "POST", f"/{release_id}/assets?name={quote(name)}", upload=folder / name
        )

    require_draft()
    uploaded = api.assets(release_id)
    if not published_assets_valid(uploaded) or any(
        (uploaded[name]["size"], uploaded[name]["digest"]) != local[name]
        for name in ASSETS
    ):
        raise ValueError(
            "GitHub's uploaded asset sizes or SHA-256 digests differ from the tested files."
        )
    if check_tag(tag) != commit:
        raise ValueError("Refusing to publish because the release tag changed.")
    require_draft()
    result = api.request(
        "PATCH", f"/{release_id}", data={"draft": False, "make_latest": "legacy"}
    )
    if result["draft"] or result["prerelease"]:
        raise ValueError("GitHub did not publish the stable release.")
    print(result["html_url"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["verify-tag", "publish"])
    parser.add_argument("tag")
    parser.add_argument("--assets", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    sha = verify_tag(args.tag)
    if args.action == "publish":
        publish(
            Releases(os.environ["GITHUB_REPOSITORY"], os.environ["GH_TOKEN"]),
            args.tag,
            sha,
            args.assets,
        )
    else:
        print(f"{args.tag} matches the project version and commit {sha} on main.")
