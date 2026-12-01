from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any
from datetime import timedelta, timezone
import urllib.parse
import urllib.request

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 800, 480
SCALE = 2
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
RED = (215, 0, 0)
FONT_REG_CANDIDATES = (
    Path(r"C:\Windows\Fonts\arial.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
)
FONT_BOLD_CANDIDATES = (
    Path(r"C:\Windows\Fonts\arialbd.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
)
FONT_ITALIC_BOLD_CANDIDATES = (
    Path(r"C:\Windows\Fonts\arialbi.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf"),
)


def _first_font(candidates: tuple[Path, ...]) -> Path:
    return next((candidate for candidate in candidates if candidate.exists()), candidates[-1])


FONT_REG = _first_font(FONT_REG_CANDIDATES)
FONT_BOLD = _first_font(FONT_BOLD_CANDIDATES)
FONT_ITALIC_BOLD = _first_font(FONT_ITALIC_BOLD_CANDIDATES)


def _font(size: int, weight: str = "regular") -> ImageFont.FreeTypeFont:
    path = {"regular": FONT_REG, "bold": FONT_BOLD, "italic": FONT_ITALIC_BOLD}[weight]
    return ImageFont.truetype(str(path), size * SCALE)


def _text(draw: ImageDraw.ImageDraw, x: float, y: float, value: Any,
          size: int = 18, color: tuple[int, int, int] = BLACK,
          weight: str = "regular", anchor: str | None = None) -> None:
    draw.text((round(x * SCALE), round(y * SCALE)), str(value),
              font=_font(size, weight), fill=color, anchor=anchor)


def _measure(draw: ImageDraw.ImageDraw, value: str, size: int,
             weight: str = "regular") -> float:
    return draw.textlength(value, font=_font(size, weight)) / SCALE


def _fit(draw: ImageDraw.ImageDraw, value: str, width: int, size: int,
         weight: str = "regular") -> str:
    value = str(value or "").strip()
    if _measure(draw, value, size, weight) <= width:
        return value
    while value and _measure(draw, value + "…", size, weight) > width:
        value = value[:-1]
    return value.rstrip() + "…"


def _wrap(draw: ImageDraw.ImageDraw, value: str, width: int, size: int,
          weight: str = "regular", max_lines: int = 2) -> list[str]:
    words = str(value or "").split()
    if not words:
        return [""]
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if _measure(draw, candidate, size, weight) <= width:
            current = candidate
            continue
        if current:
            lines.append(current)
        current = word
        if len(lines) == max_lines:
            break
    if len(lines) < max_lines and current:
        lines.append(current)
    consumed = " ".join(lines).split()
    if len(consumed) < len(words):
        lines[-1] = _fit(draw, lines[-1] + " …", width, size, weight)
    return lines


def _line(draw: ImageDraw.ImageDraw, y: int, left: int = 24,
          right: int = WIDTH - 24, color: tuple[int, int, int] = BLACK,
          width: int = 1) -> None:
    draw.line((left * SCALE, y * SCALE, right * SCALE, y * SCALE),
              fill=color, width=width * SCALE)


def _bar(draw: ImageDraw.ImageDraw, x: int, y: int, width: int,
         remaining: int, height: int = 12) -> None:
    remaining = max(0, min(100, int(remaining)))
    draw.rectangle((x * SCALE, y * SCALE, (x + width) * SCALE,
                    (y + height) * SCALE), fill=WHITE, outline=BLACK, width=SCALE)
    fill_width = round((width - 2) * remaining / 100)
    if fill_width:
        draw.rectangle(((x + 1) * SCALE, (y + 1) * SCALE,
                        (x + 1 + fill_width) * SCALE,
                        (y + height - 1) * SCALE), fill=BLACK)


def _windows(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    codex = data.get("codex") or data.get("codex_usage") or data.get("codexUsage") or {}
    result: dict[str, dict[str, Any]] = {}
    if isinstance(codex, dict):
        for item in codex.get("windows", []):
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).lower()
            if name in {"5h", "five_hour", "five-hour", "primary"}:
                result["5h"] = item
            elif name in {"7d", "seven_day", "seven-day", "secondary"}:
                result["7d"] = item
    return result


def _percent(data: dict[str, Any], name: str) -> int:
    usage = data.get("usage", {})
    windows = _windows(data)
    if name == "5h":
        raw = usage.get("session_5h_percent")
    else:
        raw = usage.get("seven_day_percent", usage.get("weekly_percent"))
    if raw is None:
        raw = windows.get(name, {}).get("pct", windows.get(name, {}).get("percent", 0))
    try:
        return max(0, min(100, round(float(raw))))
    except (TypeError, ValueError):
        return 0


def _reset(data: dict[str, Any], name: str) -> str:
    usage = data.get("usage", {})
    key = "session_5h_reset" if name == "5h" else "seven_day_reset"
    direct = usage.get(key)
    if direct:
        return str(direct)
    windows = _windows(data)
    raw = windows.get(name, {}).get("resets_at")
    if not raw:
        return "—"
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).astimezone(
            timezone(timedelta(hours=7))).strftime("%d/%m · %H:%M")
    except (ValueError, TypeError):
        return "—"


def _draw_brand(draw: ImageDraw.ImageDraw, y: int, max_width: int) -> None:
    size = 32
    parts = (("KingCar", BLACK), ("Auto", RED), (" GLOBAL 2027", BLACK))
    while size > 20:
        font = _font(size, "italic")
        total = sum(draw.textlength(label, font=font) / SCALE for label, _ in parts)
        if total <= max_width:
            break
        size -= 1
    total = sum(draw.textlength(label, font=font) / SCALE for label, _ in parts)
    x = max(24, (WIDTH - total - 190) // 2)
    for label, color in parts:
        draw.text((round(x * SCALE), y * SCALE), label, font=font, fill=color, anchor="ls")
        x += draw.textlength(label, font=font) / SCALE


def _draw_quota(draw: ImageDraw.ImageDraw, x: int, y: int, width: int,
                label: str, used: int, reset: str) -> None:
    remaining = 100 - used
    _text(draw, x, y, label, 18, BLACK, "bold")
    _text(draw, x + width, y, f"CÒN {remaining}%", 18, RED, "bold", "ra")
    _bar(draw, x, y + 24, width, remaining, 12)
    _text(draw, x, y + 47, f"Đặt lại: {reset}", 14, BLACK)


def _draw_tasks(draw: ImageDraw.ImageDraw, tasks: list[dict[str, Any]],
                x: int, y: int, width: int) -> None:
    overdue_count = sum(1 for task in tasks if task.get("overdue"))
    count = f"{len(tasks)} việc" + (f" · {overdue_count} quá hạn" if overdue_count else "")
    _text(draw, x, y, "VIỆC CẦN LÀM", 21, BLACK, "bold")
    _text(draw, x + width, y, count, 14, RED if overdue_count else BLACK,
          "bold" if overdue_count else "regular", "ra")
    _line(draw, y + 29, x, x + width, BLACK, 1)
    row_y = y + 39
    visible = tasks[:2]
    if not visible:
        _text(draw, x, row_y, "Không có việc đang mở.", 17, BLACK)
        return
    for task in visible:
        title = str(task.get("title", "")).strip() or "(không có tiêu đề)"
        badge = "QUÁ HẠN" if task.get("overdue") else ""
        text_width = width - round(_measure(draw, badge, 12, "bold")) - 14 if badge else width - 4
        lines = _wrap(draw, title, text_width, 17, "regular", max_lines=2)
        for index, line in enumerate(lines):
            _text(draw, x, row_y + index * 19, line, 17, BLACK)
        if badge:
            marker_w = round(_measure(draw, badge, 12, "bold"))
            _text(draw, x + width - marker_w, row_y + len(lines) * 19 - 1,
                  badge, 12, RED, "bold")
        row_y += max(34, len(lines) * 19 + 11)
        _line(draw, row_y - 3, x, x + width, BLACK, 1)


def _draw_events(draw: ImageDraw.ImageDraw, events: list[dict[str, Any]],
                 x: int, y: int, width: int) -> None:
    for index, event in enumerate(events[:2]):
        time = str(event.get("time", "")).strip()
        title = str(event.get("title", "")).strip() or "(không có tiêu đề)"
        time_w = 52 if time else 0
        _text(draw, x, y, time, 16, RED, "bold")
        lines = _wrap(draw, title, width - time_w - 4, 17, "regular", max_lines=2)
        for line_no, line in enumerate(lines):
            _text(draw, x + time_w, y + line_no * 19, line, 17, BLACK)
        y += max(34, len(lines) * 19 + 11)
        _line(draw, y - 3, x, x + width, BLACK, 1)


def _quantize_epd(image: Image.Image) -> Image.Image:
    """Map anti-aliased artwork to the exact black/white/red panel palette."""
    rgb = image.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS).convert("RGB")
    pixels = rgb.load()
    for y in range(HEIGHT):
        for x in range(WIDTH):
            red, green, blue = pixels[x, y]
            if red >= 150 and red > green * 1.25 and red > blue * 1.25:
                pixels[x, y] = RED
            elif 0.299 * red + 0.587 * green + 0.114 * blue >= 155:
                pixels[x, y] = WHITE
            else:
                pixels[x, y] = BLACK
    return rgb


def render(data: dict[str, Any], output: str | Path) -> Path:
    image = Image.new("RGB", (WIDTH * SCALE, HEIGHT * SCALE), WHITE)
    draw = ImageDraw.Draw(image)
    week_used = _percent(data, "7d")
    five_used = _percent(data, "5h")
    week_remaining = 100 - week_used
    today = data.get("calendar", {}).get("today", []) or []
    tomorrow = data.get("calendar", {}).get("tomorrow", []) or []
    tasks = [task for task in data.get("tasks", [])
             if isinstance(task, dict) and not task.get("completed", False)]
    calendar_label = data.get("calendar_today_label", "HÔM NAY")
    tomorrow_label = data.get("tomorrow_label", "NGÀY MAI")

    # Compact brand header and a clear remaining-week indicator.
    _draw_brand(draw, 45, 555)
    _text(draw, 590, 12, "TUẦN NÀY CÒN", 14, BLACK, "bold")
    _text(draw, 590, 30, f"{week_remaining}%", 32, RED, "bold")
    reset_week = _reset(data, "7d")
    reset_text = "Đặt lại " + reset_week
    _text(draw, 776, 66, _fit(draw, reset_text, 178, 13), 13, BLACK, anchor="ra")
    _bar(draw, 24, 84, 752, week_remaining, 10)

    # Remaining quota bars always represent the amount left, matching the
    # user's battery-style reading habit (a longer dark bar means more left).
    card_gap = 34
    card_width = (752 - card_gap) // 2
    _draw_quota(draw, 24, 111, card_width, "PHIÊN 5 GIỜ", five_used, _reset(data, "5h"))
    _draw_quota(draw, 24 + card_width + card_gap, 111, card_width,
                "TUẦN 7 NGÀY", week_used, _reset(data, "7d"))
    _line(draw, 188, 24, 776, BLACK, 1)

    # Tasks and today's calendar use balanced side-by-side columns.
    column_gap = 36
    column_width = (752 - column_gap) // 2
    left_x = 24
    right_x = left_x + column_width + column_gap
    _draw_tasks(draw, tasks, left_x, 198, column_width)
    _text(draw, right_x, 198, "LỊCH HÔM NAY", 21, BLACK, "bold")
    _text(draw, right_x + column_width, 203,
          _fit(draw, calendar_label, column_width, 14, "bold"),
          14, BLACK, "bold", "ra")
    _line(draw, 227, right_x, right_x + column_width, BLACK, 1)
    if today:
        _draw_events(draw, today, right_x, 239, column_width)
    else:
        _text(draw, right_x, 243, "Không có sự kiện nào.", 17, BLACK)

    # Tomorrow spans the display width at the bottom, with no low-contrast
    # disabled strip; its text uses the same high-contrast content style.
    _line(draw, 360, 24, 776, BLACK, 1)
    _text(draw, 24, 373, f"NGÀY MAI · {str(tomorrow_label).upper()}", 18, BLACK, "bold")
    _line(draw, 404, 24, 776, BLACK, 1)
    if tomorrow:
        _draw_events(draw, tomorrow, 24, 416, 752)
    else:
        _text(draw, 24, 426, "Chưa có lịch.", 17, BLACK)

    result = _quantize_epd(image)
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result.save(output_path, format="PNG", optimize=True)
    return output_path.resolve()


def main() -> None:
    parser = argparse.ArgumentParser(description="Render the 800x480 Codex EPD dashboard.")
    parser.add_argument("input", nargs="?", help="Dashboard JSON file")
    parser.add_argument("output", nargs="?", help="Output PNG path")
    parser.add_argument("--input", dest="input_option", help="Dashboard JSON file")
    parser.add_argument("--output", dest="output_option", help="Output PNG path")
    parser.add_argument("--url", help="Authenticated Apps Script JSON endpoint")
    parser.add_argument("--token", help="Apps Script read token; never printed")
    args = parser.parse_args()
    if args.url and not args.token:
        parser.error("--token is required with --url")
    if args.url:
        separator = "&" if "?" in args.url else "?"
        url = args.url + separator + urllib.parse.urlencode({"token": args.token})
        request = urllib.request.Request(url, headers={"Cache-Control": "no-cache"})
        with urllib.request.urlopen(request, timeout=45) as response:
            data = json.loads(response.read().decode("utf-8"))
        if data.get("ok") is not True:
            raise RuntimeError("Apps Script rejected the dashboard read")
    else:
        input_path = Path(args.input_option or args.input or Path(__file__).with_name("sample-data.json"))
        data = json.loads(input_path.read_text(encoding="utf-8-sig"))
    output_path = Path(args.output_option or args.output or Path(__file__).with_name("dashboard-epd-demo.png"))
    render(data, output_path)
    print(f"Rendered {WIDTH}x{HEIGHT} EPD dashboard.")


if __name__ == "__main__":
    main()

