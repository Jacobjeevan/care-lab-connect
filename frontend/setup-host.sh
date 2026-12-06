#!/usr/bin/env bash
set -euo pipefail
frontend=$(cd "$(dirname "$0")" && pwd)
upstream=${CARE_FE_DIR:-${CARE_FE_SRC:-${LC_UPSTREAM:-"$frontend/../../upstream"}/care_fe}}
pin=ce84840af1d125808d0f202285c530648d00da0b
if [[ ! -d "$upstream/.git" ]]; then
  mkdir -p "$(dirname "$upstream")"
  git init "$upstream"
  git -C "$upstream" fetch --depth 1 https://github.com/ohcnetwork/care_fe.git "$pin"
  git -C "$upstream" checkout --detach FETCH_HEAD
fi
[[ "$(git -C "$upstream" rev-parse HEAD)" = "$pin" ]] || { echo "Unexpected CARE frontend revision at $upstream" >&2; exit 1; }
(cd "$frontend" && npm ci --no-fund --no-audit && npm run build:federated)
(cd "$upstream" && npm ci --no-fund --no-audit && REACT_CARE_API_URL= REACT_ENABLED_APPS='ohcnetwork/labconnect@/plugs/labconnect/assets/remoteEntry.js' REACT_RECAPTCHA_SITE_KEY= npm run build)
