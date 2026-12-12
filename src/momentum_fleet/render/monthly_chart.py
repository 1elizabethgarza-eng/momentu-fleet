"""Monthly goals chart (owner request 2026-12-09): one bar per month, a dotted target line, the best month.
Also the 📅 Big Picture (owner 2026-12-12): every monthly goal's year in one picture.

Pure drawing (data in, PNG bytes out), in the weekly images' colors and fonts. No emoji: server fonts have none.
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from PIL import Image, ImageDraw

from ..domain.goals import format_amount
from .weekly_images import BOX, MUTED, NAVY_BOTTOM, ORANGE, SOFT, TRACK, WHITE, _fit, font

W, PANEL_H, PAD = 900, 300, 32
GREEN = (74, 222, 128)


@dataclass(frozen=True)
class MonthBar:
    label: str          # "Dec"
    done: Decimal
    target: Decimal


@dataclass(frozen=True)
class Panel:
    title: str          # "Phone calls (calls)"
    bars: Sequence[MonthBar]


def _panel(d: ImageDraw.ImageDraw, top: int, p: Panel) -> None:
    d.rounded_rectangle((PAD, top, W - PAD, top + PANEL_H - 16), 18, fill=BOX)
    d.text((PAD + 20, top + 14), p.title, font=font(26, True), fill=WHITE)
    best = max(p.bars, key=lambda b: b.done) if p.bars else None
    if best is not None and best.done > 0:
        d.text((W - PAD - 20, top + 18), f"Best: {best.label} · {format_amount(best.done)}", font=font(20),
               fill=SOFT, anchor="ra")
    base, height = top + PANEL_H - 60, PANEL_H - 120
    peak = max([b.done for b in p.bars] + [b.target for b in p.bars] + [Decimal(1)])
    n = max(1, len(p.bars))
    slot = (W - 2 * PAD - 60) / n
    bar_w = min(90, slot * 0.6)
    for i, b in enumerate(p.bars):
        cx = PAD + 30 + slot * (i + 0.5)
        h = float(b.done / peak) * height
        hit = b.target > 0 and b.done >= b.target
        d.rounded_rectangle((cx - bar_w / 2, base - height, cx + bar_w / 2, base), 8, fill=TRACK)
        if h > 0:
            d.rounded_rectangle((cx - bar_w / 2, base - h, cx + bar_w / 2, base), 8, fill=GREEN if hit else ORANGE)
        if b.target > 0:      # dotted target line over the bar
            ty = base - float(b.target / peak) * height
            x = cx - bar_w / 2 - 6
            while x < cx + bar_w / 2 + 6:
                d.line((x, ty, min(x + 6, cx + bar_w / 2 + 6), ty), fill=WHITE, width=3)
                x += 11
        d.text((cx, base - h - 8), format_amount(b.done), font=font(20, True), fill=WHITE, anchor="md")
        d.text((cx, base + 10), b.label, font=font(20), fill=MUTED, anchor="ma")


def render_chart(panels: Sequence[Panel]) -> bytes:
    h = PAD + PANEL_H * max(1, len(panels)) + PAD
    img = Image.new("RGB", (W, h), NAVY_BOTTOM)
    d = ImageDraw.Draw(img)
    for i, p in enumerate(panels):
        _panel(d, PAD + i * PANEL_H, p)
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()


# ------------------------------------------------------------------ 📅 Big Picture (owner 2026-12-12)

RED = (248, 113, 113)
MONTH_LETTERS = "JFMAMJJASOND"
CLOSE_AT = Decimal("0.8")       # 80%+ of the target is "close" (orange)


@dataclass(frozen=True)
class YearMonth:
    done: Decimal
    target: Decimal


@dataclass(frozen=True)
class YearRow:
    title: str                                   # "Workouts"
    unit: str                                    # "workouts"; "$" goes in front of the numbers
    months: Sequence[YearMonth | None]           # Jan..Dec; None = no target that month (not set yet, or ahead)
    started: Decimal | None = None               # the year's first target, shown only when it differs from now
    now: Decimal | None = None

    @property
    def done(self) -> Decimal:
        return sum((m.done for m in self.months if m), Decimal(0))

    @property
    def planned(self) -> Decimal:
        return sum((m.target for m in self.months if m), Decimal(0))


def _amount(x: Decimal, unit: str) -> str:
    return f"${format_amount(x)}" if unit == "$" else format_amount(x)


def square_color(m: YearMonth | None, current: bool):
    if m is None or m.target <= 0:
        return TRACK
    if current:
        return SOFT
    r = m.done / m.target
    return GREEN if r >= 1 else ORANGE if r >= CLOSE_AT else RED


def months_on_target(rows: Sequence[YearRow], current: int) -> tuple[int, int]:
    """(hit, counted) over finished months with a target; the month in progress doesn't count yet."""
    ms = [m for r in rows for i, m in enumerate(r.months) if m and m.target > 0 and i < current]
    return sum(1 for m in ms if m.done >= m.target), len(ms)


def _track(d: ImageDraw.ImageDraw, x0: float, y0: float, x1: float, h: int, pct: float) -> None:
    d.rounded_rectangle((x0, y0, x1, y0 + h), h // 2, fill=TRACK)
    if pct > 0:
        d.rounded_rectangle((x0, y0, x0 + max(h, (x1 - x0) * min(1.0, pct)), y0 + h), h // 2, fill=ORANGE)


def render_big_picture(year: int, current: int, rows: Sequence[YearRow]) -> bytes:
    """All monthly goals for one year in one picture: a year line, then one row per goal with its year total and
    twelve month squares. `current` is the month in progress, 0 = January."""
    row_h, top = 92, PAD + 150
    h = top + row_h * max(1, len(rows)) + 70
    img = Image.new("RGB", (W, h), NAVY_BOTTOM)
    d = ImageDraw.Draw(img)
    d.text((PAD, PAD), "Big Picture", font=font(34, True), fill=WHITE)
    d.text((PAD + d.textlength("Big Picture  ", font=font(34, True)), PAD), str(year), font=font(34, True),
           fill=ORANGE)
    d.text((W - PAD, PAD + 12), "Jan - Dec", font=font(20), fill=MUTED, anchor="ra")
    hit, counted = months_on_target(rows, current)
    y = PAD + 62
    head = (f"Months on target: {hit} of {counted}  ·  {round(100 * hit / counted)}%" if counted
            else "Your first month is still going")
    d.text((PAD, y), head, font=font(22, True), fill=WHITE)
    _track(d, PAD, y + 38, W - PAD, 22, hit / counted if counted else 0.0)
    sq, gap, mx0 = 22, 5, 532
    for i, ch in enumerate(MONTH_LETTERS):
        d.text((mx0 + i * (sq + gap) + sq / 2, top - 26), ch, font=font(15, True), fill=MUTED, anchor="ma")
    y = top
    for r in rows:
        d.rounded_rectangle((PAD, y, W - PAD, y + row_h - 12), 14, fill=BOX)
        d.text((PAD + 18, y + 14), _fit(d, r.title, font(21, True), 200), font=font(21, True), fill=WHITE)
        unit = "" if r.unit == "$" else f" {r.unit}"
        amount = f"{_amount(r.done, r.unit)} of {_amount(r.planned, r.unit)}{unit}"
        d.text((PAD + 18, y + 44), _fit(d, amount, font(17), 200), font=font(17), fill=SOFT)
        pct = float(r.done / r.planned) if r.planned > 0 else 0.0
        _track(d, PAD + 230, y + 22, PAD + 400, 18, pct)
        d.text((PAD + 470, y + 31), f"{round(100 * pct)}%", font=font(20, True), fill=WHITE, anchor="rm")
        if r.started is not None and r.now is not None and r.started != r.now:
            d.text((PAD + 230, y + 50), f"Started at {_amount(r.started, r.unit)}/mo · now {_amount(r.now, r.unit)}/mo",
                   font=font(15), fill=MUTED)
        for i, m in enumerate(list(r.months)[:12]):
            sx = mx0 + i * (sq + gap)
            d.rounded_rectangle((sx, y + 22, sx + sq, y + 22 + sq), 5, fill=square_color(m, i == current))
        y += row_h
    lx = PAD
    for c, label in ((GREEN, "hit"), (ORANGE, "close (80%+)"), (RED, "low"), (SOFT, "this month"),
                     (TRACK, "not set")):
        d.rounded_rectangle((lx, y + 16, lx + 16, y + 32), 4, fill=c)
        d.text((lx + 24, y + 24), label, font=font(16), fill=MUTED, anchor="lm")
        lx += 24 + d.textlength(label, font=font(16)) + 28
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()
