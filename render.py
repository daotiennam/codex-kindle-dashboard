from __future__ import annotations

import json
import argparse
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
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
    Path(r"C:\Windows\Fonts\arialnbi.ttf"),
    Path(r"C:\Windows\Fonts\arialbi.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-BoldOblique.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf"),
]
FONT_BOLD_ITALIC = next((candidate for candidate in _FONT_ITALIC_CANDIDATES if candidate.exists()), FONT_BOLD)
ACCENT = 82  # muted red in RGB maps to a dark, readable gray on the Kindle


def font(size: int, bold: bool = False):
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT_REG), (size + 4) * SCALE)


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


def section_text(draw, xy, value, size=30, bold=False, fill=BLACK, anchor=None):
    """Render selected body sections 20% larger, including the existing size offset."""
    larger_size = round((size + 4) * 1.2) - 4
    text(draw, xy, value, larger_size, bold, fill, anchor)


def section_text_fit(draw, value, max_width, size, bold=False):
    larger_size = round((size + 4) * 1.2) - 4
    return text_fit(draw, value, max_width, larger_size, bold)


def brand_logo(draw, y, max_width):
    """Draw a proportional, centered wordmark below the Kindle status icons."""
    size = 85
    labels = (("KingCar", BLACK), ("Auto", ACCENT), (" GLOBAL ", BLACK), ("2027", ACCENT))
    while size > 30:
        f = italic_font(size)
        if sum(draw.textlength(label, font=f) for label, _ in labels) <= max_width * SCALE:
            break
        size -= 1
    total_width = sum(draw.textlength(label, font=f) for label, _ in labels)
    cursor = (WIDTH * SCALE - total_width) / 2
    baseline = y * SCALE
    for label, color in labels:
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


def normalize_usage(data):
    usage = data.get("usage", {})
    if "weekly_percent" in usage:
        return dict(usage)
    codex = data.get("codex") or data.get("codex_usage") or data.get("codexUsage") or {}
    if not isinstance(codex, dict):
        return {}
    five = _window(codex, {"5h", "five_hour"})
    seven = _window(codex, {"7d", "seven_day"})
    weekly_pct = float(seven.get("pct", seven.get("percent", 0)) or 0)
    five_pct = float(five.get("pct", five.get("percent", 0)) or 0)
    # Vietnam has used UTC+07:00 without daylight-saving transitions.
    # A fixed offset also keeps rendering self-contained on Windows, where
    # `zoneinfo` needs an extra tzdata package.
    tz = timezone(timedelta(hours=7))

    def formatted_reset(window):
        reset = _parse_time(window.get("resets_at"))
        return reset.astimezone(tz).strftime("%d/%m · %H:%M") if reset else "—"

    result = {
        "weekly_percent": round(weekly_pct),
        "session_5h_percent": round(five_pct),
        "session_5h_reset": formatted_reset(five),
        "seven_day_percent": round(weekly_pct),
        "seven_day_reset": formatted_reset(seven),
        "session_5h_reset_at": five.get("resets_at"),
        "seven_day_reset_at": seven.get("resets_at"),
    }
    return result


def _remaining(raw_used):
    try:
        return max(0, min(100, 100 - round(float(raw_used))))
    except (TypeError, ValueError):
        return 0


def _minutes_until(reset):
    parsed = _parse_time(reset)
    if not parsed:
        return None
    return max(0, round((parsed - datetime.now(timezone.utc)).total_seconds() / 60))


def _reset_caption(reset, reset_at=None):
    mins = _minutes_until(reset_at or reset)
    if mins is None:
        return f"Đặt lại: {reset or '—'}"
    return f"Đặt lại sau {mins // 60} giờ {mins % 60:02d} phút  ·  {reset}"


def render(data, output):
    """Render a portrait Kindle dashboard inspired by the supplied widget mockup."""
    image = Image.new("L", (WIDTH*SCALE, HEIGHT*SCALE), WHITE)
    d = ImageDraw.Draw(image)
    usage = normalize_usage(data)
    calendar = data.get("calendar", {})
    today = calendar.get("today", []) or []
    tomorrow = calendar.get("tomorrow", []) or []
    tasks = [task for task in data.get("tasks", []) if not task.get("completed", False)]
    today_label = data.get("calendar_today_label", "LỊCH HÔM NAY")
    tomorrow_label = data.get("tomorrow_label", "NGÀY MAI")
    five_left = _remaining(usage.get("session_5h_percent", 0))
    week_left = _remaining(usage.get("seven_day_percent", usage.get("weekly_percent", 0)))
    five_reset = usage.get("session_5h_reset", "—")
    week_reset = usage.get("seven_day_reset", "—")
    now = datetime.now(timezone(timedelta(hours=7)))

    # Clock block on the left; account quota summary on the right.
    text(d, (MARGIN, 86), "CODEX · TÀI KHOẢN ĐANG DÙNG", 22, True, DARK)
    text(d, (MARGIN-4, 206), now.strftime("%H:%M"), 96, False, BLACK)
    weekdays = ("THỨ HAI", "THỨ BA", "THỨ TƯ", "THỨ NĂM", "THỨ SÁU", "THỨ BẢY", "CHỦ NHẬT")
    date_label = f"{weekdays[now.weekday()]} · {now:%d/%m/%Y}"
    text(d, (MARGIN+6, 324), date_label, 24, True, DARK)
    text(d, (MARGIN+6, 360), "Mức sử dụng được đồng bộ từ Codex", 19, False, MID)

    right = WIDTH - MARGIN
    text(d, (right, 92), "CODEX · HẠN MỨC GÓI", 22, True, DARK, anchor="ra")
    text(d, (right, 158), f"CÒN {five_left}%", 45, True, BLACK, anchor="ra")
    text(d, (right, 218), "hạn mức phiên 5 giờ", 23, False, DARK, anchor="ra")
    text(d, (right, 263), f"CÒN {week_left}%  ·  HẠN MỨC TUẦN", 23, True, BLACK, anchor="ra")
    text(d, (right, 305), _reset_caption(five_reset, usage.get("session_5h_reset_at")), 17, False, MID, anchor="ra")
    text(d, (right, 336), f"Tuần: đặt lại {week_reset}", 17, False, MID, anchor="ra")

    rule(d, (MARGIN, 397, WIDTH-MARGIN, 397), LIGHT, 2)

    # Large, glanceable quota meters with a full dark bar meaning more remains.
    gap = 38
    card_w = (WIDTH-2*MARGIN-gap)//2
    for x, title, remaining, reset in (
        (MARGIN, "PHIÊN 5 GIỜ", five_left, five_reset),
        (MARGIN+card_w+gap, "TUẦN 7 NGÀY", week_left, week_reset),
    ):
        text(d, (x+8, 456), title, 32, True, BLACK)
        text(d, (x+card_w-8, 456), f"CÒN {remaining}%", 32, True, DARK, anchor="ra")
        bar(d, x+8, 515, card_w-16, 26, remaining)
        caption = f"Đặt lại: {reset}"
        text(d, (x+8, 570), text_fit(d, caption, card_w-16, 22), 22, False, DARK)

    rule(d, (MARGIN, 635, WIDTH-MARGIN, 635), LIGHT, 2)

    # Utility row echoes the four compact status panels in the reference.
    columns = [MARGIN, MARGIN+250, MARGIN+500, MARGIN+750]
    stats = [
        ("PHIÊN", f"{five_left}%", "còn lại"),
        ("TUẦN", f"{week_left}%", "còn lại"),
        ("ĐẶT LẠI", five_reset.split("·")[-1].strip() if "·" in five_reset else five_reset, "phiên 5 giờ"),
        ("ĐỒNG BỘ", now.strftime("%H:%M"), "Codex"),
    ]
    for x, (label, value, note) in zip(columns, stats):
        text(d, (x, 680), label, 18, True, DARK)
        text(d, (x, 730), value, 27, True, BLACK)
        text(d, (x, 764), note, 17, False, MID)

    rule(d, (MARGIN, 814, WIDTH-MARGIN, 814), LIGHT, 2)

    # Keep the existing personal dashboard content beneath the Codex widgets.
    overdue = sum(1 for task in tasks if task.get("overdue"))
    count = f"{len(tasks)} việc" + (f" · {overdue} quá hạn" if overdue else "")
    section_text(d, (MARGIN+8, 862), "VIỆC CẦN LÀM", 31, True)
    section_text(d, (WIDTH-MARGIN-8, 868), count, 21, False, DARK, anchor="ra")
    rule(d, (MARGIN+8, 910, WIDTH-MARGIN-8, 910), BLACK, 2)
    task_y = 930
    if not tasks:
        section_text(d, (MARGIN+8, task_y), "Không có việc đang mở.", 24, False, MID)
    for task in tasks[:3]:
        title = section_text_fit(d, task.get("title", ""), WIDTH-2*MARGIN-56, 20)
        section_text(d, (MARGIN+8, task_y), "□", 27, False, BLACK)
        section_text(d, (MARGIN+48, task_y), title, 20)
        if task.get("overdue"):
            section_text(d, (WIDTH-MARGIN-8, task_y), "QUÁ HẠN", 15, True, BLACK, anchor="ra")
        rule(d, (MARGIN+8, task_y+45, WIDTH-MARGIN-8, task_y+45), LIGHT, 1)
        task_y += 58

    rule(d, (MARGIN, 1120, WIDTH-MARGIN, 1120), LIGHT, 2)
    section_text(d, (MARGIN+8, 1150), "LỊCH HÔM NAY", 29, True)
    section_text(d, (WIDTH-MARGIN-8, 1157), today_label, 20, True, DARK, anchor="ra")
    rule(d, (MARGIN+8, 1193, WIDTH-MARGIN-8, 1193), BLACK, 2)
    if today:
        y = 1210
        for event in today[:2]:
            event_time = str(event.get("time", ""))
            section_text(d, (MARGIN+8, y), event_time, 22, True)
            section_text(d, (MARGIN+120, y), section_text_fit(d, event.get("title", ""), WIDTH-2*MARGIN-140, 22), 22)
            y += 45
    else:
        section_text(d, (MARGIN+8, 1215), "Không có sự kiện nào.", 23, False, MID)

    section_text(d, (MARGIN+8, 1350), f"{tomorrow_label.upper()}", 22, True, MID)
    rule(d, (MARGIN+8, 1385, WIDTH-MARGIN-8, 1385), MID, 2)
    if tomorrow:
        event = tomorrow[0]
        value = f"{event.get('time', '')}  {event.get('title', '')}".strip()
        section_text(d, (MARGIN+8, 1394), section_text_fit(d, value, WIDTH-2*MARGIN-16, 20), 20, False, MID)
    else:
        section_text(d, (MARGIN+8, 1394), "Chưa có lịch.", 20, False, MID)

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
    print("Live dashboard rendered successfully." if args.url else output_path.resolve())


