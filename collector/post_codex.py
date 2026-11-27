"""Read the existing Kindle Dashboard Codex collector and forward its payload to GAS."""
import json
import os
import sys
import urllib.parse
import urllib.error
import urllib.request

SOURCE = os.environ.get("CODEX_USAGE_URL", "http://127.0.0.1:8787/api/usage")
GAS_URL = os.environ["GAS_WEBAPP_URL"]
INGEST_TOKEN = os.environ["GAS_INGEST_TOKEN"]

def get_json(url):
    with urllib.request.urlopen(url, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))

def main():
    data = get_json(SOURCE)
    codex = data.get("codex") or data.get("codex_usage") or data.get("codexUsage")
    if not isinstance(codex, dict):
        tools = data.get("tools", [])
        if isinstance(tools, list):
            codex = next((item for item in tools if isinstance(item, dict) and str(item.get("tool", "")).lower() == "codex"), None)
    if not isinstance(codex, dict):
        raise RuntimeError("/api/usage did not return a Codex usage object")
    body = json.dumps({"codex": codex}, separators=(",", ":")).encode("utf-8")
    req = urllib.request.Request(GAS_URL + "?token=" + urllib.parse.quote(INGEST_TOKEN), data=body,
        headers={"Content-Type":"application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as response:
        result = json.loads(response.read().decode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError("Apps Script rejected the usage update")
    print("Codex usage forwarded:", result.get("savedAt", "ok"))

if __name__ == "__main__":
    try: main()
    except (KeyError, OSError, ValueError, RuntimeError, urllib.error.URLError) as exc:
        print("Codex collector error:", str(exc), file=sys.stderr)
        sys.exit(1)

