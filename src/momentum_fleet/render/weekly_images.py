"""The two Monday images in weekly-leaderboard (owner request 2026-12-07), replacing the text leaderboard and
the Tuesday recap:

1. Momentum Crew Progress: everyone with goals, by progress, with medals by level, PERFECT / STREAK / COMEBACK tags,
   and boxes (only those with somebody in them), "So close to the next medal!" among them.
2. Your Boat Placement: the boats ranked by their average, the record and the score to beat.

And This Week's Boats (owner 2026-12-28): Monday's new boats, names underneath; from Saturday with how everyone is doing.

Pure drawing (data in, PNG bytes out), in the look of the owner's final logos (2026-12-20): navy sea, brushed copper and
dark wood, cut out of the logos themselves (assets/). Server fonts have no emoji, so personal emojis are Twemoji pictures.
"""

from __future__ import annotations

import io
import math
import random
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, replace
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from ..domain.calendar import WeekId
from ..domain.scoring import format_percent
from . import twemoji

W = 840
PAD = 40
# Owner 2026-12-20: colors sampled from the final Momentum Crew logos; the wood and copper are cut out of them.
NAVY_TOP, NAVY_BOTTOM = (10, 32, 70), (5, 18, 42)
ORANGE, ORANGE_LIGHT = (238, 146, 84), (255, 190, 122)
WHITE, SOFT, MUTED = (250, 244, 237), (236, 226, 215), (208, 193, 180)
TRACK, BOX = (44, 63, 100), (12, 32, 66)
GOLD, SILVER, BRONZE = (245, 197, 66), (201, 209, 220), (208, 138, 78)
STREAK_BLUE, COMEBACK_RED = (96, 165, 250), (248, 113, 87)
DARK = (20, 28, 46)
UP_GREEN = (74, 222, 128)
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
    change: Fraction | None = None   # points up or down from their last week with goals (owner 2026-12-14)


@dataclass(frozen=True)
class CrewRow:
    rank: int
    names: tuple[str, ...]
    progress: Fraction
    emojis: tuple[str, ...] = ()   # each boat-mate's personal emoji, same order as names


def clean_name(name: str) -> str:
    """Drop characters the fonts can't draw (emoji, symbols), keep letters and accents. Fancy letters (𝕊𝕠𝕝𝕖𝕚𝕝) become
    plain ones."""
    plain = unicodedata.normalize("NFKC", name)
    kept = "".join(ch for ch in plain if ord(ch) <= 0xFFFF and unicodedata.category(ch)[0] in "LNPZM")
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


def _noise(w: int, h: int, seed: int) -> Image.Image:
    return Image.frombytes("L", (w, h), random.Random(seed).randbytes(w * h))


ASSETS = Path(__file__).resolve().parent.parent / "assets"


@lru_cache(maxsize=8)
def _asset(name: str) -> Image.Image:
    """Pieces of the owner's final logos: crest (round logo), boat, wood and copper."""
    with Image.open(ASSETS / f"{name}.png") as im:
        im.load()
        return im.copy()


@lru_cache(maxsize=64)
def _copper(w: int, h: int) -> Image.Image:
    """Brushed copper from the logo's sail, stretched along its brush lines, a little lighter at the top."""
    src = _asset("copper").convert("RGB")
    part = src if h >= 40 else src.crop((0, 40, src.width, 40 + max(h, 24)))
    part = part.resize((w, h), Image.Resampling.BICUBIC)
    light = Image.linear_gradient("L").resize((w, h)).point(lambda v: 255 - v * 60 // 255)
    return ImageEnhance.Brightness(ImageChops.multiply(part, Image.merge("RGB", (light,) * 3))).enhance(1.12)


@lru_cache(maxsize=16)
def _wood(w: int, h: int) -> Image.Image:
    """Dark wood from the logo's ring, in mirrored planks."""
    src = _asset("wood").convert("RGB")
    out = Image.new("RGB", (w, h))
    for y in range(0, h, src.height):
        for x in range(-(y * 3 % src.width), w, src.width):
            out.paste(src if y // src.height % 2 == 0 else ImageOps.flip(src), (x, y))
    return out


def _copper_text(img: Image.Image, xy: tuple[float, float], text: str, f, anchor: str = "la") -> None:
    """Text cut out of copper, with a soft shadow, like the letters on the logo."""
    x0, y0, x1, y1 = (int(v) for v in ImageDraw.Draw(img).textbbox(xy, text, font=f, anchor=anchor))
    size = (x1 - x0 + 8, y1 - y0 + 8)
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).text((xy[0] - x0 + 3, xy[1] - y0 + 3), text, font=f, fill=255, anchor=anchor)
    img.paste((4, 11, 26), (x0 - 2, y0 - 1), mask.filter(ImageFilter.GaussianBlur(1.5)))
    img.paste(ImageEnhance.Brightness(_copper(*size)).enhance(1.18), (x0 - 3, y0 - 3), mask)


FRAME = 18


def _waves(h: int) -> Image.Image:
    """Navy with soft waves, like the sea behind the boat on the square logo."""
    grad = Image.new("RGB", (1, 2))
    grad.putpixel((0, 0), NAVY_TOP)
    grad.putpixel((0, 1), NAVY_BOTTOM)
    img = grad.resize((W, h), Image.Resampling.BILINEAR)
    sea = Image.new("L", (W, h), 0)
    d = ImageDraw.Draw(sea)
    rnd = random.Random(7)
    for i, y0 in enumerate(range(-30, h + 30, 17)):
        a, b, shift = 9 + rnd.random() * 5, 5 + rnd.random() * 4, i * 0.42
        line = [(x, y0 + a * math.sin(x / 74 + shift) + b * math.sin(x / 31 - shift * 1.7)) for x in range(-10, W + 20, 10)]
        d.line(line, fill=rnd.choice((70, 110, 160)), width=rnd.choice((3, 5, 8)), joint="curve")
    sea = sea.filter(ImageFilter.GaussianBlur(2.2)).point(lambda v: v * 30 // 100)
    img.paste((74, 84, 122), (0, 0), sea)
    cloth = _noise(W, h, 3).point(lambda v: v * 5 // 256)
    return ImageChops.add(img, Image.merge("RGB", (cloth,) * 3), 1, -2)


def _background(h: int) -> Image.Image:
    """The sea, in a wooden frame with copper edges: the logo's ring around the whole picture."""
    img = _waves(h)
    inner = FRAME - 3
    img.paste(_copper(W, 3), (0, 0))
    img.paste(_wood(W, inner - 3), (0, 3))
    img.paste(_wood(W, inner - 3), (0, h - inner))
    img.paste(_copper(W, 3), (0, h - 3))
    side = _wood(h, inner - 3).transpose(Image.Transpose.ROTATE_90)
    edge = _copper(h, 3).transpose(Image.Transpose.ROTATE_90)
    for x_wood, x_edge in ((3, 0), (W - inner, W - 3)):
        img.paste(side.crop((0, 3, inner - 3, h - 3)), (x_wood, 3))
        img.paste(edge, (x_edge, 0))
    img.paste(_copper(W - 2 * inner, 3), (inner, inner))
    img.paste(_copper(W - 2 * inner, 3), (inner, h - FRAME))
    short = edge.crop((0, inner, 3, h - inner))
    img.paste(short, (inner, inner))
    img.paste(short, (W - FRAME, inner))
    return img


def _rounded(size: tuple[int, int], radius: float) -> Image.Image:
    mask = Image.new("L", (size[0] * 3, size[1] * 3), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] * 3 - 1, size[1] * 3 - 1), radius=radius * 3, fill=255)
    return mask.resize(size, Image.Resampling.LANCZOS)


PLANK_H = 48


def _plank(img: Image.Image, y: int, text: str) -> None:
    """The week's good news on a wooden sign with a copper edge."""
    w = W - 2 * PAD
    img.paste(_copper(w, PLANK_H), (PAD, y), _rounded((w, PLANK_H), 12))
    img.paste(_wood(w - 6, PLANK_H - 6), (PAD + 3, y + 3), _rounded((w - 6, PLANK_H - 6), 9))
    d = ImageDraw.Draw(img)
    f = font(21, True)
    for pt in range(21, 13, -1):
        f = font(pt, True)
        if _w(d, text, f) <= w - 40:
            break
    _copper_text(img, (W / 2, y + PLANK_H / 2), _fit(d, text, f, w - 40), f, "mm")


def _medal(img: Image.Image, cx: int, cy: int, kind: int, label: str = "", r: int = 14) -> None:
    """A metal coin: a star for a level (gold, silver, bronze), or the place number for the boat race."""
    k, size = 4, 2 * r
    metal = ImageOps.autocontrast(_copper(size, size).convert("L"), cutoff=2)
    dark, mid, light = {1: ((176, 122, 20), (244, 196, 62), (255, 236, 150)),
                        2: ((120, 130, 146), (196, 205, 217), (246, 249, 252)),
                        3: ((112, 58, 30), (178, 104, 62), (226, 156, 108))}[kind]
    coin = ImageOps.colorize(metal, dark, light, mid=mid)
    rim = Image.new("L", (size * k, size * k), 0)
    e = ImageDraw.Draw(rim)
    e.ellipse((0, 0, size * k - 1, size * k - 1), fill=255)
    img.paste(tuple(v * 6 // 10 for v in dark), (cx - r, cy - r), rim.resize((size, size), Image.Resampling.LANCZOS))
    face = Image.new("L", (size * k, size * k), 0)
    ImageDraw.Draw(face).ellipse((6, 6, size * k - 7, size * k - 7), fill=255)
    img.paste(coin, (cx - r, cy - r), face.resize((size, size), Image.Resampling.LANCZOS))
    if label:
        ImageDraw.Draw(img).text((cx, cy), label, font=font(round(r * 1.2), True), fill=(44, 26, 14), anchor="mm")
        return
    star = Image.new("L", (size * k, size * k), 0)
    c = size * k / 2
    pts = [(c + rad * math.sin(i * math.pi / 5), c - rad * math.cos(i * math.pi / 5))
           for i in range(10) for rad in ((r * k * 0.66) if i % 2 == 0 else (r * k * 0.28),)]
    ImageDraw.Draw(star).polygon(pts, fill=255)
    img.paste((60, 34, 16), (cx - r, cy - r), star.resize((size, size), Image.Resampling.LANCZOS))


@lru_cache(maxsize=8)
def _boat_icon(size: int) -> Image.Image:
    boat = _asset("boat").convert("RGBA")
    boat.thumbnail((size, size), Image.Resampling.LANCZOS)
    return boat


def _boat(img: Image.Image, x: int, cy: int, size: int) -> None:
    """The logo's own boat, with its left edge at x."""
    boat = _boat_icon(size)
    img.paste(boat, (x, cy - boat.height // 2), boat)


def _change(d: ImageDraw.ImageDraw, x: int, cy: int, change: Fraction) -> int:
    """▲ 12% green, ▼ 5% red, = the same: against their own last week."""
    f, txt = font(15, True), format_percent(abs(change), 0)
    if not change:
        d.text((x, cy), "same", font=f, fill=MUTED, anchor="lm")
        return x + int(_w(d, "same", f))
    color, s = (UP_GREEN, 1) if change > 0 else (COMEBACK_RED, -1)
    d.polygon([(x, cy + 5 * s), (x + 12, cy + 5 * s), (x + 6, cy - 5 * s)], fill=color)
    d.text((x + 17, cy), txt, font=f, fill=color, anchor="lm")
    return x + 17 + int(_w(d, txt, f))


def _box(img: Image.Image, x0: int, y0: int, x1: int, y1: int) -> None:
    """A panel with a thin copper edge."""
    size = (x1 - x0 + 1, y1 - y0 + 1)
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=14, outline=170, width=2)
    ImageDraw.Draw(img).rounded_rectangle((x0, y0, x1, y1), radius=14, fill=BOX)
    img.paste(_copper(*size), (x0, y0), mask)


def _bar(img: Image.Image, x0: int, y0: int, x1: int, h: int, pct: float) -> None:
    """A wooden track filled with copper."""
    w = x1 - x0
    img.paste(ImageEnhance.Brightness(_wood(w, h)).enhance(0.8), (x0, y0), _rounded((w, h), h / 2))
    fill_w = round(w * max(0.0, min(100.0, pct)) / 100)
    if fill_w > 0:
        fill_w = max(fill_w, h)
        img.paste(_copper(w, h).crop((0, 0, fill_w, h)), (x0, y0), _rounded((fill_w, h), h / 2))


def _emoji(img: Image.Image, x: int, cy: int, emoji: str, size: int) -> bool:
    """Paste a Twemoji picture with its left edge at x, centred on cy. False if there's no picture for it."""
    pic = twemoji.image(emoji, size) if emoji else None
    if pic is None:
        return False
    if emoji == "⚓":      # the one everybody starts with: copper, like the logo (it was dark blue on navy)
        img.paste(_copper(*pic.size), (int(x), int(cy - size / 2)), pic.getchannel("A"))
    else:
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


def _names_font(d: ImageDraw.ImageDraw, names: Sequence[str], width: float, size: int = 22):
    """The biggest bold font (19 down to 14) that shows every name in full (owner 2026-12-20)."""
    for pt in range(19, 13, -1):
        f = font(pt, True)
        if sum(_w(d, n, f) + size + 8 for n in names) + _w(d, " · ", f) * (len(names) - 1) <= width:
            break
    return f


def _place(img: Image.Image, cx: int, cy: int, rank: int) -> None:
    """Gold, silver and bronze coins for the first three boats (ties share them), a plain number after."""
    if rank in (1, 2, 3):
        _medal(img, cx, cy, rank, str(rank), 16)
    else:
        ImageDraw.Draw(img).text((cx, cy), str(rank), font=font(17, True), fill=MUTED, anchor="mm")


def _pill(d: ImageDraw.ImageDraw, x: int, cy: int, text: str, color) -> int:
    f = font(12, True)
    w = int(_w(d, text, f)) + 16
    d.rounded_rectangle((x, cy - 11, x + w, cy + 11), radius=11, fill=color)
    d.text((x + w / 2, cy), text, font=f, fill=DARK, anchor="mm")
    return x + w + 6


HEADER = 168        # where the content starts, below the title and the logo


def _header(img: Image.Image, left: str, accent: str, week: str, sub: str, preview: bool) -> int:
    d = ImageDraw.Draw(img)
    f = font(32, True)
    d.text((PAD, 38), left, font=f, fill=WHITE)
    _copper_text(img, (PAD + _w(d, left + " ", f), 38), accent, f)
    wf = font(19, True)
    d.text((PAD, 87), week, font=wf, fill=SOFT)
    if preview:
        d.text((PAD + _w(d, week + "    ", wf), 90), "PREVIEW · not posted", font=font(16, True), fill=ORANGE)
    d.text((PAD, 117), sub, font=font(18), fill=MUTED)
    _crest(img)
    return HEADER


def _crest(img: Image.Image, size: int = 122) -> None:
    """The round Momentum Crew logo in the top-right corner, big enough to read (owner 2026-12-20)."""
    crest = _asset("crest").convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
    x, y = W - FRAME - 14 - size, FRAME + 12
    shadow = Image.new("L", (size + 24, size + 24), 0)
    shadow.paste(crest.getchannel("A").point(lambda v: v * 150 // 255), (12, 14))
    img.paste((2, 8, 20), (x - 12, y - 12), shadow.filter(ImageFilter.GaussianBlur(5)))
    img.paste(crest, (x, y), crest)


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


# ------------------------------------------------------------------------------------------- 1. standings

LEVELS = ((90, "gold"), (80, "silver"), (70, "bronze"))


def so_close(people: Sequence[PersonRow], within: int = 5) -> list[str]:
    """Members of the challenge crew a few points short of their next medal: the push for the new week."""
    out = []
    for p in people:
        gap, metal = next(((lv - p.progress, m) for lv, m in reversed(LEVELS) if p.progress < lv), (None, ""))
        if p.made and gap is not None and gap <= within:
            out.append(f"{p.name} · {max(1, round(gap))}% from {metal}")
    return out


def headline(made: int, total: int) -> str:
    if not made:
        return "A new week is a fresh start. Let's go, crew!"
    if made == total:
        return "The whole crew made the challenge!" if total > 1 else "1 member made the challenge!"
    return f"{made} of {total} made the challenge!"


def standings_png(week: WeekId, people: Sequence[PersonRow], not_completed: int, *, preview: bool = False) -> bytes:
    scratch = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    people = [replace(p, name=clean_name(p.name)) for p in people]
    shown = list(people[:MAX_PEOPLE])
    extra = len(people) - len(shown)
    row_h = 40
    half, full = (W - 2 * PAD - 14) // 2, W - 2 * PAD
    bf = font(17)
    perfect = [p.name for p in people if p.perfect]
    streaks = [f"{p.name} · {p.streak} weeks" for p in sorted(people, key=lambda p: (-p.streak, p.rank)) if p.streak >= 2]
    comebacks = [p.name for p in people if p.comeback]
    missed = [p.name for p in people if not p.made]     # named, with a kind line under them (owner 2026-12-14)
    # Only the boxes with somebody in them (owner 2026-12-20): an empty "Perfect week —" helps nobody.
    items = [("Perfect week", GOLD, perfect), ("On streak", STREAK_BLUE, streaks),
             ("Strong comebacks", COMEBACK_RED, comebacks), ("So close to the next medal!", ORANGE, so_close(people)),
             ("Challenge not completed", MUTED, missed)]
    boxes = [b for b in items if b[2]]
    if not missed and not_completed:     # names unknown (e.g. "just for me"): the count, as before
        boxes.append(("Challenge not completed", MUTED, [f"{not_completed} member{'' if not_completed == 1 else 's'}"]))
    placed, y_box = [], 0
    for k in range(0, len(boxes), 2):
        pair = boxes[k:k + 2]
        bw = half if len(pair) == 2 else full
        drawn = [(t, c, _wrap(scratch, names, bf, bw - 32)) for t, c, names in pair]
        bh = max(54 + len(lines) * 26 + (24 if t == "Challenge not completed" else 0) for t, _, lines in drawn)
        placed += [(PAD + n * (half + 14), y_box, bw, bh, *b) for n, b in enumerate(drawn)]
        y_box += bh + 14
    body = (len(shown) * row_h + (30 if extra else 0)) if shown else 60
    h = HEADER + PLANK_H + 20 + body + 18 + y_box + 84

    img = _background(h)
    d = ImageDraw.Draw(img)
    y = _header(img, "MOMENTUM CREW", "PROGRESS", f"Week {week.iso_week} · {week.iso_year}",   # owner 2026-12-14
                "How everyone did on their own weekly goals", preview)
    _plank(img, y, headline(sum(p.made for p in people), len(people)))
    y += PLANK_H + 20
    boat_x, name_x, bar_x0, bar_x1, pct_r, tag_x = PAD + 36, PAD + 74, PAD + 250, W - PAD - 330, W - PAD - 250, W - PAD - 236
    if not shown:
        d.text((PAD, y + 10), "Nobody had goals this week. A fresh start is one Sunday away.",
               font=font(18), fill=SOFT)
        y += 60
    for p in shown:
        cy = y + row_h // 2
        if p.made and 1 <= p.rank <= 3:
            _medal(img, PAD + 14, cy, p.rank)
        if p.made:
            _boat(img, boat_x, cy, 30)
        room = bar_x0 - name_x - 14
        _named(img, d, name_x - 4, cy, [(p.emoji, p.name)], _names_font(d, (p.name,), room), room)
        _bar(img, bar_x0, cy - 10, bar_x1, 20, float(p.progress))
        d.text((pct_r, cy), format_percent(p.progress, 0), font=font(19, True), fill=WHITE, anchor="rm")
        x = tag_x
        if p.perfect:
            x = _pill(d, x, cy, "PERFECT", GOLD)
        if p.streak >= 2:
            x = _pill(d, x, cy, f"STREAK {p.streak}", STREAK_BLUE)
        if p.comeback:
            x = _pill(d, x, cy, "COMEBACK", COMEBACK_RED)
        if p.change is not None:
            _change(d, x + 2, cy, p.change)
        y += row_h
    if extra:
        d.text((name_x, y + 4), f"+{extra} more", font=font(17), fill=MUTED)
        y += 30
    y += 18
    for bx, by, bw, bh, title, color, lines in placed:
        by += y
        _box(img, bx, by, bx + bw, by + bh)
        d.ellipse((bx + 16, by + 20, bx + 28, by + 32), fill=color)
        d.text((bx + 38, by + 26), title, font=font(18, True), fill=WHITE, anchor="lm")
        if title == "Challenge not completed":
            d.text((bx + 16, by + bh - 20), "Keep on trying: it's about progress, not perfection!", font=font(13),
                   fill=MUTED, anchor="lm")
        for j, line in enumerate(lines):
            d.text((bx + 16, by + 48 + j * 26), _fit(d, line, bf, bw - 32), font=bf, fill=SOFT)
    _legend(img, y + y_box + 16, any(p.change is not None for p in people))
    words = [w for w, used in (("PERFECT = 100% and on time", perfect), ("STREAK = weeks in a row", streaks),
                               ("COMEBACK = came back strong", comebacks)) if used]
    d.text((W // 2, y + y_box + 44), "  ·  ".join(words) or "Small steps count.", font=font(14), fill=MUTED, anchor="mm")
    return _png(img)


def _legend(img: Image.Image, cy: int, change: bool) -> None:
    """What the pictures in the rows mean, drawn with the same pictures."""
    d, f = ImageDraw.Draw(img), font(15)
    parts = [("gold", "90%+"), ("silver", "80%+"), ("bronze", "70%+"), ("boat", "made the challenge")]
    parts += [("up", "since their last week")] if change else []
    width = sum(27 + _w(d, t, f) for _, t in parts) + 20 * (len(parts) - 1)
    x = (W - width) / 2
    for kind, text in parts:
        if kind == "boat":
            _boat(img, round(x), cy, 22)
        elif kind == "up":
            d.polygon([(x + 4, cy + 5), (x + 16, cy + 5), (x + 10, cy - 5)], fill=UP_GREEN)
        else:
            _medal(img, round(x) + 10, cy, ("gold", "silver", "bronze").index(kind) + 1, r=10)
        d.text((x + 27, cy), text, font=f, fill=MUTED, anchor="lm")
        x += 47 + _w(d, text, f)


# ------------------------------------------------------------------------------------------- 2. crews

@dataclass(frozen=True)
class BoatRecord:
    progress: Fraction
    names: tuple[str, ...]
    week_no: int


def boat_record(week: WeekId, crews: Sequence[CrewRow], before: BoatRecord | None) -> tuple[BoatRecord | None, bool]:
    """The best boat score ever, this week included, and whether this week set it (owner 2026-12-14)."""
    top = max(crews, key=lambda c: c.progress, default=None)
    if top is not None and top.progress > 0 and (before is None or top.progress > before.progress):
        return BoatRecord(top.progress, top.names, week.iso_week), before is not None
    return before, False


def _names_and(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1] if names else ""


def crews_png(week: WeekId, theme_name: str, finished: int, average: Fraction | None, record: BoatRecord | None,
              crews: Sequence[CrewRow], *, preview: bool = False) -> bytes:
    row_h = 52
    shown = [replace(c, names=tuple(clean_name(n) for n in c.names)) for c in crews[:MAX_PEOPLE]]
    best, new = boat_record(week, crews, record)
    body = len(shown) * row_h if shown else 50
    h = HEADER + PLANK_H + 18 + body + 16 + 92 + 88
    img = _background(h)
    d = ImageDraw.Draw(img)
    y = _header(img, "YOUR BOAT", "PLACEMENT", f"Week {week.iso_week} · {theme_name} week",   # owner 2026-12-14
                "Each boat's score is the average of its crew's goals", preview)
    if best is not None:     # who holds the record, so it's remembered (owner 2026-12-14)
        holders, pct = _names_and([clean_name(n) for n in best.names]), format_percent(best.progress, 0)
        _plank(img, y, f"NEW BOAT RECORD! {pct}: {holders}" if new
               else f"Boat record {pct}: {holders} · Week {best.week_no}")
    else:
        _plank(img, y, "Every boat that shows up moves the crew forward")
    y += PLANK_H + 18
    names_x, bar_x0, bar_x1, pct_r = PAD + 84, PAD + 420, W - PAD - 84, W - PAD
    if not shown:
        d.text((PAD, y + 6), "No boats this week.", font=font(18), fill=SOFT)
        y += 50
    for c in shown:
        cy = y + row_h // 2
        _place(img, PAD + 17, cy, c.rank)        # boats: medals by place, it's a race (owner 2026-12-14)
        _boat(img, PAD + 42, cy, 34)             # a boat on every row: this picture is the boats (owner 2026-12-14)
        emojis = c.emojis if len(c.emojis) == len(c.names) else ("",) * len(c.names)
        room = bar_x0 - names_x - 16
        _named(img, d, names_x, cy, list(zip(emojis, c.names, strict=True)), _names_font(d, c.names, room), room)
        _bar(img, bar_x0, cy - 13, bar_x1, 26, float(c.progress))
        d.text((pct_r, cy), format_percent(c.progress, 0), font=font(21, True), fill=WHITE, anchor="rm")
        y += row_h
    y += 16
    stats = [(str(finished), "made the challenge"),
             (format_percent(average, 0) if average is not None else "—", "crew average"),
             (format_percent(best.progress, 0) if best else "—", "boat score to beat")]
    sw = (W - 2 * PAD - 28) // 3
    for i, (big, small) in enumerate(stats):
        x = PAD + i * (sw + 14)
        _box(img, x, y, x + sw, y + 92)
        _copper_text(img, (x + sw / 2, y + 36), big, font(32, True), "mm")
        d.text((x + sw / 2, y + 70), small, font=font(16), fill=SOFT, anchor="mm")
    y += 92
    if best is not None:
        dare = f"Can your boat beat {format_percent(best.progress, 0)} this week?"
        _copper_text(img, (W / 2, y + 24), dare, font(18, True), "mm")
    else:
        d.text((W // 2, y + 24), "Small steps count.", font=font(17), fill=MUTED, anchor="mm")
    d.text((W // 2, y + 52), "Made the challenge = checked in every required day and stayed afloat all week.", font=font(14),
           fill=MUTED, anchor="mm")
    return _png(img)


# ------------------------------------------------------------------------------------------- 3. this week's boats
@dataclass(frozen=True)
class NewBoat:
    names: Sequence[str]
    emojis: Sequence[str]
    marks: Sequence[str] = ()          # ✅ ⏳ ⭐ 🛟 from Saturday; "" for nobody's mark
    strict: bool = False


BOAT_LEGEND = (("✅", "done"), ("⏳", "still going"), ("⭐", "made it up"), ("🛟", "out this week"))
BOAT_TOP, NAME_H, BOAT_GAP = 118, 34, 16


def boats_png(week: WeekId, boats: Sequence[NewBoat], stage: str = "") -> bytes:
    """One boat per boat with its crew underneath. ``stage``: "" (Monday), "saturday" or "final"."""
    cols = {1: 1, 2: 2, 4: 2}.get(len(boats), 3)
    rows = [boats[i:i + cols] for i in range(0, len(boats), cols)]
    heights = [BOAT_TOP + NAME_H * max(len(b.names) for b in r) + 16 for r in rows]
    shown = {m for b in boats for m in b.marks}
    legend = [x for x in BOAT_LEGEND if x[0] in shown]
    h = HEADER + sum(heights) + BOAT_GAP * len(rows) + (32 if legend else 0) + FRAME + 6
    sub, line = {"": ("", "Find your boat and say hi to your crew mates!"),
                 "saturday": (" · Saturday update", "There's still time to finish strong!"),
                 "final": (" · Final", "How every boat finished the week")}[stage]
    img = _background(h)
    y = _header(img, "THIS WEEK'S", "BOATS", f"Week {week.iso_week}{sub}", line, False)
    d = ImageDraw.Draw(img)
    icon, n, lead = _boat_icon(92), 0, 34 if shown else 0
    cw = (W - 2 * PAD - BOAT_GAP * (cols - 1)) // cols
    for row, rh in zip(rows, heights, strict=True):
        x0 = (W - cw * len(row) - BOAT_GAP * (len(row) - 1)) // 2
        for b in row:
            n += 1
            _box(img, x0, y, x0 + cw, y + rh)
            _boat(img, x0 + (cw - icon.width) // 2, y + 60, 92)
            _copper_text(img, (x0 + 18, y + 14), str(n), font(24, True))
            if b.strict:
                _emoji(img, x0 + cw - 42, y + 28, "⚔️", 24)
            room = cw - 40 - 32 - lead
            for pt in range(21, 14, -1):           # the biggest size that shows every name in full
                f = font(pt, True)
                if max(_w(d, name, f) for name in b.names) <= room:
                    break
            names = [_fit(d, name, f, room) for name in b.names]
            left = x0 + (cw - max(_w(d, name, f) for name in names) - 32 - lead) / 2
            for i, name in enumerate(names):
                cy = y + BOAT_TOP + 12 + NAME_H * i
                if i < len(b.marks) and b.marks[i]:
                    _emoji(img, left, cy, b.marks[i], 23)
                if not _emoji(img, left + lead, cy, b.emojis[i], 24):
                    _emoji(img, left + lead, cy, "⚓", 24)
                d.text((left + lead + 32, cy), name, font=f, fill=WHITE, anchor="lm")
            x0 += cw + BOAT_GAP
        y += rh + BOAT_GAP
    if legend:
        f = font(16)
        x = (W - sum(50 + _w(d, t, f) for _, t in legend) + 24) / 2
        for e, t in legend:
            _emoji(img, x, y + 10, e, 19)
            d.text((x + 26, y + 10), t, font=f, fill=MUTED, anchor="lm")
            x += 50 + _w(d, t, f)
    return _png(img)
