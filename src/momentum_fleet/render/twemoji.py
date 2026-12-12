"""Twemoji pictures for the images the bot draws (owner 2026-12-12): the server has no emoji font, so medals and
personal emojis are pasted in as Discord-style pictures. Emoji graphics by Twemoji (CC-BY 4.0)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PIL import Image

from ..domain.emojis import twemoji_code

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "twemoji"


def path(emoji: str) -> Path | None:
    for code in dict.fromkeys((twemoji_code(emoji), twemoji_code(emoji + "\ufe0f"))):
        p = ASSETS / f"{code}.png"
        if p.exists():
            return p
    return None


def has(emoji: str) -> bool:
    return path(emoji) is not None


@lru_cache(maxsize=256)
def image(emoji: str, size: int) -> Image.Image | None:
    p = path(emoji)
    if p is None:
        return None
    return Image.open(p).convert("RGBA").resize((size, size), Image.LANCZOS)
