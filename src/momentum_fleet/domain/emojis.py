"""Personal emoji (owner request 2026-12-12): the picker's list, the built-in blocked list and Twemoji file names.

Pure: no Discord, no files. A typed emoji is accepted only if it is exactly one emoji that the bundled Twemoji
pictures cover (render/twemoji.py), so it can be drawn on the Monday images too.
"""

from __future__ import annotations

DEFAULT = "⚓"

PICKS = ("🦋", "🐢", "🌻", "🦊", "🐬", "🌟", "🔥", "🌈", "🦉", "🍀",
         "🐝", "🌙", "🦁", "🌊", "🚀", "🎵", "🌸", "🐼", "⚡", "🏔️")

# Rude or confusing ones (🛟 is the card's "out of the challenge" icon). Admins can add or allow emojis.
BLOCKED = frozenset({"🖕", "🍆", "🍑", "💦", "👅", "💩", "🔞", "🤬", "🔫", "💀", "☠️", "☠", "🛟"})

ZWJ = "\u200d"
VS16 = "\ufe0f"


def twemoji_code(emoji: str) -> str:
    """Twemoji's file name for an emoji: lowercase hex code points joined by '-', without U+FE0F unless the
    sequence has a zero-width joiner (Twemoji's own rule)."""
    chars = emoji if ZWJ in emoji else emoji.replace(VS16, "")
    return "-".join(f"{ord(ch):x}" for ch in chars)


def clean(text: str) -> str:
    return "".join((text or "").split())


def is_blocked(emoji: str, rules: dict[str, bool]) -> bool:
    """Built-in list plus admin changes (True = blocked, False = allowed)."""
    for key in {emoji, emoji.replace(VS16, "")}:
        if key in rules:
            return rules[key]
    return emoji in BLOCKED or emoji.replace(VS16, "") in BLOCKED
