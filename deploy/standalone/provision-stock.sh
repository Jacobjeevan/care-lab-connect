#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/demo-env.sh"
cd "$LC_ROOT"
source deploy/versions.env
bash scripts/checkout-pin.sh care "$CARE_SRC" "$CARE_SHA"
bash scripts/checkout-pin.sh care_fe "$CARE_FE_SRC" "$CARE_FE_SHA"
lc_compose up -d --wait stockdb stockredis
uv venv --allow-existing -p 3.13.5 "$LC_STATE/care-venv"
uv run --no-project -p 3.13.5 python scripts/care_requirements.py "$CARE_SRC/Pipfile.lock" > "$LC_STATE/care-requirements.txt"
uv pip install -p "$LC_STATE/care-venv/bin/python" -r "$LC_STATE/care-requirements.txt"
stock_env
python "$CARE_SRC/manage.py" migrate --noinput
python "$CARE_SRC/manage.py" sync_permissions_roles
