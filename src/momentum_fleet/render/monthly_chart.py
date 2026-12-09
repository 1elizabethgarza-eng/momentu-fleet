"""Monthly goals chart (owner request 2026-12-09): one bar per month, a dotted target line, the best month.

Pure drawing (data in, PNG bytes out), in the weekly images' colors and fonts. No emoji: server fonts have none.
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from PIL import Image, ImageDraw

from ..domain.goals import format_amount
from .weekly_images import BOX, MUTED, NAVY_BOTTOM, ORANGE, SOFT, TRACK, WHITE, font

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
