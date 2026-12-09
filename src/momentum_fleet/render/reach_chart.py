"""Number goals trend chart (owner request 2026-12-09): the logged numbers as a line, a dotted target line, and the
start. Pure drawing (data in, PNG bytes out) in the monthly chart's style. No emoji: server fonts have none."""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from PIL import Image, ImageDraw

from .monthly_chart import GREEN, PAD, PANEL_H, W
from .weekly_images import BOX, MUTED, NAVY_BOTTOM, ORANGE, SOFT, WHITE, font


@dataclass(frozen=True)
class Trend:
    title: str                                   # "Weight (lb)"
    start: Decimal
    target: Decimal
    points: Sequence[tuple[date, Decimal]]
    fmt: object = str                            # value -> text (times as 25:30)


def _panel(d: ImageDraw.ImageDraw, top: int, t: Trend) -> None:
    fmt = t.fmt if callable(t.fmt) else str
    d.rounded_rectangle((PAD, top, W - PAD, top + PANEL_H - 16), 18, fill=BOX)
    d.text((PAD + 20, top + 14), t.title, font=font(26, True), fill=WHITE)
    d.text((W - PAD - 20, top + 18), f"Target: {fmt(t.target)}", font=font(20), fill=SOFT, anchor="ra")
    values = [t.start, t.target, *(v for _, v in t.points)]
    lo, hi = min(values), max(values)
    if hi == lo:
        hi = lo + 1
    left, right = PAD + 70, W - PAD - 40
    base, height = top + PANEL_H - 60, PANEL_H - 130

    def y(v: Decimal) -> float:
        return base - float((v - lo) / (hi - lo)) * height

    ty, x = y(t.target), float(left)
    while x < right:                               # dotted target line
        d.line((x, ty, min(x + 8, right), ty), fill=GREEN, width=3)
        x += 14
    d.text((left - 10, ty), fmt(t.target), font=font(18), fill=GREEN, anchor="rm")
    d.text((left - 10, y(t.start)), fmt(t.start), font=font(18), fill=MUTED, anchor="rm")
    pts = list(t.points)
    if not pts:
        d.text(((left + right) / 2, base - height / 2), "No numbers logged yet", font=font(22), fill=MUTED,
               anchor="mm")
        return
    first, last = pts[0][0], pts[-1][0]
    span = max(1, (last - first).days)
    xy = [(left + (right - left) * ((day - first).days / span if len(pts) > 1 else 0.5), y(v)) for day, v in pts]
    if len(xy) > 1:
        d.line(xy, fill=ORANGE, width=4, joint="curve")
    for px, py in xy:
        d.ellipse((px - 6, py - 6, px + 6, py + 6), fill=ORANGE)
    lx, ly = xy[-1]
    d.text((lx, ly - 12), fmt(pts[-1][1]), font=font(20, True), fill=WHITE, anchor="md")
    d.text((left, base + 12), f"{first:%b} {first.day}", font=font(18), fill=MUTED, anchor="la")
    if len(pts) > 1:
        d.text((right, base + 12), f"{last:%b} {last.day}", font=font(18), fill=MUTED, anchor="ra")


def render_trend(trends: Sequence[Trend]) -> bytes:
    h = PAD + PANEL_H * max(1, len(trends)) + PAD
    img = Image.new("RGB", (W, h), NAVY_BOTTOM)
    d = ImageDraw.Draw(img)
    for i, t in enumerate(trends):
        _panel(d, PAD + i * PANEL_H, t)
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()
