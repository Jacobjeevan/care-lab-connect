"""Check or apply a stable Lab Connect patch to one installed component."""

import argparse
import importlib
import json
import os
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

if __package__:
    from . import release_feed
else:
    import release_feed


class AlreadyRunning(Exception):
    pass


@contextmanager
def update_lock(state_dir):
    # The OS releases the lock if an update process dies. Keep the inode in place
    # so a third process cannot lock a different file during handover.
    with (state_dir / "update.lock").open("a+b") as handle:
        if os.name == "nt":
            import msvcrt

            if handle.tell() == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise AlreadyRunning from error
        else:
            import fcntl

            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise AlreadyRunning from error
        yield


def required_path(config, key):
    raw = config.get(key)
    if not isinstance(raw, str) or not Path(raw).is_absolute():
        raise ValueError(f"{key} must be an absolute path in the update configuration.")
    return Path(raw)


def run(config, check):
    component = config.get("component")
    if component not in ("gateway", "server"):
        raise ValueError("Choose gateway or server in the update configuration.")
    target = importlib.import_module(
        f"{__package__}.{component}" if __package__ else component
    )
    state_dir = required_path(config, "state_dir")
    token = required_path(config, "token_file") if config.get("token_file") else None
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    with update_lock(state_dir):
        if not check:
            target.recover(config, state_dir)
        installed = target.installed_version(config)
        available = release_feed.discover(installed, component, token)
        if available is None:
            print(f"{component} {installed} is current on its stable patch line.")
            return
        version, asset = available
        print(
            f"{component} {installed} has a stable patch available: {version}.",
            flush=True,
        )
        if check:
            return
        artifact = state_dir / "update-artifact"
        try:
            release_feed.download(asset, artifact, token)
            if target.installed_version(config) != installed:
                raise RuntimeError(
                    "The installed version changed during download. Retry the check."
                )
            target.apply(artifact, version, config, state_dir)
            if target.installed_version(config) != version:
                raise RuntimeError(
                    "Service started but its installed release could not be confirmed."
                )
            receipt = {
                "component": component,
                "previous": installed,
                "installed": version,
                "digest": asset["digest"],
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            staged = state_dir / "last-success.tmp"
            staged.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
            os.replace(staged, state_dir / "last-success.json")
            print(f"{component} updated to {version}.")
        finally:
            artifact.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Report an available release without installing it.",
    )
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8-sig"))
        if not isinstance(config, dict):
            raise ValueError("The update configuration must be a JSON object.")
        run(config, args.check)
    except AlreadyRunning:
        print("Another Lab Connect update check is already running.")
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Update check failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
