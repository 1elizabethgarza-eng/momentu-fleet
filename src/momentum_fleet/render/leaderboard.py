"""Weekly leaderboard (master spec §7.2). Equal-weight progress; ties share rank; lost members listed separately."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
from zoneinfo import ZoneInfo

from ..domain.calendar import WeekId, format_local
from ..domain.scoring import format_percent
from ..domain.themes import Theme
from ..texts.approved import CHALLENGE_NOT_COMPLETED
from ..texts.messages import STRICT_BADGE, STRONG_COMEBACK_LINE, STRONG_COMEBACKS_TITLE
from .layout import CONTENT_MAX, mention, split_text


@dataclass(frozen=True)
class LeaderRow:
    user_id: int
    progress: Fraction
    completed: int
    total: int
    constancy: Fraction | None
    punctuality: Fraction | None
    strict: bool = False       # finished the week in Strict mode


@dataclass(frozen=True)
class Ranked:
    rank: int
    row: LeaderRow


def rank(rows: Sequence[LeaderRow]) -> list[Ranked]:
    """Progress desc; equal progress shares the rank (1, 1, 3). Display order within ties: punctuality, then ID."""
    ordered = sorted(rows, key=lambda r: (-r.progress, -(r.punctuality or Fraction(0)), r.user_id))
    out: list[Ranked] = []
    for i, r in enumerate(ordered):
        same = out and out[-1].row.progress == r.progress
        out.append(Ranked(out[-1].rank if same else i + 1, r))
    return out


def _pct(v: Fraction | None) -> str:
    return format_percent(v, 0) if v is not None else "N/A"


def render_leaderboard(
    *, week: WeekId, theme: Theme, eligible: Sequence[LeaderRow], lost_ids: Sequence[int], withdrawn: int,
    updated_at: datetime | None, tz: ZoneInfo, late_changes: int = 0, preview: bool = False,
    comebacks: Sequence[tuple[int, int]] = (),
) -> list[str]:
    ranked = rank(eligible)
    lines = []
    if preview:
        lines.append("🔎 **PREVIEW — not posted (DRY_RUN or admin preview)**")
    lines += [f"🏆 **WEEKLY LEADERBOARD — {week}** · {theme.square} {theme.name} week", ""]
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    for r in ranked:
        row = r.row
        badge = f" {STRICT_BADGE}" if row.strict else ""
        place = medals.get(r.rank, f"#{r.rank}")
        lines.append(f"{place} {mention(row.user_id)}{badge} · **{format_percent(row.progress, 1)}** · "
                     f"goals {row.completed}/{row.total} · check-ins {_pct(row.constancy)} · "
                     f"on time {_pct(row.punctuality)}")
    if not ranked:
        lines.append("_No eligible participants this week._")
    else:
        avg = sum((r.progress for r in eligible), Fraction(0)) / len(eligible)
        lines += ["", f"**Group average:** {format_percent(avg, 1)} across {len(eligible)} eligible member(s)"]
        top = max(r.progress for r in eligible)
        lines.append("⭐ Top progress: " + " ".join(mention(r.user_id) for r in eligible if r.progress == top))
        full = [r for r in eligible if r.constancy == 100]
        if full:
            lines.append("📅 Checked in every required day: " + " ".join(mention(r.user_id) for r in full))
        punctual = [r for r in eligible if r.punctuality == 100]
        if punctual:
            lines.append("⏰ Always on time: " + " ".join(mention(r.user_id) for r in punctual))
        strict = [r for r in eligible if r.strict]
        if strict:
            lines.append(f"{STRICT_BADGE} Completed Strict mode: " + " ".join(mention(r.user_id) for r in strict))
    if withdrawn:
        lines.append(f"_{withdrawn} member(s) withdrew this week with an approved pause (not ranked)._")
    if lost_ids:
        members = "\n".join(mention(u) for u in sorted(lost_ids))
        lines += ["", CHALLENGE_NOT_COMPLETED.format(members=members)]
    if comebacks:   # recognition only, separate from ranking (no points)
        lines += ["", STRONG_COMEBACKS_TITLE, *[STRONG_COMEBACK_LINE.format(member=mention(u), days=n)
                                               for u, n in comebacks]]
    lines += ["", "_Weekly Progress = average of each goal's completion (each goal counts equally). "
                  "70% is a goal to aim for, not a rule._"]
    if updated_at is not None:
        extra = f" · {late_changes} late update(s) since the weekly cutoff" if late_changes else ""
        lines.append(f"_Updated {format_local(updated_at, tz)} ({tz.key}){extra}_")
    return split_text(lines, CONTENT_MAX)
