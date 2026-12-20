"""Personal channel names for new members. Pure: no Discord imports."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

NAME_MAX = 90          # Discord allows 100; leave room for a "-2" suffix
ABOUT_MAX = 600
WORKING_ON_MAX = 600
LOCATION_MAX = 100
GOAL_MAX = 200
EXTRA_MAX = 600

# "What do you hope to get out of this group?" (pick up to 3). Keys are stored; labels can change.
HOPES: dict[str, str] = {
    "accountability": "🤝 Accountability",
    "consistency": "📅 Consistency",
    "motivation": "🔥 Motivation",
    "friends": "💬 Making friends",
    "back_on_track": "🔄 Getting back on track",
}
HOPES_MAX = 3

# Optional interests (owner 2026-12-20): the tags of the introductions forum, so people find others like them. Discord
# allows 20 tags in a forum and 5 on a post. Keys are stored; the emoji and name are the tag.
INTERESTS: dict[str, tuple[str, str]] = {
    "fitness": ("💪", "Fitness"), "reading": ("📚", "Reading"), "music": ("🎵", "Music"), "art": ("🎨", "Art"),
    "cooking": ("🍳", "Cooking"), "travel": ("✈️", "Travel"), "nature": ("🌿", "Nature"), "pets": ("🐾", "Pets"),
    "gaming": ("🎮", "Gaming"), "movies": ("🎬", "Movies"), "business": ("💼", "Business"), "tech": ("💻", "Tech"),
    "faith": ("🙏", "Faith"), "parenting": ("👶", "Parenting"), "languages": ("🗣️", "Languages"),
}
INTERESTS_MAX = 5
LOVES_MAX = 200

# Card header when no country is given: one friendly emoji per member (the same every time their card is redrawn).
FALLBACK_EMOJI = ("⭐", "🚀", "🌟", "🔥", "🌈", "⚡", "🌻", "🦋", "🎯", "🌊", "🍀", "🌙")


def header_emoji(location: str, user_id: int) -> str:
    from .flags import country_code, flag
    code = country_code(location)
    return flag(code) if code else FALLBACK_EMOJI[user_id % len(FALLBACK_EMOJI)]


def hope_labels(keys) -> str:
    return ", ".join(HOPES[k] for k in keys if k in HOPES)


def interest_labels(keys) -> str:
    return ", ".join(" ".join(INTERESTS[k]) for k in keys if k in INTERESTS)


def city(location: str) -> str:
    """The first part of "Toronto, Canada, 29", for a short title; never just an age."""
    first = next((p.strip() for p in (location or "").split(",") if p.strip()), "")
    return "" if first.isdigit() else first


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
