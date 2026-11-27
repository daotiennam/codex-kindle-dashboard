# Codex Kindle Dashboard pipeline

Local Codex usage collector → Google Apps Script → GitHub Actions → GitHub Pages → Kindle Paperwhite 11 (1236 × 1648).

## 1. Google Apps Script bridge

The Web App is deployed as version 1 at:

`https://script.google.com/macros/s/AKfycbwJkP0qOVfJC-77t3CQT0dMA5t6OuoK-gjpiLU7ssTfj4_ZL_Irlmnx7V-bXK6b866R/exec`

Apps Script project ID: `19PMwcAMflUWNXS_mrwndsnuU1cqRrsLxf-yEVHMcbsBwdOHx5OXRzewX`.
The deployment executes as the Google account owner, allows anonymous web requests, and requires `READ_TOKEN` on every data read. The independent `INGEST_TOKEN` authorizes the Windows collector.

1. Create a new Apps Script project and paste `apps-script/Code.gs` into `Code.gs`. In Project Settings enable “Show `appsscript.json` manifest file” and replace it with the included manifest.
2. In **Services (+)** add **Tasks API**. In the linked Google Cloud project, enable **Google Tasks API** too. The API integration uses the documented Tasklists list and Tasks list methods; Calendar is read using the Apps Script Calendar service.
3. Set the project time zone to `Asia/Ho_Chi_Minh`. Under **Project Settings → Script properties**, create two different random values: `INGEST_TOKEN` and `READ_TOKEN`. Never put these values into repository files.
4. Run a harmless function once (or deploy) and approve Calendar read and Tasks read scopes.
5. **Deploy → New deployment → Web app**. Execute as **Me**; access can be **Anyone** because the script checks its secret token. Copy the `/exec` URL.
6. After editing code, use **Deploy → Manage deployments → Edit (pencil) → Version: New version → Deploy** to keep the same Web App URL.

`doPost` accepts JSON and saves both the original request body (`CODEX_RAW`) and parsed Codex object in Script Properties. `doGet?token=...` returns today's and tomorrow's default-calendar events, unfinished tasks from every task list, Codex usage, and the original latest usage JSON. If the Apps Script is bound to a non-default calendar, change `CalendarApp.getDefaultCalendar()` accordingly.

## 2. Local Windows collector (every 10 minutes)

This reuses the already installed Kindle Dashboard service at `http://127.0.0.1:8787/api/usage`; it selects only the `tools[]` entry whose `tool` is `codex` and never forwards Claude data. It does not read or refresh Codex login credentials. The current installation reports Codex telemetry from local session data, so the number can be stale until Codex emits another usage record. The Windows Task Scheduler job `Codex Kindle Usage Bridge` is installed to post every 10 minutes. Its token is held in a Windows DPAPI-protected credential file, not in this repository.

Open PowerShell as the Windows account that runs the dashboard and run:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
cd .\collector
.\setup-task.ps1 -AppsScriptUrl 'YOUR_APPS_SCRIPT_EXEC_URL' -PythonExe 'C:\Path\To\python.exe'
```

The setup prompts for `INGEST_TOKEN` securely, stores it with Windows DPAPI via `Export-Clixml` under `%LOCALAPPDATA%\CodexKindle`, and creates the scheduled task. The secret is decrypted only in memory when the task runs. Run `run-collector.ps1` once manually to check the connection. The workstation must stay on and the existing local dashboard service must be running.

## 3. GitHub Actions and Pages

Copy `.github/workflows/dashboard.yml` and `render.py` into the repository root. In **Settings → Secrets and variables → Actions**, add:

- `GAS_WEBAPP_URL`: Apps Script `/exec` URL.
- `GAS_READ_TOKEN`: the Apps Script `READ_TOKEN`.
- `PAGES_SECRET_PATH`: a long random URL-safe path segment, without leading/trailing `/`.

Do not put these in code, workflow literals, or commit history. In **Settings → Pages**, select **GitHub Actions** as the build/deploy source. Run the workflow once with **Actions → Render Kindle dashboard → Run workflow**. Result URL format: `https://OWNER.github.io/REPO/<PAGES_SECRET_PATH>/dash.png` (or `https://OWNER.github.io/<PAGES_SECRET_PATH>/dash.png` for a user site).

Vietnam local clock is UTC+7. The scheduled workflow runs at 08:00–23:45 every 15 minutes, then at 00:00 and 04:00 local time. GitHub cron is UTC and scheduled runs can be delayed; GitHub can disable scheduled workflows in inactive public repositories, so keep repository activity in mind. Anyone who discovers the Pages path can view the image; the secret path is an unlisted URL, not access control. The image must not include sensitive details you would not publish.

## 4. Kindle

The user already confirmed the Kindle is jailbroken and has an existing dashboard configuration. Do not repeat a jailbreak. The Kindle Dashboard installation already has a local dashboard loop. Once Pages is live, update its image URL to the secret Pages URL and use the existing refresh/setup flow. The Kindle was reachable by ping but its SSH port 22 refused connections during the earlier check, so automatic on-device changes have not been made. Confirm model/firmware-specific support before changing power-button behavior or deep-sleep/RTC hooks.

The user-provided Google Tasks REST reference is the source for task-list/task enumeration: https://developers.google.com/workspace/tasks/reference/rest?hl=vi


