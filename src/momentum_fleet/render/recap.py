"""Momentum Weekly: a short written recap of last week, posted Tuesday morning from the bot's own records.

Recognition only, no ranking. Mentions are shown but never ping (the post is sent with no allowed mentions).
"""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction

from ..domain.calendar import WeekId
from ..domain.scoring import format_percent
from ..domain.themes import Theme
from ..texts import messages
from .layout import CONTENT_MAX, mention
from .leaderboard import LeaderRow

MAX_NAMES = 10   # keeps the post short (and under Discord's 2,000 characters)


def _names(ids: Sequence[int]) -> str:
    shown = " ".join(mention(u) for u in ids[:MAX_NAMES])
    return shown + (f" +{len(ids) - MAX_NAMES} more" if len(ids) > MAX_NAMES else "")


def render_recap(*, week: WeekId, theme: Theme, eligible: Sequence[LeaderRow], lost: int, checkins: int,
                 comebacks: Sequence[tuple[int, int]], next_theme: Theme | None, preview: bool = False) -> str:
    lines = ["🔎 **PREVIEW — not posted**"] if preview else []
    lines += [messages.RECAP_TITLE.format(week=week, square=theme.square, name=theme.name), messages.RECAP_INTRO, ""]
    finished = len(eligible)
    if finished:
        avg = sum((r.progress for r in eligible), Fraction(0)) / finished
        lines.append(messages.RECAP_FINISHED.format(n=finished, avg=format_percent(avg, 0)))
    else:
        lines.append(messages.RECAP_NOBODY)
    lines.append(messages.RECAP_CHECKINS.format(n=checkins))
    if finished:
        top = max(r.progress for r in eligible)
        lines.append(messages.RECAP_TOP.format(members=_names([r.user_id for r in eligible if r.progress == top])))
        every = [r.user_id for r in eligible if r.constancy == 100]
        if every:
            lines.append(messages.RECAP_EVERY_DAY.format(n=len(every)))
        strict = sum(1 for r in eligible if r.strict)
        if strict:
            lines.append(messages.RECAP_STRICT.format(n=strict))
    if comebacks:
        lines.append(messages.RECAP_COMEBACKS.format(members=_names([u for u, _ in comebacks])))
    if lost:
        lines.append(messages.RECAP_LOST.format(n=lost))
    if next_theme is not None:
        lines += ["", messages.RECAP_MINDSET.format(square=next_theme.square, name=next_theme.name,
                                                    quote=next_theme.quote, line=next_theme.line)]
    lines += ["", messages.RECAP_FOOTER]
    text = "\n".join(lines)
    return text if len(text) <= CONTENT_MAX else text[:CONTENT_MAX - 1] + "…"
