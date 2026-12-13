"""The two Monday images in weekly-leaderboard (owner request 2026-12-07), replacing the text leaderboard and
the Tuesday recap:

1. Fleet Standings: everyone who finished the week, ranked by progress, with PERFECT / STREAK / COMEBACK tags,
   then boxes for Perfect week, On streak, Strong comebacks and a count of "Challenge not completed" (no names).
2. Momentum Weekly: the fleet's numbers and the buddy crews ranked by their average progress.

Pure drawing (data in, PNG bytes out). Server fonts have no emoji, so medals (top three only) and personal emojis are
pasted in as Twemoji pictures (owner 2026-12-12), drawn like Discord shows them; without the pictures, plain shapes.
"""

from __future__ import annotations

import io
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ..domain.calendar import WeekId
from ..domain.scoring import format_percent
from . import twemoji

W = 840
PAD = 40
NAVY_TOP, NAVY_BOTTOM = (30, 58, 107), (14, 26, 51)
ORANGE, ORANGE_LIGHT = (255, 138, 61), (255, 179, 122)
WHITE, SOFT, MUTED = (242, 244, 248), (221, 229, 242), (175, 192, 221)
TRACK, BOX = (44, 63, 100), (36, 54, 92)
GOLD, SILVER, BRONZE = (245, 197, 66), (201, 209, 220), (208, 138, 78)
STREAK_BLUE, COMEBACK_RED = (96, 165, 250), (248, 113, 87)
DARK = (20, 28, 46)
MAX_PEOPLE = 40

_FONT_DIRS = (Path("C:/Windows/Fonts"), Path("/usr/share/fonts/truetype/dejavu"))
_FONT_FILES = {False: ("segoeui.ttf", "DejaVuSans.ttf"), True: ("segoeuib.ttf", "DejaVuSans-Bold.ttf")}
_fonts: dict[tuple[int, bool], ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}


def font(size: int, bold: bool = False):
    key = (size, bold)
    if key not in _fonts:
        for d in _FONT_DIRS:
            for name in _FONT_FILES[bold]:
                if (d / name).exists():
                    _fonts[key] = ImageFont.truetype(str(d / name), size)
                    break
            if key in _fonts:
                break
        else:
            _fonts[key] = ImageFont.load_default(size)
    return _fonts[key]


def medal_level(progress: Fraction) -> int:
    """Medals by level, not place, so several people can share one (owner 2026-12-12): 🥇 90%+ · 🥈 80% · 🥉 70%.
    0 = no medal."""
    return 1 if progress >= 90 else 2 if progress >= 80 else 3 if progress >= 70 else 0


@dataclass(frozen=True)
class PersonRow:
    rank: int                  # medal level: 1 🥇, 2 🥈, 3 🥉, 0 none (only for members who made the challenge)
    name: str
    progress: Fraction
    perfect: bool = False      # 100% and every check-in on time
    streak: int = 0            # consecutive weeks finishing the challenge (shown from 2)
    comeback: bool = False     # 🔥 strong comeback
    emoji: str = ""            # their personal emoji, before the name
    made: bool = True          # ⛵ made the challenge; out members are listed too, below, without a medal (12-12)


@dataclass(frozen=True)
class CrewRow:
    rank: int
    names: tuple[str, ...]
    progress: Fraction
    emojis: tuple[str, ...] = ()   # each boat-mate's personal emoji, same order as names


def clean_name(name: str) -> str:
    """Drop characters the fonts can't draw (emoji, symbols), keep letters and accents."""
    kept = "".join(ch for ch in name if ord(ch) <= 0xFFFF and unicodedata.category(ch)[0] in "LNPZM")
    return " ".join(kept.split()) or "Member"


def _w(draw: ImageDraw.ImageDraw, text: str, f) -> float:
    return draw.textlength(text, font=f)


def _fit(draw: ImageDraw.ImageDraw, text: str, f, width: float) -> str:
    if _w(draw, text, f) <= width:
        return text
    while text and _w(draw, text + "…", f) > width:
        text = text[:-1]
    return text.rstrip() + "…"


def _wrap(draw: ImageDraw.ImageDraw, items: Sequence[str], f, width: float, sep: str = " · ") -> list[str]:
    lines: list[str] = []
    cur = ""
    for it in items:
        cand = f"{cur}{sep}{it}" if cur else it
        if cur and _w(draw, cand, f) > width:
            lines.append(cur)
            cur = _fit(draw, it, f, width)
        else:
            cur = _fit(draw, cand, f, width) if not cur else cand
    if cur:
        lines.append(cur)
    return lines


def _background(h: int) -> Image.Image:
    grad = Image.new("RGB", (1, 2))
    grad.putpixel((0, 0), NAVY_TOP)
    grad.putpixel((0, 1), NAVY_BOTTOM)
    return grad.resize((W, h), Image.Resampling.BILINEAR)


def _bar(img: Image.Image, x0: int, y0: int, x1: int, h: int, pct: float) -> None:
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((x0, y0, x1, y0 + h), radius=h // 2, fill=TRACK)
    fill_w = round((x1 - x0) * max(0.0, min(100.0, pct)) / 100)
    if fill_w <= 0:
        return
    fill_w = max(fill_w, h)
    grad = Image.new("RGB", (2, 1))
    grad.putpixel((0, 0), ORANGE)
    grad.putpixel((1, 0), ORANGE_LIGHT)
    strip = grad.resize((fill_w, h), Image.Resampling.BILINEAR)
    mask = Image.new("L", (fill_w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, fill_w - 1, h - 1), radius=h // 2, fill=255)
    img.paste(strip, (x0, y0), mask)


MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}


def _emoji(img: Image.Image, x: int, cy: int, emoji: str, size: int) -> bool:
    """Paste a Twemoji picture with its left edge at x, centred on cy. False if there's no picture for it."""
    pic = twemoji.image(emoji, size) if emoji else None
    if pic is None:
        return False
    img.paste(pic, (int(x), int(cy - size / 2)), pic)
    return True


def _named(img: Image.Image, d: ImageDraw.ImageDraw, x: int, cy: int, parts: Sequence[tuple[str, str]], f,
           width: float, size: int = 22) -> None:
    """Names with their emoji pictures in front ("🦋 Ana · 🐢 Ben"), cut to fit ``width``."""
    end = x + width
    for i, (emoji, name) in enumerate(parts):
        if i:
            sep = " · "
            if x + _w(d, sep, f) >= end:
                return
            d.text((x, cy), sep, font=f, fill=MUTED, anchor="lm")
            x += _w(d, sep, f)
        if emoji and twemoji.has(emoji) and x + size + 8 < end:
            _emoji(img, x, cy, emoji, size)
            x += size + 7
        text = _fit(d, name, f, end - x)
        if not text:
            return
        d.text((x, cy), text, font=f, fill=WHITE, anchor="lm")
        x += _w(d, text, f)
        if text != name:
            return


def _rank(d: ImageDraw.ImageDraw, cx: int, cy: int, rank: int, r: int = 16, img: Image.Image | None = None) -> None:
    """🥇🥈🥉 for the top three (ties share them), a plain number after (owner 2026-12-12)."""
    size = 2 * r - 2
    if img is not None and rank in MEDALS and _emoji(img, cx - size // 2, cy, MEDALS[rank], size):
        return
    color = {1: GOLD, 2: SILVER, 3: BRONZE}.get(rank)
    f = font(17, True)
    if color:
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color)
        d.text((cx, cy), str(rank), font=f, fill=DARK, anchor="mm")
    else:
        d.text((cx, cy), str(rank), font=f, fill=MUTED, anchor="mm")


def _pill(d: ImageDraw.ImageDraw, x: int, cy: int, text: str, color) -> int:
    f = font(12, True)
    w = int(_w(d, text, f)) + 16
    d.rounded_rectangle((x, cy - 11, x + w, cy + 11), radius=11, fill=color)
    d.text((x + w / 2, cy), text, font=f, fill=DARK, anchor="mm")
    return x + w + 6


def _header(d: ImageDraw.ImageDraw, left: str, accent: str, right: str, sub: str, preview: bool) -> int:
    f = font(32, True)
    d.text((PAD, 34), left, font=f, fill=WHITE)
    d.text((PAD + _w(d, left + " ", f), 34), accent, font=f, fill=ORANGE)
    rf = font(19)
    d.text((W - PAD, 46), right, font=rf, fill=MUTED, anchor="ra")
    y = 86
    d.text((PAD, y), sub, font=font(19), fill=MUTED)
    y += 34
    if preview:
        d.text((PAD, y), "PREVIEW · not posted", font=font(16, True), fill=ORANGE)
        y += 28
    return y + 10


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


# ------------------------------------------------------------------------------------------- 1. standings

def standings_png(week: WeekId, people: Sequence[PersonRow], not_completed: int, *, preview: bool = False) -> bytes:
    scratch = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    people = [replace(p, name=clean_name(p.name)) for p in people]
    shown = list(people[:MAX_PEOPLE])
    extra = len(people) - len(shown)
    row_h = 38
    box_w = (W - 2 * PAD - 14) // 2
    bf = font(17)
    perfect = [p.name for p in people if p.perfect]
    streaks = [f"{p.name} · {p.streak} weeks" for p in sorted(people, key=lambda p: (-p.streak, p.rank)) if p.streak >= 2]
    comebacks = [p.name for p in people if p.comeback]
    boxes = [
        ("Perfect week", GOLD, _wrap(scratch, perfect, bf, box_w - 32) or ["—"]),
        ("On streak", STREAK_BLUE, streaks or ["—"]),
        ("Strong comebacks", COMEBACK_RED, _wrap(scratch, comebacks, bf, box_w - 32) or ["—"]),
        ("Challenge not completed", MUTED, []),
    ]

    def box_h(lines: Sequence[str]) -> int:
        return 54 + max(1, len(lines)) * 26

    row1 = max(box_h(boxes[0][2]), box_h(boxes[1][2]))
    row2 = max(box_h(boxes[2][2]), 100)
    body = (len(shown) * row_h + (30 if extra else 0)) if shown else 60
    h = 120 + (28 if preview else 0) + 46 + body + 24 + row1 + 14 + row2 + 94

    img = _background(h)
    d = ImageDraw.Draw(img)
    y = _header(d, "CREW", "STANDINGS", f"Week {week.iso_week} · {week.iso_year}",
                "⛵ made the challenge · everyone's progress", preview)
    d.text((PAD, y), "Progress", font=font(21, True), fill=WHITE)
    y += 40
    boat_x, name_x, bar_x0, bar_x1, pct_r, tag_x = PAD + 40, PAD + 74, PAD + 250, W - PAD - 330, W - PAD - 250, W - PAD - 236
    if not shown:
        d.text((PAD, y + 10), "Nobody had goals this week. A fresh start is one Sunday away.",
               font=font(18), fill=SOFT)
        y += 60
    for p in shown:
        cy = y + row_h // 2
        if p.made and p.rank:
            _rank(d, PAD + 16, cy, p.rank, img=img)
        if p.made and not _emoji(img, boat_x, cy, "⛵", 24):
            d.text((boat_x, cy), "•", font=font(19, True), fill=ORANGE, anchor="lm")
        _named(img, d, name_x, cy, [(p.emoji, p.name)], font(19, True), bar_x0 - name_x - 14)
        _bar(img, bar_x0, cy - 9, bar_x1, 18, float(p.progress))
        d.text((pct_r, cy), format_percent(p.progress, 0), font=font(19, True), fill=WHITE, anchor="rm")
        x = tag_x
        if p.perfect:
            x = _pill(d, x, cy, "PERFECT", GOLD)
        if p.streak >= 2:
            x = _pill(d, x, cy, f"STREAK {p.streak}", STREAK_BLUE)
        if p.comeback:
            _pill(d, x, cy, "COMEBACK", COMEBACK_RED)
        y += row_h
    if extra:
        d.text((name_x, y + 4), f"+{extra} more", font=font(17), fill=MUTED)
        y += 30
    y += 24
    for i, (title, color, lines) in enumerate(boxes):
        col, rowi = i % 2, i // 2
        bx = PAD + col * (box_w + 14)
        by = y if rowi == 0 else y + row1 + 14
        bh = row1 if rowi == 0 else row2
        d.rounded_rectangle((bx, by, bx + box_w, by + bh), radius=14, fill=BOX)
        d.ellipse((bx + 16, by + 20, bx + 28, by + 32), fill=color)
        d.text((bx + 38, by + 26), title, font=font(18, True), fill=WHITE, anchor="lm")
        if i == 3:
            d.text((bx + 16, by + 48), str(not_completed), font=font(30, True), fill=ORANGE)
            nx = bx + 16 + _w(d, str(not_completed) + " ", font(30, True))
            d.text((nx, by + 62), "member" if not_completed == 1 else "members", font=bf, fill=SOFT)
            continue
        for j, line in enumerate(lines):
            d.text((bx + 16, by + 48 + j * 26), _fit(d, line, bf, box_w - 32), font=bf, fill=SOFT)
    y += row1 + 14 + row2 + 26
    d.text((W // 2, y + 8), "PERFECT 100% and on time  ·  STREAK weeks in a row  ·  COMEBACK came back strong",
           font=font(15), fill=MUTED, anchor="mm")
    d.text((W // 2, y + 32), "Medals for the challenge crew: gold 90%+  ·  silver 80%+  ·  bronze 70%+",
           font=font(15), fill=MUTED, anchor="mm")
    return _png(img)


# ------------------------------------------------------------------------------------------- 2. crews

def crews_png(week: WeekId, theme_name: str, finished: int, average: Fraction | None, checkins: int,
              crews: Sequence[CrewRow], *, preview: bool = False) -> bytes:
    row_h = 46
    shown = [replace(c, names=tuple(clean_name(n) for n in c.names)) for c in crews[:MAX_PEOPLE]]
    body = len(shown) * row_h if shown else 50
    h = 120 + (28 if preview else 0) + 110 + 50 + body + 80
    img = _background(h)
    d = ImageDraw.Draw(img)
    y = _header(d, "MOMENTUM", "WEEKLY", f"Week {week.iso_week} · {theme_name} week", "How the crew did last week",
                preview)
    stats = [(str(finished), "finished the challenge"), (format_percent(average, 0) if average is not None else "—",
             "group average"), (str(checkins), "check-ins")]
    sw = (W - 2 * PAD - 28) // 3
    for i, (big, small) in enumerate(stats):
        x = PAD + i * (sw + 14)
        d.rounded_rectangle((x, y, x + sw, y + 92), radius=14, fill=BOX)
        d.text((x + sw / 2, y + 36), big, font=font(32, True), fill=ORANGE, anchor="mm")
        d.text((x + sw / 2, y + 70), small, font=font(16), fill=SOFT, anchor="mm")
    y += 92 + 26
    d.text((PAD, y), "Boats", font=font(22, True), fill=WHITE)
    y += 44
    names_x, bar_x0, bar_x1, pct_r = PAD + 50, PAD + 400, W - PAD - 84, W - PAD
    if not shown:
        d.text((PAD, y + 6), "No boats this week.", font=font(18), fill=SOFT)
        y += 50
    for c in shown:
        cy = y + row_h // 2
        _rank(d, PAD + 18, cy, c.rank, r=18, img=img)
        emojis = c.emojis if len(c.emojis) == len(c.names) else ("",) * len(c.names)
        _named(img, d, names_x, cy, list(zip(emojis, c.names, strict=True)), font(19, True), bar_x0 - names_x - 16)
        _bar(img, bar_x0, cy - 12, bar_x1, 24, float(c.progress))
        d.text((pct_r, cy), format_percent(c.progress, 0), font=font(21, True), fill=WHITE, anchor="rm")
        y += row_h
    d.text((W // 2, y + 36), "Every boat that showed up moved the crew forward. Small steps count.", font=font(17),
           fill=MUTED, anchor="mm")
    return _png(img)
