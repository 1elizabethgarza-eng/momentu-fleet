"""Introductions as a forum (owner 2026-12-20): one post per member, so people scroll through faces instead of one long
chat, search by name, filter by interest, and say hi inside that person's post.

Each post goes out with the member's own name and picture, through a webhook of the forum (Discord shows its small APP
tag), and always silently. The text is a plain message, not a card, so the list shows a preview of it, and the picture is
a real attachment, so the gallery shows it. There are no buttons: members edit from their own channel or 🪪 My intro.
Their monthly progress stays on the card in their own channel, so a check-in never touches the forum.

In a forum, a post and its first message have the same id: that's how an intro's refs say "this one is in the forum".
"""

from __future__ import annotations

import asyncio
import io
import logging
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

import discord

from ..domain.intros import INTERESTS, city, header_emoji, hope_labels, interest_labels
from ..render.layout import AVATARS
from ..texts import intros as txt
from . import as_member, notify, photos
from .publisher import NO_MENTIONS

if TYPE_CHECKING:
    from ..bot import MomentumBot
    from ..db.repos.intros import Intro

log = logging.getLogger(__name__)
RENDER = "intro_forum"           # render_state kind: what the post shows now, so nothing is edited without a change
SIDE = 512
NO_PICTURE = Path(__file__).resolve().parent.parent / "assets" / "boat_icon.png"     # members without any picture
# What the bot needs in the forum, as Discord names it there.
NEEDED = {"view_channel": "View Channel", "manage_channels": "Manage Channel", "manage_webhooks": "Manage Webhooks",
          "send_messages": "Create Posts", "send_messages_in_threads": "Send Messages in Posts",
          "attach_files": "Attach Files", "manage_threads": "Manage Posts"}


def is_forum(channel: Any) -> bool:
    return getattr(channel, "type", None) == discord.ChannelType.forum


def in_forum(intro: Intro) -> bool:
    return bool(intro.intro_message_id) and intro.intro_message_id == intro.intro_channel_id


def link(intro_guild: int, post_id: int) -> str:
    return f"https://discord.com/channels/{intro_guild}/{post_id}/{post_id}"


def missing_permissions(forum: Any, me: Any) -> list[str]:
    have = forum.permissions_for(me)
    return [label for name, label in NEEDED.items() if not getattr(have, name, False)]


# ------------------------------------------------------------------ what a post shows


def title(intro: Intro, name: str, personal: str | None) -> str:
    """"🔥 Charlene · Toronto"; their personal emoji, or their flag (a custom emoji can't be in a title)."""
    emoji = personal if personal and not personal.startswith("<") else header_emoji(intro.location, intro.user_id)
    place = city(intro.location)
    return f"{emoji} {name}{f' · {place}' if place else ''}"[:100]


def body(intro: Intro, own_channel: int | None) -> str:
    lines = []
    if intro.main_goal:
        lines.append(txt.CARD_GOAL.format(goal=intro.main_goal))
    if intro.location:
        lines.append(txt.CARD_FROM.format(location=intro.location))
    if hope_labels(intro.hopes):
        lines.append(txt.CARD_HOPES.format(hopes=hope_labels(intro.hopes)))
    if interest_labels(intro.interests):
        lines.append(txt.CARD_INTERESTS.format(interests=interest_labels(intro.interests)))
    if intro.loves:
        lines.append(txt.CARD_LOVES.format(loves=intro.loves))
    if intro.extra:
        lines.append(txt.CARD_EXTRA.format(extra=intro.extra))
    if not lines:
        lines.append(txt.FORUM_EMPTY)
    if own_channel:
        lines.append(txt.CARD_CHANNEL.format(channel=f"<#{own_channel}>"))
    return "\n".join(lines)[:2000]


def _tags(forum: Any, intro: Intro) -> list[Any]:
    wanted = {INTERESTS[k][1].lower() for k in intro.interests if k in INTERESTS}
    return [t for t in forum.available_tags if t.name.lower() in wanted][:5]


async def _avatar_url(bot: MomentumBot, guild_id: int, user_id: int) -> str | None:
    """Their picture, a bit bigger than on the cards; a brand-new member's isn't remembered yet, so it's looked up."""
    url = await bot.repos.members.picture(guild_id, user_id) or AVATARS.get(user_id)      # 🖼️ My picture wins
    if not url:
        guild = bot.get_guild(guild_id)
        try:
            url = (await guild.fetch_member(user_id)).display_avatar.url if guild else None
        except discord.HTTPException as exc:
            log.info("No picture for the intro of %s: %s", user_id, exc)
    return re.sub(r"([?&]size=)\d+", rf"\g<1>{SIDE}", url) if url else None


async def _picture(bot: MomentumBot, url: str | None) -> discord.File:
    data = None
    if url and "/embed/avatars/" not in url:         # Discord's plain default picture says nothing about them
        try:
            data = await asyncio.to_thread(photos.jpeg, await bot.http.get_from_cdn(url), SIDE, True)
        except Exception as exc:                      # gone, broken or not a picture
            log.info("Intro picture not usable: %s", exc)
    if data is None:
        return discord.File(io.BytesIO(NO_PICTURE.read_bytes()), "momentum-crew.png")
    return discord.File(io.BytesIO(data), "picture.jpg")


async def _look(bot: MomentumBot, intro: Intro, name: str) -> tuple[str, str, str | None]:
    member = await bot.repos.members.get(intro.guild_id, intro.user_id)
    personal = await bot.repos.members.personal_emoji(intro.guild_id, intro.user_id)
    return (title(intro, name, personal), body(intro, member.personal_channel_id if member else None),
            await _avatar_url(bot, intro.guild_id, intro.user_id))


def _state(head: str, text: str, intro: Intro, url: str | None, before: str = "") -> str:
    """What the post shows: its words, then its picture. A picture we couldn't look up counts as unchanged."""
    picture = notify.content_hash([url or ""]) if url or not before else before.partition(":")[2]
    return f"{notify.content_hash([head, text, ','.join(intro.interests)])}:{picture}"


# ------------------------------------------------------------------ Discord


async def ensure_tags(forum: Any) -> Any:
    """Add the interest tags the forum doesn't have yet (the owner's own tags stay). Returns the forum to use."""
    have = {t.name.lower() for t in forum.available_tags}
    new = [discord.ForumTag(name=name, emoji=emoji) for emoji, name in INTERESTS.values() if name.lower() not in have]
    new = new[:max(0, 20 - len(forum.available_tags))]
    if not new:
        return forum
    return await forum.edit(available_tags=[*forum.available_tags, *new], reason="Interest tags for intros") or forum


async def post(bot: MomentumBot, forum: Any, intro: Intro, name: str) -> str:
    """Make the member's post and remember it. Returns its link."""
    gid, uid, now = intro.guild_id, intro.user_id, bot.clock.now()
    head, text, url = await _look(bot, intro, name)
    common = {"applied_tags": _tags(forum, intro), "allowed_mentions": NO_MENTIONS, "silent": True}
    post_id = None
    for _ in range(2):            # twice: the remembered webhook may have been deleted in Discord
        hook = await as_member._hook(bot, forum, create=True)
        if hook is None:
            break
        try:
            msg = await hook.send(text, username=name[:80], avatar_url=url, file=await _picture(bot, url),
                                  thread_name=head, wait=True, **common)
        except discord.NotFound:
            as_member._hooks.pop(forum.id, None)
            continue
        except discord.HTTPException as exc:          # e.g. a name Discord doesn't allow: the bot posts it
            log.warning("Intro of %s not posted with their name, posting as the bot: %s", uid, exc)
            break
        post_id = msg.id
        await bot.repos.messages.put(gid, as_member.KIND, str(msg.id), forum.id, hook.id, now)
        break
    if post_id is None:
        made = await forum.create_thread(name=head, content=text, file=await _picture(bot, url), **common)
        post_id = made.message.id
    await bot.repos.intros.set_refs(gid, uid, now, intro_channel_id=post_id, intro_message_id=post_id)
    await bot.repos.renders.put(gid, RENDER, str(uid), _state(head, text, intro, url), now)
    return link(gid, post_id)


async def update(bot: MomentumBot, intro: Intro, name: str) -> None:
    """Bring the post up to date, only if something it shows changed. NotFound when someone deleted it."""
    gid, uid, post_id = intro.guild_id, intro.user_id, intro.intro_message_id
    head, text, url = await _look(bot, intro, name)
    shown = await bot.repos.renders.get(gid, RENDER, str(uid))
    before = shown[0] if shown else ""
    state = _state(head, text, intro, url, before)
    if before == state:
        return
    thread = bot.get_channel(post_id) or await bot.fetch_channel(post_id)
    if thread.archived:                               # a quiet post is closed by Discord and can't be edited
        await thread.edit(archived=False)
    kw: dict[str, Any] = {"content": text, "allowed_mentions": NO_MENTIONS}
    if before.partition(":")[2] != state.partition(":")[2]:
        kw["attachments"] = [await _picture(bot, url)]
    forum = thread.parent
    ref = await bot.repos.messages.get(gid, as_member.KIND, str(post_id))
    if ref is None:
        await thread.get_partial_message(post_id).edit(**kw)
    else:
        hook = await as_member._hook(bot, forum, create=False) if forum else None
        if hook is None:                              # its webhook was deleted: nobody can edit that post any more
            log.warning("The intro post of %s can't be updated: its webhook is gone", uid)
            return
        await hook.edit_message(post_id, thread=thread, **kw)
    tags = _tags(forum, intro) if forum else []
    if thread.name != head or {t.id for t in thread.applied_tags} != {t.id for t in tags}:
        # the owner's own tags on the post stay
        ours = {name.lower() for _, name in INTERESTS.values()}
        keep = [t for t in thread.applied_tags if t.name.lower() not in ours]
        await thread.edit(name=head, applied_tags=[*tags, *keep][:5])
    await bot.repos.renders.put(gid, RENDER, str(uid), state, bot.clock.now())


async def remove(bot: MomentumBot, intro: Intro) -> None:
    """Privacy deletion: the whole post goes, with the hellos in it."""
    thread = bot.get_channel(intro.intro_message_id) or await bot.fetch_channel(intro.intro_message_id)
    await thread.delete(reason="Member's data deleted")
    await bot.repos.messages.forget(intro.guild_id, as_member.KIND, str(intro.intro_message_id))


async def move(bot: MomentumBot, forum: Any, only: int | None = None) -> tuple[int, list[str]]:
    """Post every intro that isn't in the forum yet (``only``: just that member's). Safe to run again. The old cards
    are left where they are. Returns (how many were posted, the names that failed)."""
    from .intro_ui import card_name
    gid = bot.cfg.guild.guild_id
    guild = bot.get_guild(gid)
    done, failed = 0, []
    forum = await ensure_tags(forum)
    for intro in await bot.repos.intros.everyone(gid):
        if in_forum(intro) or (only is not None and intro.user_id != only):
            continue
        name = card_name(intro, "Member")
        try:
            await guild.fetch_member(intro.user_id)
        except discord.NotFound:
            continue                                  # they left the server
        except discord.HTTPException:
            failed.append(name)
            continue
        try:
            await post(bot, forum, intro, name)
            done += 1
        except discord.HTTPException as exc:
            log.warning("Intro of %s not moved to the forum: %s", intro.user_id, exc)
            failed.append(name)
    return done, failed
