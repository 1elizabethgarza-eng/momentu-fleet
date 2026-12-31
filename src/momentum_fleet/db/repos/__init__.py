"""Repositories: the only code that writes SQL. Each takes a ``Database`` and returns domain objects."""

from __future__ import annotations

from dataclasses import dataclass

from ..connection import Database
from .accountability import ExceptionRepo, ExemptRepo, OutageRepo, RenderStateRepo, SnapshotRepo, StrikeRepo
from .buddies import BuddyRepo
from .checkins import CheckinRepo
from .enrollments import EnrollmentRepo
from .evidence import EvidenceRepo, WeekThemeRepo
from .guilds import GuildRepo
from .intros import IntroRepo
from .members import MemberRepo
from .monthly import MonthlyRepo
from .ops import AuditRepo, DraftRepo, HeartbeatRepo, MessageRefRepo, PauseRepo
from .outbox import OutboxRepo
from .plans import PlanRepo
from .quick_boards import QuickBoardRepo
from .quick_cards import QuickCardRepo
from .reach import ReachRepo
from .voice_notes import VoiceNoteRepo
from .voice_usage import VoiceUsageRepo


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
    evidence: EvidenceRepo
    themes: WeekThemeRepo
    strikes: StrikeRepo
    exempt: ExemptRepo
    outages: OutageRepo
    snapshots: SnapshotRepo
    exceptions: ExceptionRepo
    renders: RenderStateRepo
    buddies: BuddyRepo
    intros: IntroRepo
    voice_notes: VoiceNoteRepo
    quick_cards: QuickCardRepo
    plans: PlanRepo
    monthly: MonthlyRepo
    reach: ReachRepo
    quick_boards: QuickBoardRepo
    voice_usage: VoiceUsageRepo

    @classmethod
    def of(cls, db: Database) -> Repos:
        return cls(db, GuildRepo(db), MemberRepo(db), EnrollmentRepo(db), CheckinRepo(db), OutboxRepo(db),
                   DraftRepo(db), PauseRepo(db), MessageRefRepo(db), AuditRepo(db), HeartbeatRepo(db),
                   EvidenceRepo(db), WeekThemeRepo(db), StrikeRepo(db), ExemptRepo(db), OutageRepo(db),
                   SnapshotRepo(db), ExceptionRepo(db), RenderStateRepo(db), BuddyRepo(db), IntroRepo(db),
                   VoiceNoteRepo(db), QuickCardRepo(db), PlanRepo(db), MonthlyRepo(db), ReachRepo(db),
                   QuickBoardRepo(db), VoiceUsageRepo(db))
