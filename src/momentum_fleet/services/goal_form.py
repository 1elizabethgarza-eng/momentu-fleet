"""Turn the Add/Edit Goal modal's five text fields into a GoalDef (and back, for editing)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from ..domain.calendar import WEEKDAY_NAMES
from ..domain.goals import (
    ALL_DAYS,
    GoalDef,
    GoalType,
    format_amount,
    format_days,
    parse_amount,
    parse_days,
)

SPEC_LABELS = {
    GoalType.HABIT: ("Which days? (e.g. Mon-Fri or Mon, Wed, Fri)", "Mon-Fri"),
    GoalType.FLEXIBLE: ("Times per week (e.g. 4, '4 multi', '3 Mon-Fri')", "4"),
    GoalType.NUMERIC: ("Weekly total: number + what you count", "e.g. 300 pages, 100 push-ups or 3 hours"),
    GoalType.ONE_TIME: ("Due day, optional (e.g. Wed, or 'Wed strict')", ""),
}

TYPE_HELP = {
    GoalType.HABIT: "Same days every week, e.g. drink 2L of water Mon–Fri. A missed day can't be made up.",
    GoalType.FLEXIBLE: "A number of sessions any time in the week, e.g. gym 4 times.",
    GoalType.NUMERIC: "A weekly total, e.g. 300 pages, 100 push-ups or 3 hours.",
    GoalType.ONE_TIME: "Do it once this week, optionally by a due day.",
}


@dataclass(frozen=True)
class GoalForm:
    title: str
    emoji: str
    group: str
    spec: str
    description: str


def parse_form(goal_type: GoalType, form: GoalForm, lineage_key: str = "") -> GoalDef:
    title = " ".join(form.title.split())
    base = dict(emoji=form.emoji.strip(), group=" ".join(form.group.split()), description=form.description.strip())
    spec = form.spec.strip()
    if goal_type == GoalType.HABIT:
        days = parse_days(spec or "Mon-Fri")
        return GoalDef(lineage_key, title, goal_type, Decimal(len(days)), eligible_days=days, **base)
    if goal_type == GoalType.FLEXIBLE:
        tokens = spec.replace(",", " ").split()
        if not tokens or not tokens[0].rstrip("x").isdigit():
            raise ValueError("Times per week must start with a whole number, e.g. 4.")
        target = int(tokens[0].rstrip("x"))
        rest = [t for t in tokens[1:] if t.lower() not in ("multi", "multiple", "x", "times", "per", "week")]
        multi = any(t.lower() in ("multi", "multiple") for t in tokens[1:])
        days = parse_days(" ".join(rest)) if rest else ALL_DAYS
        return GoalDef(lineage_key, title, goal_type, Decimal(target), eligible_days=days, allow_multi=multi, **base)
    if goal_type == GoalType.NUMERIC:
        parts = spec.split(maxsplit=1)
        if len(parts) < 2:
            raise ValueError("Type the number and what you're counting, e.g. **300 pages**, **100 push-ups** or "
                             "**3 hours**.")
        return GoalDef(lineage_key, title, goal_type, parse_amount(parts[0]), unit=parts[1].strip(), **base)
    # one-time
    due, strict = None, False
    if spec:
        tokens = spec.lower().split()
        strict = "strict" in tokens
        day_words = [t for t in tokens if t != "strict"]
        if day_words:
            days = parse_days(" ".join(day_words))
            if len(days) != 1:
                raise ValueError("Pick one due day, e.g. Wed.")
            due = next(iter(days))
    return GoalDef(lineage_key, title, goal_type, Decimal(1), due_day=due, strict_due=strict, **base)


def form_of(g: GoalDef) -> GoalForm:
    if g.type == GoalType.HABIT:
        spec = format_days(g.eligible_days).replace("–", "-")
    elif g.type == GoalType.FLEXIBLE:
        spec = format_amount(g.target) + (" multi" if g.allow_multi else "")
        if g.eligible_days != ALL_DAYS:
            spec += " " + format_days(g.eligible_days).replace("–", "-")
    elif g.type == GoalType.NUMERIC:
        spec = f"{format_amount(g.target).replace(',', '')} {g.unit}"
    else:
        spec = (WEEKDAY_NAMES[g.due_day] + (" strict" if g.strict_due else "")) if g.due_day is not None else ""
    return GoalForm(g.title, g.emoji, g.group, spec, g.description)

