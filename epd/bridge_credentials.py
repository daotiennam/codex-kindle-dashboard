from __future__ import annotations

import json
import subprocess


def read_bridge_credentials() -> tuple[str, str]:
    """Read the existing DPAPI-protected credential without printing secrets."""
    script = r"""
$ErrorActionPreference = 'Stop'
$credentialPath = Join-Path $env:LOCALAPPDATA 'CodexKindle\bridge.credential.xml'
$credential = Import-Clixml -LiteralPath $credentialPath
$token = [Net.NetworkCredential]::new('', $credential.Password).Password
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
ConvertTo-Json -InputObject @($credential.UserName, $token) -Compress
"""
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    completed = subprocess.run(
        ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive",
         "-WindowStyle", "Hidden", "-Command", script],
        check=True, capture_output=True, text=True, timeout=20,
        creationflags=creation_flags,
    )
    try:
        values = json.loads(completed.stdout.strip())
    except (json.JSONDecodeError, TypeError) as exc:
        raise RuntimeError("Could not read the protected Apps Script credential") from exc
    if not isinstance(values, list) or len(values) != 2 or not all(values):
        raise RuntimeError("The protected Apps Script credential is incomplete")
    return str(values[0]), str(values[1])


