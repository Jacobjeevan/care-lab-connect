"""Install an immutable updater and bootstrap its configuration for the OS scheduler."""

from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import uuid
from pathlib import Path

# On Windows 0o700 creates a current-user ACL instead of inheriting the
# protected Administrators/SYSTEM ACL on our installation directory.
PRIVATE_DIR = 0o777 if os.name == "nt" else 0o700
HERE = Path(__file__).resolve().parent
RUNTIME = ("update.py", "gateway.py", "server.py", "release_feed.py", "VERSION")
STABLE = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", re.ASCII)


def version_key(version: str) -> tuple[int, ...]:
    match = STABLE.fullmatch(version)
    if not match:
        raise ValueError("Expected a stable release version.")
    return tuple(map(int, match.groups()))


def publish(path: Path, content: bytes) -> None:
    output = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temporary = Path(output.name)
    try:
        with output:
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def install_runtime(private: Path, source: Path) -> Path:
    helpers = private / "helpers"
    helpers.mkdir(mode=PRIVATE_DIR, exist_ok=True)
    version = (source / "VERSION").read_text().strip()
    version_key(version)
    # An administrator may re-enable a newer installation from an older archive.
    ready = [p for p in helpers.iterdir() if p.is_dir() and STABLE.fullmatch(p.name)]
    if ready:
        latest = max(ready, key=lambda p: version_key(p.name))
        if version_key(latest.name) >= version_key(version):
            return latest / "update.py"
    target = helpers / version
    staged = helpers / f".stage-{uuid.uuid4().hex}"
    staged.mkdir(mode=PRIVATE_DIR)
    try:
        for name in RUNTIME:
            shutil.copyfile(source / name, staged / name)
        os.rename(staged, target)
    finally:
        if staged.exists():
            shutil.rmtree(staged)
    return target / "update.py"


def read_token(path: Path) -> bytes:
    with path.open("rb") as stream:
        mode = os.fstat(stream.fileno()).st_mode
        if not stat.S_ISREG(mode) or (os.name == "posix" and mode & 0o077):
            raise ValueError("Use a private, owner-only regular GitHub token file.")
        content = stream.read(4097)
    if len(content) > 4096 or not re.fullmatch(rb"[A-Za-z0-9._~-]+[\r\n]*", content):
        raise ValueError("The file must contain one GitHub token.")
    return content


def compose_path(raw: str, *, secret: bool) -> str:
    import grp
    import pwd

    path = Path(raw).resolve(strict=True)
    if not path.is_file():
        raise ValueError("Compose requires a regular environment file and manifest.")
    # A member of the group with write access to the root-owned system Docker
    # socket can already administer this host. Preserve typical checkout paths.
    owners = {0}
    groups = {0}
    socket = Path("/run/docker.sock")
    if socket.exists():
        info = socket.stat()
        if (
            stat.S_ISSOCK(info.st_mode)
            and info.st_uid == 0
            and info.st_mode & stat.S_IWGRP
        ):
            docker_group = grp.getgrgid(info.st_gid)
            if docker_group.gr_name == "docker":
                groups.add(info.st_gid)
                owners.update(
                    entry.pw_uid
                    for entry in pwd.getpwall()
                    if entry.pw_gid == info.st_gid
                    or entry.pw_name in docker_group.gr_mem
                )
    # The unattended root job will trust these inputs on every run.
    for item in (path, *path.parents):
        info = item.stat()
        trusted_sticky = item.is_dir() and info.st_mode & stat.S_ISVTX
        unsafe_write = info.st_mode & stat.S_IWOTH or (
            info.st_mode & stat.S_IWGRP and info.st_gid not in groups
        )
        if info.st_uid not in owners or (unsafe_write and not trusted_sticky):
            raise ValueError(
                "Compose inputs and their paths must be writable only by root or local Docker administrators."
            )
    if secret and path.stat().st_mode & 0o077:
        raise ValueError("Restrict the Compose environment file to its owner (0600).")
    return str(path)


def configure(args, source: Path = HERE) -> Path:
    config_path = args.private / f"{args.component}.json"
    config = json.loads(config_path.read_bytes()) if config_path.exists() else {}
    if config and config.get("component") != args.component:
        raise ValueError("The saved configuration belongs to another component.")
    state = args.state / args.component
    state.mkdir(mode=PRIVATE_DIR, exist_ok=True)
    config.setdefault("component", args.component)
    config.setdefault("state_dir", str(state))
    if args.component == "server":
        for key in ("compose_file", "env_file"):
            value = getattr(args, key) or config.get(key)
            if not value:
                raise ValueError(
                    "New server schedules require --compose-file and --env-file."
                )
            config[key] = compose_path(value, secret=key == "env_file")
        if args.project_name:
            config["project_name"] = args.project_name
    elif args.compose_file or args.env_file or args.project_name:
        raise ValueError("Compose options only apply to a server schedule.")

    token = read_token(args.token_file) if args.token_file else None
    # The installer release can differ from the version of the running component.
    # This also validates any new service binding on subsequent enables.
    adapter = importlib.import_module(
        f"{__package__}.{args.component}" if __package__ else args.component
    )
    installed = adapter.installed_version(config)
    version_key(installed)
    if args.component == "server":
        adapter.validate_config(config)
    config.setdefault("installed_version", installed)
    updater = install_runtime(args.private, source)
    if token is not None:
        token_path = args.private / f"{args.component}.token"
        publish(token_path, token)
        config["token_file"] = str(token_path)
    encoded = (json.dumps(config, indent=2, sort_keys=True) + "\n").encode()
    if not config_path.exists() or config_path.read_bytes() != encoded:
        publish(config_path, encoded)
    return updater


def main() -> int:
    if sys.version_info < (3, 11):
        print(
            "Install Python 3.11 or later to enable scheduled updates.", file=sys.stderr
        )
        return 1
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("component", choices=("gateway", "server"))
    parser.add_argument("--private", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--env-file")
    parser.add_argument("--compose-file")
    parser.add_argument("--project-name")
    parser.add_argument("--token-file", type=Path)
    args = parser.parse_args()
    try:
        print(configure(args))
    except Exception as exc:
        # Adapters expose fixed diagnostic messages and do not print credentials.
        print(f"Update scheduling setup failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
