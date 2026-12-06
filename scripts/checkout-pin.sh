#!/usr/bin/env bash
set -euo pipefail
repository=$1 destination=$2 revision=$3
if [[ ! -d "$destination/.git" ]]; then
    mkdir -p "$destination"
    git -C "$destination" init -q
    git -C "$destination" remote add origin "https://github.com/ohcnetwork/$repository.git"
    git -C "$destination" fetch --depth=1 origin "$revision"
    git -C "$destination" checkout -q --detach "$revision"
fi
[[ "$(git -C "$destination" rev-parse HEAD)" == "$revision" ]] || { echo "Revision mismatch at $destination" >&2; exit 1; }
