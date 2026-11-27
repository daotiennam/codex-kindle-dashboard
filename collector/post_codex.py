"""Extract Codex rate-limit events from local rollout logs and POST them to Apps Script.

Only ``token_count`` event fields are kept in memory. Login credentials and conversation
text are neither read nor transmitted.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

EXPECTED_WINDOWS = ("5h", "7d")
GAS_URL = os.environ["GAS_WEBAPP_URL"]
INGEST_TOKEN = os.environ["GAS_INGEST_TOKEN"]


def codex_homes() -> list[Path]:
    homes = [Path.home() / ".codex"]
    for raw in os.environ.get("CODEX_EXTRA_HOMES", "").split(os.pathsep):
        if raw.strip():
            homes.append(Path(raw.strip()).expanduser())
    unique: dict[str, Path] = {}
    for home in homes:
        unique[str(home.resolve(strict=False)).casefold()] = home
    return list(unique.values())


def rollout_files() -> list[tuple[float, Path]]:
    files: list[tuple[float, Path]] = []
    for home in codex_homes():
        for section in ("sessions", "archived_sessions"):
            root = home / section
            try:
                for path in root.rglob("rollout-*.jsonl"):
                    try:
                        files.append((path.stat().st_mtime, path))
                    except OSError:
                        continue
            except OSError:
                continue
    return sorted(files, key=lambda item: item[0], reverse=True)


def parse_time(value: object) -> float | None:
    if isinstance(value, (int, float)):
        value = float(value)
        return value * 1000 if value < 100_000_000_000 else value
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp() * 1000
    except ValueError:
        return None


def read_token_events(path: Path, mtime: float) -> list[dict]:
    events = []
    try:
        with path.open("r", encoding="utf-8", errors="replace") as stream:
            for line_number, line in enumerate(stream):
                try:
                    event = json.loads(line)
                except (json.JSONDecodeError, TypeError):
                    continue
                payload = event.get("payload", event) if isinstance(event, dict) else {}
                if not isinstance(payload, dict) or payload.get("type") != "token_count":
                    continue
                observed = None
                for obj in (event, payload):
                    if isinstance(obj, dict):
                        for key in ("timestamp", "created_at", "updated_at"):
                            observed = parse_time(obj.get(key))
                            if observed is not None:
                                break
                    if observed is not None:
                        break
                events.append({
                    "payload": payload,
                    "observed_at": observed if observed is not None else mtime * 1000,
                    "file_mtime": mtime * 1000,
                    "line": line_number,
                })
    except OSError:
        return events
    return events


def window_name(key: str, value: dict) -> str:
    minutes = value.get("window_minutes")
    if minutes is None and value.get("window_seconds") is not None:
        minutes = float(value["window_seconds"]) / 60
    try:
        minutes = float(minutes)
    except (TypeError, ValueError):
        minutes = None
    if minutes == 300:
        return "5h"
    if minutes == 10080:
        return "7d"
    if key == "primary":
        return "5h"
    if key == "secondary":
        return "7d"
    return key


def reset_ms(value: object) -> float | None:
    parsed = parse_time(value)
    if parsed is not None:
        return parsed
    try:
        seconds = float(value)
        return seconds * 1000 if seconds > 0 else None
    except (TypeError, ValueError):
        return None


def select_usage(events: list[dict], now_ms: float) -> dict:
    events.sort(key=lambda event: (event["observed_at"], event["file_mtime"], event["line"]), reverse=True)
    live: dict[str, dict] = {}
    stale: dict[str, dict] = {}
    live_at: dict[str, float] = {}
    total_tokens = None
    tokens_at = float("inf")

    for event in events:
        payload = event["payload"]
        info = payload.get("info") or {}
        usage = info.get("total_token_usage") or {}
        if total_tokens is None and usage.get("total_tokens") is not None:
            total_tokens = usage["total_tokens"]
            tokens_at = event["observed_at"]
        limits = payload.get("rate_limits") or {}
        if not isinstance(limits, dict):
            continue
        for key, raw in limits.items():
            if not isinstance(raw, dict):
                continue
            try:
                pct = float(raw["used_percent"])
            except (KeyError, TypeError, ValueError):
                continue
            name = window_name(str(key), raw)
            reset = reset_ms(raw.get("resets_at"))
            window = {"name": name, "pct": pct}
            if reset is not None:
                window["resets_at"] = datetime.fromtimestamp(reset / 1000, timezone.utc).isoformat().replace("+00:00", "Z")
            if reset is not None and reset > now_ms:
                if name not in live:
                    live[name] = window
                    live_at[name] = event["observed_at"]
            elif name not in stale:
                stale[name] = window
        if total_tokens is not None and all(name in live for name in EXPECTED_WINDOWS):
            break

    windows = live or stale
    ordered = [windows[name] for name in EXPECTED_WINDOWS if name in windows]
    ordered.extend(value for name, value in windows.items() if name not in EXPECTED_WINDOWS)
    codex = {"tool": "codex", "label": "OpenAI Codex", "windows": ordered, "confidence": "live"}
    if total_tokens is not None:
        codex["tokens"] = {"total": total_tokens}
    if not live and stale:
        codex["confidence"] = "stale"
        reset_values = [reset_ms(value.get("resets_at")) or 0 for value in stale.values()]
        latest_reset = max(reset_values, default=0)
        codex["staleSince"] = datetime.fromtimestamp(latest_reset / 1000, timezone.utc).isoformat().replace("+00:00", "Z") if latest_reset else None
        codex["noteKey"] = "codexStale"
    elif not live:
        codex["confidence"] = "partial"
    return {
        "codex": codex,
        "complete": total_tokens is not None and all(name in live for name in EXPECTED_WINDOWS),
        "min_winner_at": min([tokens_at, *live_at.values()]) if live and total_tokens is not None else float("inf"),
    }


def collect_codex_usage() -> dict | None:
    files = rollout_files()
    if not files:
        return None
    events: list[dict] = []
    now_ms = datetime.now(timezone.utc).timestamp() * 1000
    selection = None
    for index, (mtime, path) in enumerate(files):
        events.extend(read_token_events(path, mtime))
        selection = select_usage(events, now_ms)
        next_mtime = files[index + 1][0] * 1000 if index + 1 < len(files) else float("-inf")
        if selection["complete"] and next_mtime < selection["min_winner_at"]:
            break
    if selection is None or (not selection["codex"].get("windows") and "tokens" not in selection["codex"]):
        return None
    return selection["codex"]


def post_usage(codex: dict) -> None:
    body = json.dumps({"codex": codex}, separators=(",", ":")).encode("utf-8")
    url = GAS_URL + "?" + urllib.parse.urlencode({"token": INGEST_TOKEN})
    request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.loads(response.read().decode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError("Apps Script rejected the Codex usage update")
    print("Codex usage posted from local rollout events:", result.get("savedAt", "ok"))


def main() -> None:
    codex = collect_codex_usage()
    if codex is None:
        print("No Codex token_count events found; retaining the last bridge snapshot")
        return
    post_usage(codex)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, ValueError, urllib.error.URLError, RuntimeError) as exc:
        print("Codex collector error:", str(exc), file=sys.stderr)
        sys.exit(1)

