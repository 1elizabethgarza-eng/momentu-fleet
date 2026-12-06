"""Helpers for building stateless components routed by custom_id (see ui/router.py)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

import discord

from ..render.layout import BUTTON_LABEL_MAX, SELECT_LABEL_MAX, truncate

EPHEMERAL_TIMEOUT = 900  # seconds; the interaction token itself expires after 15 minutes


def cid(*parts: object) -> str:
    value = "mf:" + ":".join(str(p) for p in parts)
    if len(value) > 100:
        raise ValueError(f"custom_id too long: {value}")
    return value


def view(timeout: float | None = EPHEMERAL_TIMEOUT) -> discord.ui.View:
    return discord.ui.View(timeout=timeout)


def button(v: discord.ui.View, label: str, custom_id: str, *, style=discord.ButtonStyle.secondary, row: int | None = None,
           disabled: bool = False, emoji: str | None = None) -> None:
    v.add_item(discord.ui.Button(label=truncate(label, BUTTON_LABEL_MAX), custom_id=custom_id, style=style, row=row,
                                 disabled=disabled, emoji=emoji))


def link(v: discord.ui.View, label: str, url: str, row: int | None = None) -> None:
    v.add_item(discord.ui.Button(label=label, url=url, row=row))


def select(v: discord.ui.View, custom_id: str, options: Sequence[tuple[str, str, str]], *, placeholder: str,
           row: int | None = None, multi: bool = False, defaults: Iterable[str] = ()) -> None:
    """options: (label, value, description). At most 25 (callers paginate)."""
    chosen = set(defaults)
    opts = [discord.SelectOption(label=truncate(label, SELECT_LABEL_MAX), value=value,
                                 description=truncate(desc, 100) if desc else None, default=value in chosen)
            for label, value, desc in options[:25]]
    if not opts:
        return
    v.add_item(discord.ui.Select(custom_id=custom_id, options=opts, placeholder=placeholder, row=row,
                                 min_values=1 if not multi else 0, max_values=len(opts) if multi else 1))


def modal(title: str, custom_id: str, fields: Sequence[discord.ui.TextInput]) -> discord.ui.Modal:
    m = discord.ui.Modal(title=truncate(title, 45), custom_id=custom_id, timeout=EPHEMERAL_TIMEOUT)
    for f in fields[:5]:
        m.add_item(f)
    return m


def text_input(label: str, custom_id: str, *, default: str = "", required: bool = True, max_length: int = 100,
               placeholder: str = "", long: bool = False) -> discord.ui.TextInput:
    return discord.ui.TextInput(label=truncate(label, 45), custom_id=custom_id, default=default or None,
                                required=required, max_length=max_length, placeholder=placeholder or None,
                                style=discord.TextStyle.paragraph if long else discord.TextStyle.short)


def modal_select(label: str, custom_id: str, options: Sequence[tuple[str, str]], *, default: str = "",
                 description: str = "") -> discord.ui.Label:
    """A dropdown inside a modal (Discord Label component). options: (label, value); at most 25."""
    opts = [discord.SelectOption(label=truncate(text, SELECT_LABEL_MAX), value=value, default=value == default)
            for text, value in options[:25]]
    return discord.ui.Label(text=truncate(label, 45), description=description or None,
                            component=discord.ui.Select(custom_id=custom_id, options=opts, required=False,
                                                        min_values=0, max_values=1))


def modal_values(interaction: discord.Interaction) -> dict[str, str]:
    """Flatten submitted modal components (legacy action rows and Label wrappers) to {custom_id: value}."""
    out: dict[str, str] = {}

    def walk(items) -> None:
        for c in items or []:
            if "custom_id" in c and ("value" in c or "values" in c):
                out[c["custom_id"]] = c.get("value", ",".join(c.get("values", [])))
            walk(c.get("components"))
            if "component" in c:
                walk([c["component"]])

    walk((interaction.data or {}).get("components"))
    return out


def select_values(interaction: discord.Interaction) -> list[str]:
    return list((interaction.data or {}).get("values", []))


def jump(guild_id: int, channel_id: int, message_id: int | None = None) -> str:
    base = f"https://discord.com/channels/{guild_id}/{channel_id}"
    return f"{base}/{message_id}" if message_id else base
