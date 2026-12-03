"""Member profile: time zone and Proof/Honor mode. Changes never rewrite an enrolled week."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ..db.repos import Repos
from ..domain.calendar import WeekId, get_zone, local_date
from ..domain.enrollment import Mode


@dataclass(frozen=True)
class PrefsResult:
    timezone: str
    mode: Mode
    effective_week: WeekId
    immediate: bool          # True when it applies to the current week


class MemberService:
    def __init__(self, repos: Repos) -> None:
        self.r = repos

    async def effective_week(self, guild_id: int, user_id: int, tz_name: str, now: datetime) -> WeekId:
        """First week, starting with the member's current local week, that has no enrollment yet.

        An enrollment freezes its time zone and mode, so a change made mid-week (or on Sunday after
        joining next week) takes effect from the following unenrolled week.
        """
        week = WeekId.of(local_date(now, get_zone(tz_name)))
        while await self.r.enrollments.for_member_week(guild_id, user_id, week) is not None:
            week = week.next()
        return week

    async def set_prefs(self, guild_id: int, user_id: int, now: datetime, *, timezone: str | None = None,
                        mode: Mode | None = None) -> PrefsResult:
        current = await self.current(guild_id, user_id, now)
        tz = timezone or (current.timezone if current else None)
        if tz is None:
            raise ValueError("Please choose your time zone first (for example America/Chicago).")
        get_zone(tz)  # validates, raises ValueError with a friendly message
        new_mode = mode or (current.mode if current else Mode.PROOF)
        # Compute the boundary with the *current* zone so "this week" means what the member sees today.
        week = await self.effective_week(guild_id, user_id, current.timezone if current else tz, now)
        await self.r.members.set_prefs(guild_id, user_id, tz, new_mode, week, now)
        this_week = WeekId.of(local_date(now, get_zone(current.timezone if current else tz)))
        return PrefsResult(tz, new_mode, week, week == this_week)

    async def current(self, guild_id: int, user_id: int, now: datetime):
        """Prefs in force now (by the member's stored zone), or None if never set."""
        # Find the latest prefs effective at or before a far-future week, then resolve "now" in that zone.
        probe = await self.r.members.prefs_for(guild_id, user_id, WeekId(9999, 1))
        if probe is None:
            return None
        for _ in range(2):
            week = WeekId.of(local_date(now, get_zone(probe.timezone)))
            found = await self.r.members.prefs_for(guild_id, user_id, week)
            if found is None or found == probe:
                return found
            probe = found
        return probe
