# Codex KingCarAuto — Kindle Dashboard

Automatic flow: Windows Codex usage collector → Google Apps Script → GitHub Actions → GitHub Pages → Kindle.

## Deployed services

- Public repository: https://github.com/daotiennam/codex-kindle-dashboard
- Google Apps Script project: **Codex KingCarAuto - Kindle Bridge**
- Apps Script Web App URL: `https://script.google.com/macros/s/AKfycbwJkP0qOVfJC-77t3CQT0dMA5t6OuoK-gjpiLU7ssTfj4_ZL_Irlmnx7V-bXK6b866R/exec`
- GitHub Actions secrets are configured for the Apps Script URL, read token, and secret Pages path. Values are not committed.
- Pages is built by [.github/workflows/dashboard.yml](.github/workflows/dashboard.yml).

The Apps Script runs as its owner and requires `?token=` for every read. `doPost` saves both the raw Codex usage body and the parsed data. `doGet` returns Calendar events today and tomorrow, unfinished Google Tasks, and Codex usage.

## Windows collector

The Task Scheduler task **Codex Kindle Usage Bridge** posts Codex telemetry every 10 minutes. The collector reads only `token_count` rate-limit events from `~/.codex/sessions` and `~/.codex/archived_sessions`; it does not use the Kindle Dashboard app, read Codex login credentials, or send conversation text. The Apps Script ingest token is stored in a Windows DPAPI-protected file under `%LOCALAPPDATA%\CodexKindle`, outside this repository.

Codex writes fresh rate-limit data when it emits a `token_count` event. Until then, the dashboard retains the last snapshot. Keep the Windows machine on so the scheduled collector can post new events.

## Dashboard renderer and GitHub Pages

[render.py](render.py) fetches the private Apps Script JSON, renders a grayscale dashboard, and writes `dash.png`. The actual connected Kindle reports a 1072 × 1448 framebuffer, so that is the published image size.

Repository secrets already configured:

- `GAS_WEBAPP_URL`
- `GAS_READ_TOKEN`
- `PAGES_SECRET_PATH`

Do not add secret values to code or commits. The Pages image URL includes an unlisted path; anyone who learns it can open the dashboard image. The image contains calendar and task details, so keep the path private.

The workflow runs in UTC. `*/15 1-16 * * *` is 08:00–23:45 Vietnam time every 15 minutes; `0 17,21 * * *` is 00:00 and 04:00 Vietnam time. GitHub may delay scheduled runs or pause them for an inactive public repository.

## Kindle

The connected device is jailbroken, on firmware 5.18.1.1.1, and reports a Paperwhite 4 framebuffer at 1072 × 1448. The Upstart job in [kindle/kindle-dashboard.conf](kindle/kindle-dashboard.conf) runs [kindle/dash-autostart.sh](kindle/dash-autostart.sh) in the foreground and respawns it if the dashboard loop exits. [kindle/dash-loop.sh](kindle/dash-loop.sh) enables Wi-Fi, downloads and displays the Pages PNG with FBInk (or eips fallback), then disables Wi-Fi while the dashboard remains awake. It refreshes every 15 minutes. Kindle clock/Wi-Fi chrome is hidden over the dashboard; the live battery percentage is read from `com.lab126.powerd battLevel` and drawn at the top right. Cleanup restores the normal Kindle status bar. Codex shows only the shared 5-hour and 7-day limits. The secret Pages URL is stored only in the device's private `/mnt/us/dash-autostart.env`, not in this repository.

The loop reasserts the screen-saver veto and keeps the native status bar hidden every 2 seconds while active, keeps Wi-Fi off between checks, and logs low battery warnings. Kindle firmware may treat a single `preventScreenSaver=1` write as a one-shot veto.

To update Apps Script without changing its URL: **Deploy → Manage deployments → Edit → Version: New version → Deploy**.

Google Tasks REST reference: https://developers.google.com/workspace/tasks/reference/rest?hl=vi




