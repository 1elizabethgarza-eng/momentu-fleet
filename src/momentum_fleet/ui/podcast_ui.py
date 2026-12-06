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


def uploaded(interaction: discord.Interaction) -> dict[str, Any] | None:
    """The attachment submitted in the upload form (raw data from the interaction's resolved attachments)."""
    ids = c.modal_values(interaction).get("file", "")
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
