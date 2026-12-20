"""Photos sent through a form: downloaded, turned the right way up, made smaller and cleaned of hidden data."""

from __future__ import annotations

import asyncio
import io
import logging

import discord

log = logging.getLogger(__name__)

MAX_BYTES = 25 * 1024 * 1024


def jpeg(data: bytes, side: int, square: bool = False) -> bytes:
    """Any photo as a modest JPEG without its hidden data (location, phone model); ``square`` keeps the middle."""
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(data)) as raw:
        im = ImageOps.exif_transpose(raw)
        if square:
            n = min(im.size)
            im = ImageOps.fit(im, (min(n, side), min(n, side)))
        else:
            im.thumbnail((side, side))
        im = im.convert("RGBA")
        flat = Image.new("RGB", im.size, "white")
        flat.paste(im, mask=im.getchannel("A"))
    out = io.BytesIO()
    flat.save(out, "JPEG", quality=85)
    return out.getvalue()


async def from_form(interaction: discord.Interaction, field: str, side: int,
                    square: bool = False) -> tuple[bytes | None, bool]:
    """(the photo ready to use or None, whether one was sent but can't be used)."""
    from . import podcast_ui
    att = podcast_ui.uploaded(interaction, field)
    if att is None:
        return None, False
    if int(att.get("size", 0)) > MAX_BYTES:
        return None, True
    try:
        data = await podcast_ui.fetch_attachment(interaction, att)
        return await asyncio.to_thread(jpeg, data, side, square), False
    except Exception as exc:      # not a picture, broken or too big
        log.info("Photo not usable: %s", exc)
        return None, True
