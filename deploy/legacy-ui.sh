#!/usr/bin/env bash
# Run only for the optional archived CARE extension.
set -euo pipefail
pin=10ac763a04de52792e78affa689b4b9f64a528bd
source_repo=${LABCONNECT_LEGACY_SOURCE:-"$LC_ROOT"}
if ! git -C "$source_repo" cat-file -e "$pin^{commit}" 2>/dev/null; then
    echo "The embedded extension requires historical commit $pin. Set LABCONNECT_LEGACY_SOURCE to a trusted local Git checkout containing it." >&2
    exit 1
fi
destination="$LC_STATE/archived-ui"
mkdir -p "$destination"
git -C "$source_repo" archive "$pin" frontend profiles | tar -x -C "$destination"
if [[ ! -e "$destination/evidence" ]]; then
    ln -s "$LC_ROOT/evidence" "$destination/evidence"
fi
