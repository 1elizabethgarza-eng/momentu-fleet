"""Weekly enrollments and their frozen goal snapshots."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from ...domain.calendar import WeekId
from ...domain.enrollment import EnrollmentStatus, Mode
from ...domain.goals import GoalDef, GoalType
from ..connection import Database
from .common import ConflictError, day, days_to_text, dec, parse_day, parse_ts, text_to_days, ts


class AlreadyEnrolledError(RuntimeError):
    pass


@dataclass(frozen=True)
class Enrollment:
    id: int
    guild_id: int
    user_id: int
    week: WeekId
    timezone: str
    mode: Mode
    active_days: frozenset[int]
    status: EnrollmentStatus
    confirmed_at: datetime
    first_allowed_date: date
    lost_at: datetime | None
    version: int
    strict: bool = False      # strict mode: one missed required check-in ends the week's challenge
    personal: bool = False    # "just for me" week: tracker and check-ins only, outside the challenge


def _enrollment(row) -> Enrollment:
    return Enrollment(
        row["id"], row["guild_id"], row["user_id"], WeekId.parse(row["iso_week"]), row["timezone"], Mode(row["mode"]),
        text_to_days(row["active_days"]), EnrollmentStatus(row["status"]), parse_ts(row["confirmed_at"]),  # type: ignore[arg-type]
        parse_day(row["first_allowed_date"]), parse_ts(row["lost_at"]), row["version"], bool(row["strict"]),
        bool(row["personal"]),
    )


def _goal(row) -> GoalDef:
    return GoalDef(
        lineage_key=row["lineage_key"],
        title=row["title"],
        type=GoalType(row["type"]),
        target=Decimal(row["target"]),
        eligible_days=text_to_days(row["eligible_days"]),
        emoji=row["emoji"],
        description=row["description"],
        group=row["group_name"] or "",
        unit=row["unit"],
        due_day=row["due_day"],
        strict_due=bool(row["strict_due"]),
        allow_multi=bool(row["allow_multi"]),
        sort=row["sort"],
        goal_id=row["id"],
        photo=bool(row["photo"]),
    )


class EnrollmentRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def create(
        self, *, guild_id: int, user_id: int, week: WeekId, timezone: str, mode: Mode,
        active_days: frozenset[int], goals: list[GoalDef], confirmed_at: datetime, first_allowed: date,
        strict: bool = False, personal: bool = False,
    ) -> Enrollment:
        """Create the enrollment and its goal snapshot atomically. Exactly one per member per ISO week."""
        async with self.db.transaction():
            existing = await self.db.fetchone(
                "SELECT id FROM enrollment WHERE guild_id = ? AND user_id = ? AND iso_week = ?",
                (guild_id, user_id, str(week)),
            )
            if existing:
                raise AlreadyEnrolledError(f"Already enrolled for {week}")
            eid = await self.db.execute(
                "INSERT INTO enrollment (guild_id, user_id, iso_week, timezone, mode, active_days, status, confirmed_at, "
                "first_allowed_date, updated_at, strict, personal) VALUES (?, ?, ?, ?, ?, ?, 'enrolled', ?, ?, ?, ?, ?)",
                (guild_id, user_id, str(week), timezone, str(mode), days_to_text(active_days), ts(confirmed_at),
                 day(first_allowed), ts(confirmed_at), int(strict), int(personal)),
            )
            await self._insert_goals(eid, goals)
        enrollment = await self.get(eid)
        assert enrollment is not None
        return enrollment

    async def _insert_goals(self, enrollment_id: int, goals: list[GoalDef]) -> None:
        group_ids: dict[str, int] = {}
        for g in sorted(goals, key=lambda x: x.sort):
            gname = g.group.strip()
            gid = None
            if gname:
                if gname not in group_ids:
                    group_ids[gname] = await self.db.execute(
                        "INSERT INTO goal_group (enrollment_id, name, sort) VALUES (?, ?, ?)",
                        (enrollment_id, gname, len(group_ids)),
                    )
                gid = group_ids[gname]
            await self.db.execute(
                "INSERT INTO goal_snapshot (enrollment_id, group_id, lineage_key, title, description, emoji, type, target, "
                "unit, eligible_days, due_day, strict_due, allow_multi, sort, photo) VALUES (?, ?, ?, ?, ?, ?, ?, ?, "
                "?, ?, ?, ?, ?, ?, ?)",
                (enrollment_id, gid, g.lineage_key, g.title, g.description, g.emoji, str(g.type), dec(g.target), g.unit,
                 days_to_text(g.eligible_days), g.due_day, int(g.strict_due), int(g.allow_multi), g.sort,
                 int(g.photo)),
            )

    async def replace_goals(self, enrollment_id: int, goals: list[GoalDef], expected_version: int, now: datetime,
                            active_days: frozenset[int] | None = None, strict: bool | None = None,
                            mode: str | None = None) -> None:
        """Edit goal definitions (only allowed before anything is logged; the service checks the window)."""
        async with self.db.transaction():
            logged = await self.db.fetchone(
                "SELECT 1 FROM goal_entry ge JOIN goal_snapshot gs ON gs.id = ge.goal_id WHERE gs.enrollment_id = ? LIMIT 1",
                (enrollment_id,),
            )
            if logged:
                raise ConflictError("Goals are frozen once progress has been logged.")
            await self._bump(enrollment_id, expected_version, now)
            await self.db.execute("DELETE FROM goal_snapshot WHERE enrollment_id = ?", (enrollment_id,))
            await self.db.execute("DELETE FROM goal_group WHERE enrollment_id = ?", (enrollment_id,))
            await self._insert_goals(enrollment_id, goals)
            if active_days is not None:
                await self.db.execute("UPDATE enrollment SET active_days = ? WHERE id = ?",
                                      (days_to_text(active_days), enrollment_id))
            if strict is not None:
                await self.db.execute("UPDATE enrollment SET strict = ? WHERE id = ?", (int(strict), enrollment_id))
            if mode is not None:
                await self.db.execute("UPDATE enrollment SET mode = ? WHERE id = ?", (str(mode), enrollment_id))

    async def _bump(self, enrollment_id: int, expected_version: int, now: datetime) -> None:
        n = await self.db.execute_rowcount(
            "UPDATE enrollment SET version = version + 1, updated_at = ? WHERE id = ? AND version = ?",
            (ts(now), enrollment_id, expected_version),
        )
        if n != 1:
            raise ConflictError("This enrollment was changed elsewhere. Please reopen and try again.")

    async def get(self, enrollment_id: int) -> Enrollment | None:
        row = await self.db.fetchone("SELECT * FROM enrollment WHERE id = ?", (enrollment_id,))
        return _enrollment(row) if row else None

    async def for_member_week(self, guild_id: int, user_id: int, week: WeekId) -> Enrollment | None:
        row = await self.db.fetchone(
            "SELECT * FROM enrollment WHERE guild_id = ? AND user_id = ? AND iso_week = ?", (guild_id, user_id, str(week))
        )
        return _enrollment(row) if row else None

    async def latest_before(self, guild_id: int, user_id: int, week: WeekId) -> Enrollment | None:
        """Most recent earlier enrollment, used by Repeat Last Week."""
        row = await self.db.fetchone(
            "SELECT * FROM enrollment WHERE guild_id = ? AND user_id = ? AND iso_week < ? ORDER BY iso_week DESC LIMIT 1",
            (guild_id, user_id, str(week)),
        )
        return _enrollment(row) if row else None

    async def for_member(self, guild_id: int, user_id: int, limit: int = 12) -> list[Enrollment]:
        """Most recent weeks first."""
        rows = await self.db.fetchall(
            "SELECT * FROM enrollment WHERE guild_id = ? AND user_id = ? ORDER BY iso_week DESC LIMIT ?",
            (guild_id, user_id, limit),
        )
        return [_enrollment(r) for r in rows]

    async def for_week(self, guild_id: int, week: WeekId, statuses: tuple[EnrollmentStatus, ...] = (),
                       include_personal: bool = False) -> list[Enrollment]:
        """The week's challenge enrollments. "Just for me" weeks are left out unless include_personal."""
        sql = "SELECT * FROM enrollment WHERE guild_id = ? AND iso_week = ?"
        if not include_personal:
            sql += " AND personal = 0"
        params: list = [guild_id, str(week)]
        if statuses:
            sql += f" AND status IN ({', '.join('?' for _ in statuses)})"
            params += [str(s) for s in statuses]
        rows = await self.db.fetchall(sql + " ORDER BY user_id", tuple(params))
        return [_enrollment(r) for r in rows]

    async def goals(self, enrollment_id: int) -> list[GoalDef]:
        rows = await self.db.fetchall(
            "SELECT gs.*, gg.name AS group_name FROM goal_snapshot gs LEFT JOIN goal_group gg ON gg.id = gs.group_id "
            "WHERE gs.enrollment_id = ? ORDER BY gs.sort, gs.id",
            (enrollment_id,),
        )
        return [_goal(r) for r in rows]

    async def reinstate(self, enrollment_id: int, now: datetime) -> None:
        """Admin correction for a genuine technical error only: lost -> enrolled (never automatic)."""
        async with self.db.transaction():
            await self.db.execute("UPDATE enrollment SET status = 'enrolled', lost_at = NULL, version = version + 1, "
                                  "updated_at = ? WHERE id = ? AND status = 'lost'", (ts(now), enrollment_id))

    async def set_status(self, enrollment_id: int, status: EnrollmentStatus, expected_version: int,
                         now: datetime) -> None:
        """Lost is irrevocable for that week; a lost enrollment is never moved back."""
        async with self.db.transaction():
            current = await self.get(enrollment_id)
            if current is None:
                raise KeyError(enrollment_id)
            if current.status == EnrollmentStatus.LOST and status != EnrollmentStatus.LOST:
                raise ConflictError("A lost challenge week cannot be reopened.")
            await self._bump(enrollment_id, expected_version, now)
            await self.db.execute(
                "UPDATE enrollment SET status = ?, lost_at = CASE WHEN ? = 'lost' THEN COALESCE(lost_at, ?) "
                "ELSE lost_at END "
                "WHERE id = ?",
                (str(status), str(status), ts(now), enrollment_id),
            )
