#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source deploy/env.sh
python scripts/service.py stop ui api worker terminology
docker compose down --volumes
# LC_STATE and the Compose project are derived from this checkout in env.sh.
[[ "$LC_STATE" == "$LC_ROOT/.demo" && ! -L "$LC_STATE" ]]
rm -rf -- "$LC_STATE"
