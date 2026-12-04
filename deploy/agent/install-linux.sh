#!/bin/sh
# Root installation for a Debian-family systemd workstation.
set -eu
if [ "$#" -lt 3 ] || [ "$#" -gt 4 ]; then
    echo "usage: install-linux.sh BINARY HTTPS_EDGE_URL ENROLLMENT_FILE [CA_PEM]" >&2
    exit 2
fi
unit_dir=$(CDPATH='' cd -- "$(dirname "$0")" && pwd)
umask 077
if ! id care-labconnect >/dev/null 2>&1; then
    useradd --system --user-group --home-dir /var/lib/care-labconnect --shell /usr/sbin/nologin care-labconnect
fi
install -d -m 0755 /usr/local/libexec
install -d -m 0750 -o root -g care-labconnect /etc/care-labconnect
install -d -m 0700 -o care-labconnect -g care-labconnect /var/lib/care-labconnect
install -m 0755 "$1" /usr/local/libexec/labconnect-agent
install -o root -g care-labconnect -m 0640 "$3" /etc/care-labconnect/enrollment
ca=""
if [ "$#" -eq 4 ]; then
    ca=/etc/care-labconnect/ca.pem
    install -o root -g care-labconnect -m 0640 "$4" "$ca"
fi
python3 - "$2" "$ca" <<'PY' > /etc/care-labconnect/agent.json
import json, sys
print(json.dumps({
    "server": sys.argv[1],
    "state_dir": "/var/lib/care-labconnect",
    "credential_file": "/etc/care-labconnect/enrollment",
    "ca_file": sys.argv[2],
}))
PY
chown root:care-labconnect /etc/care-labconnect/agent.json
chmod 0640 /etc/care-labconnect/agent.json
install -m 0644 "$unit_dir/care-labconnect.service" /etc/systemd/system/care-labconnect.service
systemctl daemon-reload
systemctl enable --now care-labconnect.service
