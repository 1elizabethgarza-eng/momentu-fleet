"""Weekly Setup: drafts (Repeat Last Week / Start Fresh), goal builder operations, review and confirmation.

Drafts live in the database so the wizard survives expired ephemeral messages and restarts.
Confirming is the only way to enroll; copying goals never enrolls anyone.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

from ..db.repos import Repos
from ..db.repos.enrollments import Enrollment
from ..domain import enrollment as enr
from ..domain.calendar import WeekId, enrollable_week, get_zone, local_date, registration_open
from ..domain.goal_tips import WEEKS, GoalTip, tip_for
from ..domain.goals import (
    GROUP_MAX,
    WEEKDAYS,
    GoalDef,
    GoalType,
    ValidationResult,
    goal_from_dict,
    goal_to_dict,
    habit_rest_conflicts,
    new_lineage_key,
    validate_goal,
    validate_goal_set,
)
from ..domain.scoring import score_goal
from ..domain.themes import Theme, ThemeLibrary

DRAFT_KIND = "weekly_setup"


class SetupError(ValueError):
    """A user-facing reason the requested setup action is not possible."""


@dataclass
class SetupDraft:
    goals: list[GoalDef] = field(default_factory=list)
    groups: list[str] = field(default_factory=list)
    active_days: frozenset[int] = WEEKDAYS
    keep_rest_conflicts: bool = False
    started: bool = False
    strict: bool = False      # opt-in per week; never copied by Repeat Last Week
    personal: bool = False    # a "just for me" week for the current week (sign-up already closed)

    def to_payload(self) -> dict[str, Any]:
        return {"goals": [goal_to_dict(g) for g in self.goals], "groups": self.groups,
                "active_days": sorted(self.active_days), "keep_rest_conflicts": self.keep_rest_conflicts,
                "started": self.started, "strict": self.strict, "personal": self.personal}

    @classmethod
    def from_payload(cls, p: dict[str, Any]) -> SetupDraft:
        return cls([goal_from_dict(g) for g in p.get("goals", [])], list(p.get("groups", [])),
                   frozenset(p.get("active_days", sorted(WEEKDAYS))), bool(p.get("keep_rest_conflicts", False)),
                   bool(p.get("started", False)), bool(p.get("strict", False)), bool(p.get("personal", False)))

    def normalize(self) -> None:
        """Keep goals grouped (in group order, ungrouped last) and re-number sort orders."""
        for g in self.goals:
            if g.group and g.group not in self.groups:
                self.groups.append(g.group)
        order = {name: i for i, name in enumerate(self.groups)}
        indexed = list(enumerate(self.goals))
        indexed.sort(key=lambda p: (order.get(p[1].group, len(order)), p[0]))
        self.goals = [g.with_sort(i) for i, (_, g) in enumerate(indexed)]

    def find(self, key: str) -> int:
        for i, g in enumerate(self.goals):
            if g.lineage_key == key:
                return i
        raise SetupError("That goal no longer exists. Reopen the setup.")


@dataclass(frozen=True)
class SetupContext:
    guild_id: int
    user_id: int
    week: WeekId
    window_open: bool
    timezone: str
    mode: str
    enrollment: Enrollment | None
    can_edit: bool
    has_previous: bool
    theme: Theme
    max_goals: int = 50
    personal: bool = False        # this context is a "just for me" week (the current week, after sign-up closed)
    late_offer: bool = False      # sign-up for the current week is closed and a "just for me" week is possible


class EnrollmentService:
    def __init__(self, repos: Repos, themes: ThemeLibrary, max_goals: int = 50) -> None:
        self.r = repos
        self.themes = themes
        self.max_goals = max_goals
        from .monthly_svc import MonthlyService
        self.monthly = MonthlyService(repos)
        from .reach_svc import ReachService
        self.reach = ReachService(repos, self.monthly)

    async def with_monthly(self, ctx: SetupContext, draft: SetupDraft) -> SetupDraft:
        """Monthly goals join every week's draft with that week's share (owner 2026-12-09)."""
        draft.goals, draft.groups = await self.monthly.apply_to_goals(ctx.guild_id, ctx.user_id, ctx.week,
                                                                     draft.goals, draft.groups)
        draft.goals, draft.groups = await self.reach.apply_to_goals(ctx.guild_id, ctx.user_id, ctx.week,
                                                                   draft.goals, draft.groups)   # number goals
        draft.normalize()
        return draft

    # ------------------------------------------------------------------ context

    async def theme_for(self, guild_id: int, week: WeekId, now: datetime, freeze: bool = False) -> Theme:
        frozen = await self.r.themes.get(guild_id, week)
        if frozen:
            return frozen
        theme = self.themes.for_week(week)
        return await self.r.themes.snapshot(guild_id, week, theme, now) if freeze else theme

    async def context(self, guild_id: int, user_id: int, now: datetime) -> SetupContext:
        probe = await self.r.members.prefs_for(guild_id, user_id, WeekId(9999, 1))
        if probe is None:
            raise SetupError("First run **/setup** to choose your time zone and Proof/Honor mode.")
        tz = get_zone(probe.timezone)
        week = enrollable_week(tz, now)
        if week is None:
            week = WeekId.of(local_date(now, tz)).next()
        prefs = await self.r.members.prefs_for(guild_id, user_id, week) or probe
        tz = get_zone(prefs.timezone)
        is_open = registration_open(week, tz, now)
        enrollment = await self.r.enrollments.for_member_week(guild_id, user_id, week)
        can_edit = False
        if enrollment is not None:
            has_entries = await self.r.checkins.has_entries(enrollment.id)
            can_edit = enr.can_edit_definitions(week, get_zone(enrollment.timezone), now, has_entries)
        personal = late_offer = False
        current = WeekId.of(local_date(now, tz))
        if not is_open and week != current and local_date(now, tz).weekday() != 6:
            # Monday afternoon to Saturday: this week's sign-up is over. A "just for me" week is possible.
            if await self.r.enrollments.for_member_week(guild_id, user_id, current) is None:
                late_offer = True
                p = await self.r.drafts.load(guild_id, user_id, DRAFT_KIND, str(current))
                if p and p.get("personal"):
                    week, personal, is_open, enrollment = current, True, True, None
                    prefs = await self.r.members.prefs_for(guild_id, user_id, current) or prefs
        previous = await self.r.enrollments.latest_before(guild_id, user_id, week)
        theme = await self.theme_for(guild_id, week, now)
        settings = await self.r.guilds.get(guild_id)
        cap = settings.max_goals if settings else self.max_goals
        return SetupContext(guild_id, user_id, week, is_open, prefs.timezone, str(prefs.mode), enrollment, can_edit,
                            previous is not None, theme, cap, personal, late_offer)

    # ------------------------------------------------------------------ drafts

    async def load(self, ctx: SetupContext) -> SetupDraft | None:
        p = await self.r.drafts.load(ctx.guild_id, ctx.user_id, DRAFT_KIND, str(ctx.week))
        return SetupDraft.from_payload(p) if p else None

    async def save(self, ctx: SetupContext, draft: SetupDraft, now: datetime) -> SetupDraft:
        draft.normalize()
        draft.started = True
        await self.r.drafts.save(ctx.guild_id, ctx.user_id, DRAFT_KIND, str(ctx.week), draft.to_payload(), now)
        return draft

    async def discard(self, ctx: SetupContext) -> None:
        await self.r.drafts.delete(ctx.guild_id, ctx.user_id, DRAFT_KIND, str(ctx.week))

    async def start_fresh(self, ctx: SetupContext, now: datetime) -> SetupDraft:
        return await self.save(ctx, await self.with_monthly(ctx, SetupDraft(personal=ctx.personal)), now)

    async def start_personal(self, ctx: SetupContext, now: datetime) -> SetupContext:
        """Begin a "just for me" draft for the current week; returns the context that now points at it."""
        if not ctx.late_offer:
            raise SetupError("A just-for-me week is only for days after this week's sign-up has closed.")
        if not ctx.personal:
            current = WeekId.of(local_date(now, get_zone(ctx.timezone)))
            await self.r.drafts.save(ctx.guild_id, ctx.user_id, DRAFT_KIND, str(current),
                                     SetupDraft(personal=True).to_payload(), now)
        return await self.context(ctx.guild_id, ctx.user_id, now)

    async def repeat_last_week(self, ctx: SetupContext, now: datetime) -> SetupDraft:
        """Copy definitions, groups, schedule and emojis — never progress, photos or strikes."""
        prev = await self.r.enrollments.latest_before(ctx.guild_id, ctx.user_id, ctx.week)
        if prev is None:
            raise SetupError("There is no earlier week to repeat yet. Use **Start Fresh**.")
        goals = [replace(g, goal_id=None) for g in await self.r.enrollments.goals(prev.id)]
        groups: list[str] = []
        for g in goals:
            if g.group and g.group not in groups:
                groups.append(g.group)
        draft = SetupDraft(goals, groups, prev.active_days, personal=ctx.personal)
        return await self.save(ctx, await self.with_monthly(ctx, draft), now)

    async def edit_existing(self, ctx: SetupContext, now: datetime) -> SetupDraft:
        """Start a draft from the confirmed enrollment (only while edits are allowed)."""
        if ctx.enrollment is None or not ctx.can_edit:
            raise SetupError("Your goals for this week are locked (registration closed or progress already logged).")
        goals = await self.r.enrollments.goals(ctx.enrollment.id)
        draft = SetupDraft([replace(g, goal_id=None) for g in goals], [], ctx.enrollment.active_days,
                           strict=ctx.enrollment.strict)
        return await self.save(ctx, await self.with_monthly(ctx, draft), now)

    # ------------------------------------------------------------------ goal tips (owner 2026-12-12)

    async def tips(self, ctx: SetupContext) -> dict[str, GoalTip]:
        """Per lineage: the coach tip from the last 3 weeks that goal ran (weeks before the one being set up; the
        current week counts as it stands so far). Monthly and number goals manage themselves, so no tip."""
        managed = {m.lineage_key for m in await self.monthly.goals(ctx.guild_id, ctx.user_id)}
        managed |= {m.lineage_key for m in await self.reach.goals(ctx.guild_id, ctx.user_id)}
        history: dict[str, list] = {}
        last: dict[str, GoalDef] = {}
        for e in await self.r.enrollments.for_member(ctx.guild_id, ctx.user_id, limit=8):
            if e.week >= ctx.week or e.status == enr.EnrollmentStatus.WITHDRAWN:
                continue
            entries = await self.r.checkins.entries(e.id)
            for g in await self.r.enrollments.goals(e.id):
                if g.lineage_key in managed or g.target <= 0:
                    continue
                scores = history.setdefault(g.lineage_key, [])
                if len(scores) < WEEKS:
                    scores.append(score_goal(g, entries, e.week).score)
                    last.setdefault(g.lineage_key, g)
        out = {}
        for key, scores in history.items():
            tip = tip_for(last[key], scores)
            if tip is not None:
                out[key] = tip
        return out

    @staticmethod
    def pending_tips(draft: SetupDraft, tips: dict[str, GoalTip]) -> list[GoalDef]:
        """Goals in the draft whose number differs from the suggestion (what Use Suggestions would change)."""
        return [g for g in draft.goals if (t := tips.get(g.lineage_key)) and t.target is not None
                and g.type in (GoalType.FLEXIBLE, GoalType.NUMERIC) and g.target != t.target]

    async def use_tips(self, ctx: SetupContext, draft: SetupDraft, now: datetime) -> tuple[SetupDraft, int]:
        tips = await self.tips(ctx)
        changed = 0
        for g in self.pending_tips(draft, tips):
            draft.goals[draft.find(g.lineage_key)] = replace(g, target=tips[g.lineage_key].target)
            changed += 1
        return await self.save(ctx, draft, now), changed

    # ------------------------------------------------------------------ goal builder

    async def add_goal(self, ctx: SetupContext, draft: SetupDraft, goal: GoalDef, now: datetime) -> SetupDraft:
        if len(draft.goals) >= ctx.max_goals:
            raise SetupError(f"You can register up to {ctx.max_goals} goals per week.")
        goal = replace(goal, lineage_key=goal.lineage_key or new_lineage_key(), sort=len(draft.goals))
        self._check(goal, draft, ignore_key=None)
        draft.goals.append(goal)
        return await self.save(ctx, draft, now)

    async def update_goal(self, ctx: SetupContext, draft: SetupDraft, goal: GoalDef, now: datetime) -> SetupDraft:
        i = draft.find(goal.lineage_key)
        goal = replace(goal, sort=draft.goals[i].sort, photo=draft.goals[i].photo)
        self._check(goal, draft, ignore_key=goal.lineage_key)
        draft.goals[i] = goal
        return await self.save(ctx, draft, now)

    async def remove_goal(self, ctx: SetupContext, draft: SetupDraft, key: str, now: datetime) -> SetupDraft:
        draft.goals.pop(draft.find(key))
        return await self.save(ctx, draft, now)

    async def remove_goals(self, ctx: SetupContext, draft: SetupDraft, keys: set[str], now: datetime) -> SetupDraft:
        """🧹 Clean up (owner 2026-12-14): remove several goals at once (all of them = start fresh)."""
        draft.goals = [g for g in draft.goals if g.lineage_key not in keys]
        return await self.save(ctx, draft, now)

    async def remove_groups(self, ctx: SetupContext, draft: SetupDraft, names: set[str], now: datetime) -> SetupDraft:
        """🧹 Clean up: delete goal groups. Their goals stay, without a group, so nothing is lost by accident."""
        draft.groups = [n for n in draft.groups if n not in names]
        draft.goals = [replace(g, group="") if g.group in names else g for g in draft.goals]
        return await self.save(ctx, draft, now)

    async def move_goal(self, ctx: SetupContext, draft: SetupDraft, key: str, delta: int, now: datetime) -> SetupDraft:
        """Move a goal up/down within its group."""
        i = draft.find(key)
        group = draft.goals[i].group
        same = [j for j, g in enumerate(draft.goals) if g.group == group]
        pos = same.index(i)
        target = pos + delta
        if 0 <= target < len(same):
            j = same[target]
            draft.goals[i], draft.goals[j] = draft.goals[j], draft.goals[i]
        return await self.save(ctx, draft, now)

    async def add_group(self, ctx: SetupContext, draft: SetupDraft, name: str, now: datetime) -> SetupDraft:
        name = " ".join(name.split())
        if not name:
            raise SetupError("Give the category a name.")
        if len(name) > GROUP_MAX:
            raise SetupError(f"Category names are limited to {GROUP_MAX} characters.")
        if name.casefold() in (g.casefold() for g in draft.groups):
            raise SetupError("You already have a category with that name.")
        draft.groups.append(name)
        return await self.save(ctx, draft, now)

    async def set_active_days(self, ctx: SetupContext, draft: SetupDraft, days: frozenset[int], now: datetime) -> SetupDraft:
        if not days:
            raise SetupError("Choose at least one active check-in day, or use Pause instead.")
        draft.active_days = days
        draft.keep_rest_conflicts = False
        return await self.save(ctx, draft, now)

    async def set_photo_goals(self, ctx: SetupContext, draft: SetupDraft, keys: set[str], now: datetime) -> SetupDraft:
        """Proof mode: only the goals in ``keys`` need a photo (owner 2026-12-13)."""
        draft.goals = [replace(g, photo=g.lineage_key in keys) for g in draft.goals]
        return await self.save(ctx, draft, now)

    async def set_mode(self, ctx: SetupContext, mode: enr.Mode, now: datetime) -> None:
        """🤝 No photos this week / 📷 Use photos on the Review step (owner 2026-12-29). It joins the week on Confirm,
        like the goals, and stays for the next weeks until they change it."""
        await self.r.members.set_prefs(ctx.guild_id, ctx.user_id, ctx.timezone, mode, ctx.week, now)

    async def set_strict(self, ctx: SetupContext, draft: SetupDraft, strict: bool, now: datetime) -> SetupDraft:
        draft.strict = strict
        return await self.save(ctx, draft, now)

    async def keep_rest_conflicts(self, ctx: SetupContext, draft: SetupDraft, now: datetime) -> SetupDraft:
        draft.keep_rest_conflicts = True
        return await self.save(ctx, draft, now)

    def _check(self, goal: GoalDef, draft: SetupDraft, ignore_key: str | None) -> None:
        res = validate_goal(goal)
        if not res.ok:
            raise SetupError("\n".join(res.errors))
        for g in draft.goals:
            if g.lineage_key != ignore_key and (g.group.casefold(), g.title.strip().casefold()) == (
                    goal.group.casefold(), goal.title.strip().casefold()):
                raise SetupError(f"You already have {goal.title!r} in that category.")

    # ------------------------------------------------------------------ review & confirm

    def review(self, draft: SetupDraft, max_goals: int | None = None) -> tuple[ValidationResult, list[GoalDef]]:
        """Validation plus the scheduled habits that fall on check-in rest days (need an explicit choice)."""
        res = validate_goal_set(draft.goals, draft.active_days, max_goals or self.max_goals)
        conflicts = [] if draft.keep_rest_conflicts else habit_rest_conflicts(draft.goals, draft.active_days)
        return res, conflicts

    async def confirm(self, ctx: SetupContext, draft: SetupDraft, now: datetime) -> Enrollment:
        draft = await self.with_monthly(ctx, draft)
        res, conflicts = self.review(draft, ctx.max_goals)
        if not res.ok:
            raise SetupError("\n".join(res.errors[:10]))
        if conflicts:
            raise SetupError("Choose what to do with goals scheduled on your rest days first.")
        tz = get_zone(ctx.timezone)
        errors = enr.can_confirm(ctx.week, tz, now, len(draft.goals), draft.active_days)
        if ctx.personal:   # sign-up is closed on purpose: only the goal checks apply
            errors = [x for x in errors if not x.startswith("Registration")]
        if errors:
            raise SetupError("\n".join(errors))
        if ctx.enrollment is not None:
            if not ctx.can_edit:
                raise SetupError("Your goals for this week are locked.")
            await self.r.enrollments.replace_goals(ctx.enrollment.id, draft.goals, ctx.enrollment.version, now,
                                                   active_days=draft.active_days, strict=draft.strict,
                                                   mode=ctx.mode)
            await self.discard(ctx)
            updated = await self.r.enrollments.get(ctx.enrollment.id)
            assert updated is not None
            return updated
        prefs = await self.r.members.prefs_for(ctx.guild_id, ctx.user_id, ctx.week)
        assert prefs is not None
        enrollment = await self.r.enrollments.create(
            guild_id=ctx.guild_id, user_id=ctx.user_id, week=ctx.week, timezone=prefs.timezone, mode=prefs.mode,
            active_days=draft.active_days, goals=draft.goals, confirmed_at=now,
            first_allowed=enr.first_reportable_date(ctx.week, tz, now), strict=draft.strict and not ctx.personal,
            personal=ctx.personal,
        )
        await self.theme_for(ctx.guild_id, ctx.week, now, freeze=True)
        await self.r.outbox.enqueue(
            dedupe_key=tracker_key(ctx.guild_id, ctx.user_id, ctx.week), kind="tracker_publish", guild_id=ctx.guild_id,
            payload={"enrollment_id": enrollment.id}, due=enr.tracker_due_at(ctx.week, tz, now), now=now,
        )
        await self.discard(ctx)
        return enrollment


def tracker_key(guild_id: int, user_id: int, week: WeekId) -> str:
    return f"tracker:{guild_id}:{user_id}:{week}"
