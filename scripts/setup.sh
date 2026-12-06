#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source deploy/versions.env
source deploy/env.sh
bash scripts/checkout-pin.sh care "$CARE_SRC" "$CARE_SHA"
bash scripts/checkout-pin.sh care_fe "$CARE_FE_SRC" "$CARE_FE_SHA"
uv venv --allow-existing -p 3.13.5 .venv
python3 scripts/care_requirements.py "$CARE_SRC/Pipfile.lock" > "$LC_STATE/requirements.txt"
uv pip install -p .venv/bin/python -r "$LC_STATE/requirements.txt"
uv pip install -p .venv/bin/python --no-deps -e .
docker compose up -d --wait
python "$CARE_SRC/manage.py" migrate --noinput
python "$CARE_SRC/manage.py" sync_permissions_roles
