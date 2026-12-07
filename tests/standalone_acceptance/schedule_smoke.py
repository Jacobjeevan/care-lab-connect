"""Exercise real systemd or Task Scheduler registration on a disposable native CI host."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "deploy/updates"
TASK = "CARE Lab Connect Gateway Update"


def run(*args):
    return subprocess.check_output([str(arg) for arg in args], text=True).strip()


def linux(token):
    install = ["sudo", "-n", TOOLS / "enable-linux.sh", "gateway"]
    unit = "care-labconnect-update-gateway"
    private = Path("/etc/care-labconnect/updates")
    try:
        run(*install, "--token-file", token)
        run("systemctl", "is-enabled", unit + ".timer")
        run("systemctl", "is-active", unit + ".timer")
        run("systemd-analyze", "verify", unit + ".timer", unit + ".service")
        raw = run("sudo", "-n", "cat", private / "gateway.json")
        saved = json.loads(raw)
        for file in (private / "gateway.json", Path(saved["token_file"])):
            assert run("sudo", "-n", "stat", "-c", "%a:%u", file) == "600:0"
        run(*install, "--disable")
        run(*install)
        run("systemctl", "is-enabled", unit + ".timer")
        assert raw == run("sudo", "-n", "cat", private / "gateway.json")
    finally:
        run(*install, "--disable")
    assert subprocess.run(["systemctl", "is-enabled", unit + ".timer"]).returncode != 0


def windows(token):
    # The Actions tool cache lies outside Program Files. Install an isolated
    # copy of this Python runtime with Program Files ACLs for the SYSTEM task.
    program = Path(os.environ["ProgramFiles"])
    config = (
        Path(os.environ["ProgramData"]) / "CARE Lab Connect Updates" / "gateway.json"
    )
    with tempfile.TemporaryDirectory(dir=program) as runtime:
        dest = Path(runtime)
        base = Path(sys.base_prefix)
        for pattern in ("python.exe", "python*.dll", "vcruntime*.dll"):
            for file in base.glob(pattern):
                shutil.copyfile(file, dest / file.name)
        for name in ("DLLs", "Lib"):
            shutil.copytree(
                base / name,
                dest / name,
                ignore=shutil.ignore_patterns("site-packages", "__pycache__"),
            )
        powershell = ["pwsh", "-NoProfile", "-Command"]
        installer = ["pwsh", "-NoProfile", "-File", TOOLS / "enable-windows.ps1"]
        literal = str(token).replace("'", "''")
        acl = run(
            *powershell,
            f"$p='{literal}'; $acl=Get-Acl -LiteralPath $p; "
            "$acl.SetSecurityDescriptorSddlForm('O:BAG:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)'); "
            "Set-Acl -LiteralPath $p -AclObject $acl; "
            "(Get-Acl -LiteralPath $p).GetAccessRules($true,$true,[System.Security.Principal.SecurityIdentifier]) "
            "| ForEach-Object { $_.IdentityReference.Value }",
        )
        expected_sids = {"S-1-5-18", "S-1-5-32-544"}
        assert set(acl.splitlines()) == expected_sids, (
            f"Unexpected fixture ACL SIDs: {acl}"
        )
        try:
            run(*installer, "-PythonExe", dest / "python.exe", "-TokenFile", token)
            task = f"Get-ScheduledTask -TaskPath '\\' -TaskName '{TASK}'"
            assert run(*powershell, f"({task}).State") in {"Ready", "Running"}
            principal = run(*powershell, f"({task}).Principal.UserId")
            assert principal.upper() in {"SYSTEM", "NT AUTHORITY\\SYSTEM", "S-1-5-18"}
            raw = config.read_bytes()
            saved = json.loads(raw)
            assert Path(saved["token_file"]).read_bytes() == token.read_bytes()
            for target in (config, Path(saved["token_file"])):
                literal = str(target).replace("'", "''")
                rules = run(
                    *powershell,
                    f"(Get-Acl -LiteralPath '{literal}').GetAccessRules($true,$true,[System.Security.Principal.SecurityIdentifier]) | ForEach-Object {{ $_.IdentityReference.Value }}",
                )
                assert set(rules.splitlines()) == expected_sids, (
                    f"Unexpected installed ACL SIDs: {rules}"
                )
            run(*installer, "-Disable")
            run(*installer, "-PythonExe", dest / "python.exe")
            assert run(*powershell, f"({task}).State") in {"Ready", "Running"}
            assert config.read_bytes() == raw
        finally:
            run(*installer, "-Disable")
        assert run(*powershell, f"({task}).State") == "Disabled"

        # Fresh real directories must work on first enable; actual junctions
        # must still be rejected before the installer changes any ACL or task.
        with tempfile.TemporaryDirectory() as fake_program_data:
            parent = Path(fake_program_data)
            target = parent / "redirect-target"
            target.mkdir()
            junction = parent / "CARE Lab Connect Updates"
            run("cmd", "/d", "/c", "mklink", "/J", junction, target)
            check = subprocess.run(
                [*installer, "-Disable"],
                env={**os.environ, "ProgramData": str(parent)},
                capture_output=True,
                text=True,
            )
            assert check.returncode != 0 and "without redirection" in check.stderr


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        sys.exit("This scheduled-task smoke requires a disposable GitHub Actions host.")
    with tempfile.TemporaryDirectory() as temp:
        token = Path(temp) / "synthetic.token"
        token.write_text("synthetic_ci_placeholder")
        token.chmod(0o600)
        (windows if os.name == "nt" else linux)(token)
    print(
        "Daily gateway schedule, private bootstrap, idempotent registration and disable passed."
    )


if __name__ == "__main__":
    main()
