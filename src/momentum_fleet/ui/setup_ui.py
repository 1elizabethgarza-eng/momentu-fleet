"""Weekly Setup wizard (master spec §3): private, draft-backed, restart-safe."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import TYPE_CHECKING

import discord

from ..domain.calendar import WEEKDAY_NAMES, format_local, get_zone, registration_closes, registration_opens
from ..domain.enrollment import Mode
from ..domain.goals import ALL_DAYS, TYPE_LABELS, WEEKDAYS, GoalType, format_days
from ..render.layout import clamp_page
from ..render.setup_summary import SETUP_PAGE_SIZE, render_setup
from ..services.enrollment_svc import SetupContext, SetupDraft, SetupError, tracker_key
from ..services.goal_form import SPEC_LABELS, TYPE_HELP, GoalForm, form_of, parse_form
from ..texts import messages
from . import components as c
from .router import UserFacingError, route

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

P = discord.ButtonStyle.primary
S = discord.ButtonStyle.success
D = discord.ButtonStyle.danger


# ------------------------------------------------------------------ helpers


async def _ctx(bot: MomentumBot, interaction: discord.Interaction) -> SetupContext:
    return await bot.setup_svc.context(interaction.guild_id or bot.cfg.guild.guild_id, interaction.user.id, bot.clock.now())


async def _draft(bot: MomentumBot, ctx: SetupContext) -> SetupDraft:
    d = await bot.setup_svc.load(ctx)
    if d is None:
        raise UserFacingError("Your setup draft wasn't found. Open **Set Up My Week** again.")
    return d


async def _show(interaction: discord.Interaction, embed: discord.Embed, v: discord.ui.View, new: bool) -> None:
    if new:
        await interaction.response.send_message(embed=embed, view=v, ephemeral=True)
    else:
        await interaction.response.edit_message(content=None, embed=embed, view=v)


def _embed(ctx: SetupContext, description: str) -> discord.Embed:
    return discord.Embed(title=f"⚓ MOMENTUM CREW · {ctx.week.short}", description=description,
                         color=ctx.theme.accent_int)


def _next_signup(ctx: SetupContext) -> str:
    tz = get_zone(ctx.timezone)
    week = ctx.week.next() if ctx.personal else ctx.week
    return format_local(registration_opens(week, tz), tz)


def _window_line(ctx: SetupContext) -> str:
    tz = get_zone(ctx.timezone)
    if ctx.personal:
        return messages.PERSONAL_WINDOW
    if ctx.window_open:
        return f"Registration is open until **{format_local(registration_closes(ctx.week, tz), tz)}** (your local time)."
    return (f"Registration for {ctx.week.short} opens **{format_local(registration_opens(ctx.week, tz), tz)}** "
            "(your local time). You can prepare your goals now and confirm then.")


# ------------------------------------------------------------------ screens


async def open_setup(bot: MomentumBot, interaction: discord.Interaction, new: bool = True,
                     skip_late: bool = False) -> None:
    try:
        ctx = await _ctx(bot, interaction)
    except SetupError as exc:
        raise UserFacingError(str(exc)) from exc
    if ctx.window_open and not ctx.personal and await _review_first(bot, interaction, ctx, new=new):
        return
    draft = await bot.setup_svc.load(ctx)
    if draft is not None and (draft.started or not ctx.personal):   # a new just-for-me week: repeat/fresh first
        await show_builder(bot, interaction, ctx, draft, new=new)
        return
    if ctx.enrollment is not None:
        await show_enrolled(bot, interaction, ctx, new=new)
        return
    if ctx.late_offer and not ctx.personal and not skip_late:   # missed this week's sign-up: offer a "just for me" week
        v = c.view()
        c.button(v, "Just for me this week", c.cid("su", "solo"), style=S, emoji="🌱")
        c.button(v, "Plan next week instead", c.cid("su", "next"), emoji="📅")
        await _show(interaction, _embed(ctx, messages.LATE_SIGNUP.format(opens=_next_signup(ctx))), v, new)
        return
    lines = [f"{ctx.theme.square} **{ctx.theme.name.upper()} WEEK**", f"*{ctx.theme.quote}*", ctx.theme.line, "",
             "**SET YOUR WEEKLY GOALS**", _window_line(ctx)]
    v = c.view()
    c.button(v, "Repeat Last Week", c.cid("su", "repeat"), style=P, disabled=not ctx.has_previous, emoji="🔁")
    c.button(v, "Start Fresh", c.cid("su", "fresh"), emoji="✨")
    if ctx.personal:
        c.button(v, "Plan next week instead", c.cid("su", "next"), emoji="📅")
    await _show(interaction, _embed(ctx, "\n".join(lines)), v, new)


async def _review_first(bot: MomentumBot, interaction: discord.Interaction, ctx: SetupContext, new: bool) -> bool:
    """Look back, then choose goals (owner 2026-12-20): last week's review comes before the new week's goals.
    True when it was asked for. Once sign-up is open it's asked on opening; Confirm checks too (older drafts)."""
    if ctx.enrollment is not None:
        return False
    from . import review_ui
    last = await review_ui.missing(bot, ctx.guild_id, ctx.user_id, ctx.week)
    if last is None:
        return False
    text = review_ui.FIRST.format(week=last.week.iso_week)
    if await bot.setup_svc.load(ctx) is not None:
        text += "\n" + review_ui.DRAFT_SAVED
    v = c.view()
    c.button(v, review_ui.BUTTON, c.cid("rv", "open", last.id, "su"), style=S, emoji="📝")
    await _show(interaction, _embed(ctx, f"{text}\n{review_ui.WHO_SEES}"), v, new)
    return True


async def show_enrolled(bot: MomentumBot, interaction: discord.Interaction, ctx: SetupContext, new: bool) -> None:
    e = ctx.enrollment
    assert e is not None
    goals = await bot.repos.enrollments.goals(e.id)
    text, _ = render_setup(week=ctx.week, theme=ctx.theme, tz=get_zone(e.timezone), goals=goals, groups=[],
                           active_days=e.active_days, enrolled=True)
    if e.strict:
        text += "\n\n" + (messages.STRICT_PERSONAL_ON if e.personal else messages.STRICT_REVIEW_ON)
    v = c.view()
    ref = await bot.repos.messages.get(e.guild_id, "tracker", str(e.id))
    if ref:
        c.link(v, "Open my tracker", c.jump(e.guild_id, ref[0], ref[1]))
    if ctx.can_edit:
        c.button(v, "Edit Goals", c.cid("su", "editex"), emoji="✏️")
    await _show(interaction, _embed(ctx, text), v, new)


async def show_builder(bot: MomentumBot, interaction: discord.Interaction, ctx: SetupContext, draft: SetupDraft,
                       *, page: int = 0, notice: str = "", new: bool = False) -> None:
    tips = await bot.setup_svc.tips(ctx)
    text, pages = render_setup(week=ctx.week, theme=ctx.theme, tz=get_zone(ctx.timezone), goals=draft.goals,
                               groups=draft.groups, active_days=draft.active_days, page=page,
                               notice=notice or _window_line(ctx), tips={k: t.note for k, t in tips.items()})
    page = clamp_page(page, pages)
    v = c.view()
    chunk = draft.goals[page * SETUP_PAGE_SIZE:(page + 1) * SETUP_PAGE_SIZE]
    c.select(v, c.cid("su", "edsel", page), [
        (f"{g.emoji} {g.title}".strip(), g.lineage_key, f"{TYPE_LABELS[g.type]}" + (f" · {g.group}" if g.group else ""))
        for g in chunk], placeholder="Edit / remove / reorder a goal…", row=0)
    c.button(v, "Add Goal", c.cid("su", "add"), style=P, emoji="➕", row=1,
             disabled=len(draft.goals) >= ctx.max_goals)
    c.button(v, "Category", c.cid("su", "grp"), emoji="➕", row=1)   # short: phones cut it (owner 2026-12-20)
    if pages > 1:
        c.button(v, "◀", c.cid("su", "pg", max(0, page - 1)), row=1, disabled=page == 0)
        c.button(v, "▶", c.cid("su", "pg", min(pages - 1, page + 1)), row=1, disabled=page >= pages - 1)
    c.button(v, "Mon–Fri", c.cid("su", "days", "weekdays"), row=2,
             style=S if draft.active_days == WEEKDAYS else discord.ButtonStyle.secondary)
    c.button(v, "Every Day", c.cid("su", "days", "all"), row=2,
             style=S if draft.active_days == ALL_DAYS else discord.ButtonStyle.secondary)
    c.button(v, "Custom Schedule", c.cid("su", "cdays"), row=2,
             style=S if draft.active_days not in (WEEKDAYS, ALL_DAYS) else discord.ButtonStyle.secondary)
    if bot.setup_svc.pending_tips(draft, tips):
        c.button(v, "Use Suggestions", c.cid("su", "tips"), style=P, emoji="💡", row=3)
    c.button(v, "Review & Confirm", c.cid("su", "review"), style=S, emoji="✅", row=3, disabled=not draft.goals)
    c.button(v, "Clean up", c.cid("su", "clean"), emoji="🧹", row=3, disabled=not (draft.goals or draft.groups))
    c.button(v, "Discard Draft", c.cid("su", "discard"), style=D, row=3)
    await _show(interaction, _embed(ctx, text), v, new)


async def _builder(bot, interaction, notice: str = "", page: int = 0) -> None:
    ctx = await _ctx(bot, interaction)
    await show_builder(bot, interaction, ctx, await _draft(bot, ctx), page=page, notice=notice)


# ------------------------------------------------------------------ start


@route("su", "open")
async def open_route(bot, interaction, args) -> None:
    from_ephemeral = interaction.message is not None and interaction.message.flags.ephemeral
    await open_setup(bot, interaction, new=not from_ephemeral)


@route("su", "repeat")
async def repeat(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    draft = await bot.setup_svc.repeat_last_week(ctx, bot.clock.now())
    await show_builder(bot, interaction, ctx, draft,
                       notice="Copied last week's goals, categories and schedule (no progress). Review, then confirm.")


@route("su", "solo")
async def solo(bot, interaction, args) -> None:
    try:
        await bot.setup_svc.start_personal(await _ctx(bot, interaction), bot.clock.now())
    except SetupError as exc:
        raise UserFacingError(str(exc)) from exc
    await open_setup(bot, interaction, new=False)


@route("su", "next")
async def plan_next(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    if ctx.personal:   # changed their mind about a just-for-me week
        await bot.setup_svc.discard(ctx)
    await open_setup(bot, interaction, new=False, skip_late=True)


@route("su", "fresh")
async def fresh(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    await show_builder(bot, interaction, ctx, await bot.setup_svc.start_fresh(ctx, bot.clock.now()))


@route("su", "editex")
async def edit_existing(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    draft = await bot.setup_svc.edit_existing(ctx, bot.clock.now())
    await show_builder(bot, interaction, ctx, draft, notice="Editing your confirmed goals. Confirm again to save.")


@route("su", "pg")
async def page(bot, interaction, args) -> None:
    await _builder(bot, interaction, page=int(args[0]))


@route("su", "back")
async def back(bot, interaction, args) -> None:
    await _builder(bot, interaction)


# ------------------------------------------------------------------ add / edit goals


@route("su", "add")
async def add(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    v = c.view()
    c.select(v, c.cid("su", "type"), [(TYPE_LABELS[t], str(t), TYPE_HELP[t]) for t in GoalType],
             placeholder="What kind of goal?")
    c.button(v, "Back", c.cid("su", "back"))
    desc = "\n".join(f"**{TYPE_LABELS[t]}**: {TYPE_HELP[t]}" for t in GoalType)
    await interaction.response.edit_message(embed=_embed(ctx, "**Add a goal**\n" + desc), view=v)


NO_GROUP = "__none__"   # the "No group" choice in the group dropdown


def group_names(draft) -> list[str]:
    """The member's groups this week, in order: created groups plus any named on a goal."""
    names = list(draft.groups)
    for g in draft.goals:
        if g.group and g.group not in names:
            names.append(g.group)
    return names


def _group_field(current: str, groups: Sequence[str]):
    """No groups yet: a text box (typing a name creates the group). Otherwise a dropdown of the member's groups,
    so the second goal never needs the name typed again (owner request 2026-12-06)."""
    if not groups:
        return c.text_input("Category (optional)", "group", default=current, required=False, max_length=40,
                            placeholder="e.g. Health (typing a name creates the category)")
    options = [(f"🗂️ {name}", name) for name in groups[:24]] + [("No category", NO_GROUP)]
    return c.modal_select("Category (optional)", "group", options, default=current or NO_GROUP,
                          description="New category? Tap ➕ Category on your setup card first.")


def goal_modal(goal_type: GoalType, custom_id: str, form: GoalForm | None = None, title: str = "Add goal",
               group_hint: str = "", groups: Sequence[str] = (), heading: str = "") -> discord.ui.Modal:
    """``heading`` replaces the title (the goal tip while editing, so it stays visible on a phone)."""
    label, placeholder = SPEC_LABELS[goal_type]
    f = form or GoalForm("", "", group_hint, placeholder if goal_type == GoalType.HABIT else "", "")
    return c.modal(heading or f"{title}: {TYPE_LABELS[goal_type]}", custom_id, [
        c.text_input("Short title", "title", default=f.title, max_length=100, placeholder="e.g. Gym"),
        c.text_input("Emoji (optional)", "emoji", default=f.emoji, required=False, max_length=10, placeholder="🏋"),
        _group_field(f.group, groups),
        c.text_input(label, "spec", default=f.spec, required=goal_type in (GoalType.FLEXIBLE, GoalType.NUMERIC),
                     max_length=60, placeholder=placeholder),
        c.text_input("Description (optional)", "description", default=f.description, required=False, max_length=500,
                     long=True),
    ])


def _form(interaction: discord.Interaction, draft=None) -> GoalForm:
    vals = c.modal_values(interaction)
    group = vals.get("group", "")
    group = "" if group == NO_GROUP else " ".join(group.split())
    for name in group_names(draft) if draft is not None else []:
        if name.casefold() == group.casefold():   # "health" joins the existing "Health" group
            group = name
            break
    return GoalForm(vals.get("title", ""), vals.get("emoji", ""), group, vals.get("spec", ""),
                    vals.get("description", ""))


@route("su", "type")
async def pick_type(bot, interaction, args) -> None:
    goal_type = GoalType(c.select_values(interaction)[0])
    ctx = await _ctx(bot, interaction)
    draft = await _draft(bot, ctx)
    used = {g.group for g in draft.goals}
    empty = [g for g in draft.groups if g not in used]
    await interaction.response.send_modal(goal_modal(goal_type, c.cid("su", "addm", goal_type),
                                                     group_hint=empty[-1] if empty else "",
                                                     groups=group_names(draft)))


@route("su", "addm")
async def add_submit(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    draft = await _draft(bot, ctx)
    goal = parse_form(GoalType(args[0]), _form(interaction, draft))
    draft = await bot.setup_svc.add_goal(ctx, draft, goal, bot.clock.now())
    await show_builder(bot, interaction, ctx, draft, page=(len(draft.goals) - 1) // SETUP_PAGE_SIZE,
                       notice=f"Added **{goal.title}**.")


@route("su", "edsel")
async def edit_select(bot, interaction, args) -> None:
    await show_goal_menu(bot, interaction, c.select_values(interaction)[0])


async def show_goal_menu(bot, interaction, key: str, notice: str = "") -> None:
    ctx = await _ctx(bot, interaction)
    draft = await _draft(bot, ctx)
    g = draft.goals[draft.find(key)]
    lines = [f"**{g.emoji} {g.title}**".replace("** ", "**"), f"{TYPE_LABELS[g.type]} · {form_of(g).spec or 'no due day'}"]
    if g.group:
        lines.append(f"Category: {g.group}")
    if g.description:
        lines.append(f"> {g.description}")
    tip = (await bot.setup_svc.tips(ctx)).get(key)
    if tip:
        lines.append(f"💡 {tip.span.capitalize()} {tip.percent}% → {tip.advice}")
    if notice:
        lines += ["", notice]
    v = c.view()
    c.button(v, "Edit", c.cid("su", "edit", key), style=P, emoji="✏️")
    c.button(v, "Move Up", c.cid("su", "mv", key, -1), emoji="⬆️")
    c.button(v, "Move Down", c.cid("su", "mv", key, 1), emoji="⬇️")
    c.button(v, "Remove", c.cid("su", "rm", key), style=D)
    c.button(v, "Back", c.cid("su", "back"), row=1)
    await interaction.response.edit_message(embed=_embed(ctx, "\n".join(lines)), view=v)


@route("su", "edit")
async def edit(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    draft = await _draft(bot, ctx)
    g = draft.goals[draft.find(args[0])]
    tip = (await bot.setup_svc.tips(ctx)).get(g.lineage_key)
    await interaction.response.send_modal(goal_modal(g.type, c.cid("su", "editm", g.lineage_key), form_of(g), "Edit",
                                                     groups=group_names(draft), heading=tip.short if tip else ""))


@route("su", "editm")
async def edit_submit(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    draft = await _draft(bot, ctx)
    old = draft.goals[draft.find(args[0])]
    goal = parse_form(old.type, _form(interaction, draft), lineage_key=old.lineage_key)
    await bot.setup_svc.update_goal(ctx, draft, goal, bot.clock.now())
    await show_goal_menu(bot, interaction, old.lineage_key, notice="Saved.")


@route("su", "tips")
async def use_tips(bot, interaction, args) -> None:
    """Use Suggestions: set each frequency/number goal to its tip (owner 2026-12-12). Scheduled habits stay as they
    are: the member picks which day to add or drop."""
    ctx = await _ctx(bot, interaction)
    draft, changed = await bot.setup_svc.use_tips(ctx, await _draft(bot, ctx), bot.clock.now())
    log.info("goal tips used guild=%s changed=%s", ctx.guild_id, changed)    # count only, for the owner
    notice = f"💡 Updated {changed} goal{'s' if changed != 1 else ''}. Check them, then **Review & Confirm**."
    await show_builder(bot, interaction, ctx, draft, notice=notice)


@route("su", "mv")
async def move(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    await bot.setup_svc.move_goal(ctx, await _draft(bot, ctx), args[0], int(args[1]), bot.clock.now())
    await show_goal_menu(bot, interaction, args[0], notice="Moved.")


@route("su", "rm")
async def remove(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    draft = await _draft(bot, ctx)
    g = draft.goals[draft.find(args[0])]
    v = c.view()
    c.button(v, f"Remove {g.title}", c.cid("su", "rmc", g.lineage_key), style=D)
    c.button(v, "Keep it", c.cid("su", "back"))
    await interaction.response.edit_message(embed=_embed(ctx, f"Remove **{g.title}** from this week's goals?"), view=v)


@route("su", "rmc")
async def remove_confirm(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    draft = await bot.setup_svc.remove_goal(ctx, await _draft(bot, ctx), args[0], bot.clock.now())
    await show_builder(bot, interaction, ctx, draft, notice="Goal removed.")


# ------------------------------------------------------------------ 🧹 clean up (owner 2026-12-14)
# Remove several goals or groups at once, e.g. after Repeat Last Week copied goals you don't want. The picks travel in
# the button id as positions in the draft plus the list size, so a draft that changed meanwhile is caught, not guessed at.

CLEAN_TEXT = ("🧹 **Clean up**\n"
              "Pick the goals or categories to remove, or clear them all. You'll be asked to confirm first.\n"
              "Removing a category keeps its goals: they just lose the category.")
CHANGED = "Your goals changed meanwhile. Nothing was removed: open 🧹 **Clean up** again."


def _picked(args: list[str], size: int) -> list[int] | None:
    """Positions from a clean-up button id (kind, size, "all" or "0.3.5"); None if the draft changed since."""
    if len(args) < 3 or not args[1].isdigit() or int(args[1]) != size or size == 0:
        return None
    if args[2] == "all":
        return list(range(size))
    idx = sorted({int(x) for x in args[2].split(".") if x.isdigit()})
    return idx if idx and all(i < size for i in idx) else None


@route("su", "clean")
async def clean(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    draft = await _draft(bot, ctx)
    v = c.view()
    if draft.goals:
        c.select(v, c.cid("su", "clsel", "g", len(draft.goals)),
                 [(f"{g.emoji} {g.title}".strip(), str(i), g.group) for i, g in enumerate(draft.goals[:25])],
                 placeholder="Remove some goals… (pick one or more)", multi=True, row=0)
    if draft.groups:
        c.select(v, c.cid("su", "clsel", "r", len(draft.groups)),
                 [(n, str(i), "Its goals stay") for i, n in enumerate(draft.groups[:25])],
                 placeholder="Remove some categories… (their goals stay)", multi=True, row=1)
    if draft.goals:
        c.button(v, "Clear all goals", c.cid("su", "clask", "g", len(draft.goals), "all"), style=D, emoji="🧹", row=2)
    if draft.groups:
        c.button(v, "Clear all categories", c.cid("su", "clask", "r", len(draft.groups), "all"), style=D, row=2)
    c.button(v, "Back to goals", c.cid("su", "back"), row=2)
    await interaction.response.edit_message(embed=_embed(ctx, CLEAN_TEXT), view=v)


async def _clean_ask(bot, interaction, args: list[str]) -> None:
    """Confirmation step: lists what will go, with a red Yes button carrying the same picks."""
    ctx = await _ctx(bot, interaction)
    draft = await _draft(bot, ctx)
    kind = args[0]
    items = draft.goals if kind == "g" else draft.groups
    idx = _picked(args, len(items))
    if idx is None:
        await show_builder(bot, interaction, ctx, draft, notice=CHANGED)
        return
    names = [draft.goals[i].title if kind == "g" else draft.groups[i] for i in idx]
    n = len(idx)
    what = ("goal" if n == 1 else "goals") if kind == "g" else ("category" if n == 1 else "categories")
    lines = [f"🧹 Remove {'all ' if n == len(items) and n > 1 else ''}**{n} {what}**?",
             ", ".join(f"**{x}**" for x in names[:25]) + (" …" if n > 25 else "")]
    lines.append("Their goals stay, without a category." if kind == "r" else "You can add new goals right after.")
    picks = "all" if n == len(items) else ".".join(str(i) for i in idx)
    v = c.view()
    c.button(v, f"Yes, remove {n}", c.cid("su", "clyes", kind, len(items), picks), style=D)
    c.button(v, "Keep them", c.cid("su", "clean"))
    await interaction.response.edit_message(embed=_embed(ctx, "\n".join(lines)), view=v)


@route("su", "clsel")
async def clean_select(bot, interaction, args) -> None:
    chosen = ".".join(x for x in c.select_values(interaction) if x.isdigit())
    await _clean_ask(bot, interaction, [args[0], args[1], chosen])


@route("su", "clask")
async def clean_all(bot, interaction, args) -> None:
    await _clean_ask(bot, interaction, args)


@route("su", "clyes")
async def clean_confirm(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    draft = await _draft(bot, ctx)
    kind = args[0]
    idx = _picked(args, len(draft.goals) if kind == "g" else len(draft.groups))
    if idx is None:
        await show_builder(bot, interaction, ctx, draft, notice=CHANGED)
        return
    now, n = bot.clock.now(), len(idx)
    if kind == "g":
        draft = await bot.setup_svc.remove_goals(ctx, draft, {draft.goals[i].lineage_key for i in idx}, now)
        note = f"🧹 Removed {n} goal{'' if n == 1 else 's'}. Tap **Add Goal** to add new ones."
    else:
        draft = await bot.setup_svc.remove_groups(ctx, draft, {draft.groups[i] for i in idx}, now)
        note = f"🧹 Removed {n} categor{'y' if n == 1 else 'ies'}. Their goals are still here."
    await show_builder(bot, interaction, ctx, draft, notice=note)


# ------------------------------------------------------------------ groups and days


@route("su", "grp")
async def group(bot, interaction, args) -> None:
    await interaction.response.send_modal(c.modal("New category", c.cid("su", "grpm"), [
        c.text_input("Category name", "name", max_length=40, placeholder="e.g. Morning Routine")]))


@route("su", "grpm")
async def group_submit(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    name = c.modal_values(interaction).get("name", "")
    draft = await bot.setup_svc.add_group(ctx, await _draft(bot, ctx), name, bot.clock.now())
    await show_builder(bot, interaction, ctx, draft,
                       notice=f"Category **{name.strip()}** created. Tap **Add Goal**: it's already picked there.")


@route("su", "days")
async def days_preset(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    days = WEEKDAYS if args[0] == "weekdays" else ALL_DAYS
    draft = await bot.setup_svc.set_active_days(ctx, await _draft(bot, ctx), days, bot.clock.now())
    await show_builder(bot, interaction, ctx, draft, notice=f"Active check-in days: **{format_days(days)}**.")


@route("su", "cdays")
async def custom_days(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    draft = await _draft(bot, ctx)
    v = c.view()
    c.select(v, c.cid("su", "cdsel"), [(WEEKDAY_NAMES[d], str(d), "") for d in range(7)],
             placeholder="Choose your check-in days", multi=True, defaults=[str(d) for d in draft.active_days])
    c.button(v, "Back", c.cid("su", "back"))
    await interaction.response.edit_message(embed=_embed(ctx, "Pick the days you will check in (1–7 days).\n"
                                                         "No days at all? Use **Pause** instead."), view=v)


@route("su", "cdsel")
async def custom_days_select(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    days = frozenset(int(x) for x in c.select_values(interaction))
    draft = await bot.setup_svc.set_active_days(ctx, await _draft(bot, ctx), days, bot.clock.now())
    await show_builder(bot, interaction, ctx, draft, notice=f"Active check-in days: **{format_days(days)}**.")


# ------------------------------------------------------------------ review and confirm


@route("su", "review")
async def review(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    # monthly and number goals join the draft here, not only at Confirm, so they're in the 📷 photo list too
    # (owner 2026-12-20: the gym needed a photo though the review said "Photo goals (0 of 5)")
    draft = await bot.setup_svc.save(ctx, await bot.setup_svc.with_monthly(ctx, await _draft(bot, ctx)), bot.clock.now())
    res, conflicts = bot.setup_svc.review(draft, ctx.max_goals)
    tz = get_zone(ctx.timezone)
    lines = [f"**Review · {ctx.week}**", f"{len(draft.goals)} goals · check-in days: {format_days(draft.active_days)}",
             f"Mode: {MODE_LINE[ctx.mode]} · time zone {ctx.timezone}", "",
             ("Each active day, check in by **11:59 PM the same day** (your local time)." if draft.strict else
              "Each active day, check in by **noon the next day** (your local time)."),
             "Goal days and check-in days are separate: you can still work on flexible goals on rest days.", ""]
    quote = await bot.repos.members.quote(ctx.guild_id, ctx.user_id, str(ctx.week))
    lines += [QUOTE_LINE.format(quote=discord.utils.escape_markdown(quote)) if quote else QUOTE_NONE, ""]
    if ctx.personal:
        lines.append(messages.PERSONAL_REVIEW)
        lines.append(messages.STRICT_PERSONAL_ON if draft.strict else messages.STRICT_PERSONAL_OFF)
    else:
        lines.append(messages.STRICT_REVIEW_ON if draft.strict else messages.STRICT_REVIEW_OFF)
        lines += await _buddy_lines(bot, interaction.user.id)
    v = c.view()
    if res.errors:
        lines += ["", "**Please fix:**", *[f"• {x}" for x in res.errors[:10]]]
    elif conflicts:
        lines += ["", "**Scheduled habits on your check-in rest days:**",
                  *[f"• {g.title} ({format_days(g.eligible_days - draft.active_days)})" for g in conflicts],
                  "Tap **✅ Keep them** to report those days later, or edit the goal's days."]
        # owner 2026-12-20: one row each, short names: on phones a full row cut it to "Keep ..."
        c.button(v, "Keep them", c.cid("su", "keep"), style=P, emoji="✅", row=0)
    else:
        if res.warnings:
            lines += ["", *[f"ℹ️ {w}" for w in res.warnings[:5]]]
        if ctx.personal or ctx.window_open:
            _confirm_button(v, ctx, row=0)
        else:
            lines += ["", f"Registration opens {format_local(registration_opens(ctx.week, tz), tz)}. "
                          "Your draft is saved; come back then to confirm."]
    if ctx.mode == "proof" and draft.goals:      # owner 2026-12-13: Proof members pick which goals need a photo
        photo = [g for g in draft.goals if g.photo]
        lines += ["", PHOTO_LINE.format(n=len(photo), total=len(draft.goals),
                                        names=", ".join(g.title for g in photo) or "none")]
        # owner 2026-12-14: with every goal ticked the list only showed goal names; mark it as the photo list
        c.select(v, c.cid("su", "photo"), [(f"📷 {g.title}", g.lineage_key, "Ticked = needs a photo")
                                           for g in draft.goals[:25]],
                 placeholder="📷 Photo goals: untick the ones that don't need a photo", multi=True,
                 defaults=[g.lineage_key for g in photo], row=3)
    if draft.strict:   # late joiners too (owner 2026-12-09): plan cards, no challenge to lose
        c.button(v, "Turn off Strict mode", c.cid("su", "strict", "0"), emoji="⚔️", row=1)
    else:
        c.button(v, "Turn on Strict mode", c.cid("su", "strict", "1"), style=D, emoji="⚔️", row=1)
    if not ctx.personal and await bot.buddy_svc.enabled():
        c.button(v, "Big why", c.cid("bd", "why", "su"), emoji="💭", row=1)
    c.button(v, "Quote for the week", c.cid("su", "quote"), emoji="✍️", row=2)     # optional (owner 2026-12-09)
    if not quote and await bot.repos.members.last_quote(ctx.guild_id, ctx.user_id, str(ctx.week)):
        c.button(v, "Last week's quote", c.cid("su", "quoterep"), emoji="🔁", row=2)
    if ctx.enrollment is None or ctx.can_edit:   # owner 2026-12-29: every goal starts with 📷, easy to miss
        to, label, emoji = ("honor", NO_PHOTOS, "🤝") if ctx.mode == "proof" else ("proof", "Use photos", "📷")
        c.button(v, label, c.cid("su", "mode", to), emoji=emoji, row=4)
    c.button(v, "Back to goals", c.cid("su", "back"), emoji="↩️", row=4)
    await interaction.response.edit_message(embed=_embed(ctx, "\n".join(lines)), view=v)


NO_PHOTOS = "No photos this week"
MODE_LINE = {"proof": "📷 Proof", "honor": "🤝 Honor (no photos)"}


@route("su", "mode")
async def photos_on_or_off(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    if ctx.enrollment is not None and not ctx.can_edit:
        raise UserFacingError("Your week is locked, so photos can't be changed now. Ask an admin if you need help. 🙂")
    await _draft(bot, ctx)
    await bot.setup_svc.set_mode(ctx, Mode(args[0]), bot.clock.now())
    await review(bot, interaction, [])


PHOTO_LINE = ("📷 **Photo goals ({n} of {total}):** {names}. A photo for each one when you check it off.\n"
              "👇 To change them, open the **📷 list below** (tap the arrow) and untick the goals that don't need a photo.\n"
              "🤝 Don't want photos at all? Tap **No photos this week**.")
QUOTE_LINE = "✍️ Your quote for the week: *{quote}*"


@route("su", "photo")
async def photo_goals(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    await bot.setup_svc.set_photo_goals(ctx, await _draft(bot, ctx), set(c.select_values(interaction)), bot.clock.now())
    await review(bot, interaction, args)
QUOTE_NONE = "✍️ Want a quote for the week? It shows next to your picture on your goals card (optional)."


@route("su", "quote")
async def quote_open(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    cur = await bot.repos.members.quote(ctx.guild_id, ctx.user_id, str(ctx.week))
    await interaction.response.send_modal(c.modal("Quote for the week", c.cid("su", "quotem"), [
        c.text_input("A quote to guide your week (blank = none)", "quote", default=cur, required=False,
                     max_length=150, long=True, placeholder="Small steps every day.")]))


@route("su", "quoterep")
async def quote_repeat(bot, interaction, args) -> None:
    """🔁 Last week's quote: reuse their most recent one (owner 2026-12-09)."""
    ctx = await _ctx(bot, interaction)
    last = await bot.repos.members.last_quote(ctx.guild_id, ctx.user_id, str(ctx.week))
    if last:
        await bot.repos.members.set_quote(ctx.guild_id, ctx.user_id, str(ctx.week), last, bot.clock.now())
        if ctx.enrollment is not None:
            await bot.publisher.refresh_tracker(ctx.enrollment.id)
    await review(bot, interaction, [])


@route("su", "quotem")
async def quote_submit(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    text = " ".join(c.modal_values(interaction).get("quote", "").split())[:150]
    await bot.repos.members.set_quote(ctx.guild_id, ctx.user_id, str(ctx.week), text, bot.clock.now())
    if ctx.enrollment is not None:         # already confirmed: the card shows it right away
        await bot.publisher.refresh_tracker(ctx.enrollment.id)
    await review(bot, interaction, [])


async def _buddy_lines(bot: MomentumBot, user_id: int) -> list[str]:
    """Review-step lines about this week's buddy and the member's big why (when buddies are on)."""
    from ..texts import buddies as btxt
    if not await bot.buddy_svc.enabled():
        return []
    p = await bot.buddy_svc.profile(user_id)
    lines = ["", btxt.REVIEW_WHY.format(why=p.big_why) if p.big_why else btxt.REVIEW_WHY_NONE]
    lines.append(btxt.REVIEW_BUDDY_LINE)
    return lines


@route("su", "strict")
async def strict(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    if ctx.enrollment is not None and not ctx.can_edit:
        raise UserFacingError("Your week is locked, so Strict mode can't be changed now.")
    await bot.setup_svc.set_strict(ctx, await _draft(bot, ctx), args[0] == "1", bot.clock.now())
    await review(bot, interaction, args)


@route("su", "keep")
async def keep(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    await bot.setup_svc.keep_rest_conflicts(ctx, await _draft(bot, ctx), bot.clock.now())
    await review(bot, interaction, args)


def _confirm_button(v: discord.ui.View, ctx: SetupContext, row: int | None = None) -> None:
    if ctx.personal:
        c.button(v, "Start My Just-for-Me Week", c.cid("su", "confirm"), style=S, emoji="🌱", row=row)
    else:
        c.button(v, "Confirm & Join Weekly Challenge", c.cid("su", "confirm"), style=S, emoji="⚓", row=row)


async def next_goals_view(bot: MomentumBot, guild_id: int, user_id: int) -> discord.ui.View | None:
    """⚓ Set my new goals, under "Your review is posted" in My reminders (owner 2026-12-20): only while sign-up is
    open and they haven't joined yet."""
    try:
        ctx = await bot.setup_svc.context(guild_id, user_id, bot.clock.now())
    except SetupError:
        return None
    if ctx.enrollment is not None or ctx.personal or not ctx.window_open:
        return None
    v = c.view()
    c.button(v, NEW_GOALS, c.cid("su", "open"), style=S, emoji="⚓")
    return v


NEW_GOALS = "Set my new goals"


async def after_review(bot: MomentumBot, interaction: discord.Interaction, text: str) -> None:
    """Last week's review is posted: on to the new week's goals (or back to the ones already started)."""
    ctx = await _ctx(bot, interaction)
    v = c.view()
    draft = await bot.setup_svc.load(ctx)
    if draft is not None and draft.goals:
        c.button(v, "Review & Confirm", c.cid("su", "review"), style=S, emoji="✅")
        c.button(v, "Back to goals", c.cid("su", "back"))
        then = "**Now finish your goals for the new week** 👇"
    else:
        c.button(v, NEW_GOALS, c.cid("su", "open"), style=S, emoji="⚓")
        then = "**Now choose your goals for the new week** 👇"
    await interaction.edit_original_response(embed=_embed(ctx, f"{text}\n\n{then}"), view=v)


@route("su", "confirm")
async def confirm(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    draft = await _draft(bot, ctx)
    now = bot.clock.now()
    editing = ctx.enrollment is not None
    if await _review_first(bot, interaction, ctx, new=False):      # required since 2026-12-20; the draft stays saved
        return
    e = await bot.setup_svc.confirm(ctx, draft, now)
    await interaction.response.edit_message(embed=_embed(ctx, "Saving…"), view=None)
    tz = get_zone(e.timezone)
    member = await bot.repos.members.get(e.guild_id, e.user_id)
    where = f"<#{member.personal_channel_id}>" if member and member.personal_channel_id else "your goals channel"
    if not editing:
        from .inactive import restore
        await restore(bot, e.user_id)   # back from the Inactive category, if they were there
        from ..services.accountability_svc import registration_key
        from .notify import delete_sent
        await delete_sent(bot, e.user_id, [registration_key(e.guild_id, e.user_id, e.week)])   # its job is done
        last = await bot.repos.enrollments.for_member_week(e.guild_id, e.user_id, e.week.prev())
        if last is not None:   # this week's card drops its Set Up Next Week button
            try:
                await bot.publisher.refresh_tracker(last.id)
            except discord.HTTPException:
                log.info("Card %s not refreshed after joining", last.id)
    if not editing and not e.personal:
        from .join_roll import refresh
        await refresh(bot, e.week)      # everyone sees who's in, as they join
    if editing:
        await bot.publisher.refresh_tracker(e.id)
        text = f"✅ Saved your changes for **{e.week}**."
    elif now >= (item := await bot.repos.outbox.get(tracker_key(e.guild_id, e.user_id, e.week))).next_attempt_utc:
        await bot.worker.deliver(item.dedupe_key)
        text = (messages.PERSONAL_DONE.format(where=where, opens=_next_signup(ctx)) if e.personal
                else f"⚓ **You're in for {e.week}!** Your tracker is ready in {where}.")
    else:
        text = (f"⚓ **You're in for {e.week}!** Your tracker will appear in {where} at "
                f"**{format_local(item.next_attempt_utc, tz)}** (your local time).")
    await interaction.edit_original_response(embed=_embed(ctx, text), view=None)


@route("su", "discard")
async def discard(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    v = c.view()
    c.button(v, "Yes, discard draft", c.cid("su", "discc"), style=D)
    c.button(v, "Keep editing", c.cid("su", "back"))
    note = " Your confirmed goals stay as they are." if ctx.enrollment else ""
    await interaction.response.edit_message(embed=_embed(ctx, f"Discard this draft?{note}"), view=v)


@route("su", "discc")
async def discard_confirm(bot, interaction, args) -> None:
    ctx = await _ctx(bot, interaction)
    await bot.setup_svc.discard(ctx)
    await open_setup(bot, interaction, new=False)
