#!/bin/sh
# Install a daily systemd check with catch-up after workstation downtime.
set -eu
umask 077
usage() {
    echo "usage: enable-linux.sh gateway|server [--token-file FILE] [--compose-file FILE --env-file FILE [--project-name NAME]] | gateway|server --disable" >&2
    exit 2
}
[ "$#" -ge 1 ] || usage
component=$1
shift
case "$component" in gateway|server) ;; *) usage ;; esac
[ "$(id -u)" = 0 ] || { echo 'Run this installer as root.' >&2; exit 1; }
private=/etc/care-labconnect/updates
state=/var/lib/care-labconnect-updates
units=/etc/systemd/system
unit=care-labconnect-update-$component
private_dir() {
    if [ -L "$1" ] || { [ -e "$1" ] && [ "$(stat -c %u "$1")" -ne 0 ]; }; then
        echo 'Update installation requires an administrator-owned directory.' >&2
        exit 1
    fi
    install -d -m 0700 "$1"
}
if [ ! -d /etc/care-labconnect ]; then
    install -d -m 0755 /etc/care-labconnect
fi
private_dir "$private"
exec 9>"$private/.schedule.lock"
flock -x 9
if [ "${1:-}" = --disable ]; then
    [ "$#" -eq 1 ] || usage
    if [ -f "$units/$unit.timer" ]; then systemctl disable --now "$unit.timer"; fi
    echo "Daily $component updates disabled. Installed configuration and state are retained."
    exit 0
fi
private_dir "$state"
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
runner=$(/usr/bin/python3 -E -s -B "$here/setup_schedule.py" "$component" "$@" --private "$private" --state "$state")
case "$runner" in "$private"/helpers/*/update.py) ;; *) echo 'Invalid installed update path.' >&2; exit 1 ;; esac
write_unit() {
    target=$units/$1
    staged=$(mktemp "$units/.$1.XXXXXX")
    trap 'rm -f -- "$staged"' EXIT
    cat > "$staged"
    chmod 0644 "$staged"
    mv -f -- "$staged" "$target"
    trap - EXIT
}
write_unit "$unit.service" <<EOF
[Unit]
Description=Check and apply CARE Lab Connect $component patch releases
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -E -s -B $runner --config $private/$component.json
UMask=0077
PrivateTmp=yes
EOF
write_unit "$unit.timer" <<EOF
[Unit]
Description=Daily CARE Lab Connect $component patch update

[Timer]
OnCalendar=*-*-* 03:15:00
RandomizedDelaySec=30min
Persistent=true

[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl enable --now "$unit.timer"
echo "Daily $component updates enabled. Check the schedule with systemctl list-timers $unit.timer."
