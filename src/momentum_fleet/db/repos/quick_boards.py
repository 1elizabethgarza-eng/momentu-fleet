"""The shared quick-goals card: up to 6 members, one bar each, and one sprint at a time (owner 2026-12-20)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime

from ..connection import Database
from .common import ts

REPOST = "repost"          # render_state: post the card again, a name on top of it has to go


@dataclass
class Sprint:
    minutes: int
    end: int                                       # Unix seconds
    by: int
    members: list[int] = field(default_factory=list)
    running: bool = True
    wait: list[int] = field(default_factory=list)  # pinged at the end and hasn't tapped Again or Done yet


@dataclass
class QuickBoard:
    id: int
    guild_id: int
    local_date: date
    channel_id: int
    message_id: int | None = None
    line: str = ""
    posted_at: str | None = None
    sprint: Sprint | None = None
    render_state: str = ""
    closed_at: str | None = None
    summary: str = ""
    buttons: bool = False

    @property
    def sprinting(self) -> bool:
        return self.sprint is not None and self.sprint.running

    def in_sprint(self, user_id: int) -> bool:
        return self.sprinting and user_id in self.sprint.members


def _board(r) -> QuickBoard:
    sprint = Sprint(**json.loads(r["sprint_json"])) if r["sprint_json"] else None
    return QuickBoard(r["id"], r["guild_id"], date.fromisoformat(r["local_date"]), r["channel_id"], r["message_id"],
                      r["line"], r["posted_at"], sprint, r["render_state"], r["closed_at"], r["summary"],
                      bool(r["buttons"]))


class QuickBoardRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def get(self, board_id: int | None) -> QuickBoard | None:
        r = await self.db.fetchone("SELECT * FROM quick_board WHERE id = ?", (board_id,)) if board_id else None
        return _board(r) if r else None

    async def open(self, guild_id: int) -> list[QuickBoard]:
        rows = await self.db.fetchall("SELECT * FROM quick_board WHERE guild_id = ? AND closed_at IS NULL ORDER BY id",
                                      (guild_id,))
        return [_board(r) for r in rows]

    async def with_buttons(self, guild_id: int) -> list[QuickBoard]:
        rows = await self.db.fetchall("SELECT * FROM quick_board WHERE guild_id = ? AND closed_at IS NOT NULL "
                                      "AND buttons = 1", (guild_id,))
        return [_board(r) for r in rows]

    async def create(self, guild_id: int, day: date, channel_id: int, now: datetime) -> QuickBoard:
        async with self.db.transaction():
            await self.db.execute("INSERT INTO quick_board (guild_id, local_date, channel_id, created_at) "
                                  "VALUES (?, ?, ?, ?)", (guild_id, day.isoformat(), channel_id, ts(now)))
            r = await self.db.fetchone("SELECT * FROM quick_board WHERE id = last_insert_rowid()")
        return _board(r)

    async def save(self, b: QuickBoard) -> None:
        async with self.db.transaction():
            await self.db.execute(
                "UPDATE quick_board SET channel_id = ?, message_id = ?, line = ?, posted_at = ?, sprint_json = ?, "
                "render_state = ?, closed_at = ?, summary = ?, buttons = ? WHERE id = ?",
                (b.channel_id, b.message_id, b.line, b.posted_at, json.dumps(asdict(b.sprint)) if b.sprint else "",
                 b.render_state, b.closed_at, b.summary, int(b.buttons), b.id))

    async def forget(self, guild_id: int, user_id: int) -> None:
        """Data deletion (called inside a transaction): off the sprints, and the line that may hold their name. The
        summary may hold one too; an open card is posted again without them on the next tick."""
        for r in await self.db.fetchall("SELECT * FROM quick_board WHERE guild_id = ?", (guild_id,)):
            s = _board(r).sprint
            if s is not None:
                s.members, s.wait = [u for u in s.members if u != user_id], [u for u in s.wait if u != user_id]
                s.by = 0 if s.by == user_id else s.by
            await self.db.execute("UPDATE quick_board SET sprint_json = ?, line = '', render_state = ? WHERE id = ?",
                                  (json.dumps(asdict(s)) if s else "", "" if r["closed_at"] else REPOST, r["id"]))
