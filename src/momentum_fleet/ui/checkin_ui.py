"""Daily check-in editor (master spec §6.1) and proof mapping (§6.2), private to the tracker owner."""

from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

import discord

from ..domain.calendar import format_date, format_deadline, get_zone
from ..domain.checkin import EntryStatus
from ..domain.goals import format_amount, parse_amount
from ..render.layout import EMBED_DESCRIPTION_MAX, clamp_page, pages, truncate
from ..services.checkin_svc import Attachment, CheckinError, Editor
from ..texts import messages
from . import components as c
from .router import UserFacingError, route

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

PAGE = 20
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".heif")
P = discord.ButtonStyle.primary
S = discord.ButtonStyle.success
D = discord.ButtonStyle.danger


def is_image(a: discord.Attachment) -> bool:
    return bool((a.content_type or "").startswith("image/") or a.filename.lower().endswith(IMAGE_EXT))


def _status(ed: Editor, g) -> str:
    e = ed.draft.entries.get(g.lineage_key)
    if e is None:
        return "▫️"
    if e.status == EntryStatus.MISSED:
        return "❌"
    if e.status == EntryStatus.SKIP:
        return "⏩"
    if g.is_quantity:
        return f"✅ {format_amount(e.amount)}{(' ' + g.unit) if g.unit else ''}"
    return "✅"


PHOTO_HOW = "post them in your channel, hold the post (right-click on a computer), then **Apps → Use as Proof**."


def _photos(n: int) -> str:
    return f"{n} photo{'' if n == 1 else 's'}"


def editor_text(ed: Editor, page: int) -> str:
    lines = [f"Deadline: **{format_deadline(ed.day, ed.tz, strict=ed.enrollment.strict)}** (your local time)"]
    if ed.existing_report:
        timing = "on time" if ed.existing_report.on_time else "late"
        lines.append(f"Already published ({timing}). Publishing again saves a correction; punctuality doesn't change.")
    elif not ed.required:
        lines.append("🌿 Rest day: a voluntary report counts toward goals, with no punctuality credit and no strike.")
    elif ed.now >= ed.deadline:
        lines.append("🕒 The deadline has passed: this will be recorded as a **late** report, with the date above.")
    lines.append("")
    eligible = ed.eligible
    chunk = pages(eligible, PAGE)[page]
    proofed = {p.goal_key for p in ed.draft.proof}
    positive = set(ed.positive_keys())
    for g in chunk:
        proof = ""
        if ed.proof_mode and g.photo:      # 📷 stays on photo goals every day (owner 2026-12-13)
            proof = (" · 📷 ✅" if g.lineage_key in proofed else " · 📷 needed" if g.lineage_key in positive
                     else " · 📷")
        mark = "☑️ " if g.lineage_key in ed.draft.selected else ""
        label = f"{g.emoji} {g.title}" if g.emoji else g.title
        lines.append(f"{_status(ed, g)}  {mark}{label}{proof}")
    if not eligible:
        lines.append("_No goals are scheduled on this date._")
    if len(eligible) > PAGE:
        lines.append(f"*Page {page + 1}/{-(-len(eligible) // PAGE)}*")
    if ed.draft.selected:
        lines += ["", f"Selected: {len(ed.draft.selected)} goal(s). Choose an action below."]
    elif ed.proof_mode and ed.draft.pool and not positive:
        lines += ["", f"📷 **{_photos(len(ed.draft.pool))} saved!** Now pick the goals you did, then tap **✅ Done**."]
    else:
        marked, left = sum(g.lineage_key in ed.draft.entries for g in eligible), bool(ed.unspecified())
        if marked and left:           # owner 2026-12-29: let them know a few goals now and the rest later is fine
            lines += ["", f"💾 **{marked} of {len(eligible)} saved.** Come back later for the rest, then publish."]
        else:
            lines += ["", "Pick the goals you did, then tap **✅ Done**."]
            if left:
                lines.append("-# 💾 Only did some? They save as you go. Finish later!")
    if ed.missing_proof():
        lines.append(f"📷 **Photos:** {PHOTO_HOW}")
    return truncate("\n".join(lines), EMBED_DESCRIPTION_MAX)


def editor_view(ed: Editor, page: int, latest_post: bool) -> discord.ui.View:
    eid, d = ed.enrollment.id, ed.day.isoformat()
    v = c.view()
    chunk = pages(ed.eligible, PAGE)[page]
    c.select(v, c.cid("ci", "sel", eid, d, page), [
        (f"{g.emoji} {g.title}".strip(), g.lineage_key, _status(ed, g).replace("▫️", "not marked")) for g in chunk],
        placeholder="Select goals…", multi=True, row=0, defaults=ed.draft.selected)
    none = not ed.draft.selected
    c.button(v, "Done", c.cid("ci", "st", eid, d, "done"), style=S, emoji="✅", row=1, disabled=none)
    c.button(v, "Missed", c.cid("ci", "st", eid, d, "missed"), emoji="❌", row=1, disabled=none)
    c.button(v, "Skip / Do Later", c.cid("ci", "st", eid, d, "skip"), emoji="⏩", row=1, disabled=none)
    c.button(v, "Enter Amount", c.cid("ci", "amt", eid, d), emoji="🔢", row=1,
             disabled=not any(g.is_quantity for g in ed.eligible))
    c.button(v, "Undo", c.cid("ci", "clr", eid, d), emoji="↩️", row=1, disabled=none)
    c.button(v, messages.AFLOAT, c.cid("ci", "zero", eid, d), emoji="⚓", row=2)   # zero progress (owner 2026-12-28)
    c.button(v, "Mark remaining…", c.cid("ci", "rem", eid, d), row=2, disabled=not ed.unspecified())
    c.button(v, "Change date", c.cid("ci", "date", eid, d), emoji="📅", row=2)
    if ed.proof_mode:
        c.button(v, "Photos", c.cid("ci", "proof", eid, d), emoji="📷", row=3)
        if latest_post:
            c.button(v, "Use My Photo Post", c.cid("ci", "latest", eid, d), row=3)
    c.button(v, "Publish Check-in", c.cid("ci", "pub", eid, d), style=P, emoji="📣", row=3)
    n = -(-len(ed.eligible) // PAGE)
    if n > 1:
        c.button(v, "◀", c.cid("ci", "pg", eid, d, max(0, page - 1)), row=4, disabled=page == 0)
        c.button(v, "▶", c.cid("ci", "pg", eid, d, min(n - 1, page + 1)), row=4, disabled=page >= n - 1)
    return v


async def show_editor(bot: MomentumBot, interaction: discord.Interaction, eid: int, day: date | None, *,
                      new_message: bool = False, notice: str = "", page: int | None = None,
                      ed: Editor | None = None) -> None:
    try:
        ed = ed or await bot.checkin_svc.open(eid, interaction.user.id, bot.clock.now(), day)
    except CheckinError as exc:
        raise UserFacingError(str(exc)) from exc
    from . import plan_ui
    if await plan_ui.require_plan(bot, interaction, ed.enrollment, ed.day):
        return
    if page is not None:
        ed.draft.page = page
        await bot.checkin_svc.save(ed)
    if ed.draft.pool and ed.missing_proof():      # photos first, goals after: they find each other here
        await bot.checkin_svc.match_photos(ed)
    p = clamp_page(ed.draft.page, -(-len(ed.eligible) // PAGE) or 1)
    text = editor_text(ed, p)
    behind = [d for d in await missing_days(bot, ed) if d != ed.day]
    if behind:   # a gentle pointer to days that can still be caught up (late, but they count)
        notice = "\n".join(x for x in (notice, messages.CATCH_UP_HINT.format(
            days=", ".join(format_date(d) for d in behind))) if x)
    if notice:
        text = truncate(f"{notice}\n\n{text}", EMBED_DESCRIPTION_MAX)
    embed = discord.Embed(title=f"Check-in · {format_date(ed.day)} · {ed.week.short}", description=text)
    v = editor_view(ed, p, bot.cfg.proof_latest_post)
    if new_message:
        await interaction.response.send_message(embed=embed, view=v, ephemeral=True)
    elif interaction.response.is_done():
        await interaction.edit_original_response(embed=embed, view=v)
    else:
        await interaction.response.edit_message(content=None, embed=embed, view=v)


async def _ed(bot: MomentumBot, interaction: discord.Interaction, args: list[str]) -> Editor:
    try:
        return await bot.checkin_svc.open(int(args[0]), interaction.user.id, bot.clock.now(), date.fromisoformat(args[1]))
    except CheckinError as exc:
        raise UserFacingError(str(exc)) from exc


def _problems(items: list[str]) -> str:
    return "⚠️ " + "\n⚠️ ".join(items[:6]) if items else ""


# ------------------------------------------------------------------ marking


@route("ci", "open")
async def reopen(bot, interaction, args) -> None:
    new = interaction.message is None or not interaction.message.flags.ephemeral
    await show_editor(bot, interaction, int(args[0]), date.fromisoformat(args[1]), new_message=new)


@route("ci", "pg")
async def page_nav(bot, interaction, args) -> None:
    ed = await _ed(bot, interaction, args)
    await show_editor(bot, interaction, ed.enrollment.id, ed.day, ed=ed, page=int(args[2]))


@route("ci", "sel")
async def select_goals(bot, interaction, args) -> None:
    ed = await _ed(bot, interaction, args)
    page_keys = {g.lineage_key for g in pages(ed.eligible, PAGE)[clamp_page(int(args[2]), -(-len(ed.eligible) // PAGE))]}
    keep = [k for k in ed.draft.selected if k not in page_keys]
    ed.draft.selected = keep + c.select_values(interaction)
    await bot.checkin_svc.save(ed)
    await show_editor(bot, interaction, ed.enrollment.id, ed.day, ed=ed)


@route("ci", "st")
async def set_status(bot, interaction, args) -> None:
    ed = await _ed(bot, interaction, args)
    status = EntryStatus(args[2])
    reach = await _reach(bot, ed)
    quantity = [g for g in ed.goals if g.lineage_key in ed.draft.selected and (g.lineage_key in reach or (
        g.is_quantity and not (g.type.value == "flexible" and not g.allow_multi)))]
    if status == EntryStatus.DONE and quantity:
        # Mark the simple goals now; numeric goals need their amounts first, number goals their number.
        qkeys = {g.lineage_key for g in quantity}
        await bot.checkin_svc.mark(ed, [k for k in ed.draft.selected if k not in qkeys], status)
        ed.draft.selected = [k for k in ed.draft.selected if k in qkeys]
        await bot.checkin_svc.save(ed)
        await interaction.response.send_modal(amount_modal(ed, quantity, reach))
        return
    problems = await bot.checkin_svc.mark(ed, list(ed.draft.selected), status)
    ed.draft.selected = []
    await bot.checkin_svc.save(ed)
    await show_editor(bot, interaction, ed.enrollment.id, ed.day, ed=ed, notice=_problems(problems))


@route("ci", "clr")
async def clear(bot, interaction, args) -> None:
    ed = await _ed(bot, interaction, args)
    await bot.checkin_svc.clear(ed, list(ed.draft.selected))
    ed.draft.selected = []
    await bot.checkin_svc.save(ed)
    await show_editor(bot, interaction, ed.enrollment.id, ed.day, ed=ed)


async def _reach(bot: MomentumBot, ed: Editor) -> dict:
    """The member's number goals by lineage key (owner 2026-12-09)."""
    try:
        return await bot.setup_svc.reach.by_lineage(ed.enrollment.guild_id, ed.enrollment.user_id)
    except Exception:
        log.exception("number goals for %s", ed.enrollment.user_id)
        return {}


def amount_modal(ed: Editor, goals, reach: dict | None = None) -> discord.ui.Modal:
    fields = []
    for g in goals[:5]:
        r = (reach or {}).get(g.lineage_key)
        if r is not None:      # a number goal: today's number, not an amount
            unit = f" ({r.unit})" if r.unit else ""
            fields.append(c.text_input(f"{g.title}{unit} for {format_date(ed.day)}"[:45], g.lineage_key,
                                       required=False, max_length=12,
                                       placeholder="Your number today, e.g. " + ("25:30" if r.is_time else "182.4")))
            continue
        cur = ed.draft.entries.get(g.lineage_key)
        unit = g.unit or "sessions"
        fields.append(c.text_input(f"{g.title} ({unit}) for {format_date(ed.day)}", g.lineage_key,
                                   default=format_amount(cur.amount) if cur and cur.amount > 0 else "",
                                   required=False, max_length=12, placeholder="Daily total, e.g. 50"))
    return c.modal("Enter today's amounts", c.cid("ci", "amtm", ed.enrollment.id, ed.day.isoformat()), fields)


@route("ci", "amt")
async def amount(bot, interaction, args) -> None:
    ed = await _ed(bot, interaction, args)
    chosen = [g for g in ed.eligible if g.is_quantity and g.lineage_key in ed.draft.selected]
    chosen = chosen or [g for g in ed.eligible if g.is_quantity]
    await interaction.response.send_modal(amount_modal(ed, chosen))


@route("ci", "amtm")
async def amount_submit(bot, interaction, args) -> None:
    ed = await _ed(bot, interaction, args)
    amounts: dict[str, Decimal] = {}
    problems: list[str] = []
    logged: list[str] = []
    titles = {g.lineage_key: g.title for g in ed.goals}
    reach = await _reach(bot, ed)
    for key, raw in c.modal_values(interaction).items():
        if key not in titles or not raw.strip():
            continue
        if key in reach:       # a number goal: save the number, and logging it counts as done
            try:
                value = number_value(raw, reach[key].is_time)
            except ValueError as exc:
                problems.append(f"{titles[key]}: {exc}")
                continue
            bad = await bot.checkin_svc.mark(ed, [key], EntryStatus.DONE)
            if bad:
                problems += bad
                continue
            logged.append(await bot.setup_svc.reach.log(reach[key], ed.day, value, bot.clock.now()))
            continue
        try:
            amounts[key] = parse_amount(raw)
        except ValueError as exc:
            problems.append(f"{titles[key]}: {exc}")
    problems += await bot.checkin_svc.set_amounts(ed, amounts)
    ed.draft.selected = []
    await bot.checkin_svc.save(ed)
    notice = "\n".join(x for x in ("\n".join(logged), _problems(problems)) if x)
    await show_editor(bot, interaction, ed.enrollment.id, ed.day, ed=ed, notice=notice)


def number_value(raw: str, is_time: bool) -> Decimal:
    """A number goal's entry: '182.4', or a time '25:30' (a plain number for a time goal means minutes)."""
    from ..domain import reach as rc
    value, was_time = rc.parse_value(raw)
    if is_time and not was_time:
        return value * 60
    if was_time and not is_time:
        raise ValueError("this goal is a number, not a time.")
    return value


@route("ci", "zero")
async def zero(bot, interaction, args) -> None:
    ed = await _ed(bot, interaction, args)
    v = c.view()
    c.button(v, "Yes, nothing done today", c.cid("ci", "zeroc", *args), emoji="⚓", style=P)
    c.button(v, "Back", c.cid("ci", "open", *args))
    await interaction.response.edit_message(embed=discord.Embed(
        title=f"⚓ Slow day? · {format_date(ed.day)}",
        description=messages.AFLOAT_ASK + (messages.AFLOAT_CLEARS if ed.positive_keys() else "")), view=v)


@route("ci", "zeroc")
async def zero_confirm(bot, interaction, args) -> None:
    ed = await _ed(bot, interaction, args)
    await bot.checkin_svc.zero_progress(ed)
    await show_editor(bot, interaction, ed.enrollment.id, ed.day, ed=ed, notice=messages.AFLOAT_READY)


@route("ci", "rem")
async def remaining(bot, interaction, args) -> None:
    ed = await _ed(bot, interaction, args)
    names = ", ".join(g.title for g in ed.unspecified()[:10])
    v = c.view()
    c.button(v, "Mark as Missed", c.cid("ci", "remc", *args, "missed"), emoji="❌")
    c.button(v, "Mark as Skip / Do Later", c.cid("ci", "remc", *args, "skip"), emoji="⏩")
    c.button(v, "Back", c.cid("ci", "open", *args))
    await interaction.response.edit_message(embed=discord.Embed(
        title="Mark remaining goals", description=f"Not marked yet: {names}\nHow should they be recorded?"), view=v)


@route("ci", "remc")
async def remaining_confirm(bot, interaction, args) -> None:
    ed = await _ed(bot, interaction, args)
    notes = await bot.checkin_svc.mark_remaining(ed, EntryStatus(args[2]))
    await show_editor(bot, interaction, ed.enrollment.id, ed.day, ed=ed, notice=_problems(notes))


def day_status(mw, d: date, now) -> tuple[str, str]:
    """(emoji, words) for one date of the member's week, as shown when catching up on missed days."""
    if d in mw.reports:
        return ("✅", "done" if mw.reports[d] or d not in mw.required else "done (late)")
    if d in mw.required:
        if mw.deadline(d) <= now:
            return ("❌", "needs check-in")
        return ("⏳", "due today by 11:59 PM" if mw.strict else "due by noon tomorrow")
    return ("⏸️", "paused") if d in mw.exempt else ("💤", "rest day")


async def missing_days(bot: MomentumBot, ed: Editor) -> list[date]:
    """Required dates of this week whose deadline passed with no check-in yet (oldest first)."""
    mw = await bot.accountability.member_week(ed.enrollment)
    now = bot.clock.now()
    return [d for d in mw.required if d not in mw.reports and mw.deadline(d) <= now]


@route("ci", "date")
async def change_date(bot, interaction, args) -> None:
    from ..services.checkin_svc import reportable_dates
    ed = await _ed(bot, interaction, args)
    mw = await bot.accountability.member_week(ed.enrollment)
    now = bot.clock.now()
    opts = []
    for d in reversed(reportable_dates(ed.enrollment, now)):
        emoji, words = day_status(mw, d, now)
        opts.append((f"{emoji} {format_date(d)}", d.isoformat(), words))
    v = c.view()
    c.select(v, c.cid("ci", "dsel", ed.enrollment.id), opts, placeholder="Which date are you reporting?")
    c.button(v, "Back", c.cid("ci", "open", *args))
    await interaction.response.edit_message(embed=discord.Embed(
        title="Choose a date", description="Only dates from this challenge week up to today. For last week, open "
                                           "last week's tracker or use `/checkin` with a date."), view=v)


@route("ci", "dsel")
async def date_selected(bot, interaction, args) -> None:
    await show_editor(bot, interaction, int(args[0]), date.fromisoformat(c.select_values(interaction)[0]))


# ------------------------------------------------------------------ proof


def proof_text(ed: Editor) -> str:
    """Short on purpose (owner 2026-12-29: the old screen looked like more steps to do)."""
    have = {p.goal_key for p in ed.draft.proof}
    missing = {g.lineage_key for g in ed.missing_proof()}
    lines = [f"**📷 Photos saved for {format_date(ed.day)}!**" if have or ed.draft.pool
             else f"**📷 No photos yet for {format_date(ed.day)}**"]
    lines += [f"✅ {g.title}" if g.lineage_key in have else f"⚠️ {g.title}: needs a photo"
              for g in ed.goals if g.lineage_key in have | missing]
    if ed.draft.pool:
        lines.append(f"📷 {_photos(len(ed.draft.pool))} extra, ready for your next goals")
    lines.append("")
    if missing or not (have or ed.draft.pool):
        lines.append(f"To add photos: {PHOTO_HOW}")
    elif ed.unspecified():
        lines.append("Still doing more today? You can stop here and finish later.")
    else:
        lines.append("Last step: tap **✅ Finish my check-in** and publish it.")
    return "\n".join(lines)


def proof_view(ed: Editor) -> discord.ui.View:
    eid, d = ed.enrollment.id, ed.day.isoformat()
    v = c.view()
    c.button(v, "Finish my check-in", c.cid("ci", "open", eid, d), style=S, emoji="✅")
    if ed.draft.proof and len(ed.draft.proof) + len(ed.draft.pool) > 1:
        c.button(v, "Swap photos", c.cid("ci", "swap", eid, d), emoji="🔄")
    return v


@route("ci", "proof")
async def proof(bot, interaction, args) -> None:
    ed = await _ed(bot, interaction, args)
    await interaction.response.edit_message(embed=discord.Embed(description=proof_text(ed)), view=proof_view(ed))


def _numbered(ed: Editor) -> list[tuple[int, str]]:
    """Their photos in the order they posted them: [(attachment id, file name)]."""
    return sorted([(p.attachment_id, p.filename) for p in ed.draft.proof]
                  + [(a.attachment_id, a.filename) for a in ed.draft.pool])


async def _show_swap(interaction: discord.Interaction, ed: Editor) -> None:
    eid, d = ed.enrollment.id, ed.day.isoformat()
    number = {aid: n for n, (aid, _) in enumerate(_numbered(ed), 1)}
    of = {p.goal_key: number[p.attachment_id] for p in ed.draft.proof}
    goals = [g for g in ed.goals if g.lineage_key in ed.positive_keys() and (g.photo or g.lineage_key in of)]
    now = {g.lineage_key: f"photo {of[g.lineage_key]}" if g.lineage_key in of else "no photo" for g in goals}
    v = c.view()
    if goals and number:
        c.select(v, c.cid("ci", "adjg", eid, d), [(g.title, g.lineage_key, now[g.lineage_key]) for g in goals[:25]],
                 placeholder="Which goal has the wrong photo?")
    c.button(v, "Back", c.cid("ci", "proof", eid, d), emoji="↩️")
    c.button(v, "Remove all photos", c.cid("ci", "pclr", eid, d), disabled=not number)
    await interaction.response.edit_message(embed=discord.Embed(description="\n".join([
        "**🔄 Swap photos**", *[f"{g.title}: **{now[g.lineage_key]}**" for g in goals], "",
        "Photo 1 is the first one you posted. All good? Tap **Back**."])), view=v)


@route("ci", "swap")
async def swap(bot, interaction, args) -> None:
    await _show_swap(interaction, await _ed(bot, interaction, args))


@route("ci", "pclr")
async def proof_clear(bot, interaction, args) -> None:
    ed = await _ed(bot, interaction, args)
    await bot.checkin_svc.clear_proof(ed)
    await interaction.response.edit_message(embed=discord.Embed(description=proof_text(ed)), view=proof_view(ed))


@route("ci", "adjg")
async def adjust_goal(bot, interaction, args) -> None:
    ed = await _ed(bot, interaction, args)
    goal_key = c.select_values(interaction)[0]
    title = next((g.title for g in ed.goals if g.lineage_key == goal_key), "this goal")
    v = c.view()
    c.select(v, c.cid("ci", "adja", ed.enrollment.id, ed.day.isoformat(), goal_key),
             [(f"Photo {n}", str(aid), name) for n, (aid, name) in enumerate(_numbered(ed)[:25], 1)],
             placeholder=f"Which photo is for {title}?"[:100])
    c.button(v, "Back", c.cid("ci", "swap", ed.enrollment.id, ed.day.isoformat()), emoji="↩️")
    await interaction.response.edit_message(view=v)


@route("ci", "adja")
async def adjust_attachment(bot, interaction, args) -> None:
    ed = await _ed(bot, interaction, args)
    try:
        await bot.checkin_svc.assign_photo(ed, args[2], int(c.select_values(interaction)[0]))
    except CheckinError as exc:
        raise UserFacingError(str(exc)) from exc
    await bot.checkin_svc.match_photos(ed)        # a real swap: the other goal gets the photo this one had
    await _show_swap(interaction, ed)


async def offer(bot: MomentumBot, interaction: discord.Interaction, message: discord.Message) -> None:
    """Shared by the 'Use as Proof' context menu (option B) and 'Use My Photo Post' (option A)."""
    member = await bot.repos.members.get(interaction.guild_id, interaction.user.id)
    if message.author.id != interaction.user.id:
        raise UserFacingError("You can only use your own photo posts as proof.")
    if member is None or message.channel.id != member.personal_channel_id or message.guild is None \
            or message.guild.id != interaction.guild_id:
        raise UserFacingError("Proof photos must be posted in your own goals channel.")
    photos = [Attachment(a.id, message.id, message.channel.id, a.filename) for a in message.attachments if is_image(a)]
    if not photos:
        raise UserFacingError("That post has no photos. Attach images to a message in your channel first.")
    now = bot.clock.now()
    prefs = await bot.members_svc.current(interaction.guild_id, interaction.user.id, now)
    ed = await bot.checkin_svc.photo_editor(interaction.guild_id, interaction.user.id, now,
                                            get_zone(prefs.timezone)) if prefs else None
    if ed is None:
        raise UserFacingError("You don't have a check-in open this week. Set your goals first, then add your photos. 🙂")
    if not ed.proof_mode:
        raise UserFacingError("🤝 You're not using photos this week, so there's nothing to add. Just tap **✅ Check in**.")
    from . import plan_ui
    if await plan_ui.require_plan(bot, interaction, ed.enrollment, ed.day):
        return
    notes = _problems(await bot.checkin_svc.offer_photos(ed, photos))
    if not ed.positive_keys():                    # photos first is fine too: straight to today's goals
        await show_editor(bot, interaction, ed.enrollment.id, ed.day, ed=ed, new_message=True, notice=notes)
        return
    desc = "\n\n".join(x for x in (notes, proof_text(ed)) if x)
    await interaction.response.send_message(embed=discord.Embed(description=truncate(desc, EMBED_DESCRIPTION_MAX)),
                                            view=proof_view(ed), ephemeral=True)


@route("ci", "latest")
async def latest_post(bot, interaction, args) -> None:
    """Option A (flagged): needs the Message Content intent, otherwise attachments are invisible to the bot."""
    if not bot.cfg.proof_latest_post:
        raise UserFacingError("This option is turned off. Use **Apps → Use as Proof** on your photo post.")
    channel = interaction.channel
    async for msg in channel.history(limit=25):  # type: ignore[union-attr]
        if msg.author.id == interaction.user.id and any(is_image(a) for a in msg.attachments):
            await offer(bot, interaction, msg)
            return
    raise UserFacingError("I couldn't find a recent photo post from you in this channel.")


# ------------------------------------------------------------------ publish


async def clear_missed_notices(bot: MomentumBot, e, day: date) -> None:
    """A check-in for a day deletes that day's reminder from the member's channel (owner 2026-12-12: reminders
    delete themselves once done)."""
    from ..services.accountability_svc import reminder_key
    from .notify import delete_sent
    await delete_sent(bot, e.user_id, [reminder_key(e.guild_id, e.user_id, e.week, day.isoformat())])


@route("ci", "pub")
async def publish(bot, interaction, args) -> None:
    ed = await _ed(bot, interaction, args)
    if ed.draft.pool and ed.missing_proof():
        await bot.checkin_svc.match_photos(ed)
    blockers = bot.checkin_svc.blockers(ed)
    if blockers:
        await show_editor(bot, interaction, ed.enrollment.id, ed.day, ed=ed, notice=_problems(blockers))
        return
    from . import plan_ui
    if await plan_ui.require_plan(bot, interaction, ed.enrollment, ed.day):   # Strict mode: no plan, no check-in
        return
    await interaction.response.defer()
    result = await bot.checkin_svc.publish(ed)
    receipt_url = None
    from . import review_ui
    try:
        if result.created:   # new check-in: one post below the day's photos, the summary and the goals card
            receipt_url = await bot.publisher.post_checkin(ed.enrollment.id, ed.day)
            await clear_missed_notices(bot, ed.enrollment, ed.day)
            if review_ui.is_last_day(ed.enrollment, ed.day):   # week done: silent "Write my review" offer
                await review_ui.offer(bot, ed.enrollment)
        else:
            receipt_url = await bot.publisher.post_receipt(ed.enrollment.id, ed.day, corrected=True)
            await bot.publisher.refresh_tracker(ed.enrollment.id)
        await review_ui.refresh_totals(bot, ed.enrollment)     # review already written: its totals stay right
        await plan_ui.after_publish(bot, ed.enrollment, ed.day, result.created)   # orange plan card under 100%
    except Exception:
        log.exception("Check-in %s/%s saved but the Discord update failed", ed.enrollment.id, ed.day)
    timing = ("voluntary rest-day report" if not result.report.required else
              "on time" if result.report.on_time else "late report")
    what = "Correction saved" if not result.created else "Check-in published"
    text = f"📣 **{what}** for {format_date(ed.day)} ({timing})."
    if receipt_url:
        text += f"\n[See your daily summary]({receipt_url})"
    else:
        text += "\nYour check-in is saved. The summary post will be retried; an admin can see it in /admin status."
    view = None
    behind = await missing_days(bot, ed)
    if behind:   # catching up: go straight to the next day that still needs a check-in
        text += "\n\n" + messages.CATCH_UP_NEXT.format(count=len(behind), days=", ".join(format_date(d) for d in behind))
        view = c.view()
        c.button(view, f"Next missing day: {format_date(behind[0])}", c.cid("ci", "open", ed.enrollment.id,
                                                                            behind[0].isoformat()),
                 style=discord.ButtonStyle.primary, emoji="▶️")
    await interaction.edit_original_response(embed=discord.Embed(description=text), view=view)
    e = ed.enrollment
    if (await bot.setup_svc.monthly.goals(e.guild_id, e.user_id)       # the intro card's bars move too
            or await bot.setup_svc.reach.goals(e.guild_id, e.user_id)):
        from .monthly_ui import refresh_intro
        await refresh_intro(bot, e.guild_id, e.user_id, interaction)


# ------------------------------------------------------------------ recovery mode (owner request 2026-12-06)
# The buttons ride on the existing warnings (private DM, public warning, removal post). Nothing about scoring changes:
# One Thing is only a focus for today; the week's goals, totals and missed days stay as they are.


async def _own_enrollment(bot: MomentumBot, interaction: discord.Interaction, eid: int):
    e = await bot.repos.enrollments.get(eid)
    if e is None or e.user_id != interaction.user.id:
        raise UserFacingError(messages.NOT_YOUR_RECOVERY)
    return e


@route("rc", "full")
async def recovery_full(bot, interaction, args) -> None:
    e = await _own_enrollment(bot, interaction, int(args[0]))
    await show_editor(bot, interaction, e.id, None, new_message=True)


@route("rc", "one")
async def recovery_one(bot, interaction, args) -> None:
    e = await _own_enrollment(bot, interaction, int(args[0]))
    try:
        ed = await bot.checkin_svc.open(e.id, interaction.user.id, bot.clock.now(), None)
    except CheckinError as exc:
        raise UserFacingError(str(exc)) from exc
    v = c.view()
    c.select(v, c.cid("rc", "onesel", e.id, ed.day.isoformat()),
             [(f"{g.emoji} {g.title}".strip(), g.lineage_key, "") for g in ed.eligible],
             placeholder="Today's one thing…")
    await interaction.response.send_message(messages.ONE_THING_PICK, view=v, ephemeral=True)


@route("rc", "onesel")
async def recovery_one_selected(bot, interaction, args) -> None:
    e = await _own_enrollment(bot, interaction, int(args[0]))
    day = date.fromisoformat(args[1])
    key = c.select_values(interaction)[0]
    goals = {g.lineage_key: g for g in await bot.repos.enrollments.goals(e.id)}
    goal = goals.get(key)
    title = f"{goal.emoji} {goal.title}".strip() if goal else "your goal"
    await show_editor(bot, interaction, e.id, day, notice=messages.ONE_THING_SET.format(goal=title))


@route("rc", "mind")
async def recovery_mindset(bot, interaction, args) -> None:
    from ..texts import community as ctxt
    from .community_ui import mindset_view
    await interaction.response.send_message(ctxt.MINDSET_PANEL, view=mindset_view(), ephemeral=True)


@route("rc", "back")
async def recovery_back(bot, interaction, args) -> None:
    """🔥 Check Back In on the comeback message: opens the check-in; the message disappears (owner 2026-12-10)."""
    e = await _own_enrollment(bot, interaction, int(args[0]))
    await show_editor(bot, interaction, e.id, None, new_message=True)
    await _delete_message(interaction)


@route("rc", "skip")
async def recovery_skip(bot, interaction, args) -> None:
    await _own_enrollment(bot, interaction, int(args[0]))
    await interaction.response.defer()
    await _delete_message(interaction)


@route("msg", "skip")
async def skip_message(bot, interaction, args) -> None:
    """Dismiss on any quiet message in a member's channel: deletes it; only that member can use it (owner 2026-12-12)."""
    if int(args[0]) != interaction.user.id:
        raise UserFacingError(messages.NOT_YOUR_RECOVERY)
    await interaction.response.defer()
    await _delete_message(interaction)


async def _delete_message(interaction: discord.Interaction) -> None:
    try:
        if interaction.message is not None:
            await interaction.message.delete()
    except discord.HTTPException:
        pass                                        # already gone
