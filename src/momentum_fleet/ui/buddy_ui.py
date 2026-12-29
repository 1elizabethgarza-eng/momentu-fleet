"""Accountability buddy buttons, /buddy settings and the admin pair tools (docs/ACCOUNTABILITY_BUDDY_PLAN.md).

Buddy messages may sit in a member's personal channel where others can see them, so every member button
carries the owner's id and refuses anyone else. Reports are only ever answered privately.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from ..domain.calendar import WeekId
from ..render.layout import mention
from ..services.buddy_svc import BuddyError, names
from ..texts import buddies as txt
from ..texts import community as ctxt
from . import components as c
from .publisher import NO_MENTIONS, NoChannelError
from .router import UserFacingError, reply, route

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

P = discord.ButtonStyle.primary
S = discord.ButtonStyle.success
D = discord.ButtonStyle.danger


def _owner(interaction: discord.Interaction, uid: str) -> int:
    if interaction.user.id != int(uid):
        raise UserFacingError(txt.NOT_YOURS)
    return int(uid)


async def _deliver(bot: MomentumBot, keys: list[str]) -> None:
    for k in keys:
        await bot.worker.deliver(k)


async def _edit_or_reply(interaction: discord.Interaction, content: str, view: discord.ui.View | None = None) -> None:
    if interaction.message is not None and interaction.message.flags.ephemeral and \
            interaction.type == discord.InteractionType.component:
        await interaction.response.edit_message(content=content, view=view, embed=None)
    else:
        await reply(interaction, content, **({"view": view} if view else {}))


# ------------------------------------------------------------------ member buttons


@route("bd", "ch")
async def cheer(bot, interaction, args) -> None:
    week, sender, kind = WeekId.parse(args[0]), _owner(interaction, args[1]), args[2]
    try:
        sent, keys = await bot.buddy_svc.cheer(week, sender, kind, bot.clock.now())
    except BuddyError as exc:
        raise UserFacingError(str(exc)) from None
    await reply(interaction, txt.CHEER_SENT.format(emoji=txt.CHEERS[kind][1], buddies=names(sent)))
    await _deliver(bot, keys)


@route("bd", "out")
async def opt_out(bot, interaction, args) -> None:
    """Old Opt out buttons on earlier messages: buddies are no longer optional (owner 2026-12-09)."""
    await reply(interaction, txt.NO_OPT_OUT)


@route("bd", "in")
async def opt_in(bot, interaction, args) -> None:
    uid = _owner(interaction, args[0])
    await bot.buddy_svc.update(uid, bot.clock.now(), opted_out=False)
    await _edit_or_reply(interaction, txt.OPTED_IN)


@route("bd", "rep")
async def report_open(bot, interaction, args) -> None:
    uid = _owner(interaction, args[1])
    await interaction.response.send_modal(c.modal("Report / ask for a swap", c.cid("bd", "repm", args[0], uid), [
        c.text_input(txt.REPORT_LABEL, "note", required=False, max_length=500, long=True)]))


@route("bd", "repm")
async def report_submit(bot, interaction, args) -> None:
    week, uid = WeekId.parse(args[0]), _owner(interaction, args[1])
    now = bot.clock.now()
    note = c.modal_values(interaction).get("note", "")
    rid = await bot.buddy_svc.report(week, uid, note, now)
    await reply(interaction, txt.REPORT_THANKS)
    s = await bot.repos.guilds.get(bot.cfg.guild.guild_id)
    if s and s.alert_channel_id:
        r = await bot.repos.buddies.report(rid)
        text = txt.REPORT_ADMIN.format(id=rid, week=week, reporter=mention(uid), buddies=names(r.buddy_ids),
                                       note=f"> {r.note}\n" if r.note else "")
        try:
            from . import notify
            await notify.post_to_id(bot, s.alert_channel_id, text, [
                ["Don't pair them again", f"mf:bd:ablk:{rid}"], ["Take reporter out this week", f"mf:bd:aout:{rid}"],
                ["Mark handled", f"mf:bd:aok:{rid}"]])
        except discord.HTTPException as exc:
            log.warning("Could not post buddy report #%s to the alert channel: %s", rid, exc)


@route("bd", "ty")
@route("bd", "tym")
@route("bd", "hh")
@route("bd", "hhm")
async def old_prompt(bot, interaction, args) -> None:
    """Sunday thanks and Hump Day Hype buttons from before ⚓ Your day on deck (owner 2026-12-28)."""
    await reply(interaction, txt.OLD_PROMPT)


async def _sent(bot, interaction, week: WeekId, uid: int, day: int, text: str, keys: list[str],
                view: discord.ui.View | None = None) -> None:
    await reply(interaction, text, **({"view": view} if view else {}))
    await _deliver(bot, keys)
    try:
        await bot.buddy_svc.waiting(week, uid, day, bot.clock.now())
    except BuddyError:                                   # everyone on the boat got something: the prompt did its job
        from .notify import delete_sent
        await delete_sent(bot, uid, [bot.buddy_svc.deck_key(week, uid, day)])


@route("bd", "dk")
async def deck_cheer(bot, interaction, args) -> None:
    """⚓ Your day on deck: one tap cheers on every boat-mate."""
    week, uid, day, kind = WeekId.parse(args[0]), _owner(interaction, args[1]), int(args[2]), args[3]
    try:
        sent, keys = await bot.buddy_svc.cheer_boat(week, uid, day, kind, bot.clock.now())
    except BuddyError as exc:
        raise UserFacingError(str(exc)) from None
    emoji = txt.DECK_CHEERS[kind].button.split()[0]
    await _sent(bot, interaction, week, uid, day, txt.CHEERED.format(emoji=emoji, buddies=names(sent)), keys)


@route("bd", "nt")
async def note_open(bot, interaction, args) -> None:
    """One box per boat-mate; with two of them, either can stay empty."""
    week, uid, day = WeekId.parse(args[0]), _owner(interaction, args[1]), int(args[2])
    try:
        to = await bot.buddy_svc.waiting(week, uid, day, bot.clock.now())
    except BuddyError as exc:
        raise UserFacingError(str(exc)) from None
    called = await bot.worker.display_names(to)
    await interaction.response.send_modal(c.modal(txt.NOTE_TITLE, c.cid("bd", "ntm", week, uid, day), [
        c.text_input(txt.NOTE_LABEL.format(name=called.get(b) or "your buddy"), f"note{b}", required=len(to) == 1,
                     max_length=300, long=True, placeholder=txt.note_hint(uid)) for b in to]))


@route("bd", "ntm")
async def note_submit(bot, interaction, args) -> None:
    week, uid, day = WeekId.parse(args[0]), _owner(interaction, args[1]), int(args[2])
    notes = {int(k[4:]): v for k, v in c.modal_values(interaction).items() if k[4:].isdigit()}
    try:
        sent, keys = await bot.buddy_svc.note_boat(week, uid, day, notes, bot.clock.now())
    except BuddyError as exc:
        raise UserFacingError(str(exc)) from None
    channels = " and ".join([await bot.buddy_svc.channel(b) for b in sent])
    called, v = await bot.worker.display_names(sent), c.view()
    for b in sent:
        label = txt.DELETE_NOTE if len(sent) == 1 else txt.DELETE_NOTE_TO.format(name=called.get(b) or "your buddy")
        c.button(v, label, c.cid("bd", "nd", week, uid, day, b))
    await _sent(bot, interaction, week, uid, day, txt.NOTED.format(channels=channels), keys, v)


@route("bd", "nd")
async def note_delete(bot, interaction, args) -> None:
    """The bot posted the note, so its writer can't delete it in Discord: this button does (owner 2026-12-28)."""
    from . import as_member
    week, uid, day, buddy = WeekId.parse(args[0]), _owner(interaction, args[1]), int(args[2]), int(args[3])
    key, gid = bot.buddy_svc.sent_key(week, uid, day, buddy), bot.cfg.guild.guild_id
    item = await bot.repos.outbox.get(key)
    if item is None or item.payload.get("note_from") != uid:
        raise UserFacingError(txt.NOTE_GONE)
    if item.status == "pending":
        await bot.repos.outbox.cancel(key, bot.clock.now())
    elif item.result_message_id:
        try:
            channel = await bot.publisher.personal_channel(gid, buddy)
            if not await as_member.delete(bot, channel, gid, item.result_message_id):
                raise UserFacingError(txt.NOTE_STAYS)
        except (discord.NotFound, NoChannelError, KeyError):
            raise UserFacingError(txt.NOTE_GONE) from None
        except discord.HTTPException:
            raise UserFacingError(txt.NOTE_STAYS) from None
    await reply(interaction, txt.NOTE_DELETED)


async def _answered(bot, interaction, uid: int, text: str, keys: list[str]) -> None:
    """The message stays until its owner taps ✖; only the answer button goes away."""
    from .notify import buttons_view
    await interaction.response.edit_message(view=buttons_view([[txt.CLOSE_BUTTON, c.cid("msg", "skip", uid)]]))
    await interaction.followup.send(text, ephemeral=True, allowed_mentions=NO_MENTIONS)
    await _deliver(bot, keys)


@route("bd", "bk")
async def cheer_back(bot, interaction, args) -> None:
    week, uid = WeekId.parse(args[0]), _owner(interaction, args[1])
    try:
        text, key = await bot.buddy_svc.send_back(week, uid, int(args[2]), int(args[3]), bot.clock.now())
        keys = [key]
    except BuddyError as exc:
        text, keys = str(exc), []
    await _answered(bot, interaction, uid, text, keys)


@route("bd", "boat")
async def my_boat(bot, interaction, args) -> None:
    """⛵ My Boat on the check-in card: the boat-mates' goals and big why, privately, any day (owner 2026-12-12)."""
    week, uid = WeekId.parse(args[0]), _owner(interaction, args[1])
    text = await bot.buddy_svc.boat_text(week, uid)
    await reply(interaction, text)


# ------------------------------------------------------------------ settings (/buddy, Get Started, setup review)


async def settings_text(bot: MomentumBot, uid: int) -> tuple[str, discord.ui.View]:
    p = await bot.buddy_svc.profile(uid)
    text = txt.SETTINGS.format(status=txt.STATUS_IN, why=f"*{p.big_why}*" if p.big_why else txt.WHY_NONE)
    v = c.view()
    c.button(v, "Set my big why", c.cid("bd", "why", "set"), emoji="💭")
    return text, v


@route("bd", "dl")
async def delivery(bot, interaction, args) -> None:
    """Old "My channel / DM" buttons: everything goes to their own channel now (owner 2026-12-12)."""
    if len(args) > 1 and args[1] == "gs":
        prefs = await bot.members_svc.current(interaction.guild_id or bot.cfg.guild.guild_id, interaction.user.id,
                                              bot.clock.now())
        from .community_ui import MODE_NAMES, _setup_week_view
        done = ctxt.GET_STARTED_DONE.format(timezone=prefs.timezone if prefs else "?",
                                            mode=MODE_NAMES[str(prefs.mode)] if prefs else "?")
        await _edit_or_reply(interaction, done, _setup_week_view())
        return
    text, v = await settings_text(bot, interaction.user.id)
    await _edit_or_reply(interaction, text, v)


@route("bd", "why")
async def why_open(bot, interaction, args) -> None:
    p = await bot.buddy_svc.profile(interaction.user.id)
    src = args[0] if args else "set"
    await interaction.response.send_modal(c.modal("Your big why", c.cid("bd", "whym", src), [
        c.text_input(txt.WHY_LABEL, "why", default=p.big_why, required=False, max_length=200, long=True,
                     placeholder=txt.WHY_PLACEHOLDER)]))


@route("bd", "whym")
async def why_submit(bot, interaction, args) -> None:
    why = c.modal_values(interaction).get("why", "")
    p = await bot.buddy_svc.update(interaction.user.id, bot.clock.now(), big_why=why)
    if args and args[0] == "su":       # back to the weekly-setup review screen
        from .setup_ui import review
        await review(bot, interaction, [])
        return
    text, v = await settings_text(bot, interaction.user.id)
    head = txt.WHY_SAVED.format(why=p.big_why) if p.big_why else txt.WHY_CLEARED
    await reply(interaction, f"{head}\n\n{text}", view=v)


# ------------------------------------------------------------------ admin buttons


async def _require_admin(bot, interaction) -> None:
    from .admin_cmds import is_admin_interaction
    if not await is_admin_interaction(bot, interaction):
        raise UserFacingError("Only Momentum Crew admins can do this.")


def change_view(kind: str, week: WeekId, a: int, b: int) -> discord.ui.View:
    v = c.view()
    c.button(v, "Confirm", c.cid("bd", "acf", kind, week, a, b), style=S)
    c.button(v, "Cancel", c.cid("bd", "ax"))
    return v


@route("bd", "ablk")
async def admin_block(bot, interaction, args) -> None:
    await _require_admin(bot, interaction)
    try:
        n = await bot.buddy_svc.block_report(int(args[0]), interaction.user.id, bot.clock.now())
    except BuddyError as exc:
        raise UserFacingError(str(exc)) from None
    await reply(interaction, f"Done: {n} pair(s) won't be paired again. Report #{args[0]} marked handled.")


@route("bd", "aok")
async def admin_handled(bot, interaction, args) -> None:
    await _require_admin(bot, interaction)
    ok = await bot.repos.buddies.handle_report(int(args[0]), interaction.user.id)
    await reply(interaction, f"Report #{args[0]} marked handled." if ok else "That report was already handled.")


@route("bd", "aout")
async def admin_take_out(bot, interaction, args) -> None:
    await _require_admin(bot, interaction)
    r = await bot.repos.buddies.report(int(args[0]))
    if r is None:
        raise UserFacingError("That report no longer exists.")
    try:
        plan = await bot.buddy_svc.plan_change("out", r.week, interaction.user.id, r.reporter_id)
    except BuddyError as exc:
        raise UserFacingError(str(exc)) from None
    await reply(interaction, "\n".join(plan.lines), view=change_view("out", r.week, r.reporter_id, 0))


@route("bd", "acf")
async def admin_confirm(bot, interaction, args) -> None:
    await _require_admin(bot, interaction)
    kind, week, a, b = args[0], WeekId.parse(args[1]), int(args[2]), int(args[3])
    now = bot.clock.now()
    try:
        plan = await bot.buddy_svc.plan_change(kind, week, interaction.user.id, a, b)
        await bot.buddy_svc.apply_change(plan, now)
    except BuddyError as exc:
        raise UserFacingError(str(exc)) from None
    await _edit_or_reply(interaction, "✅ Done. " + " ".join(plan.lines[:1]))
    from .boats_post import refresh
    await refresh(bot, week)
    for item in await bot.repos.outbox.by_status(bot.cfg.guild.guild_id, "pending", limit=50):
        if item.kind == "buddy" and item.next_attempt_utc <= now:
            await bot.worker.deliver(item.dedupe_key)


@route("bd", "ax")
async def admin_cancel(bot, interaction, args) -> None:
    await _edit_or_reply(interaction, "No changes made.")


@route("bd", "arun")
async def admin_run(bot, interaction, args) -> None:
    await _require_admin(bot, interaction)
    week = WeekId.parse(args[0])
    try:
        await bot.buddy_svc.pair_week(week, bot.clock.now(), actor_id=interaction.user.id)
    except BuddyError as exc:
        raise UserFacingError(str(exc)) from None
    lines = await bot.buddy_svc.overview(week)
    await _edit_or_reply(interaction, "✅ Paired.\n" + "\n".join(lines))
    for item in await bot.repos.outbox.by_status(bot.cfg.guild.guild_id, "pending", limit=200):
        if item.kind == "buddy" and item.next_attempt_utc <= bot.clock.now():
            await bot.worker.deliver(item.dedupe_key)


# ------------------------------------------------------------------ commands


def register(bot: MomentumBot) -> None:
    @app_commands.command(name="buddy", description="Your accountability buddy settings and big why")
    @app_commands.guild_only()
    async def buddy_cmd(interaction: discord.Interaction) -> None:
        text, v = await settings_text(bot, interaction.user.id)
        await interaction.response.send_message(text, view=v, ephemeral=True, allowed_mentions=NO_MENTIONS)

    bot.tree.add_command(buddy_cmd, guild=bot.guild_obj)


def register_admin(bot: MomentumBot, group: app_commands.Group, admin_check) -> None:
    async def week_of(text: str | None) -> WeekId:
        return WeekId.parse(text.strip()) if text else await bot.buddy_svc.current_week(bot.clock.now())

    async def send_lines(interaction: discord.Interaction, lines: list[str], view=None) -> None:
        from ..render.layout import split_text
        parts = split_text(lines)
        kw = {"view": view} if view else {}
        await interaction.response.send_message(parts[0], ephemeral=True, allowed_mentions=NO_MENTIONS,
                                                **(kw if len(parts) == 1 else {}))
        for i, part in enumerate(parts[1:], 1):
            await interaction.followup.send(part, ephemeral=True, allowed_mentions=NO_MENTIONS,
                                            **(kw if i == len(parts) - 1 else {}))

    @group.command(name="pairs", description="See this week's accountability buddy pairs")
    @app_commands.describe(week="ISO week, e.g. 2027-W02 (default: this week)")
    @app_commands.check(admin_check)
    async def pairs(interaction: discord.Interaction, week: str | None = None) -> None:
        try:
            w = await week_of(week)
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        s = await bot.repos.guilds.get(interaction.guild_id)
        lines = await bot.buddy_svc.overview(w)
        if s and not s.buddies_enabled:
            lines.insert(0, "⏸️ Buddies are **off** (`/admin setting buddies_enabled on` to turn them on).")
        await send_lines(interaction, lines)

    @group.command(name="pairs-swap", description="Swap two members between buddy groups (with preview)")
    @app_commands.check(admin_check)
    async def pairs_swap(interaction: discord.Interaction, member_a: discord.Member, member_b: discord.Member) -> None:
        w = await bot.buddy_svc.current_week(bot.clock.now())
        try:
            plan = await bot.buddy_svc.plan_change("swap", w, interaction.user.id, member_a.id, member_b.id)
        except BuddyError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True, allowed_mentions=NO_MENTIONS)
            return
        await send_lines(interaction, plan.lines, change_view("swap", w, member_a.id, member_b.id))

    @group.command(name="pairs-move", description="Move a member into another member's buddy group (with preview)")
    @app_commands.describe(member="Who to move", target="Someone in the group they should join")
    @app_commands.check(admin_check)
    async def pairs_move(interaction: discord.Interaction, member: discord.Member, target: discord.Member) -> None:
        w = await bot.buddy_svc.current_week(bot.clock.now())
        try:
            plan = await bot.buddy_svc.plan_change("move", w, interaction.user.id, member.id, target.id)
        except BuddyError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True, allowed_mentions=NO_MENTIONS)
            return
        await send_lines(interaction, plan.lines, change_view("move", w, member.id, target.id))

    @group.command(name="pairs-run", description="Pair this week's members now (normally automatic Monday 1 PM)")
    @app_commands.check(admin_check)
    async def pairs_run(interaction: discord.Interaction) -> None:
        w = await bot.buddy_svc.current_week(bot.clock.now())
        if await bot.repos.buddies.is_paired(interaction.guild_id, w):
            await interaction.response.send_message(f"{w} is already paired. See `/admin pairs`.", ephemeral=True)
            return
        n = len(await bot.buddy_svc.candidates(w))
        v = c.view()
        c.button(v, f"Pair {n} member(s) now", c.cid("bd", "arun", w), style=S)
        c.button(v, "Cancel", c.cid("bd", "ax"))
        await interaction.response.send_message(
            f"Pair **{n}** enrolled member(s) for **{w}** now? Anyone who joins later this week won't get a "
            "buddy until next Monday. Buddy messages go out right away.", view=v, ephemeral=True)
