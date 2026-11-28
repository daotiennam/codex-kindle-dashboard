from __future__ import annotations

import json
import argparse
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1072, 1448
SCALE = 2
MARGIN = 40
BLACK, DARK, MID, LIGHT, PALE, WHITE = 12, 48, 110, 190, 232, 255
_FONT_CANDIDATES = [
    (Path(r"C:\Windows\Fonts\arial.ttf"), Path(r"C:\Windows\Fonts\arialbd.ttf")),
    (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
]
FONT_REG, FONT_BOLD = next(((regular,bold) for regular,bold in _FONT_CANDIDATES if regular.exists() and bold.exists()), _FONT_CANDIDATES[-1])
_FONT_ITALIC_CANDIDATES = [
    Path(r"C:\Windows\Fonts\arialbi.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf"),
]
FONT_BOLD_ITALIC = next((candidate for candidate in _FONT_ITALIC_CANDIDATES if candidate.exists()), FONT_BOLD)
ACCENT = 82  # muted red in RGB maps to a dark, readable gray on the Kindle


def font(size: int, bold: bool = False):
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT_REG), size * SCALE)


def italic_font(size: int):
    return ImageFont.truetype(str(FONT_BOLD_ITALIC), size * SCALE)


def text(draw, xy, value, size=30, bold=False, fill=BLACK, anchor=None):
    draw.text((xy[0] * SCALE, xy[1] * SCALE), str(value), font=font(size, bold), fill=fill, anchor=anchor)


def rule(draw, xy, fill=BLACK, width=2):
    draw.line(tuple(int(v * SCALE) for v in xy), fill=fill, width=width * SCALE)


def bar(draw, x, y, w, h, pct):
    pct = max(0, min(100, int(pct)))
    draw.rectangle((x*SCALE, y*SCALE, (x+w)*SCALE, (y+h)*SCALE), fill=PALE)
    fill_w = max(0, min(w, round(w * pct / 100)))
    if fill_w:
        draw.rectangle((x*SCALE, y*SCALE, (x+fill_w)*SCALE, (y+h)*SCALE), fill=BLACK)


def text_fit(draw, value, max_width, size, bold=False):
    value = str(value)
    f = font(size, bold)
    if draw.textlength(value, font=f) <= max_width * SCALE:
        return value
    while value and draw.textlength(value + "…", font=f) > max_width * SCALE:
        value = value[:-1]
    return value.rstrip() + "…"


def brand_logo(draw, x, y):
    """Draw the horizontal KingCarAuto Global 2027 wordmark in monochrome."""
    f = italic_font(45)
    cursor = x * SCALE
    baseline = y * SCALE
    for label, color in (("KingCar", BLACK), ("Auto", ACCENT), (" GLOBAL ", BLACK), ("2027", ACCENT)):
        draw.text((cursor, baseline), label, font=f, fill=color, anchor="ls")
        cursor += draw.textlength(label, font=f)


def _parse_time(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _window(codex, names):
    for window in codex.get("windows", []):
        if str(window.get("name", "")).lower() in names:
            return window
    return {}


def _format_credit_balance(value):
    try:
        amount = float(value)
        return str(int(round(amount)))
    except (TypeError, ValueError):
        return str(value)


def normalize_usage(data):
    usage = data.get("usage", {})
    if "weekly_percent" in usage:
        result = dict(usage)
        codex = data.get("codex") or data.get("codex_usage") or data.get("codexUsage") or {}
        credits = codex.get("credits") or {} if isinstance(codex, dict) else {}
        if isinstance(credits, dict) and credits.get("balance") is not None:
            result["credit_balance"] = _format_credit_balance(credits["balance"])
        return result
    codex = data.get("codex") or data.get("codex_usage") or data.get("codexUsage") or {}
    if not isinstance(codex, dict):
        return {}
    five = _window(codex, {"5h", "five_hour"})
    seven = _window(codex, {"7d", "seven_day"})
    weekly_pct = float(seven.get("pct", seven.get("percent", 0)) or 0)
    five_pct = float(five.get("pct", five.get("percent", 0)) or 0)
    tz = ZoneInfo("Asia/Ho_Chi_Minh")
    now = datetime.now(tz)

    def formatted_reset(window):
        reset = _parse_time(window.get("resets_at"))
        return reset.astimezone(tz).strftime("%d/%m · %H:%M") if reset else "—"

    weekly_reset = _parse_time(seven.get("resets_at"))
    if weekly_reset:
        elapsed = 100 * (1 - (weekly_reset.astimezone(tz) - now).total_seconds() / timedelta(days=7).total_seconds())
        elapsed = max(0, min(100, round(elapsed)))
    else:
        elapsed = 0
    result = {
        "weekly_percent": round(weekly_pct),
        "weekly_time_elapsed_percent": elapsed,
        "weekly_reset": formatted_reset(seven),
        "session_5h_percent": round(five_pct),
        "session_5h_reset": formatted_reset(five),
        "seven_day_percent": round(weekly_pct),
        "seven_day_reset": formatted_reset(seven),
    }
    credits = codex.get("credits") or {}
    if isinstance(credits, dict) and credits.get("balance") is not None:
        result["credit_balance"] = _format_credit_balance(credits["balance"])
    return result


def render(data, output):
    image = Image.new("L", (WIDTH*SCALE, HEIGHT*SCALE), WHITE)
    d = ImageDraw.Draw(image)
    usage = normalize_usage(data)
    calendar = data.get("calendar", {})
    today = calendar.get("today", [])
    tomorrow = calendar.get("tomorrow", [])
    tasks = [task for task in data.get("tasks", []) if not task.get("completed", False)]
    today_label = data.get("today_label", "Thứ Bảy · 28/11/2026")
    calendar_today_label = data.get("calendar_today_label", "Thứ Bảy 28/11")
    tomorrow_label = data.get("tomorrow_label", "Thứ Sáu")
    weekly = max(0, min(100, int(usage.get("weekly_percent", 0))))
    weekly_remaining = 100 - weekly

    # Brand and remaining-balance header, following the supplied reference.
    brand_logo(d, MARGIN, 70)
    text(d, (WIDTH-MARGIN, 12), f"{weekly_remaining}%", 92, True, ACCENT, anchor="ra")
    credit_balance = usage.get("credit_balance")
    if credit_balance is not None:
        text(d, (MARGIN, 127), f"TK Credit: {credit_balance}", 26, True, ACCENT)
    text(d, (WIDTH-570, 127), "TUẦN NÀY CÒN", 22, True, ACCENT)
    text(d, (WIDTH-355, 127), f"Đặt lại {usage.get('weekly_reset', '—')}", 20, False, DARK)
    # Keep the quota bar 15 px below the credit line and clear of the large
    # weekly percentage above it. Device battery is overlaid at screen bottom
    # by dash-loop.sh, so it must not be painted into the header here.
    bar(d, MARGIN, 169, WIDTH-2*MARGIN, 42, weekly_remaining)
    rule(d, (MARGIN, 241, WIDTH-MARGIN, 241), LIGHT, 1)

    # Two compact quota cards.
    gap = 24
    card_w = (WIDTH-2*MARGIN-gap)//2
    y1 = 266
    cards = [
        (MARGIN, "PHIÊN 5 GIỜ", usage.get("session_5h_percent", 0), usage.get("session_5h_reset", "—")),
        (MARGIN+card_w+gap, "TUẦN 7 NGÀY", usage.get("seven_day_percent", 0), usage.get("seven_day_reset", "—")),
    ]
    for x, title, raw_used_pct, reset in cards:
        remaining_pct = 100 - max(0, min(100, int(raw_used_pct)))
        text(d, (x+24, y1+22), title, 29, True)
        text(d, (x+card_w-24, y1+22), f"CÒN {remaining_pct}%", 27, True, ACCENT, anchor="ra")
        bar(d, x+24, y1+75, card_w-48, 22, remaining_pct)
        text(d, (x+24, y1+124), f"Đặt lại: {reset}", 21, False, DARK)
    rule(d, (MARGIN, 452, WIDTH-MARGIN, 452), LIGHT, 1)

    # Task panel shows the two overdue items first; the heading retains total open count.
    tasks_top, tasks_bottom = 481, 710
    overdue = sum(1 for task in tasks if task.get("overdue"))
    text(d, (MARGIN+12, tasks_top+23), "VIỆC CẦN LÀM", 31, True)
    count_label = f"{len(tasks)} việc" + (f" · {overdue} quá hạn" if overdue else "")
    text(d, (WIDTH-MARGIN-12, tasks_top+28), count_label, 21, False, DARK, anchor="ra")
    rule(d, (MARGIN+12, tasks_top+63, WIDTH-MARGIN-12, tasks_top+63), BLACK, 2)
    task_y = tasks_top + 73
    for task in tasks[:2]:
        box = (MARGIN+12, task_y+12, MARGIN+36, task_y+36)
        d.rectangle(tuple(v*SCALE for v in box), outline=BLACK, width=2*SCALE,
                    fill=BLACK if task.get("completed") else WHITE)
        task_title = text_fit(d, task.get("title", ""), WIDTH-300 if task.get("overdue") else WIDTH-150, 22)
        text(d, (MARGIN+58, task_y+7), task_title, 22)
        if task.get("overdue"):
            text(d, (WIDTH-MARGIN-75, task_y+8), "QUÁ HẠN", 16, True, BLACK, anchor="ma")
        rule(d, (MARGIN+12, task_y+51, WIDTH-MARGIN-12, task_y+51), LIGHT, 1)
        task_y += 63
    rule(d, (MARGIN, tasks_bottom, WIDTH-MARGIN, tasks_bottom), LIGHT, 1)

    # Calendar below tasks; tomorrow is a quiet secondary strip at the bottom.
    text(d, (MARGIN+12, 904), "LỊCH HÔM NAY", 30, True)
    text(d, (WIDTH-MARGIN-12, 910), calendar_today_label, 21, True, DARK, anchor="ra")
    rule(d, (MARGIN+12, 947, WIDTH-MARGIN-12, 947), BLACK, 2)
    if today:
        row_y = 973
        for event in today[:3]:
            text(d, (MARGIN+12, row_y), event.get("time", ""), 25, True)
            text(d, (MARGIN+132, row_y), text_fit(d, event.get("title", ""), WIDTH-220, 25), 25)
            rule(d, (MARGIN+12, row_y+43, WIDTH-MARGIN-12, row_y+43), LIGHT, 1)
            row_y += 61
    else:
        text(d, (MARGIN+12, 975), "Không có sự kiện nào.", 24, False, MID)

    text(d, (MARGIN+12, 1280), f"NGÀY MAI · {tomorrow_label.upper()}", 25, True, MID)
    rule(d, (MARGIN+12, 1322, WIDTH-MARGIN-12, 1322), MID, 2)
    if tomorrow:
        row_y = 1340
        for event in tomorrow[:2]:
            text(d, (MARGIN+12, row_y), event.get("time", ""), 23, True, MID)
            text(d, (MARGIN+132, row_y), text_fit(d, event.get("title", ""), WIDTH-220, 23), 23, False, MID)
            row_y += 50
    else:
        text(d, (MARGIN+12, 1340), "Chưa có lịch.", 24, False, MID)

    image.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS).save(output, format="PNG", optimize=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("input", nargs="?", help="JSON input file; defaults to sample-data.json")
    parser.add_argument("output_pos", nargs="?", help="output PNG when using positional sample mode")
    parser.add_argument("--url", default=os.environ.get("GAS_WEBAPP_URL"), help="Apps Script Web App URL")
    parser.add_argument("--token", default=os.environ.get("GAS_READ_TOKEN"), help="Apps Script read token")
    parser.add_argument("--output", help="output PNG path")
    args = parser.parse_args()
    if args.url:
        if not args.token:
            parser.error("--token is required with --url")
        url = args.url + "?" + urllib.parse.urlencode({"token":args.token})
        with urllib.request.urlopen(url, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8"))
        if not data.get("ok", True):
            raise RuntimeError("Apps Script returned an error response")
        secret_path = os.environ.get("PAGES_SECRET_PATH", "")
        if not secret_path or "/" in secret_path or "\\" in secret_path or secret_path in {".", ".."}:
            raise RuntimeError("PAGES_SECRET_PATH must be one non-empty URL path segment")
        output_path = Path(args.output or (Path("site") / secret_path / "dash.png"))
    else:
        data_path = Path(args.input) if args.input else Path(__file__).with_name("sample-data.json")
        output_path = Path(args.output or args.output_pos or Path(__file__).with_name("dashboard-demo.png"))
        data = json.loads(data_path.read_text(encoding="utf-8-sig"))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    render(data, output_path)
    print(output_path.resolve())


