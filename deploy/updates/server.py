"""Update an existing production Compose project without applying database migrations."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
from pathlib import Path
from typing import NamedTuple

REPOSITORY = "care-labconnect-server"
JOURNAL = "server-transaction.json"
MARKER = b"# Lab Connect updater: selected server release\n"
SELECTOR = b"LABCONNECT_SERVER_IMAGE="
VERSION_PROBE = (
    "from importlib.metadata import version; print(version('care-labconnect'))"
)
HEALTH_PROBE = """
import http.client, json
from django.conf import settings
host = next((name for name in settings.ALLOWED_HOSTS if name and name != '*'), 'localhost')
if host.startswith('.'):
    host = 'health' + host
conn = http.client.HTTPConnection('127.0.0.1', 8000, timeout=4)
conn.request('GET', '/health/', headers={'Host': host, 'X-Forwarded-Proto': 'https'})
response = conn.getresponse()
assert response.status == 200 and json.loads(response.read()) == {
    'service': 'care-lab-connect', 'mode': 'standalone'}
"""


def _sync_dir(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _replace(path, content, preserve=False):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
        temp = Path(output.name)
        try:
            output.write(content)
            output.flush()
            if preserve:
                old = path.stat()
                if (old.st_uid, old.st_gid) != (os.geteuid(), os.getegid()):
                    os.fchown(output.fileno(), old.st_uid, old.st_gid)
                shutil.copystat(path, temp)
                os.utime(temp)
            os.fsync(output.fileno())
            os.replace(temp, path)
            _sync_dir(path.parent)
        finally:
            temp.unlink(missing_ok=True)


def _select(path, image):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_./:@-]*", image):
        raise RuntimeError("Invalid server image selector")
    data = path.read_bytes()
    # Keep private dotenv contents (including comments, quotes and multiline values)
    # byte-for-byte. Compose uses the final assignment. Only replace our own trailer.
    trailer = re.escape(MARKER + SELECTOR) + rb"[a-zA-Z0-9_./:@-]+\n\Z"
    prefix = re.sub(trailer, b"", data)
    if prefix and not prefix.endswith(b"\n"):
        prefix += b"\n"
    selected = prefix + MARKER + SELECTOR + image.encode("ascii") + b"\n"
    if selected != data:
        _replace(path, selected, preserve=True)


def _check_archive(artifact, tag):
    # Reject unexpected or extra release tags before docker load can replace an
    # unrelated local image. Authenticate the download in the calling runner.
    entries = []
    try:
        with tarfile.open(artifact, "r|gz") as archive:
            for member in archive:
                if member.name.removeprefix("./") != "manifest.json":
                    continue
                if not member.isfile() or member.size > 1024 * 1024:
                    raise RuntimeError("Invalid Docker save manifest")
                stream = archive.extractfile(member)
                if stream is None:
                    raise RuntimeError("Missing Docker save manifest")
                entries.append(json.load(stream))
    except (tarfile.TarError, OSError, UnicodeError, json.JSONDecodeError):
        raise RuntimeError("Cannot read the Docker save archive manifest") from None
    if len(entries) != 1 or not isinstance(entries[0], list) or len(entries[0]) != 1:
        raise RuntimeError("Expected a single release image in the Docker save archive")
    entry = entries[0][0]
    if not isinstance(entry, dict) or entry.get("RepoTags") != [tag]:
        raise RuntimeError(
            "Release archive does not contain exactly the expected image tag"
        )
    config_name = entry.get("Config", "")
    if not isinstance(config_name, str):
        raise RuntimeError("Invalid image configuration digest in the release manifest")
    digest = re.fullmatch(
        r"(?:blobs/sha256/([a-f0-9]{64})|([a-f0-9]{64})\.json)", config_name
    )
    if not digest:
        raise RuntimeError(
            "Docker save manifest is missing its image configuration digest"
        )
    return "sha256:" + (digest[1] or digest[2])


def _path(config, key):
    value = config.get(key)
    if not isinstance(value, (str, Path)):
        raise RuntimeError(
            f"Set {key} to the absolute path of the existing production file"
        )
    path = Path(value)
    if not path.is_absolute() or not path.is_file():
        raise RuntimeError(
            f"Set {key} to the absolute path of the existing production file"
        )
    return path.resolve()


class Container(NamedTuple):
    image_id: str
    image_ref: str
    status: str
    restart_count: str
    started_at: str


class Stack:
    def __init__(self, config):
        self.compose_file = _path(config, "compose_file")
        self.env_file = _path(config, "env_file")
        self.timeout = int(config.get("health_timeout", 90))
        if not 1 <= self.timeout <= 900:
            raise RuntimeError("health_timeout must be between 1 and 900 seconds")
        self.base = [
            "compose",
            "--env-file",
            str(self.env_file),
            "-f",
            str(self.compose_file),
        ]
        if project := config.get("project_name"):
            self.base.extend(["--project-name", project])
        self.project = self.model()["name"]

    def docker(self, *args, selector=None, timeout=180):
        # Host shell variables must not override this project's private configuration.
        keep = {"PATH", "HOME", "XDG_CONFIG_HOME", "XDG_RUNTIME_DIR", "SSH_AUTH_SOCK"}
        env = {
            k: v for k, v in os.environ.items() if k in keep or k.startswith("DOCKER_")
        }
        env["LABCONNECT_ENV_FILE"] = str(self.env_file)
        if selector:
            env["LABCONNECT_SERVER_IMAGE"] = selector
        try:
            run = subprocess.run(
                ["docker", *args],
                env=env,
                cwd=self.compose_file.parent,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                timeout=timeout,
                check=True,
            )
        except (subprocess.SubprocessError, OSError):
            # Compose diagnostics and expanded config can contain private env values.
            raise RuntimeError(
                "Docker command failed while managing the existing server project"
            ) from None
        return run.stdout.decode("utf-8").strip()

    def compose(self, *args, **options):
        return self.docker(*self.base, *args, **options)

    def model(self, image=None):
        return json.loads(
            self.compose(
                "config", "--format", "json", "--no-env-resolution", selector=image
            )
        )

    def check_selector(self, image, override=False):
        model = self.model(image if override else None)
        if model["name"] != self.project or any(
            model["services"][name].get("image") != image
            for name in ("web", "worker", "migrate")
        ):
            raise RuntimeError(
                "The installed Compose file must select LABCONNECT_SERVER_IMAGE for web, "
                "worker and migrate. Install the release Compose template in the existing project."
            )

    def check_configured_release(self, current):
        self.check_selector(f"{REPOSITORY}:selector-check", override=True)
        services = self.model()["services"]
        refs = {services[name]["image"] for name in ("web", "worker", "migrate")}
        if refs != {current.image_ref}:
            raise RuntimeError(
                "Set LABCONNECT_SERVER_IMAGE in the private environment file to the image "
                "of the currently running server before enabling unattended updates."
            )

    def container(self, service):
        ids = self.compose("ps", "--all", "--quiet", service).splitlines()
        if len(ids) != 1:
            raise RuntimeError(
                f"Expected one existing {service} in the configured server project"
            )
        fields = self.docker(
            "inspect",
            "--format",
            "{{.Image}}\n{{.Config.Image}}\n{{.State.Status}}\n{{.RestartCount}}\n{{.State.StartedAt}}\n"
            '{{index .Config.Labels "com.docker.compose.project"}}\n'
            '{{index .Config.Labels "com.docker.compose.project.config_files"}}\n'
            '{{index .Config.Labels "com.docker.compose.project.environment_file"}}',
            ids[0],
        ).splitlines()
        if (
            len(fields) != 8
            or fields[5] != self.project
            or fields[6] != str(self.compose_file)
            or fields[7] != str(self.env_file)
        ):
            raise RuntimeError(
                "Compose project, configuration or environment file differs from the running installation"
            )
        return Container(*fields[:5])

    def installed(self):
        images = [self.container(service) for service in ("web", "worker")]
        if images[0].image_id != images[1].image_id or any(
            container.status != "running" for container in images
        ):
            raise RuntimeError(
                "The web and worker must run the same image before updating"
            )
        versions = {
            self.compose("exec", "-T", service, "python", "-c", VERSION_PROBE)
            for service in ("web", "worker")
        }
        if len(versions) != 1:
            raise RuntimeError("Installed server components report different versions")
        return versions.pop(), images[0]

    def start(self, image_id):
        self.compose(
            "up", "-d", "--no-deps", "--no-build", "--pull", "never", "web", "worker"
        )
        end = time.monotonic() + self.timeout
        previous = None
        while time.monotonic() < end:
            try:
                states = [self.container(service) for service in ("web", "worker")]
                if all(
                    info.image_id == image_id and info.status == "running"
                    for info in states
                ):
                    self.compose(
                        "exec", "-T", "web", "python", "-c", HEALTH_PROBE, timeout=10
                    )
                    if previous == states:
                        return
                    previous = states
                else:
                    previous = None
            except RuntimeError:
                previous = None
            time.sleep(1)
        raise RuntimeError("The server did not pass the HTTP health and worker checks")


def validate_config(config: dict) -> None:
    """Reject a static Compose template at initial scheduler setup."""
    stack = Stack(config)
    stack.check_configured_release(stack.container("web"))


def installed_version(config: dict) -> str:
    return Stack(config).installed()[0]


def recover(config: dict, state_dir: Path) -> None:
    journal = state_dir / JOURNAL
    if not journal.exists():
        return
    transaction = json.loads(journal.read_bytes())
    stack = Stack(config)
    if [stack.project, str(stack.compose_file), str(stack.env_file)] != transaction[
        "site"
    ]:
        raise RuntimeError(
            "Interrupted server update belongs to a different Compose installation"
        )
    if stack.container("db").status != "running":
        raise RuntimeError(
            "The configured project's database must be running for recovery"
        )
    old_id = transaction["old_id"]
    anchor = transaction["anchor"]
    if stack.docker("image", "inspect", "-f", "{{.Id}}", anchor) != old_id:
        raise RuntimeError("The recorded rollback image is unavailable")
    previous = transaction["old_ref"]
    try:
        usable = stack.docker("image", "inspect", "-f", "{{.Id}}", previous) == old_id
    except RuntimeError:
        usable = False
    _select(stack.env_file, previous if usable else anchor)
    stack.check_selector(previous if usable else anchor)
    stack.start(old_id)
    journal.unlink()
    _sync_dir(state_dir)


def apply(artifact: Path, version: str, config: dict, state_dir: Path) -> None:
    """Install an authenticated release under the caller's exclusive lock."""
    recover(config, state_dir)
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise RuntimeError("Expected a numeric server release version")
    tag = f"{REPOSITORY}:{version}"
    stack = Stack(config)
    _, current = stack.installed()
    stack.check_configured_release(current)
    if stack.container("db").status != "running":
        raise RuntimeError(
            "The existing project database must be running for an update"
        )

    expected_id = _check_archive(artifact, tag)
    existing_id = stack.docker(
        "image", "ls", "--no-trunc", "--quiet", "--filter", f"reference={tag}"
    )
    if existing_id and existing_id != expected_id:
        raise RuntimeError(
            "The release tag already names a different local image. Resolve this before updating."
        )
    if not existing_id:
        stack.docker("image", "load", "--input", str(artifact.resolve()), timeout=900)
    new_id = stack.docker("image", "inspect", "-f", "{{.Id}}", tag)
    if new_id != expected_id:
        raise RuntimeError("Loaded image identity differs from the release manifest")
    run = ["run", "--rm", "--no-deps", "--pull", "never", "-T", "migrate"]
    if stack.compose(*run, "python", "-c", VERSION_PROBE, selector=tag) != version:
        raise RuntimeError(
            "Release image package version differs from the requested release"
        )
    try:
        # migrate --check exits nonzero if any migration is pending and applies none.
        stack.compose(
            *run, "labconnect-server", "migrate", "--check", "--noinput", selector=tag
        )
    except RuntimeError:
        raise RuntimeError(
            "Migration preflight failed. Check database connectivity and use a planned "
            "upgrade for releases with pending migrations. The installed services are still running."
        ) from None

    if stack.installed()[1] != current:
        raise RuntimeError(
            "Installed services changed during preflight. Retry the update."
        )
    project_key = hashlib.sha256(
        f"{stack.project}:{stack.compose_file}".encode()
    ).hexdigest()[:24]
    anchor = f"{REPOSITORY}:rollback-{project_key}"
    stack.docker("image", "tag", current.image_id, anchor)
    journal = state_dir / JOURNAL
    transaction = {
        "site": [stack.project, str(stack.compose_file), str(stack.env_file)],
        "old_id": current.image_id,
        "old_ref": current.image_ref,
        "anchor": anchor,
    }
    _replace(journal, json.dumps(transaction).encode())
    try:
        stack.compose("stop", "--timeout", "60", "web", "worker")
        _select(stack.env_file, tag)
        stack.check_selector(tag)
        stack.start(new_id)
    except Exception as exc:
        try:
            recover(config, state_dir)
        except Exception:
            raise RuntimeError(
                "Server update and recovery failed. Retained the rollback journal for retry."
            ) from None
        raise RuntimeError(
            "Server update failed. Restored the previous web and worker image."
        ) from exc
    journal.unlink()
    _sync_dir(state_dir)
