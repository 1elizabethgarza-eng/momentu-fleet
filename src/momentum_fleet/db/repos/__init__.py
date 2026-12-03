"""Repositories: the only code that writes SQL. Each takes a ``Database`` and returns domain objects."""

from __future__ import annotations

from dataclasses import dataclass

from ..connection import Database
from .checkins import CheckinRepo
from .enrollments import EnrollmentRepo
from .guilds import GuildRepo
from .members import MemberRepo
from .ops import AuditRepo, DraftRepo, HeartbeatRepo, MessageRefRepo, PauseRepo
from .outbox import OutboxRepo


@dataclass(frozen=True)
class Repos:
    db: Database
    guilds: GuildRepo
    members: MemberRepo
    enrollments: EnrollmentRepo
    checkins: CheckinRepo
    outbox: OutboxRepo
    drafts: DraftRepo
    pauses: PauseRepo
    messages: MessageRefRepo
    audit: AuditRepo
    heartbeat: HeartbeatRepo

    @classmethod
    def of(cls, db: Database) -> Repos:
        return cls(db, GuildRepo(db), MemberRepo(db), EnrollmentRepo(db), CheckinRepo(db), OutboxRepo(db),
                   DraftRepo(db), PauseRepo(db), MessageRefRepo(db), AuditRepo(db), HeartbeatRepo(db))
