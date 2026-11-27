#!/bin/sh
# Codex KingCarAuto Kindle dashboard loop.
# Fetches a private-path GitHub Pages image, displays it, disables Wi-Fi,
# and suspends until the next Vietnam-time boundary using the RTC.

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

cleanup() {
  lipc-set-prop com.lab126.powerd preventScreenSaver 0 >/dev/null 2>&1 || true
  wifi_off
  rm -f "$PIDFILE" "$TMP"
}
trap cleanup EXIT INT TERM

battery_level() {
  VALUE=$(lipc-get-prop com.lab126.powerd battLevel 2>/dev/null | tr -cd '0-9')
  case "$VALUE" in ''|*[!0-9]*) VALUE=100;; esac
  echo "$VALUE"
}

next_delay() {
  NOW=$(date -u +%s)
  VN_SECONDS=$(((NOW + 7 * 3600) % 86400))
  if [ "$VN_SECONDS" -ge 28800 ]; then
    REMAINDER=$((VN_SECONDS % 900))
    [ "$REMAINDER" -eq 0 ] && echo 900 || echo $((900 - REMAINDER))
  elif [ "$VN_SECONDS" -lt 14400 ]; then
    echo $((14400 - VN_SECONDS))
  else
    echo $((28800 - VN_SECONDS))
  fi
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
    "$FBINK" -f -x 1 -y 0 "LOW BATTERY ${LEVEL}%" >/dev/null 2>&1 || true
  fi
}

display_image() {
  if [ -x "$FBINK" ]; then
    "$FBINK" -g "file=$IMG" -W GC16 >/dev/null 2>&1
  elif [ -x "$EIPS" ]; then
    "$EIPS" -g "$IMG" >/dev/null 2>&1
  else
    return 1
  fi
}

log "starting; Vietnam-time schedule is 00:00/04:00 and 08:00–23:45 every 15 minutes"
rm -f "$STOP"

while [ ! -f "$STOP" ]; do
  BATTERY=$(battery_level)
  if [ "$BATTERY" -le "$CRITICAL_BATTERY" ]; then
    show_battery_warning "$BATTERY"
  else
    if wifi_on; then
      if curl -fLsS --connect-timeout 20 --max-time 90 "$PC" -o "$TMP" 2>/dev/null && [ -s "$TMP" ]; then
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
  lipc-set-prop com.lab126.powerd preventScreenSaver 0 >/dev/null 2>&1 || true
  DELAY=$(next_delay)
  log "Wi-Fi off; RTC sleep for ${DELAY}s"
  if command -v rtcwake >/dev/null 2>&1; then
    rtcwake -u -m mem -s "$DELAY" >/dev/null 2>&1 || sleep "$DELAY"
  else
    log "rtcwake missing; using regular sleep"
    sleep "$DELAY"
  fi
done

log "stop requested"

