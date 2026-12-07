"""Privileged portion of the native update smoke, run only on the disposable CI VM."""

import sys
import tempfile
from pathlib import Path

from deploy.updates import gateway


def exercise(candidate, broken, parent):
    # This runs as root on Linux. Also remove the private test state as root.
    with tempfile.TemporaryDirectory(dir=parent) as directory:
        verify_transaction(candidate, broken, Path(directory))


def verify_transaction(candidate, broken, state):
    installed = gateway._installed()
    next_version = gateway._version(candidate)
    broken_version = gateway._version(broken)
    assert next_version != gateway.installed_version({})
    gateway.apply(candidate, next_version, {}, state)
    assert installed.read_bytes() == candidate.read_bytes()
    try:
        gateway.apply(broken, broken_version, {}, state)
    except RuntimeError as exc:
        if "the original executable was restored" not in str(exc):
            raise
    else:
        raise AssertionError(
            "A binary that cannot start a service passed health verification"
        )
    assert installed.read_bytes() == candidate.read_bytes()
    assert gateway.installed_version({}) == next_version
    assert not (state / gateway.PENDING).exists()


if __name__ == "__main__":
    exercise(*(Path(arg).resolve() for arg in sys.argv[1:]))
