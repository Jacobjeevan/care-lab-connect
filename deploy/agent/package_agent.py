"""Package both standalone executables with native installers and redistribution notices."""

import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "dist"


def notices(go_bin):
    def go(*args):
        return subprocess.check_output(
            [go_bin, *args], cwd=ROOT / "agent", text=True
        ).strip()

    goroot = Path(go("env", "GOROOT"))
    parts = []
    modules = [
        "go.etcd.io/bbolt",
        "go.bug.st/serial",
        "golang.org/x/sys",
        "github.com/creack/goselect",
        "fyne.io/systray",
    ]
    for name, path in [("The Go Project", goroot)] + [
        (go("list", "-m", name), Path(go("list", "-m", "-f", "{{.Dir}}", name)))
        for name in modules
    ]:
        for basename in ["LICENSE", "PATENTS", "NOTICE"]:
            doc = path / basename
            if doc.exists():
                parts.append(f"{name}\n{basename}\n\n{doc.read_text()}")
    return "\n\n".join(parts).encode()


def main():
    licenses = notices(sys.argv[1])
    for os_name, suffix in [("linux", ""), ("windows", ".exe")]:
        exe = f"labconnect-agent-{os_name}-amd64{suffix}"
        files = [
            DIST / exe,
            ROOT / "LICENSE",
            ROOT / "docs/edge-agent.md",
            ROOT / "deploy/agent/enroll.py",
        ]
        if os_name == "linux":
            files.extend(
                [
                    ROOT / "deploy/agent/install-linux.sh",
                    ROOT / "deploy/agent/care-labconnect.service",
                ]
            )
        else:
            files += [
                ROOT / "deploy/agent/install-windows.ps1",
                DIST / "labconnect-tray.exe",
            ]
        updates = ROOT / "deploy/updates"
        scheduler = "enable-linux.sh" if os_name == "linux" else "enable-windows.ps1"
        update_files = [
            (f"updates/{name}", (updates / name).read_bytes())
            for name in (
                scheduler,
                "setup_schedule.py",
                "update.py",
                "release_feed.py",
                "gateway.py",
                "server.py",
                "VERSION",
            )
        ]
        archive = DIST / f"labconnect-agent-{os_name}-amd64.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            for filename, data in (
                [(f.name, f.read_bytes()) for f in files]
                + [("THIRD_PARTY_NOTICES.txt", licenses)]
                + update_files
            ):
                info = zipfile.ZipInfo(filename, date_time=(2025, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = (
                    0o100755
                    if filename in (exe, "install-linux.sh", "updates/enable-linux.sh")
                    else 0o100644
                ) << 16
                bundle.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(archive) as verify:
            if verify.testzip():
                raise ValueError("corrupt installer bundle")


if __name__ == "__main__":
    main()
