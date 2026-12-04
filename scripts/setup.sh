#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source deploy/versions.env
source deploy/env.sh
checkout() {
    local repository=$1 destination=$2 revision=$3
    if [[ ! -d "$destination/.git" ]]; then
        mkdir -p "$destination"
        git -C "$destination" init -q
        git -C "$destination" remote add origin "https://github.com/ohcnetwork/$repository.git"
        git -C "$destination" fetch --depth=1 origin "$revision"
        git -C "$destination" checkout -q --detach "$revision"
    fi
    if [[ "$(git -C "$destination" rev-parse HEAD)" != "$revision" ]]; then
        echo "Revision mismatch for $destination. Choose a separate directory with LC_UPSTREAM." >&2
        exit 1
    fi
}
checkout care "$CARE_SRC" "$CARE_SHA"
checkout care_fe "$CARE_FE_SRC" "$CARE_FE_SHA"
uv venv --allow-existing -p 3.13.5 .venv
python3 scripts/care_requirements.py "$CARE_SRC/Pipfile.lock" > "$LC_STATE/requirements.txt"
uv pip install -p .venv/bin/python -r "$LC_STATE/requirements.txt"
uv pip install -p .venv/bin/python --no-deps -e .
docker compose up -d --wait
python "$CARE_SRC/manage.py" migrate --noinput
python "$CARE_SRC/manage.py" sync_permissions_roles
