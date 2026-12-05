"""Accountability buddies: member settings, weekly groups, blocks and private reports."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ...domain.buddies import Grouping
from ...domain.calendar import WeekId
from ..connection import Database
from .common import ts

DELIVERIES = ("channel", "dm")


@dataclass(frozen=True)
class BuddyProfile:
    guild_id: int
    user_id: int
    opted_out: bool = False
    delivery: str = "channel"
    dm_blocked: bool = False
    big_why: str = ""


@dataclass(frozen=True)
class BuddySlot:
    user_id: int
    group_id: int
    status: str
    reason: str
    moved: bool


@dataclass(frozen=True)
class BuddyGroup:
    id: int
    strict: bool
    members: tuple[int, ...]          # active members only


@dataclass(frozen=True)
class BuddyReport:
    id: int
    week: WeekId
    reporter_id: int
    buddy_ids: tuple[int, ...]
    note: str
    status: str
    created_at: str


def _profile(row, guild_id: int, user_id: int) -> BuddyProfile:
    if row is None:
        return BuddyProfile(guild_id, user_id)
    return BuddyProfile(row["guild_id"], row["user_id"], bool(row["opted_out"]), row["delivery"],
                        bool(row["dm_blocked"]), row["big_why"])


class BuddyRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ profile

    async def profile(self, guild_id: int, user_id: int) -> BuddyProfile:
        row = await self.db.fetchone("SELECT * FROM buddy_profile WHERE guild_id = ? AND user_id = ?",
                                     (guild_id, user_id))
        return _profile(row, guild_id, user_id)

    async def profiles(self, guild_id: int, user_ids: list[int]) -> dict[int, BuddyProfile]:
        out = {u: BuddyProfile(guild_id, u) for u in user_ids}
        if not user_ids:
            return out
        marks = ", ".join("?" for _ in user_ids)
        for row in await self.db.fetchall(
                f"SELECT * FROM buddy_profile WHERE guild_id = ? AND user_id IN ({marks})", (guild_id, *user_ids)):
            out[row["user_id"]] = _profile(row, guild_id, row["user_id"])
        return out

    async def update_profile(self, guild_id: int, user_id: int, now: datetime, *, opted_out: bool | None = None,
                             delivery: str | None = None, dm_blocked: bool | None = None,
                             big_why: str | None = None) -> BuddyProfile:
        """Change some settings; the member row must exist (members are created by /setup or Get Started)."""
        if delivery is not None and delivery not in DELIVERIES:
            raise ValueError(f"Unknown delivery {delivery!r}.")
        cur = await self.profile(guild_id, user_id)
        new = BuddyProfile(
            guild_id, user_id,
            cur.opted_out if opted_out is None else opted_out,
            cur.delivery if delivery is None else delivery,
            (False if delivery == "dm" else cur.dm_blocked) if dm_blocked is None else dm_blocked,
            cur.big_why if big_why is None else big_why,
        )
        async with self.db.transaction():
            await self.db.execute(
                "INSERT INTO buddy_profile (guild_id, user_id, opted_out, delivery, dm_blocked, big_why, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(guild_id, user_id) DO UPDATE SET "
                "opted_out = excluded.opted_out, delivery = excluded.delivery, dm_blocked = excluded.dm_blocked, "
                "big_why = excluded.big_why, updated_at = excluded.updated_at",
                (guild_id, user_id, int(new.opted_out), new.delivery, int(new.dm_blocked), new.big_why, ts(now)))
        return new

    # ------------------------------------------------------------------ weeks and groups

    async def is_paired(self, guild_id: int, week: WeekId) -> bool:
        return await self.db.fetchone("SELECT 1 FROM buddy_week WHERE guild_id = ? AND iso_week = ?",
                                      (guild_id, str(week))) is not None

    async def save_pairing(self, guild_id: int, week: WeekId, groups: list[Grouping], now: datetime) -> bool:
        """Store the week's groups once. Returns False if the week was already paired."""
        async with self.db.transaction():
            n = await self.db.execute_rowcount(
                "INSERT INTO buddy_week (guild_id, iso_week, paired_at) VALUES (?, ?, ?) "
                "ON CONFLICT(guild_id, iso_week) DO NOTHING", (guild_id, str(week), ts(now)))
            if n != 1:
                return False
            for g in groups:
                gid = await self.db.execute(
                    "INSERT INTO buddy_group (guild_id, iso_week, strict, created_at) VALUES (?, ?, ?, ?)",
                    (guild_id, str(week), int(g.strict), ts(now)))
                for uid in g.members:
                    await self.db.execute(
                        "INSERT INTO buddy_member (guild_id, iso_week, user_id, group_id, first_group_id, "
                        "updated_at) VALUES (?, ?, ?, ?, ?, ?)", (guild_id, str(week), uid, gid, gid, ts(now)))
        return True

    async def slots(self, guild_id: int, week: WeekId) -> list[BuddySlot]:
        rows = await self.db.fetchall(
            "SELECT * FROM buddy_member WHERE guild_id = ? AND iso_week = ? ORDER BY group_id, user_id",
            (guild_id, str(week)))
        return [BuddySlot(r["user_id"], r["group_id"], r["status"], r["reason"], bool(r["moved"])) for r in rows]

    async def slot(self, guild_id: int, week: WeekId, user_id: int) -> BuddySlot | None:
        r = await self.db.fetchone("SELECT * FROM buddy_member WHERE guild_id = ? AND iso_week = ? AND user_id = ?",
                                   (guild_id, str(week), user_id))
        return BuddySlot(r["user_id"], r["group_id"], r["status"], r["reason"], bool(r["moved"])) if r else None

    async def groups(self, guild_id: int, week: WeekId) -> list[BuddyGroup]:
        """Groups with their active members (groups left empty are omitted)."""
        rows = await self.db.fetchall("SELECT id, strict FROM buddy_group WHERE guild_id = ? AND iso_week = ? "
                                      "ORDER BY id", (guild_id, str(week)))
        members: dict[int, list[int]] = {r["id"]: [] for r in rows}
        for s in await self.slots(guild_id, week):
            if s.status == "active" and s.group_id in members:
                members[s.group_id].append(s.user_id)
        return [BuddyGroup(r["id"], bool(r["strict"]), tuple(members[r["id"]])) for r in rows if members[r["id"]]]

    async def buddies_of(self, guild_id: int, week: WeekId, user_id: int) -> list[int]:
        """Active buddies of an active member this week ([] when not paired or removed)."""
        s = await self.slot(guild_id, week, user_id)
        if s is None or s.status != "active":
            return []
        rows = await self.db.fetchall(
            "SELECT user_id FROM buddy_member WHERE group_id = ? AND status = 'active' AND user_id != ? "
            "ORDER BY user_id", (s.group_id, user_id))
        return [r["user_id"] for r in rows]

    async def move(self, guild_id: int, week: WeekId, user_id: int, group_id: int, reason: str,
                   now: datetime) -> None:
        async with self.db.transaction():
            await self.db.execute(
                "UPDATE buddy_member SET group_id = ?, status = 'active', reason = ?, moved = 1, updated_at = ? "
                "WHERE guild_id = ? AND iso_week = ? AND user_id = ?",
                (group_id, reason, ts(now), guild_id, str(week), user_id))

    async def remove(self, guild_id: int, week: WeekId, user_id: int, reason: str, now: datetime) -> bool:
        async with self.db.transaction():
            n = await self.db.execute_rowcount(
                "UPDATE buddy_member SET status = 'removed', reason = ?, updated_at = ? "
                "WHERE guild_id = ? AND iso_week = ? AND user_id = ? AND status = 'active'",
                (reason, ts(now), guild_id, str(week), user_id))
        return n == 1

    async def history_pairs(self, guild_id: int, week: WeekId) -> set[frozenset[int]]:
        """Every pair of members who were buddies that week: paired on Monday, or in the same group after a
        mid-week change. Members removed mid-week (Strict miss, pause, withdrawal) still count."""
        rows = await self.db.fetchall("SELECT group_id, first_group_id, user_id FROM buddy_member "
                                      "WHERE guild_id = ? AND iso_week = ? ORDER BY user_id", (guild_id, str(week)))
        out: set[frozenset[int]] = set()
        for col in ("first_group_id", "group_id"):
            by_group: dict[int, list[int]] = {}
            for r in rows:
                by_group.setdefault(r[col], []).append(r["user_id"])
            for ms in by_group.values():
                out |= {frozenset((a, b)) for i, a in enumerate(ms) for b in ms[i + 1:]}
        return out

    # ------------------------------------------------------------------ blocks

    async def block(self, guild_id: int, a: int, b: int, actor_id: int, now: datetime) -> bool:
        lo, hi = sorted((a, b))
        if lo == hi:
            return False
        async with self.db.transaction():
            return await self.db.execute_rowcount(
                "INSERT INTO buddy_block (guild_id, user_a, user_b, created_by, created_at) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT DO NOTHING", (guild_id, lo, hi, actor_id, ts(now))) == 1

    async def blocks(self, guild_id: int) -> set[frozenset[int]]:
        rows = await self.db.fetchall("SELECT user_a, user_b FROM buddy_block WHERE guild_id = ?", (guild_id,))
        return {frozenset((r["user_a"], r["user_b"])) for r in rows}

    # ------------------------------------------------------------------ reports

    async def add_report(self, guild_id: int, week: WeekId, reporter_id: int, buddy_ids: list[int], note: str,
                         now: datetime) -> int:
        async with self.db.transaction():
            return await self.db.execute(
                "INSERT INTO buddy_report (guild_id, iso_week, reporter_id, buddy_ids, note, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (guild_id, str(week), reporter_id, ",".join(str(b) for b in buddy_ids), note[:500], ts(now)))

    async def report(self, report_id: int) -> BuddyReport | None:
        r = await self.db.fetchone("SELECT * FROM buddy_report WHERE id = ?", (report_id,))
        return self._report(r) if r else None

    async def reports(self, guild_id: int, week: WeekId | None = None, status: str | None = None) -> list[BuddyReport]:
        sql, params = "SELECT * FROM buddy_report WHERE guild_id = ?", [guild_id]
        if week is not None:
            sql += " AND iso_week = ?"
            params.append(str(week))
        if status is not None:
            sql += " AND status = ?"
            params.append(status)
        return [self._report(r) for r in await self.db.fetchall(sql + " ORDER BY id", tuple(params))]

    async def handle_report(self, report_id: int, actor_id: int) -> bool:
        async with self.db.transaction():
            return await self.db.execute_rowcount(
                "UPDATE buddy_report SET status = 'handled', handled_by = ? WHERE id = ? AND status = 'open'",
                (actor_id, report_id)) == 1

    @staticmethod
    def _report(r) -> BuddyReport:
        ids = tuple(int(x) for x in r["buddy_ids"].split(",") if x)
        return BuddyReport(r["id"], WeekId.parse(r["iso_week"]), r["reporter_id"], ids, r["note"], r["status"],
                           r["created_at"])

    # ------------------------------------------------------------------ privacy

    async def forget(self, guild_id: int, user_id: int) -> None:
        """Remove a member's buddy data (inside the caller's transaction)."""
        ex = self.db.execute_rowcount
        await ex("DELETE FROM buddy_profile WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))
        await ex("DELETE FROM buddy_member WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))
        await ex("DELETE FROM buddy_block WHERE guild_id = ? AND (user_a = ? OR user_b = ?)",
                 (guild_id, user_id, user_id))
        await ex("DELETE FROM buddy_report WHERE guild_id = ? AND reporter_id = ?", (guild_id, user_id))
