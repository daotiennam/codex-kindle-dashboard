# Codex KingCarAuto — Kindle Dashboard

Pipeline: Windows Codex usage collector → Google Apps Script → GitHub Actions → GitHub Pages → Kindle Paperwhite 11 (1236 × 1648).

## Deployment already configured

- Public repository: https://github.com/daotiennam/codex-kindle-dashboard
- Apps Script project: Codex KingCarAuto - Kindle Bridge
- The Web App runs as its owner. Anonymous access is enabled because the app checks a required read token; POST ingestion uses a different token.
- GitHub Actions secrets are configured for the Web App URL, read token, and private Pages path. Secret values are intentionally not stored in this repository.
- GitHub Pages is set to deploy through the repository workflow.

## Apps Script bridge

Source: [apps-script/Code.gs](apps-script/Code.gs), manifest: [apps-script/appsscript.json](apps-script/appsscript.json).

The bridge stores the original Codex usage request and parsed usage in Script Properties. GET requests return today's and tomorrow's default-calendar events, unfinished tasks from Google Tasks, and Codex usage. Every GET requires `?token=...`.

To edit the deployed bridge, open the Apps Script project **Codex KingCarAuto - Kindle Bridge**. After changes use **Deploy → Manage deployments → Edit (pencil) → Version: New version → Deploy**. This preserves the existing Web App URL.

## Windows Codex usage collector

The existing Windows installation exposes usage at `http://127.0.0.1:8787/api/usage`. The collector selects only the `tools[]` entry named `codex`; Claude usage is not forwarded. A Task Scheduler task named `Codex Kindle Usage Bridge` posts every 10 minutes. It reuses a DPAPI-protected credential file under `%LOCALAPPDATA%\CodexKindle`.

The collector reads locally reported usage. It does not extract or refresh Codex authentication tokens, and the usage may be stale when Codex has not reported new telemetry.

## GitHub Actions and Pages

Workflow: [.github/workflows/dashboard.yml](.github/workflows/dashboard.yml). Renderer: [render.py](render.py).

Required repository secrets are already configured:

- `GAS_WEBAPP_URL`
- `GAS_READ_TOKEN`
- `PAGES_SECRET_PATH`

Do not place any secret values in code or commit history. To publish manually, choose **Actions → Render Kindle dashboard → Run workflow**. The resulting image is published at the Pages domain under the secret path, as `dash.png`. Anyone who learns that path can view the image, so it is an unlisted URL rather than access control.

The cron schedule uses UTC: `*/15 1-16 * * *` runs 08:00–23:45 Vietnam time every 15 minutes; `0 17,21 * * *` runs at 00:00 and 04:00 Vietnam time. GitHub may delay scheduled jobs and may disable schedules for inactive public repositories.

## Kindle

The Kindle is already jailbroken and has an existing dashboard installation. SSH port 22 refused connections during setup, so the device has not yet been updated to the Pages image URL. The previously existing local dashboard endpoint remains available. Update the Kindle's current configuration/refresh flow when the device connection is available; do not repeat the jailbreak.

The user requested the Google Tasks REST reference: https://developers.google.com/workspace/tasks/reference/rest?hl=vi
