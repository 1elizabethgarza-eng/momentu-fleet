"""Goal definitions and validation (master spec §3.1)."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import StrEnum

from .calendar import WEEKDAY_NAMES

ALL_DAYS: frozenset[int] = frozenset(range(7))  # 0 = Monday ... 6 = Sunday
WEEKDAYS: frozenset[int] = frozenset(range(5))

TITLE_MAX = 100            # full title stored; tracker shows a shorter display form
TITLE_DISPLAY = 20         # recommended tracker width (grapheme-ish, Unicode-aware)
DESCRIPTION_MAX = 500
GROUP_MAX = 40
UNIT_MAX = 20
EMOJI_MAX_CODEPOINTS = 10
NUMERIC_MAX = Decimal("1000000")
NUMERIC_PLACES = 2         # e.g. 1.25 hours
MULTI_PER_DAY_MAX = 20
DEFAULT_MAX_GOALS = 50
MIN_SUPPORTED_GOALS = 25


class GoalType(StrEnum):
    HABIT = "habit"          # one completion per scheduled goal-day; target = number of scheduled days
    FLEXIBLE = "flexible"    # N sessions within the week on eligible days
    ONE_TIME = "one_time"    # target 1, optional due date
    NUMERIC = "numeric"      # cumulative quantity with a unit (pages, steps, hours)


TYPE_LABELS = {
    GoalType.HABIT: "Scheduled habit",
    GoalType.FLEXIBLE: "Weekly frequency",
    GoalType.ONE_TIME: "One-time task",
    GoalType.NUMERIC: "Numeric total",
}


@dataclass(frozen=True)
class GoalDef:
    """One registered goal for one enrollment week.

    ``lineage_key`` is a stable ID reused across weeks via Repeat Last Week so history can follow a
    goal even if it is renamed; it is never inferred from the title.
    """

    lineage_key: str
    title: str
    type: GoalType
    target: Decimal
    eligible_days: frozenset[int] = ALL_DAYS
    emoji: str = ""
    description: str = ""
    group: str = ""
    unit: str = ""
    due_day: int | None = None          # ONE_TIME only: weekday index of due date
    strict_due: bool = False            # ONE_TIME only: completion after due day does not count
    allow_multi: bool = False           # FLEXIBLE only: more than one instance per date
    sort: int = 0
    goal_id: int | None = None          # database id once stored
    photo: bool = True                  # Proof mode: this goal needs a photo (owner 2026-12-13: members pick)

    # ---- helpers

    @property
    def is_quantity(self) -> bool:
        """Numerator is a sum of daily amounts (flexible/numeric) rather than a count of dates."""
        return self.type in (GoalType.FLEXIBLE, GoalType.NUMERIC)

    def eligible_on(self, d: date) -> bool:
        return d.weekday() in self.eligible_days

    def display_title(self, width: int = TITLE_DISPLAY) -> str:
        return truncate_display(self.title, width)

    def due_text(self) -> str:
        """'due Wed' / 'due Wed (strict)' for a one-time task with a due day, else ''."""
        if self.type != GoalType.ONE_TIME or self.due_day is None:
            return ""
        return f"due {WEEKDAY_NAMES[self.due_day]}" + (" (strict)" if self.strict_due else "")

    def with_sort(self, sort: int) -> GoalDef:
        return replace(self, sort=sort)


def habit(lineage_key: str, title: str, days: frozenset[int], **kw) -> GoalDef:
    return GoalDef(lineage_key, title, GoalType.HABIT, Decimal(len(days)), eligible_days=days, **kw)


def flexible(lineage_key: str, title: str, target: int, days: frozenset[int] = ALL_DAYS, **kw) -> GoalDef:
    return GoalDef(lineage_key, title, GoalType.FLEXIBLE, Decimal(target), eligible_days=days, **kw)


def one_time(lineage_key: str, title: str, due_day: int | None = None, strict: bool = False, **kw) -> GoalDef:
    return GoalDef(lineage_key, title, GoalType.ONE_TIME, Decimal(1), due_day=due_day, strict_due=strict, **kw)


def numeric(lineage_key: str, title: str, target: str | int | Decimal, unit: str,
            days: frozenset[int] = ALL_DAYS, **kw) -> GoalDef:
    return GoalDef(lineage_key, title, GoalType.NUMERIC, Decimal(str(target)), eligible_days=days, unit=unit, **kw)


# --------------------------------------------------------------------------- text helpers


def display_len(text: str) -> int:
    """Approximate visible length: combining marks, variation selectors and ZWJ add no width."""
    n = 0
    for ch in text:
        if unicodedata.combining(ch) or ch in ("‍", "️", "︎"):
            continue
        n += 1
    return n


def truncate_display(text: str, width: int) -> str:
    """Truncate for compact display only; the full title is always preserved elsewhere."""
    if display_len(text) <= width:
        return text
    out: list[str] = []
    n = 0
    for ch in text:
        zero = unicodedata.combining(ch) or ch in ("‍", "️", "︎")
        if not zero:
            if n >= width - 1:
                break
            n += 1
        out.append(ch)
    return "".join(out).rstrip() + "…"


def is_valid_emoji(text: str) -> bool:
    """Accept a single Unicode emoji (including ZWJ sequences, flags, keycaps, skin tones).

    Rejects plain text, custom Discord emoji markup and overly long sequences.
    """
    if not text:
        return True
    if len(text) > EMOJI_MAX_CODEPOINTS or any(ch.isspace() for ch in text):
        return False
    if text.startswith("<") or any(ch.isascii() and ch.isalpha() for ch in text):
        return False
    keycap = "⃣" in text
    if any(ch in "#*0123456789" for ch in text) and not keycap:
        return False
    for ch in text:
        cp = ord(ch)
        if ch in ("‍", "️", "⃣") or 0x1F3FB <= cp <= 0x1F3FF or 0xE0020 <= cp <= 0xE007F:
            continue
        if ch in "#*0123456789":
            continue
        cat = unicodedata.category(ch)
        if cat not in ("So", "Sk", "Sm") and not (0x1F1E6 <= cp <= 0x1F1FF):
            return False
    return True


def parse_amount(text: str) -> Decimal:
    """Parse a user-entered nonnegative amount. Accepts '1,250', '1.5'. Raises ValueError."""
    cleaned = text.strip().replace(",", "").replace("_", "")
    if not cleaned:
        raise ValueError("Please enter a number.")
    try:
        value = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"{text!r} is not a number.") from exc
    if not value.is_finite():
        raise ValueError("Please enter a normal number.")
    if value < 0:
        raise ValueError("Amounts cannot be negative.")
    if value > NUMERIC_MAX:
        raise ValueError(f"Amounts are limited to {NUMERIC_MAX:,}.")
    exp = value.normalize().as_tuple().exponent
    if isinstance(exp, int) and exp < -NUMERIC_PLACES:
        raise ValueError(f"Use at most {NUMERIC_PLACES} decimal places.")
    return canonical_decimal(value)


def canonical_decimal(value: Decimal) -> Decimal:
    """Stable representation without exponent notation: 100 -> 100, 1.50 -> 1.5, 0.00 -> 0."""
    if value == value.to_integral_value():
        return value.quantize(Decimal(1))
    return value.normalize()


def format_amount(value: Decimal) -> str:
    """1250 -> '1,250'; 1.50 -> '1.5'; 3 -> '3'."""
    q = canonical_decimal(value)
    if q == q.to_integral_value():
        return f"{int(q):,}"
    return f"{q:,f}"


# --------------------------------------------------------------------------- validation


@dataclass
class ValidationResult:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def validate_goal(g: GoalDef) -> ValidationResult:
    r = ValidationResult()
    title = g.title.strip()
    if not title:
        r.errors.append("Every goal needs a title.")
    elif len(title) > TITLE_MAX:
        r.errors.append(f"Title is too long (max {TITLE_MAX} characters).")
    if len(g.description) > DESCRIPTION_MAX:
        r.errors.append(f"Description is too long (max {DESCRIPTION_MAX} characters).")
    if len(g.group) > GROUP_MAX:
        r.errors.append(f"Group name is too long (max {GROUP_MAX} characters).")
    if not is_valid_emoji(g.emoji):
        r.errors.append("Emoji must be a single standard emoji (or left empty).")
    if not g.eligible_days:
        r.errors.append("Choose at least one day for this goal.")
    if any(d not in ALL_DAYS for d in g.eligible_days):
        r.errors.append("Invalid weekday.")
    if g.target <= 0:
        r.errors.append("Target must be greater than zero.")
    if g.target > NUMERIC_MAX:
        r.errors.append(f"Target is limited to {NUMERIC_MAX:,}.")

    if g.type == GoalType.HABIT:
        if g.target != len(g.eligible_days):
            r.errors.append("A scheduled habit's target equals its number of scheduled days.")
    elif g.type == GoalType.FLEXIBLE:
        if g.target != g.target.to_integral_value():
            r.errors.append("Weekly frequency targets must be whole numbers.")
        elif not g.allow_multi and g.target > len(g.eligible_days):
            r.errors.append(
                f"Target {int(g.target)}× is not reachable with one session per day on "
                f"{len(g.eligible_days)} eligible day(s). Add days or allow multiple sessions per day."
            )
        elif g.allow_multi and g.target > len(g.eligible_days) * MULTI_PER_DAY_MAX:
            r.errors.append("Target is not reachable within the allowed sessions per day.")
    elif g.type == GoalType.ONE_TIME:
        if g.target != 1:
            r.errors.append("A one-time task has a target of 1.")
        if g.due_day is not None and g.due_day not in g.eligible_days:
            r.errors.append("The due day must be one of the goal's days.")
        if g.strict_due and g.due_day is None:
            r.errors.append("A strict deadline needs a due day.")
    elif g.type == GoalType.NUMERIC:
        if not g.unit.strip():
            r.errors.append("Numeric goals need a unit (e.g. pages, steps, hours).")
        if len(g.unit) > UNIT_MAX:
            r.errors.append(f"Unit is too long (max {UNIT_MAX} characters).")
        exp = g.target.as_tuple().exponent
        if isinstance(exp, int) and exp < -NUMERIC_PLACES:
            r.errors.append(f"Use at most {NUMERIC_PLACES} decimal places.")

    if g.type != GoalType.ONE_TIME and (g.due_day is not None or g.strict_due):
        r.errors.append("Only one-time tasks have a due day.")
    if g.type != GoalType.FLEXIBLE and g.allow_multi:
        r.errors.append("Only weekly-frequency goals can allow several sessions per day.")
    return r


def validate_goal_set(
    goals: list[GoalDef], active_days: frozenset[int], max_goals: int = DEFAULT_MAX_GOALS
) -> ValidationResult:
    """Validate a whole weekly registration, including schedule conflicts with check-in rest days."""
    r = ValidationResult()
    if not goals:
        r.errors.append("Add at least one goal to join the weekly challenge.")
    if len(goals) > max_goals:
        r.errors.append(f"You can register up to {max_goals} goals per week.")
    if not active_days:
        r.errors.append("Choose at least one active check-in day, or use Pause instead.")
    seen: set[tuple[str, str]] = set()
    for g in goals:
        sub = validate_goal(g)
        r.errors.extend(f"{g.title or '(untitled)'}: {e}" for e in sub.errors)
        key = (g.group.strip().casefold(), g.title.strip().casefold())
        if key in seen:
            r.errors.append(f"Duplicate goal {g.title!r} in the same group.")
        seen.add(key)
        if g.type == GoalType.HABIT:
            rest = sorted(g.eligible_days - active_days)
            if rest:
                names = ", ".join(WEEKDAY_NAMES[d] for d in rest)
                r.warnings.append(
                    f"{g.title}: scheduled on {names}, which is a check-in rest day. "
                    "Move the goal's schedule, or keep it and report those days later."
                )
    return r


def habit_rest_conflicts(goals: list[GoalDef], active_days: frozenset[int]) -> list[GoalDef]:
    """Scheduled habits with a goal-day on a check-in rest day (needs explicit member choice)."""
    return [g for g in goals if g.type == GoalType.HABIT and (g.eligible_days - active_days)]


# --------------------------------------------------------------------------- serialization & schedule text

_DAY_ALIASES = {
    "mon": 0, "monday": 0, "m": 0, "tue": 1, "tues": 1, "tuesday": 1, "wed": 2, "wednesday": 2, "w": 2,
    "thu": 3, "thur": 3, "thurs": 3, "thursday": 3, "fri": 4, "friday": 4, "f": 4,
    "sat": 5, "saturday": 5, "sun": 6, "sunday": 6,
}


def parse_days(text: str) -> frozenset[int]:
    """Parse 'Mon-Fri', 'every day', 'weekdays', 'weekends', 'Mon, Wed, Fri', 'Sat-Sun'. Raises ValueError."""
    t = text.strip().lower().replace("–", "-").replace("—", "-")
    if t in ("", "every day", "everyday", "daily", "all", "mon-sun", "all week"):
        return ALL_DAYS
    if t in ("weekdays", "mon-fri"):
        return WEEKDAYS
    if t in ("weekends", "weekend", "sat-sun"):
        return frozenset({5, 6})
    days: set[int] = set()
    for part in t.replace(";", ",").replace("/", ",").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = (p.strip() for p in part.split("-", 1))
            if a not in _DAY_ALIASES or b not in _DAY_ALIASES:
                raise ValueError(f"I didn't recognise the days {part!r}. Try 'Mon-Fri' or 'Mon, Wed, Fri'.")
            start, end = _DAY_ALIASES[a], _DAY_ALIASES[b]
            if end < start:
                raise ValueError(f"{part!r}: write ranges from Monday towards Sunday, e.g. 'Sat-Sun'.")
            days.update(range(start, end + 1))
        else:
            for word in part.split():
                if word not in _DAY_ALIASES:
                    raise ValueError(f"I didn't recognise the day {word!r}. Try 'Mon-Fri' or 'Mon, Wed, Fri'.")
                days.add(_DAY_ALIASES[word])
    if not days:
        raise ValueError("Choose at least one day.")
    return frozenset(days)


def format_days(days: frozenset[int]) -> str:
    if days == ALL_DAYS:
        return "Every day"
    if days == WEEKDAYS:
        return "Mon–Fri"
    if days == frozenset({5, 6}):
        return "Sat–Sun"
    return ", ".join(WEEKDAY_NAMES[d] for d in sorted(days))


def goal_to_dict(g: GoalDef) -> dict:
    return {
        "lineage_key": g.lineage_key, "title": g.title, "type": str(g.type), "target": format(g.target, "f"),
        "eligible_days": sorted(g.eligible_days), "emoji": g.emoji, "description": g.description, "group": g.group,
        "unit": g.unit, "due_day": g.due_day, "strict_due": g.strict_due, "allow_multi": g.allow_multi, "sort": g.sort,
        "photo": g.photo,
    }


def goal_from_dict(d: dict) -> GoalDef:
    return GoalDef(
        lineage_key=d["lineage_key"], title=d["title"], type=GoalType(d["type"]), target=Decimal(d["target"]),
        eligible_days=frozenset(d["eligible_days"]), emoji=d.get("emoji", ""), description=d.get("description", ""),
        group=d.get("group", ""), unit=d.get("unit", ""), due_day=d.get("due_day"),
        strict_due=bool(d.get("strict_due", False)), allow_multi=bool(d.get("allow_multi", False)), sort=d.get("sort", 0),
        photo=bool(d.get("photo", True)),
    )


def new_lineage_key() -> str:
    import uuid
    return uuid.uuid4().hex[:12]
