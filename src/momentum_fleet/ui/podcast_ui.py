"""Weekly podcast, step 1: members add a voice note (upload, agree to share, replace or remove).

Routes (all stateless, so the button on the Thursday post keeps working after restarts):
  pod:add        Add my voice note (shows your current note, or opens the upload form)
  pod:new        open the upload form (replace)
  pod:up         upload form submitted
  pod:ok:<id>    agree to share
  pod:del:<id>   remove (deletes the file)
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

import discord

from ..domain import podcast as rules
from ..domain.calendar import WeekId
from ..texts import podcast as txt
from . import components as c
from . import notify
from .router import UserFacingError, reply, route

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)


def voice_dir(bot: MomentumBot) -> Path:
    return Path(bot.cfg.db_path).parent / "voice_notes"


def remove_file(path: str | None) -> None:
    if path:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            log.warning("Could not delete voice note file %s", path)


def call_text(week: WeekId) -> str:
    """The Thursday call for voice notes, with this week's rotating question."""
    return txt.VOICE_CALL.format(week=week.short, prompt=txt.PROMPTS[rules.prompt_index(week, len(txt.PROMPTS))])


def call_buttons() -> list[list[str]]:
    return [[txt.ADD_BUTTON, c.cid("pod", "add")]]


def upload_modal() -> discord.ui.Modal:
    m = discord.ui.Modal(title=txt.MODAL_TITLE, custom_id=c.cid("pod", "up"), timeout=c.EPHEMERAL_TIMEOUT)
    m.add_item(discord.ui.Label(text=txt.FILE_LABEL, description=txt.FILE_HELP,
                                component=discord.ui.FileUpload(custom_id="file", min_values=1, max_values=1)))
    m.add_item(c.text_input(txt.TOPIC_LABEL, "topic", required=False, max_length=100,
                            placeholder=txt.TOPIC_PLACEHOLDER))
    return m


def note_view(note_id: int, status: str) -> discord.ui.View | None:
    if status == "used":
        return None
    v = c.view()
    if status == "draft":
        c.button(v, txt.AGREE, c.cid("pod", "ok", note_id), style=discord.ButtonStyle.success)
    c.button(v, txt.REPLACE, c.cid("pod", "new"))
    c.button(v, txt.REMOVE, c.cid("pod", "del", note_id), style=discord.ButtonStyle.danger)
    return v


def uploaded(interaction: discord.Interaction, field: str = "file") -> dict[str, Any] | None:
    """The attachment submitted in the upload form (raw data from the interaction's resolved attachments)."""
    ids = c.modal_values(interaction).get(field, "")
    resolved = ((interaction.data or {}).get("resolved") or {}).get("attachments") or {}
    for aid in [x for x in ids.split(",") if x]:
        if aid in resolved:
            return resolved[aid]
    return None


async def fetch_attachment(interaction: discord.Interaction, data: dict[str, Any]) -> bytes:
    """Download the uploaded file (tests replace this)."""
    return await discord.Attachment(data=data, state=interaction._state).read()  # type: ignore[arg-type]


async def _own_note(bot: MomentumBot, interaction: discord.Interaction, args: list[str]):
    note = await bot.repos.voice_notes.get(int(args[0]))
    if note is None:
        raise UserFacingError(txt.GONE)
    if note.user_id != interaction.user.id:
        raise UserFacingError(txt.NOT_YOURS)
    return note


@route("pod", "add")
async def add(bot: MomentumBot, interaction: discord.Interaction, args: list[str]) -> None:
    week = rules.episode_week(bot.clock.now())
    note = await bot.repos.voice_notes.for_member_week(interaction.guild_id or bot.cfg.guild.guild_id,
                                                       interaction.user.id, week)
    if note is None:
        await interaction.response.send_modal(upload_modal())
        return
    view = note_view(note.id, note.status)
    await reply(interaction, txt.EXISTING[note.status].format(week=week.short), **({"view": view} if view else {}))


@route("pod", "new")
async def new(bot: MomentumBot, interaction: discord.Interaction, args: list[str]) -> None:
    await interaction.response.send_modal(upload_modal())


@route("pod", "up")
async def upload(bot: MomentumBot, interaction: discord.Interaction, args: list[str]) -> None:
    att = uploaded(interaction)
    if att is None:
        raise UserFacingError(txt.NO_FILE)
    filename, ctype = str(att.get("filename", "")), str(att.get("content_type", ""))
    size, duration = int(att.get("size", 0)), att.get("duration_secs")
    why = rules.problem(filename, ctype, size, float(duration) if duration is not None else None)
    if why:
        raise UserFacingError(why)
    now = bot.clock.now()
    gid, uid = interaction.guild_id or bot.cfg.guild.guild_id, interaction.user.id
    week = rules.episode_week(now)
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        data = await fetch_attachment(interaction, att)
    except (discord.HTTPException, OSError):
        log.warning("Voice note download failed for %s", uid, exc_info=True)
        raise UserFacingError(txt.SAVE_FAILED) from None
    if len(data) > rules.MAX_BYTES:
        raise UserFacingError(rules.problem(filename, ctype, len(data), None) or txt.SAVE_FAILED)
    folder = voice_dir(bot)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{week}_{uid}_{int(now.timestamp())}{rules.safe_suffix(filename)}"
    path.write_bytes(data)
    await bot.repos.members.ensure(gid, uid, now)
    try:
        note, replaced = await bot.repos.voice_notes.save_draft(
            gid, uid, week, now, file_path=str(path), filename=filename[:100], content_type=ctype[:50],
            size_bytes=len(data), duration_secs=float(duration) if duration is not None else None,
            topic=c.modal_values(interaction).get("topic", "").strip()[:100])
    except ValueError:
        remove_file(str(path))
        raise
    remove_file(replaced)
    await reply(interaction, txt.CONSENT.format(filename=filename or "Your file", week=week.short),
                view=note_view(note.id, note.status))


@route("pod", "ok")
async def agree(bot: MomentumBot, interaction: discord.Interaction, args: list[str]) -> None:
    note = await _own_note(bot, interaction, args)
    if note.status == "draft":
        await bot.repos.voice_notes.share(note.id, bot.clock.now())
    await reply(interaction, txt.SHARED.format(week=note.week.short), view=note_view(note.id, "shared"))


@route("pod", "del")
async def remove(bot: MomentumBot, interaction: discord.Interaction, args: list[str]) -> None:
    note = await _own_note(bot, interaction, args)
    if note.status == "used":
        raise UserFacingError(txt.EXISTING["used"].format(week=note.week.short))
    remove_file(await bot.repos.voice_notes.delete(note.id))
    await reply(interaction, txt.REMOVED)


# ------------------------------------------------------------------ the "Drop your voice note here" thread
VOICE_THREAD_KIND = "voice_thread"   # message_ref kind; scope "<week>:<thread id>", channel = the thread


def call_prompt(week: WeekId) -> str:
    return txt.PROMPTS[rules.prompt_index(week, len(txt.PROMPTS))]


async def post_call(bot: MomentumBot, week: WeekId) -> int:
    """Post the Thursday call. With voice_thread on, open the "Drop your voice note here" thread under it, with
    step-by-step instructions. The upload button stays as a fallback (e.g. if the thread can't be opened)."""
    if not bot.cfg.voice_thread:   # open channel: members answer right in it, everyone can react
        return await notify.post(bot, "podcast", txt.show_post(rules.prompt_index(week, len(txt.SHOWS))))
    gid = bot.cfg.guild.guild_id
    prompt = call_prompt(week)
    channel = await notify.channel_for(bot, "podcast")
    msg = await channel.send(txt.VOICE_CALL_THREAD.format(week=week.short, prompt=prompt),
                             allowed_mentions=notify.NO_MENTIONS, view=notify.buttons_view(call_buttons()))
    try:
        thread = await msg.create_thread(name=txt.THREAD_NAME, auto_archive_duration=rules.THREAD_ARCHIVE_MINUTES)
        await bot.repos.messages.put(gid, VOICE_THREAD_KIND, f"{week}:{thread.id}", thread.id, msg.id,
                                     bot.clock.now())
        await thread.send(txt.THREAD_HOWTO.format(prompt=prompt), allowed_mentions=notify.NO_MENTIONS)
    except discord.HTTPException as exc:
        log.warning("Podcast thread not opened: %s", exc)
        s = await bot.repos.guilds.get(gid)
        if s and s.alert_channel_id:
            try:
                await notify.post_to_id(bot, s.alert_channel_id, txt.THREAD_FAILED_ADMIN.format(error=exc.text or exc))
            except discord.HTTPException:
                log.warning("Admin alert not posted", exc_info=True)
    return msg.id


async def _answer(message: discord.Message, text: str) -> None:
    try:
        await message.reply(text, allowed_mentions=discord.AllowedMentions(
            everyone=False, roles=False, users=[message.author], replied_user=True))
    except discord.HTTPException:
        log.warning("Could not reply in the podcast thread", exc_info=True)


async def on_thread_message(bot: MomentumBot, message: discord.Message) -> None:
    """A member's answer in the thread: a voice message (or audio file) or text of up to 150 words.
    Posting there is agreeing to share (the thread says so); their latest answer replaces an earlier one."""
    if message.author.bot or message.guild is None or message.guild.id != bot.cfg.guild.guild_id:
        return
    gid, uid = message.guild.id, message.author.id
    scope = await bot.repos.messages.scope_for_channel(gid, VOICE_THREAD_KIND, message.channel.id)
    if scope is None:
        return                                   # not a podcast thread
    if message.reference is not None and not message.attachments:
        return                                   # a reply to someone = chatting, not an answer
    week, now, who = WeekId.parse(scope.split(":")[0]), bot.clock.now(), message.author.mention
    old = await bot.repos.voice_notes.for_member_week(gid, uid, week)
    if week != rules.episode_week(now) or (old is not None and old.status == "used"):
        await _answer(message, txt.THREAD_CLOSED.format(member=who))
        return
    audio = [a for a in message.attachments if rules.is_audio(a.filename, a.content_type or "")]
    if message.attachments and not audio:
        await _answer(message, txt.THREAD_NOT_AUDIO.format(member=who))
        return
    await bot.repos.members.ensure(gid, uid, now)
    path = None
    try:
        if audio:
            a = audio[0]
            secs = a.duration
            if (secs is not None and secs > rules.MAX_SECONDS + 1) or a.size > rules.MAX_BYTES:
                await _answer(message, txt.THREAD_TOO_LONG_VOICE.format(member=who, secs=round(secs or 0) or "over 60"))
                return
            data = await a.read()
            folder = voice_dir(bot)
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"{week}_{uid}_{int(now.timestamp())}{rules.safe_suffix(a.filename)}"
            path.write_bytes(data)
            replaced = await bot.repos.voice_notes.save_from_thread(
                gid, uid, week, now, message_id=message.id, kind="audio", file_path=str(path),
                filename=a.filename[:100], content_type=(a.content_type or "")[:50], size_bytes=len(data),
                duration_secs=float(secs) if secs is not None else None)
        else:
            text = (message.content or "").strip()
            if not text:
                return
            words = rules.word_count(text)
            if words > rules.TEXT_MAX_WORDS:
                await _answer(message, txt.THREAD_TOO_LONG_TEXT.format(member=who, words=words))
                return
            replaced = await bot.repos.voice_notes.save_from_thread(
                gid, uid, week, now, message_id=message.id, kind="text", text_body=text)
    except ValueError:                           # the episode went out meanwhile
        remove_file(str(path) if path else None)
        await _answer(message, txt.THREAD_CLOSED.format(member=who))
        return
    except (discord.HTTPException, OSError):
        log.warning("Podcast thread answer not saved for %s", uid, exc_info=True)
        remove_file(str(path) if path else None)
        return
    remove_file(replaced)
    try:
        await message.add_reaction(txt.THREAD_SAVED_REACTION)
    except discord.HTTPException:
        log.info("Could not react to the podcast answer %s", message.id)


async def on_thread_message_deleted(bot: MomentumBot, message_id: int) -> None:
    """Deleting the thread message takes the answer back (until the episode is out)."""
    note = await bot.repos.voice_notes.by_message(message_id)
    if note is not None and note.status != "used":
        remove_file(await bot.repos.voice_notes.delete(note.id))


# ------------------------------------------------------------------ weekly invites (owner request 2026-12-06)
INVITES_ON = False   # owner 2026-12-08: maybe later, "once we get more comfortable" (taking turns)
async def invite_text(bot: MomentumBot, week: WeekId) -> str:
    s = await bot.repos.guilds.get(bot.cfg.guild.guild_id)
    i = rules.prompt_index(week, len(txt.PROMPTS))
    return txt.INVITE.format(q1=txt.PROMPTS[i], q2=txt.PROMPTS[(i + 1) % len(txt.PROMPTS)],
                             channel=s.channel("podcast") if s else 0)


async def pick_invitees(bot: MomentumBot, week: WeekId) -> list[int]:
    """Half of the members who joined this week (else of everyone with a goals channel), rounded up: fewest past
    invites first, random ties, so everyone gets a turn about every other week."""
    import math
    import random

    from ..domain.enrollment import EnrollmentStatus
    gid = bot.cfg.guild.guild_id
    bound = {m.user_id for m in await bot.repos.members.list_bound(gid)}
    joined = {e.user_id for e in await bot.repos.enrollments.for_week(gid, week, (EnrollmentStatus.ENROLLED,))}
    pool = sorted((joined & bound) or bound)
    rows = await bot.repos.db.fetchall("SELECT dedupe_key FROM outbox WHERE dedupe_key LIKE ?", (f"podinvite:{gid}:%",))
    past: dict[int, int] = {}
    for r in rows:
        uid = int(r["dedupe_key"].rsplit(":", 1)[1])
        past[uid] = past.get(uid, 0) + 1
    if any(r["dedupe_key"].startswith(f"podinvite:{gid}:{week}:") for r in rows):
        return []                                    # this week's invites already went out
    random.shuffle(pool)
    n = math.ceil(len(pool) * rules.INVITE_SHARE)
    return sorted(pool, key=lambda u: past.get(u, 0))[:n]


async def send_invites(bot: MomentumBot, week: WeekId) -> list[int]:
    """Queue this week's invites (each posted in the member's goals channel, pinging only them).
    Off since 2026-12-08 (owner: not pushy at the start; the weekly show post is the only ping)."""
    if not INVITES_ON:
        return []
    gid, now = bot.cfg.guild.guild_id, bot.clock.now()
    invited = await pick_invitees(bot, week)
    for uid in invited:
        await bot.repos.outbox.enqueue(dedupe_key=f"podinvite:{gid}:{week}:{uid}", kind="pod_invite", guild_id=gid,
                                       payload={"user_id": uid, "week": str(week)}, due=now, now=now)
    return invited
