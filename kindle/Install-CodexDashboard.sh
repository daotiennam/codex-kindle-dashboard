#!/bin/sh
# Run once from the Kindle library after ejecting USB.
BASE=/mnt/us/documents
LOG=/mnt/us/codex-dashboard-install.log
say() { echo "[codex-dashboard-install] $(date) $*" >> "$LOG"; }
fail() { say "ERROR: $*"; exit 1; }
ROOT_RW=0
restore_root_ro() {
  if [ "$ROOT_RW" = 1 ]; then
    if /usr/sbin/mntroot ro >> "$LOG" 2>&1; then
      ROOT_RW=0
      say 'Root filesystem restored to read-only.'
    else
      say 'ERROR: Could not restore root filesystem to read-only.'
    fi
  fi
}
trap restore_root_ro EXIT
[ -x /usr/sbin/mntroot ] || fail 'mntroot utility is missing; cannot safely install Upstart job.'
[ "$(id -u)" = 0 ] || fail 'This Scriptlet must run as root.'
[ -s "$BASE/codex-dashboard.env" ] || fail 'Missing dashboard URL configuration.'
. "$BASE/codex-dashboard.env"
case "${PC:-}" in https://*/*/dash.png) ;; *) fail 'PC URL is missing or invalid.';; esac
cp "$BASE/dash-loop.sh" /mnt/us/dash-loop.sh || fail 'Could not install loop.'
cp "$BASE/dash-autostart.sh" /mnt/us/dash-autostart.sh || fail 'Could not install launcher.'
cp "$BASE/codex-dashboard.env" /mnt/us/dash-autostart.env || fail 'Could not install URL.'
if [ -s "$BASE/dashboard-initial.png" ]; then cp "$BASE/dashboard-initial.png" /mnt/us/dash.png || fail 'Could not install initial dashboard image.'; fi
chmod 755 /mnt/us/dash-loop.sh /mnt/us/dash-autostart.sh
rm -f /mnt/us/dash-loop.stop /mnt/us/dash-autostart.disabled
sync
say 'Remounting root filesystem read-write for Upstart job installation.'
/usr/sbin/mntroot rw >> "$LOG" 2>&1 || fail 'Could not remount root filesystem read-write.'
ROOT_RW=1
mkdir -p /etc/upstart || fail 'Could not create /etc/upstart.'
cp "$BASE/kindle-dashboard.conf" /etc/upstart/codex-dashboard.conf || fail 'Could not install Upstart job; check root remount and /etc/upstart permissions.'
sync
restore_root_ro
if /sbin/initctl reload-configuration >> "$LOG" 2>&1; then
  say 'Upstart configuration reloaded.'
else
  say 'WARNING: Upstart did not reply to reload; the installed job will be read at boot.'
fi
if /sbin/initctl start codex-dashboard >> "$LOG" 2>&1; then
  say 'Dashboard start requested through Upstart.'
else
  say 'WARNING: Upstart did not start the job; launching dashboard directly now.'
  if command -v nohup >/dev/null 2>&1; then
    nohup /bin/sh /mnt/us/dash-autostart.sh >> /mnt/us/dash-autostart.log 2>&1 </dev/null &
  else
    /bin/sh /mnt/us/dash-autostart.sh >> /mnt/us/dash-autostart.log 2>&1 </dev/null &
  fi
fi
sleep 5
pgrep -f '/mnt/us/dash-loop.sh' >/dev/null 2>&1 && say 'Dashboard loop running.' || fail 'Dashboard did not start; check codex-dashboard.log and dash-autostart.log.'

