"""Discord limits and safe pagination helpers."""

from __future__ import annotations

from collections.abc import Sequence

CONTENT_MAX = 2000
EMBED_TITLE_MAX = 256
EMBED_DESCRIPTION_MAX = 4096
EMBED_TOTAL_MAX = 6000
SELECT_OPTIONS_MAX = 25
SELECT_LABEL_MAX = 100
SELECT_DESCRIPTION_MAX = 100
BUTTON_LABEL_MAX = 80
MODAL_INPUTS_MAX = 5
ATTACHMENTS_PER_MESSAGE = 10

def discord_len(text: str) -> int:
    """Discord counts length in UTF-16 code units for most limits; this is the safe upper bound."""
    return len(text.encode("utf-16-le")) // 2


def pages[T](items: Sequence[T], size: int) -> list[Sequence[T]]:
    if size <= 0:
        raise ValueError("page size must be positive")
    return [items[i:i + size] for i in range(0, len(items), size)] or [items[:0]]


def clamp_page(page: int, count: int) -> int:
    return max(0, min(page, max(0, count - 1)))


def truncate(text: str, limit: int) -> str:
    if discord_len(text) <= limit:
        return text
    out = []
    n = 0
    for ch in text:
        w = discord_len(ch)
        if n + w > limit - 1:
            break
        out.append(ch)
        n += w
    return "".join(out) + "…"


def split_text(lines: Sequence[str], limit: int = CONTENT_MAX) -> list[str]:
    """Join lines into chunks no longer than ``limit``, never splitting a line unless it alone is too long."""
    chunks: list[str] = []
    current = ""
    for line in lines:
        line = truncate(line, limit)
        candidate = f"{current}\n{line}" if current else line
        if discord_len(candidate) > limit:
            chunks.append(current)
            current = line
        else:
            current = candidate
    if current or not chunks:
        chunks.append(current)
    return chunks


def mention(user_id: int) -> str:
    """A member mention; anonymized members (negative placeholder ids) show as a neutral label."""
    return f"<@{user_id}>" if user_id > 0 else "_former member_"
