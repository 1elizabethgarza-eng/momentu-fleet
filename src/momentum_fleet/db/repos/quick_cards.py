"""Quick-goals cards: one per member per local day (owner request 2026-12-08)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime

from ..connection import Database
from .common import ts

FINISH_GRACE = 10 * 60    # seconds after 🔴 Finish by
FINISH_FIX = 10 * 60      # seconds to fix a typo in it; then it stays for the day (owner 2026-12-30)


@dataclass
class QuickGoal:
    id: int
    what: str
    due: int | None = None      # Unix seconds, or no time at all
    done: bool = False
    pinged: bool = False        # its ⏰ already rang (alone, or with others or a sprint's end)
    round: int = 0              # rounds in one day (owner 2026-12-12): finish them all, add more, a fresh card
    photo: bool = False         # it has a 📷 (ui/quick_photos.py)
    coming: bool = False        # photo proof: no check mark until the photo is there (owner 2026-12-21)


    @property
    def owed(self) -> bool:
        return self.coming and not self.photo


@dataclass
class QuickCard:
    id: int
    guild_id: int
    user_id: int
    local_date: date
    name: str
    goals: list[QuickGoal] = field(default_factory=list)
    channel_id: int | None = None
    message_id: int | None = None
    finished_at: str | None = None
    deleted_at: str | None = None
    created_at: str = ""
    summary_at: str | None = None   # their day is over: 🏁 Finish my day, or the 4 AM reset
    board_id: int | None = None     # the shared card they're on (owner 2026-12-20)
    active_at: str | None = None
    dropped: bool = False           # their day ended unfinished: quietly off the shared card
    carried: bool = False
    pinged: bool = False
    finish_by: int | None = None    # 🔴 their own finish time, Unix seconds; None = when their day ends, 4 AM
    finish_set_at: int | None = None

    def finish_locked(self, now: float) -> bool:
        """Picked more than a few minutes ago (or already passed): it can't be moved or removed."""
        return self.finish_by is not None and (now >= self.finish_by or now >= (self.finish_set_at or 0) + FINISH_FIX)

    @property
    def red_at(self) -> int | None:
        """When an unfinished list turns 🔴: 5:00 PM still counts through 5:09 (owner 2026-12-30). Members aren't told."""
        return None if self.finish_by is None else self.finish_by + FINISH_GRACE

    @property
    def done_count(self) -> int:
        return sum(g.done for g in self.goals)

    @property
    def photo_count(self) -> int:
        return sum(g.photo for g in self.goals)

    @property
    def percent(self) -> int:
        return round(100 * self.done_count / len(self.goals)) if self.goals else 0

    @property
    def open_goals(self) -> list[QuickGoal]:
        return [g for g in self.goals if not g.done]

    @property
    def all_done(self) -> bool:
        return bool(self.goals) and not self.open_goals

    @property
    def round(self) -> int:
        return max((g.round for g in self.goals), default=0)

    @property
    def shown(self) -> list[QuickGoal]:
        """This round's goals: what the card lists. Earlier rounds are all done and only counted."""
        r = self.round
        return [g for g in self.goals if g.round == r]

    @property
    def earlier_done(self) -> int:
        r = self.round
        return sum(1 for g in self.goals if g.round < r and g.done)

    def goal(self, goal_id: int) -> QuickGoal | None:
        return next((g for g in self.goals if g.id == goal_id), None)

    def next_id(self) -> int:
        return max((g.id for g in self.goals), default=0) + 1


def _card(r) -> QuickCard:
    goals = [QuickGoal(**g) for g in json.loads(r["goals_json"])]
    return QuickCard(r["id"], r["guild_id"], r["user_id"], date.fromisoformat(r["local_date"]), r["name"], goals,
                     r["channel_id"], r["message_id"], r["finished_at"], r["deleted_at"], r["created_at"],
                     r["summary_at"], r["board_id"], r["active_at"], bool(r["dropped"]), bool(r["carried"]),
                     bool(r["pinged"]), r["finish_by"], r["finish_set_at"])


class QuickCardRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def get(self, card_id: int) -> QuickCard | None:
        r = await self.db.fetchone("SELECT * FROM quick_card WHERE id = ?", (card_id,))
        return _card(r) if r else None

    async def for_day(self, guild_id: int, user_id: int, day: date) -> QuickCard | None:
        r = await self.db.fetchone("SELECT * FROM quick_card WHERE guild_id = ? AND user_id = ? AND local_date = ?",
                                   (guild_id, user_id, day.isoformat()))
        return _card(r) if r else None

    async def on_day(self, guild_id: int, day: date) -> dict[int, QuickCard]:
        """Everyone's card for that day, for who-checked-in (each member's own day)."""
        rows = await self.db.fetchall("SELECT * FROM quick_card WHERE guild_id = ? AND local_date = ?",
                                      (guild_id, day.isoformat()))
        return {c.user_id: c for c in map(_card, rows)}

    async def latest_before(self, guild_id: int, user_id: int, day: date) -> QuickCard | None:
        r = await self.db.fetchone(
            "SELECT * FROM quick_card WHERE guild_id = ? AND user_id = ? AND local_date < ? AND deleted_at IS NULL "
            "ORDER BY local_date DESC LIMIT 1", (guild_id, user_id, day.isoformat()))
        return _card(r) if r else None

    async def create(self, guild_id: int, user_id: int, day: date, name: str, now: datetime) -> QuickCard:
        async with self.db.transaction():
            await self.db.execute(
                "INSERT OR IGNORE INTO quick_card (guild_id, user_id, local_date, name, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)", (guild_id, user_id, day.isoformat(), name, ts(now), ts(now)))
        card = await self.for_day(guild_id, user_id, day)
        assert card is not None
        return card

    async def save(self, card: QuickCard, now: datetime) -> None:
        goals = json.dumps([{"id": g.id, "what": g.what, "due": g.due, "done": g.done, "pinged": g.pinged,
                             "round": g.round, **({"photo": True} if g.photo else {}),
                             **({"coming": True} if g.coming else {})}
                            for g in card.goals])
        async with self.db.transaction():
            await self.db.execute(
                "UPDATE quick_card SET name = ?, goals_json = ?, channel_id = ?, message_id = ?, finished_at = ?, "
                "deleted_at = ?, summary_at = ?, board_id = ?, active_at = ?, dropped = ?, carried = ?, pinged = ?, "
                "finish_by = ?, finish_set_at = ?, updated_at = ? WHERE id = ?",
                (card.name, goals, card.channel_id, card.message_id, card.finished_at, card.deleted_at,
                 card.summary_at, card.board_id, card.active_at, int(card.dropped), int(card.carried),
                 int(card.pinged), card.finish_by, card.finish_set_at, ts(now), card.id))

    async def on_board(self, board_id: int) -> list[QuickCard]:
        """Everyone who was on this shared card, in the order they joined."""
        rows = await self.db.fetchall("SELECT * FROM quick_card WHERE board_id = ? AND deleted_at IS NULL "
                                      "ORDER BY created_at, id", (board_id,))
        return [_card(r) for r in rows]

    async def awaiting_summary(self, since: date) -> list[QuickCard]:
        """Unfinished cards (from ``since`` on) whose day hasn't been closed yet."""
        rows = await self.db.fetchall(
            "SELECT * FROM quick_card WHERE local_date >= ? AND finished_at IS NULL AND summary_at IS NULL "
            "AND deleted_at IS NULL", (since.isoformat(),))
        return [_card(r) for r in rows]

    async def stale_unfinished(self, before: date) -> list[QuickCard]:
        """Unfinished, still-posted cards from days before ``before`` (to be cleaned up)."""
        rows = await self.db.fetchall(
            "SELECT * FROM quick_card WHERE local_date < ? AND finished_at IS NULL AND deleted_at IS NULL",
            (before.isoformat(),))
        return [_card(r) for r in rows]

    async def delete_member(self, guild_id: int, user_id: int) -> None:
        async with self.db.transaction():
            await self.db.execute("DELETE FROM quick_card WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))

