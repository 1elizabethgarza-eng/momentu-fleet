"""Member introductions (owner request 2026-12-06).

A new member's first Get Started step: a five-field intro (name, city/country/age, main goal, what they
hope to get from the group, anything else); the name also names their channel. The bot then
1. creates their personal channel in the My Goals category (permissions synced with the category) and binds it,
2. pins an intro card there, with an **Edit intro** button only they can use,
3. posts the same card in the introductions channel (cards only: the owner sets it so members can't type there), or,
   when that channel is a forum, makes the member's own post in it (intro_forum, owner 2026-12-20),
4. welcomes them on main-board with a link to their intro, and tells the admins.
The intro is saved before anything is created, so a failed step can be finished later without retyping.
Existing members (who already have a channel) can add or edit their intro with /intro.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from ..domain.intros import (
    EXTRA_MAX,
    GOAL_MAX,
    HOPES,
    HOPES_MAX,
    INTERESTS,
    INTERESTS_MAX,
    LOCATION_MAX,
    LOVES_MAX,
    NAME_MAX,
    channel_slug,
    header_emoji,
    hope_labels,
    interest_labels,
    unique_name,
)
from ..render.layout import AVATARS
from ..texts import intros as txt
from . import components as c
from . import intro_forum
from .notify import post_to_id
from .publisher import NO_MENTIONS
from .router import UserFacingError, reply, route

if TYPE_CHECKING:
    from ..bot import MomentumBot
    from ..db.repos.intros import Intro

log = logging.getLogger(__name__)
CARD_COLOR = 0x5865F2
_busy: set[int] = set()   # members whose channel is being created right now (double-tap guard)


class ChannelError(RuntimeError):
    pass


def _gid(bot: MomentumBot, interaction: discord.Interaction) -> int:
    return interaction.guild_id or bot.cfg.guild.guild_id


def _display(interaction: discord.Interaction) -> str:
    return (getattr(interaction.user, "display_name", None) or getattr(interaction.user, "name", None)
            or "a new member")


# ------------------------------------------------------------------ cards


def card_name(intro: Intro, display: str) -> str:
    """The name the member gave in their intro, else their Discord name."""
    return intro.name or intro.channel_name or display


def plain_name(intro: Intro, display: str) -> str:
    """A brand-new member's name, safe to put in a message. Never a tag: it shows as
    "@unknown-user" to anyone whose app hasn't loaded them, and the bot learns their server name only later
    (owner 2026-12-20)."""
    return discord.utils.escape_markdown(card_name(intro, display))


def card_embed(intro: Intro, name: str, channel_id: int | None, month_lines: list[str] | None = None,
               personal: str | None = None) -> discord.Embed:
    lines = []
    if intro.location:
        lines.append(txt.CARD_FROM.format(location=intro.location))
    if intro.main_goal:
        lines.append(txt.CARD_GOAL.format(goal=intro.main_goal))
    if hope_labels(intro.hopes):
        lines.append(txt.CARD_HOPES.format(hopes=hope_labels(intro.hopes)))
    if interest_labels(intro.interests):
        lines.append(txt.CARD_INTERESTS.format(interests=interest_labels(intro.interests)))
    if intro.loves:
        lines.append(txt.CARD_LOVES.format(loves=intro.loves))
    if intro.extra:
        lines.append(txt.CARD_EXTRA.format(extra=intro.extra))
    if channel_id:
        lines.append(txt.CARD_CHANNEL.format(channel=f"<#{channel_id}>"))
    if month_lines:                       # 🎯 This month (owner 2026-12-09)
        lines += ["", *month_lines]
    who = f"{personal} {name}" if personal else name      # their personal emoji before their name (owner 2026-12-12)
    e = discord.Embed(title=txt.CARD_TITLE.format(emoji=header_emoji(intro.location, intro.user_id), name=who),
                      description="\n".join(lines), color=CARD_COLOR)
    e.set_footer(text=txt.CARD_FOOTER)
    if AVATARS.get(intro.user_id):   # their profile picture on the intro card (owner 2026-12-09)
        e.set_thumbnail(url=AVATARS[intro.user_id])
    return e


def card_view(user_id: int, monthly: bool = False) -> discord.ui.View:
    v = c.view(timeout=None)
    c.button(v, txt.EDIT_BUTTON, c.cid("in", "ed", user_id), emoji="✏️")
    c.button(v, "Monthly goals", c.cid("mo", "list", user_id), emoji="🎯")      # owner only (owner 2026-12-09)
    c.button(v, "Number goals", c.cid("rg", "list", user_id), emoji="🏁")       # reach a number (owner 2026-12-09)
    c.button(v, "My Emoji", c.cid("em", "open", user_id), emoji="😀")            # owner only (owner 2026-12-12)
    c.button(v, txt.INTERESTS_BUTTON, c.cid("in", "int", user_id), emoji="❤️")   # optional (owner 2026-12-20)
    if monthly:
        c.button(v, "Bars", c.cid("mo", "bars", user_id), emoji="📊")
    return v


async def month_lines(bot: MomentumBot, guild_id: int, user_id: int) -> list[str]:
    try:
        now = bot.clock.now()
        month = await bot.setup_svc.monthly.intro_lines(guild_id, user_id, now)
        reach = await bot.setup_svc.reach.intro_lines(guild_id, user_id, now)
        return month + ([""] if month and reach else []) + reach
    except Exception:
        log.exception("monthly lines for %s", user_id)
        return []


def intro_modal(custom_id: str, *, title: str, new: bool, intro: Intro | None = None,
                name: str = "") -> discord.ui.Modal:
    """Five fields: name (required), city/country/age, main goal, what they hope to get (pick list), anything else."""
    m = discord.ui.Modal(title=title, custom_id=custom_id, timeout=c.EPHEMERAL_TIMEOUT)
    m.add_item(c.text_input(txt.NAME_LABEL if new else txt.NAME_LABEL_EDIT, "name",
                            default=(intro.name if intro else "") or name, max_length=NAME_MAX,
                            placeholder=txt.NAME_PLACEHOLDER))
    m.add_item(c.text_input(txt.LOCATION_LABEL, "where", default=intro.location if intro else "", required=False,
                            max_length=LOCATION_MAX, placeholder=txt.LOCATION_PLACEHOLDER))
    m.add_item(c.text_input(txt.GOAL_LABEL, "goal", default=intro.main_goal if intro else "", required=False,
                            max_length=GOAL_MAX, placeholder=txt.GOAL_PLACEHOLDER))
    chosen = set(intro.hopes) if intro else set()
    m.add_item(discord.ui.Label(text=txt.HOPES_LABEL, description=txt.HOPES_HELP, component=discord.ui.Select(
        custom_id="hopes", required=False, min_values=0, max_values=HOPES_MAX,
        options=[discord.SelectOption(label=label, value=key, default=key in chosen) for key, label in HOPES.items()])))
    m.add_item(c.text_input(txt.EXTRA_LABEL, "extra", default=intro.extra if intro else "", required=False,
                            max_length=EXTRA_MAX, placeholder=txt.EXTRA_PLACEHOLDER, long=True))
    return m


def form(interaction: discord.Interaction) -> dict:
    """The submitted intro fields, cleaned."""
    v = c.modal_values(interaction)
    name = " ".join(v.get("name", "").split())
    if not name:
        raise UserFacingError("Please tell us your name.")
    hopes = tuple(h for h in dict.fromkeys(v.get("hopes", "").split(",")) if h in HOPES)[:HOPES_MAX]
    return {"name": name[:NAME_MAX], "location": _clean(v.get("where", ""))[:LOCATION_MAX].replace("\n", " "),
            "main_goal": _clean(v.get("goal", ""))[:GOAL_MAX], "hopes": hopes,
            "extra": _clean(v.get("extra", ""))[:EXTRA_MAX]}


def _clean(text: str) -> str:
    return "\n".join(" ".join(line.split()) for line in (text or "").strip().splitlines()).strip()


# ------------------------------------------------------------------ Discord side effects


async def _channel(bot: MomentumBot, cid: int):
    return bot.get_channel(cid) or await bot.fetch_channel(cid)


async def create_personal_channel(bot: MomentumBot, guild_id: int, user_id: int, wanted: str, display: str) -> int:
    s = await bot.repos.guilds.get(guild_id)
    cat_id = s.channel("my_goals_category") if s else 0
    if not cat_id:
        raise ChannelError("the My Goals category is not configured (/admin configure).")
    guild = bot.get_guild(guild_id)
    category = guild.get_channel(cat_id) if guild else None
    if guild is None or category is None:
        raise ChannelError("the My Goals category was not found.")
    name = unique_name(channel_slug(wanted, fallback=channel_slug(display)), [ch.name for ch in guild.channels])
    try:
        ch = await guild.create_text_channel(name, category=category, topic=f"{display}'s goals · Momentum Crew",
                                             reason="Momentum Crew: new member's personal channel")
    except discord.HTTPException as exc:
        raise ChannelError(f"Discord refused ({exc.status}: {exc.text or 'no details'}).") from None
    await bot.repos.members.bind_channel(guild_id, user_id, ch.id, bot.clock.now())
    await bot.repos.audit.record(guild_id=guild_id, actor_id=user_id, action="intro.channel", target=str(ch.id),
                                 now=bot.clock.now())
    return ch.id


async def post_cards(bot: MomentumBot, intro: Intro, display: str, *, welcome: bool) -> str | None:
    """Pin the card in the member's channel, post it in introductions and (once) welcome them on main-board.
    Returns a link to the intro (introductions copy if there is one)."""
    gid, uid = intro.guild_id, intro.user_id
    now = bot.clock.now()
    member = await bot.repos.members.get(gid, uid)
    own = member.personal_channel_id if member else None
    display = card_name(intro, display)
    months = await month_lines(bot, gid, uid)
    pe = await bot.repos.members.personal_emoji(gid, uid)
    embed = card_embed(intro, display, own, months, pe)        # no text above it: the card says "Meet {name}"
    refs: dict[str, int | None] = {}
    link = None
    if own and (not intro.card_message_id or intro.card_channel_id != own):   # none yet, or the channel was replaced
        msg = await (await _channel(bot, own)).send(embed=embed, view=card_view(uid, bool(months)),
                                                    allowed_mentions=NO_MENTIONS)
        refs.update(card_channel_id=own, card_message_id=msg.id)
        link = msg.jump_url
        try:
            await msg.pin(reason="Momentum Crew intro")
        except discord.HTTPException as exc:
            log.warning("Could not pin intro for %s: %s", uid, exc)
        if welcome:
            await post_goals_nudge(bot, gid, uid, msg.channel)
    s = await bot.repos.guilds.get(gid)
    intro_ch = s.channel("introductions") if s else 0
    place = await _channel(bot, intro_ch) if intro_ch and not intro.intro_message_id else None
    if place is not None and intro_forum.is_forum(place):
        link = await intro_forum.post(bot, place, intro, display)
    elif place is not None:
        msg = await place.send(embed=card_embed(intro, display, own, months, pe),
                               view=card_view(uid, bool(months)), allowed_mentions=NO_MENTIONS)
        refs.update(intro_channel_id=intro_ch, intro_message_id=msg.id)
        link = msg.jump_url
    await bot.repos.intros.set_refs(gid, uid, now, **refs)
    board = s.channel("main_board") if s else 0
    if welcome and board and not intro.welcome_message_id and link:
        text = txt.WELCOME.format(member=plain_name(intro, display), link=link,
                                  channel=f"<#{own}>" if own else "their channel")
        msg = await (await _channel(bot, board)).send(text, allowed_mentions=NO_MENTIONS)
        await bot.repos.intros.set_refs(gid, uid, now, welcome_message_id=msg.id)
    return link


GOALS_NUDGE = "goals_nudge"


async def post_goals_nudge(bot: MomentumBot, guild_id: int, user_id: int, channel) -> None:
    """Owner 2026-12-08: new members finished their intro, went to their new channel and never set goals. Under the
    intro card, a lone ⚓ Set My Goals button (same look as start-here's), sent silently. It is deleted when their
    first tracker is posted (publisher.publish_tracker). Members who already have a week never get it."""
    if await bot.repos.enrollments.for_member(guild_id, user_id, 1):
        return
    v = c.view(timeout=None)
    c.button(v, txt.GOALS_BUTTON, c.cid("su", "open"), style=discord.ButtonStyle.success, emoji="⚓")
    try:
        msg = await channel.send(view=v, silent=True, allowed_mentions=NO_MENTIONS)
    except discord.HTTPException as exc:
        log.info("Set My Goals button not posted for %s: %s", user_id, exc)
        return
    await bot.repos.messages.put(guild_id, GOALS_NUDGE, str(user_id), msg.channel.id, msg.id, bot.clock.now())


async def delete_goals_nudge(bot: MomentumBot, guild_id: int, user_id: int) -> None:
    ref = await bot.repos.messages.get(guild_id, GOALS_NUDGE, str(user_id))
    if ref is None:
        return
    try:
        ch = bot.get_channel(ref[0]) or await bot.fetch_channel(ref[0])
        await ch.get_partial_message(ref[1]).delete()  # type: ignore[union-attr]
    except (discord.NotFound, KeyError):
        pass
    except discord.HTTPException as exc:
        log.info("Set My Goals button %s not deleted: %s", ref[1], exc)
        return
    await bot.repos.messages.forget(guild_id, GOALS_NUDGE, str(user_id))


async def refresh_cards(bot: MomentumBot, intro: Intro, display: str) -> None:
    member = await bot.repos.members.get(intro.guild_id, intro.user_id)
    own = member.personal_channel_id if member else None
    pinned = (intro.card_channel_id, intro.card_message_id) if intro.card_channel_id == own else (None, None)
    months = await month_lines(bot, intro.guild_id, intro.user_id)
    pe = await bot.repos.members.personal_emoji(intro.guild_id, intro.user_id)
    for prefix, (ch_id, msg_id) in (("card", pinned), ("intro", (intro.intro_channel_id, intro.intro_message_id))):
        if not (ch_id and msg_id):                                    # (the old channel's card is skipped)
            continue
        try:
            if prefix == "intro" and intro_forum.in_forum(intro):
                await intro_forum.update(bot, intro, card_name(intro, display))
                continue
            await (await _channel(bot, ch_id)).get_partial_message(msg_id).edit(
                content=None, embed=card_embed(intro, card_name(intro, display), own, months, pe),
                view=card_view(intro.user_id, bool(months)))
        except discord.NotFound:                                      # deleted: forget it so post_cards re-posts it
            log.info("Intro card %s is gone; it will be posted again", msg_id)
            await bot.repos.intros.set_refs(intro.guild_id, intro.user_id, bot.clock.now(),
                                            **{f"{prefix}_channel_id": None, f"{prefix}_message_id": None})
        except discord.HTTPException as exc:
            log.info("Intro card %s not updated: %s", msg_id, exc)


async def delete_cards(bot: MomentumBot, intro: Intro | None) -> None:
    """Privacy deletion: remove the bot's intro cards (the member's own words). The welcome post stays."""
    if intro is None:
        return
    for ch_id, msg_id in ((intro.card_channel_id, intro.card_message_id),
                          (intro.intro_channel_id, intro.intro_message_id)):
        if ch_id and msg_id:
            try:
                if ch_id == msg_id:                   # their post in the introductions forum
                    await intro_forum.remove(bot, intro)
                    continue
                await (await _channel(bot, ch_id)).get_partial_message(msg_id).delete()
            except (discord.HTTPException, KeyError) as exc:
                log.info("Intro card %s not deleted: %s", msg_id, exc)
    await delete_goals_nudge(bot, intro.guild_id, intro.user_id)


async def _alert(bot: MomentumBot, guild_id: int, text: str) -> None:
    s = await bot.repos.guilds.get(guild_id)
    if s and s.alert_channel_id:
        try:
            await post_to_id(bot, s.alert_channel_id, text)
        except discord.HTTPException as exc:
            log.warning("Admin alert not posted: %s", exc)


# ------------------------------------------------------------------ flow


def _continue_view() -> discord.ui.View:
    v = c.view()
    c.button(v, "Continue", c.cid("gs", "open"), style=discord.ButtonStyle.success, emoji="➡️")
    return v


def _retry_view() -> discord.ui.View:
    v = c.view()
    c.button(v, "Create my channel", c.cid("in", "mk"), style=discord.ButtonStyle.success, emoji="📍")
    return v


async def start_intro(bot: MomentumBot, interaction: discord.Interaction) -> None:
    """Called by Get Started when the member has no personal channel yet."""
    intro = await bot.repos.intros.get(_gid(bot, interaction), interaction.user.id)
    if intro is not None:
        await reply(interaction, txt.CREATE_RETRY, view=_retry_view())
        return
    await interaction.response.send_modal(intro_modal(c.cid("in", "new"), title=txt.MODAL_TITLE, new=True,
                                                      name=_display(interaction)))


async def _finish(bot: MomentumBot, interaction: discord.Interaction, intro: Intro) -> None:
    gid, uid, display = intro.guild_id, intro.user_id, _display(interaction)
    if uid in _busy:
        raise UserFacingError("Hang on, your channel is being created. 🙂")
    _busy.add(uid)
    try:
        await interaction.response.defer(ephemeral=True, thinking=True)
        member = await bot.repos.members.get(gid, uid)
        if member is None or not member.personal_channel_id:
            try:
                await create_personal_channel(bot, gid, uid, intro.channel_name, display)
            except ChannelError as exc:
                await _alert(bot, gid, txt.ADMIN_FAILED.format(member=plain_name(intro, display), error=exc))
                await reply(interaction, txt.CHANNEL_FAILED)
                return
        await post_cards(bot, await bot.repos.intros.get(gid, uid), display, welcome=True)
        member = await bot.repos.members.get(gid, uid)
        channel = f"<#{member.personal_channel_id}>"
        await _alert(bot, gid, txt.ADMIN_NEW.format(member=plain_name(intro, display), channel=channel))
        await reply(interaction, txt.CREATED.format(channel=channel), view=_continue_view())
    finally:
        _busy.discard(uid)


@route("in", "new")
async def intro_submit(bot, interaction, args) -> None:
    f = form(interaction)
    gid, uid = _gid(bot, interaction), interaction.user.id
    now = bot.clock.now()
    await bot.repos.members.ensure(gid, uid, now)
    intro = await bot.repos.intros.save(gid, uid, now, channel_name=f["name"], **f)
    await _finish(bot, interaction, intro)


@route("in", "mk")
async def intro_make_channel(bot, interaction, args) -> None:
    intro = await bot.repos.intros.get(_gid(bot, interaction), interaction.user.id)
    if intro is None:
        await start_intro(bot, interaction)
        return
    await _finish(bot, interaction, intro)


@route("in", "show")
async def intro_show(bot, interaction, args) -> None:
    """🪪 My intro on the goals card: the intro card, privately, with its goals; Dismiss closes it (owner 2026-12-09)."""
    uid = int(args[0])
    gid = _gid(bot, interaction)
    intro = await bot.repos.intros.get(gid, uid)
    if intro is None:
        raise UserFacingError(txt.NO_INTRO_YET if uid == interaction.user.id else "They haven't made an intro card yet.")
    member = await bot.repos.members.get(gid, uid)
    own = member.personal_channel_id if member else None
    months = await month_lines(bot, gid, uid)
    extra = {"view": card_view(uid, bool(months))} if uid == interaction.user.id else {}   # their own: the buttons
    pe = await bot.repos.members.personal_emoji(gid, uid)
    await interaction.response.send_message(embed=card_embed(intro, card_name(intro, _display(interaction)), own, months,
                                                             pe),
                                            ephemeral=True, allowed_mentions=NO_MENTIONS, **extra)


@route("in", "ed")
async def intro_edit(bot, interaction, args) -> None:
    uid = int(args[0])
    if uid != interaction.user.id:
        raise UserFacingError(txt.NOT_YOURS)
    intro = await bot.repos.intros.get(_gid(bot, interaction), uid)
    if intro is None:
        raise UserFacingError(txt.NO_INTRO_YET)
    await interaction.response.send_modal(intro_modal(c.cid("in", "edm", uid), title=txt.EDIT_TITLE, new=False,
                                                      intro=intro, name=_display(interaction)))


@route("in", "edm")
async def intro_edit_submit(bot, interaction, args) -> None:
    uid = int(args[0])
    if uid != interaction.user.id:
        raise UserFacingError(txt.NOT_YOURS)
    f = form(interaction)
    gid = _gid(bot, interaction)
    if await bot.repos.intros.get(gid, uid) is None:
        raise UserFacingError(txt.NO_INTRO_YET)
    await interaction.response.defer(ephemeral=True, thinking=True)      # the forum post can take a few seconds
    intro = await bot.repos.intros.save(gid, uid, bot.clock.now(), **f)
    await refresh_cards(bot, intro, _display(interaction))
    # Re-posts a card that was deleted, or re-pins it if their channel was replaced.
    await post_cards(bot, await bot.repos.intros.get(gid, uid), _display(interaction), welcome=False)
    await reply(interaction, txt.EDIT_SAVED)


def interests_modal(intro: Intro) -> discord.ui.Modal:
    m = discord.ui.Modal(title=txt.INTERESTS_TITLE, custom_id=c.cid("in", "intm", intro.user_id),
                         timeout=c.EPHEMERAL_TIMEOUT)
    m.add_item(discord.ui.Label(text=txt.INTERESTS_LABEL, description=txt.INTERESTS_HELP, component=discord.ui.Select(
        custom_id="interests", required=False, min_values=0, max_values=INTERESTS_MAX,
        options=[discord.SelectOption(label=name, value=key, emoji=emoji, default=key in intro.interests)
                 for key, (emoji, name) in INTERESTS.items()])))
    m.add_item(c.text_input(txt.LOVES_LABEL, "loves", default=intro.loves, required=False, max_length=LOVES_MAX,
                            placeholder=txt.LOVES_PLACEHOLDER))
    return m


async def _own_intro(bot: MomentumBot, interaction: discord.Interaction, uid: int) -> Intro:
    if uid != interaction.user.id:
        raise UserFacingError(txt.NOT_YOURS)
    intro = await bot.repos.intros.get(_gid(bot, interaction), uid)
    if intro is None:
        raise UserFacingError(txt.NO_INTRO_YET)
    return intro


@route("in", "int")
async def interests_open(bot, interaction, args) -> None:
    await interaction.response.send_modal(interests_modal(await _own_intro(bot, interaction, int(args[0]))))


@route("in", "intm")
async def interests_submit(bot, interaction, args) -> None:
    intro = await _own_intro(bot, interaction, int(args[0]))
    v = c.modal_values(interaction)
    picked = tuple(k for k in dict.fromkeys(v.get("interests", "").split(",")) if k in INTERESTS)[:INTERESTS_MAX]
    await interaction.response.defer(ephemeral=True, thinking=True)
    await bot.repos.intros.set_interests(intro.guild_id, intro.user_id, bot.clock.now(), picked,
                                         _clean(v.get("loves", "")).replace("\n", " ")[:LOVES_MAX])
    await refresh_cards(bot, await bot.repos.intros.get(intro.guild_id, intro.user_id), _display(interaction))
    await reply(interaction, txt.EDIT_SAVED)


@route("in", "add")
async def intro_add_submit(bot, interaction, args) -> None:
    """/intro for a member who already has a channel: post the cards (no main-board welcome: not new)."""
    f = form(interaction)
    gid, uid, now = _gid(bot, interaction), interaction.user.id, bot.clock.now()
    await interaction.response.defer(ephemeral=True, thinking=True)
    await bot.repos.members.ensure(gid, uid, now)
    intro = await bot.repos.intros.save(gid, uid, now, **f)
    await post_cards(bot, intro, _display(interaction), welcome=False)
    await reply(interaction, txt.EDIT_SAVED)


# ------------------------------------------------------------------ /intro


def register(bot: MomentumBot) -> None:
    @app_commands.command(name="intro", description="Write or edit your introduction card")
    @app_commands.guild_only()
    async def intro_cmd(interaction: discord.Interaction) -> None:
        gid, uid = _gid(bot, interaction), interaction.user.id
        intro = await bot.repos.intros.get(gid, uid)
        member = await bot.repos.members.get(gid, uid)
        if intro is not None and member is not None and member.personal_channel_id:
            await interaction.response.send_modal(intro_modal(c.cid("in", "edm", uid), title=txt.EDIT_TITLE,
                                                              new=False, intro=intro, name=_display(interaction)))
        elif member is None or not member.personal_channel_id:
            await start_intro(bot, interaction)
        else:
            await interaction.response.send_modal(intro_modal(c.cid("in", "add"), title=txt.MODAL_TITLE,
                                                              new=False, name=_display(interaction)))

    bot.tree.add_command(intro_cmd, guild=bot.guild_obj)
