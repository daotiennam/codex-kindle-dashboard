#!/bin/sh
# Codex KingCarAuto Kindle dashboard loop.
# Fetches a private-path GitHub Pages image and keeps Wi-Fi enabled.

PC="${PC:-}"
IMG=/mnt/us/dash.png
TMP=/mnt/us/dash.png.tmp
LOG=/mnt/us/codex-dashboard.log
STOP=/mnt/us/dash-loop.stop
PIDFILE=/mnt/us/dash-loop.pid
LOCKDIR=/mnt/us/dash-loop.lock
FBINK=/mnt/us/libkh/bin/fbink
FBINK_FALLBACK=/usr/bin/fbink
EIPS=/usr/sbin/eips
LOW_BATTERY=15
CRITICAL_BATTERY=5
FRAMEWORK_STOPPED=0

log() { echo "[codex-dashboard] $(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"; }

if [ -z "$PC" ]; then
  log "missing dashboard URL (PC)"
  exit 2
fi

if ! mkdir "$LOCKDIR" 2>/dev/null; then
  LOCK_PID=$(cat "$LOCKDIR/pid" 2>/dev/null)
  LOCK_CMD=""
  if [ -n "$LOCK_PID" ] && kill -0 "$LOCK_PID" 2>/dev/null; then
    LOCK_CMD=$(tr '\000' ' ' < "/proc/$LOCK_PID/cmdline" 2>/dev/null)
  fi
  case "$LOCK_CMD" in
    *"/mnt/us/dash-loop.sh"*)
      echo "[codex-dashboard] another loop is active (pid $LOCK_PID)" >> "$LOG"
      exit 0
      ;;
  esac
  rm -f "$LOCKDIR/pid"
  rmdir "$LOCKDIR" 2>/dev/null || true
  if ! mkdir "$LOCKDIR" 2>/dev/null; then
    echo "[codex-dashboard] another instance acquired the lock" >> "$LOG"
    exit 0
  fi
fi
echo $$ > "$LOCKDIR/pid"

if [ -f "$PIDFILE" ]; then
  OLD_PID=$(cat "$PIDFILE" 2>/dev/null)
  OLD_CMD=""
  if [ -n "$OLD_PID" ] && kill -0 "$OLD_PID" 2>/dev/null; then
    OLD_CMD=$(tr '\000' ' ' < "/proc/$OLD_PID/cmdline" 2>/dev/null)
  fi
  case "$OLD_CMD" in
    *"/mnt/us/dash-loop.sh"*) kill "$OLD_PID" 2>/dev/null || true; sleep 1 ;;
  esac
fi
echo $$ > "$PIDFILE"

hide_system_chrome() {
  # Keep Kindle clock/Wi-Fi chrome out of the dashboard's header.
  lipc-set-prop com.lab126.pillow disableEnablePillow disable >/dev/null 2>&1 || true
}

hide_native_statusbar() {
  hide_system_chrome
  /sbin/stop statusbar >/dev/null 2>&1 || true
}

show_battery_percent() {
  LEVEL="$1"
  [ -n "$LEVEL" ] || return 0
  if [ -x "$FBINK" ]; then
    "$FBINK" -x -4 -y 0 "${LEVEL}%" >/dev/null 2>&1 || true
  fi
}

cleanup() {
  lipc-set-prop com.lab126.powerd preventScreenSaver 0 >/dev/null 2>&1 || true
  lipc-set-prop com.lab126.wifid enable 1 >/dev/null 2>&1 || true
  wpa_cli -i wlan0 reassociate >/dev/null 2>&1 || true
  lipc-set-prop com.lab126.pillow disableEnablePillow enable >/dev/null 2>&1 || true
  if [ "$FRAMEWORK_STOPPED" = 1 ] && [ -f "$STOP" ]; then
    /sbin/start framework >> "$LOG" 2>&1 || true
    log "restored Kindle framework after dashboard stop request"
  fi
  /sbin/start statusbar >/dev/null 2>&1 || true
  rm -f "$PIDFILE" "$TMP"
  if [ "$(cat "$LOCKDIR/pid" 2>/dev/null)" = "$$" ]; then
    rm -f "$LOCKDIR/pid"
    rmdir "$LOCKDIR" 2>/dev/null || true
  fi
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
  if [ -x "$FBINK" ] && "$FBINK" -g "file=$IMG" -W GC16 >> "$LOG" 2>&1; then
    hide_native_statusbar
    show_battery_percent "$(battery_level)"
    return 0
  fi
  if [ -x "$FBINK_FALLBACK" ] && "$FBINK_FALLBACK" -g "file=$IMG" -W GC16 >> "$LOG" 2>&1; then
    hide_native_statusbar
    show_battery_percent "$(battery_level)"
    return 0
  fi
  if [ -x "$EIPS" ] && "$EIPS" -f -g "$IMG" >> "$LOG" 2>&1; then
    hide_native_statusbar
    show_battery_percent "$(battery_level)"
    return 0
  fi
  return 1
}

take_over_framework() {
  # The Kindle home UI can repaint over framebuffer images. Keep the native
  # framework stopped while this dashboard-only display mode is active.
  FRAMEWORK_STOPPED=1
  if /sbin/stop framework >> "$LOG" 2>&1; then
    log "stopped Kindle framework for dashboard display"
    sleep 2
  else
    log "WARNING: could not stop Kindle framework; it may repaint the dashboard"
  fi
}

lipc-set-prop com.lab126.powerd preventScreenSaver 1 >/dev/null 2>&1 || true
lipc-set-prop com.lab126.wifid enable 1 >/dev/null 2>&1 || true
wpa_cli -i wlan0 reassociate >/dev/null 2>&1 || true
log "starting; dashboard remains awake, keeps Wi-Fi on, and refreshes every 15 minutes"
rm -f "$STOP"
take_over_framework

# Restore the last saved dashboard before waiting for Wi-Fi after a reboot.
if [ -s "$IMG" ]; then
  hide_native_statusbar
  if display_image; then
    log "displayed cached dashboard at startup"
  else
    log "cached dashboard display command failed"
  fi
fi

while [ ! -f "$STOP" ]; do
  BATTERY=$(battery_level)
  hide_native_statusbar
  show_battery_percent "$BATTERY"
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

  DELAY=900
  log "Wi-Fi remains on; next image check in ${DELAY}s; refreshing the screen-saver veto every 2s"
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

