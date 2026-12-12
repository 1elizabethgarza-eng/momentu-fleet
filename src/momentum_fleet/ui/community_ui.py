"""Community & mindset UI (addendum §9–§10): read-rules panel with Get Started, Mindset Reset, /mydata.

Mindset Reset handlers are deliberately stateless: no database writes, no audit rows, no log lines.
"""

from __future__ import annotations

import io
import json
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from ..domain.calendar import format_local, get_zone, is_valid_timezone, search_timezones
from ..domain.enrollment import Mode
from ..services.privacy_svc import PrivacyError
from ..texts import community as txt
from . import components as c
from .publisher import NO_MENTIONS, NoChannelError
from .router import UserFacingError, reply, route

if TYPE_CHECKING:
    from ..bot import MomentumBot

P = discord.ButtonStyle.primary
S = discord.ButtonStyle.success
D = discord.ButtonStyle.danger
MODE_NAMES = {"proof": "Proof", "honor": "Honor"}


async def _edit_or_reply(interaction: discord.Interaction, content: str, view: discord.ui.View | None = None) -> None:
    if interaction.message is not None and interaction.message.flags.ephemeral:
        await interaction.response.edit_message(content=content, view=view, embed=None)
    else:
        await reply(interaction, content, **({"view": view} if view else {}))


# ------------------------------------------------------------------ panels


async def _post_panel(bot: MomentumBot, channel_key: str, kind: str, content: str, view: discord.ui.View,
                      pin: bool) -> int:
    s = await bot.repos.guilds.get(bot.cfg.guild.guild_id)
    cid = s.channel(channel_key) if s else 0
    if not cid:
        raise NoChannelError(f"{channel_key} channel is not configured (/admin configure).")
    channel = bot.get_channel(cid) or await bot.fetch_channel(cid)
    previous = await bot.repos.messages.get(s.guild_id, kind, "main")
    msg = await channel.send(content, view=view, allowed_mentions=NO_MENTIONS)
    if pin:
        await msg.pin(reason="Momentum Crew panel")
        if previous:
            try:
                old_ch = bot.get_channel(previous[0]) or await bot.fetch_channel(previous[0])
                await old_ch.get_partial_message(previous[1]).unpin(reason="Replaced by a new panel")
            except discord.HTTPException:
                pass  # old panel already gone
    await bot.repos.messages.put(s.guild_id, kind, "main", msg.channel.id, msg.id, bot.clock.now())
    return msg.id


def rules_view() -> discord.ui.View:
    v = c.view(timeout=None)
    c.button(v, "Get Started", c.cid("gs", "open"), style=S, emoji="⚓")
    return v


def mindset_view() -> discord.ui.View:
    v = c.view(timeout=None)
    for key, (label, _) in txt.MINDSET.items():
        c.button(v, label, c.cid("mr", "ex", key), style=P)
    return v


async def post_rules_panel(bot: MomentumBot) -> int:
    return await _post_panel(bot, "read_rules", "rules_panel", txt.RULES, rules_view(), pin=True)


async def refresh_mindset_panel(bot: MomentumBot) -> None:
    """Edit the pinned Mindset Reset panel in place (new buttons; an edit never notifies). Never raises."""
    ref = await bot.repos.messages.get(bot.cfg.guild.guild_id, "mindset_panel", "main")
    if ref is None:
        return
    try:
        ch = bot.get_channel(ref[0]) or await bot.fetch_channel(ref[0])
        await ch.get_partial_message(ref[1]).edit(content=txt.MINDSET_PANEL, view=mindset_view())
    except discord.HTTPException:
        pass                                    # gone or not editable: /admin post-mindset-panel posts a new one


async def post_mindset_panel(bot: MomentumBot) -> int:
    return await _post_panel(bot, "mindset_reset", "mindset_panel", txt.MINDSET_PANEL, mindset_view(), pin=True)


# ------------------------------------------------------------------ Get Started


def _gid(bot: MomentumBot, interaction: discord.Interaction) -> int:
    return interaction.guild_id or bot.cfg.guild.guild_id


def _setup_week_view() -> discord.ui.View:
    v = c.view()
    c.button(v, "Set Up My Week", c.cid("su", "open"), style=S, emoji="⚓")
    return v


@route("gs", "open")
async def get_started(bot, interaction, args) -> None:
    prefs = await bot.members_svc.current(_gid(bot, interaction), interaction.user.id, bot.clock.now())
    if prefs is not None:
        await reply(interaction, txt.GET_STARTED_DONE.format(timezone=prefs.timezone,
                                                             mode=MODE_NAMES[str(prefs.mode)]), view=_setup_week_view())
        return
    member = await bot.repos.members.get(_gid(bot, interaction), interaction.user.id)
    if member is None or not member.personal_channel_id:   # new member: intro + their own channel first
        from .intro_ui import start_intro
        await start_intro(bot, interaction)
        return
    await reply(interaction, txt.GET_STARTED_PICK_ZONE, view=zone_view(bot.clock.now()))


def zone_view(now) -> discord.ui.View:
    """A pick list of common zones, each showing its current local time so members recognize theirs."""
    v = c.view()
    options = [(label, zone, f"Now: {format_local(now, get_zone(zone), with_date=False)}")
               for label, zone in txt.COMMON_ZONES]
    c.select(v, c.cid("gs", "tzs"), options, placeholder="Pick your time zone", row=0)
    c.button(v, "Other (type a city)", c.cid("gs", "other"), row=1, emoji="🌍")
    return v


def _mode_view(tz: str) -> discord.ui.View:
    v = c.view()
    c.button(v, "Proof mode", c.cid("gs", "mode", "proof", tz), style=P, emoji="📸")
    c.button(v, "Honor mode", c.cid("gs", "mode", "honor", tz), style=P, emoji="🤝")
    return v


@route("gs", "tzs")
async def get_started_pick_zone(bot, interaction, args) -> None:
    values = c.select_values(interaction)
    tz = values[0] if values else ""
    if not is_valid_timezone(tz):
        raise UserFacingError("Please pick a time zone from the list.")
    await _edit_or_reply(interaction, txt.GET_STARTED_PICK_MODE.format(timezone=tz), _mode_view(tz))


@route("gs", "other")
async def get_started_other_zone(bot, interaction, args) -> None:
    await interaction.response.send_modal(c.modal("Your time zone", c.cid("gs", "tz"), [
        c.text_input("Your city's time zone", "tz", max_length=60, placeholder="America/Chicago")]))


@route("gs", "tz")
async def get_started_tz(bot, interaction, args) -> None:
    text = c.modal_values(interaction).get("tz", "").strip()
    if not is_valid_timezone(text):
        found = search_timezones(text.split("/")[-1] if text else "", limit=5) if text else []
        hint = ("\nDid you mean: " + ", ".join(f"`{z}`" for z in found) + "?") if found else ""
        raise UserFacingError(txt.GET_STARTED_UNKNOWN_ZONE.format(text=text or "(empty)", suggestions=hint))
    await reply(interaction, txt.GET_STARTED_PICK_MODE.format(timezone=text), view=_mode_view(text))


@route("gs", "mode")
async def get_started_mode(bot, interaction, args) -> None:
    mode, tz = Mode(args[0]), ":".join(args[1:])
    res = await bot.members_svc.set_prefs(_gid(bot, interaction), interaction.user.id, bot.clock.now(),
                                          timezone=tz, mode=mode)
    done = txt.GET_STARTED_DONE.format(timezone=res.timezone, mode=MODE_NAMES[str(mode)])
    await _edit_or_reply(interaction, done, _setup_week_view())   # owner 2026-12-12: no DMs, so no "where" step


# ------------------------------------------------------------------ Mindset Reset (no storage, no logs)


@route("mr", "ex")
async def mindset_exercise(bot, interaction, args) -> None:
    key = args[0] if args else ""
    if key not in txt.MINDSET:
        raise UserFacingError("Please choose one of the buttons on the panel.")
    v = c.view()
    c.button(v, "Choose One Small Action", c.cid("mr", "act"), style=S)
    await reply(interaction, f"{txt.MINDSET[key][1]}\n\n{txt.SUPPORT_NOTE}", view=v)


@route("mr", "act")
async def mindset_actions(bot, interaction, args) -> None:
    v = c.view()
    for i, action in enumerate(txt.SMALL_ACTIONS):
        c.button(v, action, c.cid("mr", "pick", i), row=i // 2)
    await _edit_or_reply(interaction, "Pick one small action. Just one is enough:", v)


@route("mr", "pick")
async def mindset_pick(bot, interaction, args) -> None:
    i = int(args[0])
    if not 0 <= i < len(txt.SMALL_ACTIONS):
        raise UserFacingError("Please pick one of the actions.")
    v = c.view()
    c.button(v, "I did it", c.cid("mr", "done"), style=S)
    c.button(v, "Not now", c.cid("mr", "later"))
    await _edit_or_reply(interaction, txt.SMALL_ACTION_CHOSEN.format(action=txt.SMALL_ACTIONS[i]), v)


@route("mr", "done")
async def mindset_done(bot, interaction, args) -> None:
    await _edit_or_reply(interaction, txt.SMALL_ACTION_DONE)


@route("mr", "later")
async def mindset_later(bot, interaction, args) -> None:
    await _edit_or_reply(interaction, txt.SMALL_ACTION_LATER)


# ------------------------------------------------------------------ /mydata


def export_file(data: dict, today: str) -> discord.File:
    raw = json.dumps(data, ensure_ascii=False, indent=2, default=str).encode("utf-8")
    return discord.File(io.BytesIO(raw), filename=f"momentum-crew-my-data-{today}.json")


async def mydata_screen(bot: MomentumBot, interaction: discord.Interaction) -> None:
    v = c.view()
    c.button(v, "Export my data", c.cid("md", "exp"), style=P, emoji="📦")
    c.button(v, "Request deletion", c.cid("md", "del"), style=D)
    await reply(interaction, txt.MYDATA_INTRO, view=v)


@route("md", "exp")
async def mydata_export(bot, interaction, args) -> None:
    now = bot.clock.now()
    data = await bot.privacy_svc.export(interaction.user.id, now)
    json_file = export_file(data, now.date().isoformat())
    from pathlib import Path
    audio = [p for p in await bot.repos.voice_notes.paths_for(_gid(bot, interaction), interaction.user.id)
             if Path(p).exists()][:9]   # your podcast voice notes, too (Discord allows 10 files per message)
    if audio:
        await interaction.response.send_message(
            "Here's your data and your podcast voice notes (only you can see this).", ephemeral=True,
            files=[json_file, *(discord.File(p, filename=Path(p).name) for p in audio)])
        return
    await interaction.response.send_message("Here's your data (only you can see this).", file=json_file, ephemeral=True)


@route("md", "del")
async def mydata_delete(bot, interaction, args) -> None:
    v = c.view()
    c.button(v, "Yes, send the request", c.cid("md", "delok"), style=D)
    c.button(v, "Cancel", c.cid("md", "x"))
    await _edit_or_reply(interaction, txt.DELETION_CONFIRM, v)


@route("md", "delok")
async def mydata_delete_ok(bot, interaction, args) -> None:
    try:
        await bot.privacy_svc.request_deletion(interaction.user.id, bot.clock.now())
    except PrivacyError:
        await _edit_or_reply(interaction, txt.DELETION_ALREADY)
        return
    await _edit_or_reply(interaction, txt.DELETION_REQUESTED)


@route("md", "x")
async def mydata_cancel(bot, interaction, args) -> None:
    await _edit_or_reply(interaction, "No changes made.")


# ------------------------------------------------------------------ admin review of data requests


@route("dr", "dec")
async def data_decide(bot, interaction, args) -> None:
    """First press: show what will happen and ask for explicit confirmation (destructive)."""
    from .admin_cmds import is_admin_interaction
    if not await is_admin_interaction(bot, interaction):
        raise UserFacingError("Only Momentum Crew admins can review data requests.")
    rid, action = int(args[0]), args[1]
    effect = {
        "anonymize": "Their scores stay in group history under *former member*; their name, proof links, goal "
                     "wording, settings and pauses are removed.",
        "delete": "All their records are removed; past leaderboards are recomputed without them.",
        "deny": "Nothing is removed; they are told the request was not completed.",
    }[action]
    v = c.view()
    c.button(v, f"Confirm: {action}", c.cid("dr", "ok", rid, action), style=D if action != "deny" else P)
    c.button(v, "Cancel", c.cid("dr", "x"))
    await _edit_or_reply(interaction, f"**Request #{rid} — {action}.** {effect}\nThis cannot be undone "
                                      "(backups age out within ~4 weeks).", v)


@route("dr", "ok")
async def data_confirm(bot, interaction, args) -> None:
    from .admin_cmds import is_admin_interaction
    if not await is_admin_interaction(bot, interaction):
        raise UserFacingError("Only Momentum Crew admins can review data requests.")
    rid, action = int(args[0]), args[1]
    now = bot.clock.now()
    req = await bot.privacy_svc.get(rid)
    intro = await bot.repos.intros.get(req.guild_id, req.user_id) if req and action != "deny" else None
    voice_files = await bot.repos.voice_notes.paths_for(req.guild_id, req.user_id) if req and action != "deny" else []
    try:
        uid = await bot.privacy_svc.decide(rid, action, interaction.user.id, now)
    except PrivacyError as exc:
        raise UserFacingError(str(exc)) from None
    from .intro_ui import delete_cards
    await delete_cards(bot, intro)   # their own words: the intro cards go too (the welcome post stays)
    from .podcast_ui import remove_file
    for path in voice_files:         # and their recorded voice
        remove_file(path)
    key = f"data_request:{rid}"
    await bot.repos.outbox.enqueue(dedupe_key=key, kind="dm", guild_id=_gid(bot, interaction), now=now, due=now,
                                   payload={"user_id": uid, "content": txt.DELETION_DONE[action], "buttons": [],
                                            "private_only": True})
    await bot.worker.deliver(key)
    await _edit_or_reply(interaction, f"Request #{rid}: **{action}** done. The member was notified privately.")


@route("dr", "x")
async def data_cancel(bot, interaction, args) -> None:
    await _edit_or_reply(interaction, "No changes made.")


# ------------------------------------------------------------------ commands


def register(bot: MomentumBot) -> None:
    @app_commands.command(name="mydata", description="Export your data or ask for it to be deleted")
    @app_commands.guild_only()
    async def mydata_cmd(interaction: discord.Interaction) -> None:
        await mydata_screen(bot, interaction)

    bot.tree.add_command(mydata_cmd, guild=bot.guild_obj)
