"""Atomically update an installed gateway, keeping its service, configuration and outbox."""

import ctypes
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

LEGACY_040 = {
    "Linux": "042cfab330dd2d4cffb80b79d0575120886d6cdb6a0d7a5caa5f541b2716e6ed",
    "Windows": "93783190795e78e4c2694011a0d63a6e656fe66c32e5ac935fb93d2e54c053ec",
}
PENDING = "gateway-transaction.json"
BACKUP = "gateway-previous.bin"
SETTLE_SECONDS = 6
START_TIMEOUT = 40


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _installed() -> Path:
    system = platform.system()
    if (
        platform.machine().lower() not in {"x86_64", "amd64"}
        or system not in LEGACY_040
    ):
        raise RuntimeError("Gateway updates require Linux amd64 or Windows amd64.")
    if system == "Windows":
        return (
            Path(os.environ.get("ProgramW6432") or os.environ["ProgramFiles"])
            / "CARE Lab Connect/labconnect-agent.exe"
        )
    return Path("/usr/local/libexec/labconnect-agent")


def _version(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise RuntimeError(
            "The installed gateway executable is missing or is a symlink."
        )
    output = subprocess.run(
        [str(path), "version"], check=True, capture_output=True, text=True, timeout=10
    ).stdout.strip()
    match = re.fullmatch(
        r"labconnect-agent release ((?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}) contract 1",
        output,
    )
    if match:
        return match[1]
    if (
        output == "labconnect-agent 1.0.0 contract 1"
        and _digest(path) == LEGACY_040[platform.system()]
    ):
        return "0.4.0"
    raise RuntimeError(
        "Cannot establish a supported stamped gateway release from this executable."
    )


def installed_version(config: dict) -> str:
    return _version(_installed())


@dataclass(frozen=True)
class Status:
    state: str
    enabled: bool
    pid: int
    clean_exit: bool = True


def _systemctl(*args) -> str:
    return subprocess.run(
        ["systemctl", *args, "care-labconnect.service"],
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    ).stdout


def _powershell(command: str) -> str:
    powershell = (
        Path(os.environ["SystemRoot"])
        / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    return subprocess.run(
        [
            str(powershell),
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "$ErrorActionPreference='Stop'; " + command,
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    ).stdout


def _status() -> Status:
    if sys.platform == "win32":
        info = json.loads(
            _powershell(
                "Get-CimInstance Win32_Service -Filter \"Name='CareLabConnect'\" | Select-Object State,StartMode,ProcessId,ExitCode | ConvertTo-Json -Compress"
            )
        )
        if not info:
            raise RuntimeError("CareLabConnect is not installed.")
        return Status(
            info["State"].lower(),
            info["StartMode"] != "Disabled",
            int(info["ProcessId"]),
            int(info["ExitCode"]) == 0,
        )
    fields = dict(
        line.split("=", 1)
        for line in _systemctl(
            "show",
            "--property=LoadState,ActiveState,SubState,UnitFileState,MainPID,Result",
        ).splitlines()
    )
    if fields["LoadState"] not in {"loaded", "masked"}:
        raise RuntimeError("care-labconnect.service is not installed.")
    state = fields["SubState"]
    if fields["ActiveState"] == "inactive":
        state = "stopped"
    return Status(
        state,
        fields["UnitFileState"] in {"enabled", "enabled-runtime"},
        int(fields["MainPID"]),
        fields["Result"] == "success",
    )


def _control(action: str) -> None:
    if sys.platform == "win32":
        _powershell(
            {
                "start": "Start-Service CareLabConnect",
                "stop": "Stop-Service CareLabConnect",
            }[action]
        )
    else:
        _systemctl(action)


def _stop(require_clean: bool = False) -> None:
    _control("stop")
    status = _status()
    if status.pid or status.state not in {"stopped", "dead", "failed"}:
        raise RuntimeError("Gateway has not stopped. Its executable was not replaced.")
    if require_clean and not status.clean_exit:
        raise RuntimeError(
            "Gateway did not stop cleanly. Its executable was not replaced."
        )


class UnexpectedExecutable(RuntimeError):
    pass


def _verify_process(pid: int, installed: Path) -> None:
    if sys.platform == "win32":
        executable = Path(_powershell(f"(Get-Process -Id {int(pid)}).Path").strip())
    else:
        executable = Path("/proc") / str(pid) / "exe"
    if not executable.samefile(installed):
        raise UnexpectedExecutable(
            f"Gateway service PID {pid} is running {executable.resolve()} "
            f"instead of {installed}."
        )


def _healthy(installed: Path) -> None:
    deadline = time.monotonic() + START_TIMEOUT
    first = None
    pid = None
    startup_image_error: UnexpectedExecutable | None = None
    while time.monotonic() < deadline:
        status = _status()
        if status.state == "running" and status.pid > 0:
            if pid is not None and status.pid != pid:
                raise RuntimeError("Gateway restarted during health verification.")
            pid = status.pid
            try:
                _verify_process(pid, installed)
            except UnexpectedExecutable as error:
                # Type=simple exposes MainPID before systemd finishes setting
                # up the service namespace and executing the gateway image.
                if first is not None:
                    raise
                startup_image_error = error
            else:
                if first is None:
                    first = time.monotonic()
                if time.monotonic() - first >= SETTLE_SECONDS:
                    return
        elif pid is not None or status.state in {
            "failed",
            "stopped",
            "dead",
            "auto-restart",
        }:
            raise RuntimeError("Gateway exited during health verification.")
        time.sleep(0.5)
    if first is None and startup_image_error is not None:
        raise startup_image_error
    raise RuntimeError("Gateway did not reach a stable running state.")


def _sync_dir(directory: Path) -> None:
    if sys.platform != "win32":
        descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _copy(source: Path, destination: Path, installed: Path | None = None) -> None:
    flags = (
        os.O_WRONLY
        | os.O_TRUNC
        | os.O_CREAT
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_BINARY", 0)
    )
    if destination.is_symlink():
        raise RuntimeError("Unexpected symlink in gateway update files.")
    with (
        source.open("rb") as src,
        os.fdopen(os.open(destination, flags, 0o600), "wb") as dst,
    ):
        shutil.copyfileobj(src, dst)
        dst.flush()
        if installed and sys.platform != "win32":
            previous = installed.stat()
            os.fchown(dst.fileno(), previous.st_uid, previous.st_gid)
            shutil.copystat(installed, destination)
        os.fsync(dst.fileno())


def _replace_binary(candidate: Path, installed: Path) -> None:
    if sys.platform == "win32":
        # ReplaceFile preserves the installed executable's DACL and other NTFS metadata.
        replace = ctypes.WinDLL("kernel32", use_last_error=True).ReplaceFileW
        replace.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_wchar_p,
            ctypes.c_wchar_p,
            ctypes.c_ulong,
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        replace.restype = ctypes.c_int
        # SCM may report STOPPED just before the exiting image releases its
        # file mapping. Briefly retry only transient sharing/access conflicts.
        deadline = time.monotonic() + 5
        while not replace(str(installed), str(candidate), None, 0, None, None):
            last_error = ctypes.get_last_error()
            if last_error not in {5, 32, 33} or time.monotonic() >= deadline:
                raise ctypes.WinError(last_error)
            time.sleep(0.2)
    else:
        os.replace(candidate, installed)
        _sync_dir(installed.parent)


def _candidate(installed: Path) -> Path:
    return installed.with_name(".labconnect-gateway-update" + installed.suffix)


def _pending(state_dir: Path, previous: str, replacement: str) -> None:
    temp = state_dir / (PENDING + ".tmp")
    with temp.open("w", encoding="ascii") as out:
        json.dump({"previous": previous, "replacement": replacement}, out)
        out.flush()
        os.fsync(out.fileno())
    if sys.platform == "win32":
        move = ctypes.WinDLL("kernel32", use_last_error=True).MoveFileExW
        move.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_ulong]
        move.restype = ctypes.c_int
        # MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH.
        if not move(str(temp), str(state_dir / PENDING), 0x9):
            raise ctypes.WinError(ctypes.get_last_error())
    else:
        os.replace(temp, state_dir / PENDING)
        _sync_dir(state_dir)


def _finish(state_dir: Path) -> None:
    (state_dir / PENDING).unlink()
    _sync_dir(state_dir)


def recover(config: dict, state_dir: Path) -> None:
    """Called under the runner lock before any release/network decision."""
    journal = state_dir / PENDING
    if not journal.exists():
        return
    transaction = json.loads(journal.read_text(encoding="ascii"))
    installed = _installed()
    current = _digest(installed)
    status = _status()
    if current != transaction["previous"]:
        backup = state_dir / BACKUP
        if (
            current != transaction["replacement"]
            or _digest(backup) != transaction["previous"]
        ):
            raise RuntimeError(
                "Gateway update state differs from its recorded backups; manual reconciliation required."
            )
        if status.state not in {"stopped", "dead", "failed"} or status.pid:
            _stop()
        candidate = _candidate(installed)
        _copy(backup, candidate, installed)
        if _digest(candidate) != transaction["previous"]:
            raise RuntimeError(
                "Could not stage the recorded gateway backup for recovery."
            )
        _replace_binary(candidate, installed)
        status = _status()
    if status.enabled:
        if status.state != "running":
            _control("start")
        _healthy(installed)
    # A disabled service stays disabled. A previous interrupted transaction on
    # an enabled service had recorded that it was running before we stopped it.
    _candidate(installed).unlink(missing_ok=True)
    _finish(state_dir)


def apply(binary: Path, version: str, config: dict, state_dir: Path) -> None:
    """Apply a caller-authenticated release under the shared updater's exclusive lock."""
    recover(config, state_dir)
    installed = _installed()
    initial_version = _version(installed)
    status = _status()
    if status.state != "running" or not status.pid or not status.enabled:
        raise RuntimeError(
            "Gateway update deferred: the service is stopped or disabled."
        )
    _verify_process(status.pid, installed)
    previous = _digest(installed)
    replacement = _digest(binary)
    if previous == replacement:
        if initial_version != version:
            raise RuntimeError(
                "Verified asset version differs from the requested release."
            )
        return

    candidate = _candidate(installed)
    try:
        _copy(binary, candidate, installed)
        if _digest(candidate) != replacement or _version(candidate) != version:
            raise RuntimeError(
                "Verified asset version differs from the requested release."
            )
        backup = state_dir / BACKUP
        _copy(installed, backup)
        if _digest(backup) != previous:
            raise RuntimeError("Installed gateway changed while making the backup.")
        if _status() != status:
            raise RuntimeError(
                "Gateway service state changed before the update; retry later."
            )
        _pending(state_dir, previous, replacement)
        try:
            _stop(require_clean=True)
            _replace_binary(candidate, installed)
            _control("start")
            _healthy(installed)
        except Exception as update_error:
            try:
                recover(config, state_dir)
            except Exception as recovery_error:
                raise RuntimeError(
                    "Gateway rollback did not complete. The recorded backup is retained."
                ) from recovery_error
            raise RuntimeError(
                "Gateway update failed; the original executable was restored."
            ) from update_error
        _finish(state_dir)
    finally:
        candidate.unlink(missing_ok=True)
