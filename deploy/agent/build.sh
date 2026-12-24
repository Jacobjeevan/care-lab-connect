#!/bin/sh
set -eu
root=$(CDPATH='' cd -- "$(dirname "$0")/../.." && pwd)
cd "$root/agent"
GO_BIN=${GO_BIN:-go}
version=$("$GO_BIN" version)
case "$version" in *' go1.25.5 '*) ;; *) echo "Go 1.25.5 is required" >&2; exit 1;; esac
release=$(cat "$root/deploy/updates/VERSION")
mkdir -p "$root/dist"
for target in linux windows; do
  suffix=""
  if [ "$target" = windows ]; then suffix=".exe"; fi
  CGO_ENABLED=0 GOOS="$target" GOARCH=amd64 "$GO_BIN" build -ldflags "-X main.releaseVersion=$release" -mod=readonly -trimpath -buildvcs=false -o "$root/dist/labconnect-agent-$target-amd64$suffix" .
done
CGO_ENABLED=0 GOOS=windows GOARCH=amd64 "$GO_BIN" build -ldflags -H=windowsgui -mod=readonly -trimpath -buildvcs=false -o "$root/dist/labconnect-tray.exe" ./tray
python3 "$root/deploy/agent/package_agent.py" "$GO_BIN"
(cd "$root/dist" && sha256sum labconnect-agent-linux-amd64 labconnect-agent-windows-amd64.exe labconnect-agent-linux-amd64.zip labconnect-agent-windows-amd64.zip > SHA256SUMS-agent)
