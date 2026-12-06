"""Startup validation: configured IDs exist and the bot has the permissions it needs there.

Works on duck-typed guild/channel objects so it can be tested without Discord.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .db.repos.guilds import ALL_CHANNEL_KEYS, CHANNEL_KEYS, GuildSettings
from .domain import permissions as perms


def granted_names(permissions: Any) -> set[str]:
    """Names of permission flags that are True on a discord.Permissions-like object."""
    names = set().union(*perms.REQUIRED.values())
    return {name for name in names if getattr(permissions, name, False)}


def permission_report(guild: Any, settings: GuildSettings, personal_channel_ids: Iterable[int] = ()) -> list[str]:
    """Human-readable problems. Empty list = ready."""
    problems: list[str] = []
    if guild is None:
        return [f"The bot is not in the configured server (guild ID {settings.guild_id})."]
    me = guild.me
    for key in ALL_CHANNEL_KEYS:
        cid = settings.channel(key)
        if not cid and key not in CHANNEL_KEYS:
            continue   # optional feature, not set up
        if not cid:
            problems.append(f"{key}: not configured (use /admin configure channel).")
            continue
        channel = guild.get_channel(cid)
        if channel is None:
            problems.append(f"{key}: channel {cid} not found or not visible to the bot.")
            continue
        check_key = key
        miss = perms.missing(check_key, granted_names(channel.permissions_for(me)))
        if miss:
            problems.append(f"{key} (#{channel.name}): missing {', '.join(miss)}.")
    for cid in personal_channel_ids:
        channel = guild.get_channel(cid)
        if channel is None:
            problems.append(f"Personal channel {cid} no longer exists; rebind it with /admin bind-member.")
            continue
        miss = perms.missing("personal", granted_names(channel.permissions_for(me)))
        if miss:
            problems.append(f"Personal channel #{channel.name}: missing {', '.join(miss)}.")
    return problems
