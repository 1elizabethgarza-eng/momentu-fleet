"""The optional reflection prompts (the weekly theme itself is in the new-week-goals post)."""

from __future__ import annotations

from ..domain.themes import Theme
from ..texts import community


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
