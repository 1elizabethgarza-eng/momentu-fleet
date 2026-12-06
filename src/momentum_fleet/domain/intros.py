"""Personal channel names for new members. Pure: no Discord imports."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

NAME_MAX = 90          # Discord allows 100; leave room for a "-2" suffix
ABOUT_MAX = 600
WORKING_ON_MAX = 600


def channel_slug(text: str, fallback: str = "my-goals") -> str:
    """Discord text channel style: lowercase, words joined by dashes, letters/digits/dash/underscore only."""
    text = unicodedata.normalize("NFKC", text or "").lower().strip()
    out = []
    for ch in text:
        if ch.isalnum() or ch in "-_":
            out.append(ch)
        elif ch.isspace() or ch in "./|+":
            out.append("-")
    slug = re.sub(r"-{2,}", "-", "".join(out)).strip("-_")[:NAME_MAX].strip("-_")
    return slug or fallback


def unique_name(base: str, taken: Iterable[str]) -> str:
    """``base`` if free, else ``base-2``, ``base-3``…"""
    used = {t.lower() for t in taken}
    if base not in used:
        return base
    n = 2
    while f"{base}-{n}" in used:
        n += 1
    return f"{base}-{n}"
