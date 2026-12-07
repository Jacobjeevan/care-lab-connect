"""Bundle a clean tagged or committed checkout with its verified standalone artifacts."""

import hashlib
import json
import os
import subprocess
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    os.chdir(ROOT)
    if subprocess.check_output(["git", "status", "--porcelain"]):
        raise SystemExit("Commit the verified source before building the release.")
    version = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
    release = DIST / f"care-labconnect-{version}.zip"
    prefix = release.stem + "/"
    wheel = Path(f"dist/care_labconnect-{version}-py3-none-any.whl")
    verified = json.loads(Path("evidence/standalone-wheel.json").read_text())
    if (
        verified["status"] != "pass"
        or verified["version"] != version
        or verified["wheel"]["sha256"] != sha(wheel)
    ):
        raise ValueError(
            "Verify the exact release wheel with scripts/standalone_wheel.py before packaging."
        )
    files = [Path("dist/SHA256SUMS-agent"), wheel]
    ui_files = sorted(Path("standalone/templates").rglob("*.html"))
    static = sorted(p for p in Path("standalone/static").rglob("*") if p.is_file())
    if not ui_files or not {
        "care-logo.svg",
        "THIRD_PARTY_NOTICES.txt",
        "care-tokens.css",
        "console.css",
    } <= {s.name for s in static}:
        raise ValueError(
            "Django console templates and styles are required for release."
        )
    with zipfile.ZipFile(wheel) as installed:
        for item in [*ui_files, *static]:
            if installed.read(item.as_posix()) != item.read_bytes():
                raise ValueError(f"The release wheel does not match {item}.")
    for line in Path("dist/SHA256SUMS-agent").read_text().splitlines():
        digest, name = line.split()
        local = Path("dist", name)
        if local.parent != Path("dist") or sha(local) != digest:
            raise ValueError("Gateway artifact checksum mismatch")
        files.append(local)
    subprocess.run(
        [
            "git",
            "archive",
            "--format=zip",
            "--prefix=" + prefix,
            "-o",
            str(release),
            "HEAD",
        ],
        check=True,
    )
    with zipfile.ZipFile(release, "a") as archive:
        for item in files:
            metadata = zipfile.ZipInfo(prefix + item.as_posix(), (1980, 1, 1, 0, 0, 0))
            metadata.external_attr = (
                0o100755 if os.access(item, os.X_OK) else 0o100644
            ) << 16
            archive.writestr(
                metadata, item.read_bytes(), compress_type=zipfile.ZIP_DEFLATED
            )
    with zipfile.ZipFile(release) as archive:
        assert archive.testzip() is None
        for item in files:
            assert archive.read(prefix + item.as_posix()) == item.read_bytes()
    checksum = sha(release) + "  " + release.name
    (DIST / "SHA256SUMS-release").write_text(checksum + "\n")
    print(checksum)


if __name__ == "__main__":
    main()
