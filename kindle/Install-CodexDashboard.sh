#!/bin/sh
# Run once from the Kindle library after ejecting USB.
BASE=/mnt/us/documents
LOG=/mnt/us/codex-dashboard-install.log
say() { echo "[codex-dashboard-install] $(date) $*" >> "$LOG"; }
fail() { say "ERROR: $*"; exit 1; }
[ "$(id -u)" = 0 ] || fail 'This Scriptlet must run as root.'
[ -s "$BASE/codex-dashboard.env" ] || fail 'Missing dashboard URL configuration.'
. "$BASE/codex-dashboard.env"
case "${PC:-}" in https://*/*/dash.png) ;; *) fail 'PC URL is missing or invalid.';; esac
cp "$BASE/dash-loop.sh" /mnt/us/dash-loop.sh || fail 'Could not install loop.'
cp "$BASE/dash-autostart.sh" /mnt/us/dash-autostart.sh || fail 'Could not install launcher.'
mkdir -p /etc/upstart || fail 'Could not access Upstart job directory.'
cp "$BASE/kindle-dashboard.conf" /etc/upstart/codex-dashboard.conf || fail 'Could not install Upstart job.'
cp "$BASE/codex-dashboard.env" /mnt/us/dash-autostart.env || fail 'Could not install URL.'
if [ -s "$BASE/dashboard-initial.png" ]; then cp "$BASE/dashboard-initial.png" /mnt/us/dash.png || fail 'Could not install initial dashboard image.'; fi
chmod 755 /mnt/us/dash-loop.sh /mnt/us/dash-autostart.sh
rm -f /mnt/us/dash-loop.stop /mnt/us/dash-autostart.disabled
sync
/sbin/initctl reload-configuration >/dev/null 2>&1 || true
/sbin/initctl start codex-dashboard >/dev/null 2>&1 || true
sleep 5
pgrep -f '/mnt/us/dash-loop.sh' >/dev/null 2>&1 && say 'Dashboard loop running.' || say 'Check codex-dashboard.log and dash-autostart.log.'
