from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import time
import urllib.parse
import urllib.request
from logging.handlers import RotatingFileHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from epd.bridge_credentials import read_bridge_credentials
from epd.ble_send import EpdSender
from epd.render_epd import render


def configure_log() -> logging.Logger:
    log_root = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "CodexEPD"
    log_root.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("codex_epd")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        logger.addHandler(RotatingFileHandler(log_root / "dashboard.log", maxBytes=1_000_000,
                                              backupCount=3, encoding="utf-8"))
    return logger


def fetch_dashboard() -> dict:
    script_url, token = read_bridge_credentials()
    query = urllib.parse.urlencode({"token": token})
    separator = "&" if "?" in script_url else "?"
    request = urllib.request.Request(script_url + separator + query,
                                     headers={"Cache-Control": "no-cache"})
    with urllib.request.urlopen(request, timeout=45) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if payload.get("ok") is not True:
        raise RuntimeError("Apps Script denied the local dashboard read")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresh the Codex dashboard on NRF_EPD_BB57.")
    parser.add_argument("--input", type=Path, help="Use a local JSON file instead of Apps Script")
    parser.add_argument("--no-send", action="store_true", help="Render only; do not connect to BLE")
    parser.add_argument("--output", type=Path, help="Override the local PNG path")
    args = parser.parse_args()
    logger = configure_log()
    image_path = args.output or (Path(os.environ.get("LOCALAPPDATA", Path.home())) /
                                 "CodexEPD" / "dashboard.png")
    try:
        payload = json.loads(args.input.read_text(encoding="utf-8-sig")) if args.input else fetch_dashboard()
        render(payload, image_path)
        logger.info("Rendered current dashboard image at %s", image_path)
        if not args.no_send:
            for attempt in range(1, 4):
                try:
                    asyncio.run(EpdSender(logger).send(image_path))
                    break
                except Exception as exc:
                    logger.warning("BLE refresh attempt %d/3 failed (%s)",
                                   attempt, type(exc).__name__)
                    if attempt == 3:
                        raise
                    time.sleep(attempt * 12)
    except Exception as exc:
        # Do not log exception text: URL errors may include the query token.
        logger.error("Dashboard refresh failed (%s)", type(exc).__name__)
        raise


if __name__ == "__main__":
    main()

