# Codex KingCarAuto — NRF EPD Dashboard

The dashboard now targets the connected NRF_EPD_BB57 7.5-inch, 800×480, black/white/red panel. The old Kindle workflow is not used by the EPD sender.

## Data flow

1. A hidden Windows task reads Codex usage limits and POSTs them to Google Apps Script every 10 minutes. It reads rate-limit data only; it does not upload prompts or conversation text.
2. Apps Script stores the original request and parsed Codex snapshot in Script Properties. `doGet` returns the current Codex limits, today's and tomorrow's calendar, and unfinished Google Tasks. Reads and writes require `?token=`.
3. The hidden Windows dashboard task fetches that JSON, renders the 800×480 tri-color PNG, then sends both EPD color planes to NRF_EPD_BB57 over BLE with checksummed blocks and a confirmed refresh.
4. GitHub Actions also renders the same image and publishes it under the secret Pages path for browser preview/fallback. The board itself receives automatic updates locally over BLE.

The image keeps the approved layout: KingCarAuto wordmark, week remaining as the dark-bar fill, 5-hour and 7-day remaining quotas, open tasks, today's calendar, and tomorrow's calendar. It uses only black, white, and red. It omits credit, device status icons, and sample personal data.

## Local Windows setup

Install the packages once:

```powershell
python -m pip install -r epd/requirements.txt
```

Register both hidden tasks from an elevated or ordinary PowerShell for the same Windows account that owns the existing DPAPI bridge credential:

```powershell
.\epd\setup-tasks.ps1 -PythonExe 'C:\path\to\python.exe'
```

The setup script registers:

- **Codex EPD Dashboard** — 08:00–23:45 every 15 minutes; 00:00 and 04:00, Vietnam local time.
- **Codex Dashboard Usage Collector** — every 10 minutes.

Both run as hidden `pythonw.exe` actions. The PC must remain powered on, the Windows account must stay signed in, Bluetooth must be enabled, and the EPD device must remain discoverable. The display can retain its current image while the computer is asleep, but it cannot receive a new image then. Logs are kept locally under `%LOCALAPPDATA%\CodexEPD`; URL errors are sanitized so the token is not written to the log.

Run a one-time local preview without sending it:

```powershell
python -m epd.render_epd --input epd/sample-data.json --output dashboard-epd-demo.png
```

For a live update, run the scheduled dashboard task from Task Scheduler or launch `pythonw.exe epd/runner.py`. Do not put credentials in command history or repository files.

## Google Apps Script

The deployed Apps Script is the existing **Codex KingCarAuto - Kindle Bridge** project. Its current Web App URL remains unchanged. Version 2 accepts the existing read token and the locally protected ingest token for reads; both still require `?token=`. Project Properties keep `INGEST_TOKEN` and `READ_TOKEN` out of source control.

If updating the deployment later, use **Deploy → Manage deployments → Edit → Version: New version → Deploy** to keep the current Web App URL. The existing deployed endpoint is already authorized for the connected Google account's Calendar and Tasks data.

## GitHub Pages secrets and schedule

The public repo is `daotiennam/codex-kindle-dashboard`. Required repository secrets:

- `GAS_WEBAPP_URL`
- `GAS_READ_TOKEN`
- `PAGES_SECRET_PATH` (one unguessable path segment)

Never commit these values. The dashboard PNG includes task/calendar information; anyone who learns the unlisted Pages path can view it. The Actions schedule is in UTC: `*/15 1-16 * * *` means 08:00–23:45 Vietnam time every 15 minutes, and `0 17,21 * * *` means 00:00 and 04:00. GitHub may delay scheduled runs; local BLE updates do not depend on GitHub Actions.

## Device and protocol

The connected board reports UC8179, 7.5-inch 800×480 tri-color, firmware byte `0x68`, and APP `v2.1.0`. `epd/ble_send.py` follows the connected web controller's matching BLE UUIDs, CRC variant, active-low plane polarity, and confirmed-refresh commands. No firmware update, reset, or device data erase is part of this workflow.

Useful upstream references:

- [nRF EPD BLE protocol notes](https://github.com/YCD12/nRF_EPD/blob/main/docs/ble-protocol.md)
- [nRF EPD project](https://github.com/YCD12/nRF_EPD)
- [Google Tasks REST API](https://developers.google.com/workspace/tasks/reference/rest?hl=vi)

