"""Weekly mindset post for main-board (master spec §4) and the optional reflection prompts."""

from __future__ import annotations

from ..domain.calendar import WeekId
from ..domain.themes import Theme
from ..texts import community
from ..texts.approved import PRINCIPLE


def render_theme_post(week: WeekId, theme: Theme) -> str:
    return "\n".join([
        community.THEME_POST_TITLE.format(square=theme.square, name=theme.name.upper(), week=week.short),
        f"{theme.square} *{theme.quote}*",
        theme.line,
        "",
        f"_{PRINCIPLE}_",
    ])


def render_reflection(slot: str, theme: Theme) -> str | None:
    """slot: mon | wed | sun. None when there is nothing to post (e.g. a theme without a question)."""
    if slot == "mon":
        return community.REFLECTION_MONDAY.format(name=theme.name, square=theme.square, quote=theme.quote,
                                                  line=theme.line)
    if slot == "wed":
        return community.REFLECTION_WEDNESDAY.format(question=theme.question) if theme.question else None
    if slot == "sun":
        return community.REFLECTION_SUNDAY.format(name=theme.name)
    raise ValueError(slot)
