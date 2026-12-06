"""Create the synthetic databases' independent credentials once per checkout."""

import os
import secrets
import sys
from pathlib import Path

state = Path(sys.argv[1])
state.mkdir(mode=0o700, exist_ok=True)
for name in ("app-db", "care-db", "app-secret", "care-secret", "operator-password"):
    path = state / name
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        continue
    with os.fdopen(fd, "w") as f:
        f.write(secrets.token_hex(32) + "\n")
