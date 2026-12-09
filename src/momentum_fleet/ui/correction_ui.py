"""Confirm / cancel buttons for /admin correct-report (the command itself lives in admin_cmds)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord

from ..domain.calendar import format_date
from ..render.layout import mention
from ..services.correction_svc import ACTIONS, CorrectionError, CorrectionPlan
from ..texts import messages
from . import components as c
from .publisher import NoChannelError
from .router import UserFacingError, route

if TYPE_CHECKING:
    from ..bot import MomentumBot


def preview_text(p: CorrectionPlan) -> str:
    lines = [f"**Correction preview — {ACTIONS[p.action]}**",
             f"Member: {mention(p.user_id)} · Date: **{format_date(p.date)}**",
             f"Before: {p.before}" if p.before else "",
             f"After: **{p.after}**",
             f"Reason (shown to the member): {p.reason}"]
    lines += [f"⚠️ {n}" for n in p.notes]
    return "\n".join(x for x in lines if x)


def preview_view(p: CorrectionPlan) -> discord.ui.View:
    v = c.view()
    c.button(v, "Confirm correction", c.cid("cr", "ok", p.token), style=discord.ButtonStyle.danger)
    c.button(v, "Cancel", c.cid("cr", "x", p.token))
    return v


async def _admin(bot: MomentumBot, interaction: discord.Interaction) -> None:
    from .admin_cmds import is_admin_interaction
    if not await is_admin_interaction(bot, interaction):
        raise UserFacingError("Only Momentum Fleet admins can correct reports.")


@route("cr", "ok")
async def confirm(bot, interaction, args) -> None:
    await _admin(bot, interaction)
    now = bot.clock.now()
    try:
        p, has_report, audit_id = await bot.correction_svc.apply(interaction.user.id, args[0], now)
    except CorrectionError as exc:
        raise UserFacingError(str(exc)) from None
    await interaction.response.edit_message(content="Applying…", view=None)
    notes: list[str] = []
    try:
        if not await bot.publisher.refresh_tracker(p.enrollment_id):
            notes.append("tracker message not found (use /admin rebuild-tracker)")
        if has_report:
            await bot.publisher.post_receipt(p.enrollment_id, p.date, corrected=True)
    except (NoChannelError, discord.HTTPException) as exc:
        notes.append(f"could not update the member's channel: {exc}")
    key = f"correction:{audit_id}"
    await bot.repos.outbox.enqueue(
        dedupe_key=key, kind="dm", guild_id=bot.cfg.guild.guild_id, now=now, due=now,
        payload={"user_id": p.user_id, "buttons": [], "content": messages.ADMIN_CORRECTION_DM.format(
            date=format_date(p.date), summary=p.summary(), reason=p.reason)})
    await bot.worker.deliver(key)
    extra = "".join(f"\n• {n}" for n in p.notes if n.startswith("Challenge week reinstated")) + "".join(
        f"\n⚠️ {n}" for n in notes)
    await interaction.edit_original_response(
        content=f"✅ Correction saved and audited: {p.summary()}. The member was told privately.{extra}")


@route("cr", "x")
async def cancel(bot, interaction, args) -> None:
    await bot.correction_svc.cancel(interaction.user.id, args[0])
    await interaction.response.edit_message(content="Correction cancelled. Nothing changed.", view=None)
