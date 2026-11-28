#!/bin/sh
# Codex KingCarAuto Kindle dashboard loop.
# Fetches a private-path GitHub Pages image, displays it, disables Wi-Fi,
# and waits without suspending the Kindle until the next update.

PC="${PC:-}"
IMG=/mnt/us/dash.png
TMP=/mnt/us/dash.png.tmp
LOG=/mnt/us/codex-dashboard.log
STOP=/mnt/us/dash-loop.stop
PIDFILE=/mnt/us/dash-loop.pid
FBINK=/usr/bin/fbink
EIPS=/usr/sbin/eips
LOW_BATTERY=15
CRITICAL_BATTERY=5

log() { echo "[codex-dashboard] $(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"; }

if [ -z "$PC" ]; then
  log "missing dashboard URL (PC)"
  exit 2
fi

if [ -f "$PIDFILE" ]; then
  OLD_PID=$(cat "$PIDFILE" 2>/dev/null)
  if [ -n "$OLD_PID" ] && kill -0 "$OLD_PID" 2>/dev/null; then
    kill "$OLD_PID" 2>/dev/null
    sleep 1
  fi
fi
echo $$ > "$PIDFILE"

wifi_off() {
  lipc-set-prop com.lab126.wifid enable 0 >/dev/null 2>&1 || true
}

hide_system_chrome() {
  # Disable Kindle's status-bar updates and stop the bar service so its clock
  # and Wi-Fi symbols cannot paint over the dashboard after a refresh.
  lipc-set-prop com.lab126.pillow disableEnablePillow disable >/dev/null 2>&1 || true
  /sbin/stop statusbar >/dev/null 2>&1 || true
}

cleanup() {
  lipc-set-prop com.lab126.powerd preventScreenSaver 0 >/dev/null 2>&1 || true
  wifi_off
  lipc-set-prop com.lab126.pillow disableEnablePillow enable >/dev/null 2>&1 || true
  /sbin/start statusbar >/dev/null 2>&1 || true
  rm -f "$PIDFILE" "$TMP"
}
trap cleanup EXIT INT TERM

battery_level() {
  VALUE=$(lipc-get-prop com.lab126.powerd battLevel 2>/dev/null | tr -cd '0-9')
  case "$VALUE" in ''|*[!0-9]*) VALUE=100;; esac
  echo "$VALUE"
}

wifi_on() {
  lipc-set-prop com.lab126.wifid enable 1 >/dev/null 2>&1 || true
  wpa_cli -i wlan0 reassociate >/dev/null 2>&1 || true
  tries=0
  while [ "$tries" -lt 30 ]; do
    STATE=$(lipc-get-prop com.lab126.wifid cmState 2>/dev/null)
    [ "$STATE" = CONNECTED ] && return 0
    sleep 2
    tries=$((tries + 1))
  done
  return 1
}

show_battery_warning() {
  LEVEL="$1"
  [ "$LEVEL" -lt "$LOW_BATTERY" ] || return 0
  log "LOW BATTERY ${LEVEL}%"
  if [ -x "$FBINK" ]; then
    "$FBINK" -f -x -16 -y -3 "LOW BATTERY ${LEVEL}%" >/dev/null 2>&1 || true
  fi
}

display_image() {
  # Suppress Kindle clock/Wi-Fi overlays; place the live battery in the
  # upper-right corner, matching the dashboard reference.
  hide_system_chrome
  if [ -x "$FBINK" ]; then
    "$FBINK" -g "file=$IMG" -W GC16 >/dev/null 2>&1 || return 1
    LEVEL=$(battery_level)
    "$FBINK" -f -x -6 -y 2 "${LEVEL}%" >/dev/null 2>&1 || return 1
    hide_system_chrome
    return 0
  elif [ -x "$EIPS" ]; then
    "$EIPS" -g "$IMG" >/dev/null 2>&1
  else
    return 1
  fi
}

lipc-set-prop com.lab126.powerd preventScreenSaver 1 >/dev/null 2>&1 || true
log "starting; dashboard remains awake and refreshes every 15 minutes"
rm -f "$STOP"

while [ ! -f "$STOP" ]; do
  BATTERY=$(battery_level)
  if [ "$BATTERY" -le "$CRITICAL_BATTERY" ]; then
    show_battery_warning "$BATTERY"
  else
    if wifi_on; then
      SEP='?'
      case "$PC" in *\?*) SEP='&';; esac
      REQUEST_URL="${PC}${SEP}refresh=$(date +%s)"
      if curl -fLsS -H 'Cache-Control: no-cache' --connect-timeout 20 --max-time 90 "$REQUEST_URL" -o "$TMP" 2>/dev/null && [ -s "$TMP" ]; then
        mv "$TMP" "$IMG"
        if display_image; then
          log "image updated; battery=${BATTERY}%"
        else
          log "display command failed"
        fi
      else
        rm -f "$TMP"
        log "image download failed"
      fi
    else
      log "Wi-Fi did not connect"
    fi
    show_battery_warning "$BATTERY"
  fi

  wifi_off
  DELAY=900
  log "Wi-Fi off; next image check in ${DELAY}s; refreshing the screen-saver veto every 2s"
  REMAINING="$DELAY"
  while [ "$REMAINING" -gt 0 ] && [ ! -f "$STOP" ]; do
    # On some Kindle firmware this LIPC property only vetoes the next idle
    # transition, so reassert it while waiting instead of sleeping through it.
    lipc-set-prop com.lab126.powerd preventScreenSaver 1 >/dev/null 2>&1 || true
    hide_system_chrome
    STEP=2
    [ "$REMAINING" -lt "$STEP" ] && STEP="$REMAINING"
    sleep "$STEP"
    REMAINING=$((REMAINING - STEP))
  done
done

log "stop requested"
