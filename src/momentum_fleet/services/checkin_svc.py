"""Daily check-in editor: draft entries, proof mapping and publication (master spec §6).

A check-in becomes valid only on Publish. In Proof mode every goal with positive progress on that date
needs its own distinct photo attachment from the member's own post in their personal channel.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from ..db.repos import Repos
from ..db.repos.checkins import DailyReport
from ..db.repos.enrollments import Enrollment
from ..db.repos.evidence import Evidence
from ..domain import enrollment as enr
from ..domain.calendar import WeekId, checkin_deadline, get_zone, is_on_time, local_date, open_day
from ..domain.checkin import (
    Entry,
    EntryStatus,
    can_skip,
    goal_actual,
    normalize_amount,
    positive_goals,
    unspecified_goals,
    validate_entry,
    zero_progress_entries,
)
from ..domain.enrollment import EnrollmentStatus, Mode
from ..domain.goals import GoalDef, GoalType
from ..render.tracker import PHOTO_LINKING_FROM  # photo linking back on from week 51 (owner 2026-12-13)
from ..texts import messages

DRAFT_KIND = "checkin"
WORKING_ON_IT = timedelta(hours=6)      # a check-in touched this recently is the one a new photo is for


class CheckinError(ValueError):
    pass


@dataclass(frozen=True)
class ProofItem:
    attachment_id: int
    message_id: int
    channel_id: int
    goal_key: str
    filename: str = ""


@dataclass(frozen=True)
class Attachment:
    attachment_id: int
    message_id: int
    channel_id: int
    filename: str = ""


@dataclass
class CheckinDraft:
    entries: dict[str, Entry] = field(default_factory=dict)
    proof: list[ProofItem] = field(default_factory=list)
    pool: list[Attachment] = field(default_factory=list)    # photos offered but not yet mapped
    page: int = 0
    selected: list[str] = field(default_factory=list)       # goals picked in the editor's select menu

    def to_payload(self) -> dict[str, Any]:
        return {
            "entries": {k: {"status": str(e.status), "amount": format(e.amount, "f")} for k, e in self.entries.items()},
            "proof": [p.__dict__ for p in self.proof],
            "pool": [a.__dict__ for a in self.pool],
            "page": self.page,
            "selected": self.selected,
        }

    @classmethod
    def from_payload(cls, p: dict[str, Any], day: date) -> CheckinDraft:
        entries = {k: Entry(k, day, EntryStatus(v["status"]), Decimal(v["amount"])) for k, v in p.get("entries", {}).items()}
        return cls(entries, [ProofItem(**x) for x in p.get("proof", [])], [Attachment(**x) for x in p.get("pool", [])],
                   int(p.get("page", 0)), list(p.get("selected", [])))


@dataclass
class Editor:
    enrollment: Enrollment
    goals: list[GoalDef]
    day: date
    draft: CheckinDraft
    stored: list[Entry]              # all stored entries of the enrollment week
    existing_report: DailyReport | None
    now: datetime

    @property
    def tz(self):
        return get_zone(self.enrollment.timezone)

    @property
    def week(self) -> WeekId:
        return self.enrollment.week

    def done_before(self, goal: GoalDef) -> bool:
        """A one-time goal already done on another day isn't asked again (owner 2026-12-09: the dentist was
        done Monday and Tuesday's check-in still asked for it)."""
        if goal.type != GoalType.ONE_TIME:
            return False
        return goal_actual(goal, [e for e in self.stored if e.day != self.day], self.week) >= goal.target

    @property
    def eligible(self) -> list[GoalDef]:
        return [g for g in self.goals if g.eligible_on(self.day) and not self.done_before(g)]

    @property
    def required(self) -> bool:
        return self.day in enr.required_days(self.week, self.enrollment.active_days, self.enrollment.first_allowed_date)

    @property
    def deadline(self) -> datetime:
        return checkin_deadline(self.day, self.tz, strict=self.enrollment.strict)

    @property
    def proof_mode(self) -> bool:
        """Owner 2026-12-13: photo linking is back on for Proof members, but only 📷 goals need a photo
        (members pick them on the Review step). Was off from 2026-12-08."""
        return self.enrollment.mode == Mode.PROOF and self.week >= PHOTO_LINKING_FROM   # not mid-week 50

    def others(self) -> list[Entry]:
        """Stored entries for other dates, plus this draft — the context for Skip and target checks."""
        return [e for e in self.stored if e.day != self.day] + list(self.draft.entries.values())

    def unspecified(self) -> list[GoalDef]:
        return [g for g in unspecified_goals(self.goals, self.day, self.draft.entries.values())
                if not self.done_before(g)]

    def positive_keys(self) -> list[str]:
        order = [g.lineage_key for g in self.goals]
        keys = positive_goals(self.draft.entries.values(), self.day)
        return sorted(keys, key=order.index)

    def missing_proof(self) -> list[GoalDef]:
        if not self.proof_mode:
            return []
        mapped = {p.goal_key for p in self.draft.proof}
        return [g for g in self.goals
                if g.photo and g.lineage_key in self.positive_keys() and g.lineage_key not in mapped]


@dataclass(frozen=True)
class PublishResult:
    report: DailyReport
    created: bool
    entries: list[Entry]
    evidence: list[Evidence]


def reportable_dates(e: Enrollment, now: datetime) -> list[date]:
    today = local_date(now, get_zone(e.timezone))
    return [d for d in e.week.days() if e.first_allowed_date <= d <= today]


def default_date(e: Enrollment, reported: set[date], now: datetime) -> date | None:
    """Before noon (normal mode), yesterday if it's still open and not checked in (owner 2026-12-10); otherwise
    today when it can be reported, otherwise the week's last open date."""
    options = reportable_dates(e, now)
    if not options:
        return None
    tz = get_zone(e.timezone)
    today = local_date(now, tz)
    first = open_day(now, tz, strict=e.strict)
    if first != today and first in options and first not in reported:
        return first
    return today if today in options else options[-1]


class CheckinService:
    def __init__(self, repos: Repos) -> None:
        self.r = repos

    def _scope(self, enrollment_id: int, day: date) -> str:
        return f"{enrollment_id}:{day.isoformat()}"

    async def open(self, enrollment_id: int, actor_id: int, now: datetime, day: date | None = None) -> Editor:
        e = await self.r.enrollments.get(enrollment_id)
        if e is None:
            raise CheckinError("That challenge week no longer exists.")
        if e.user_id != actor_id:
            raise CheckinError("This tracker belongs to another member — only they can update it.")
        if e.status == EnrollmentStatus.WITHDRAWN:
            raise CheckinError("This week was withdrawn, so it can't be updated.")
        reports = await self.r.checkins.reports(e.id)
        reported = {rp.local_date for rp in reports}
        if day is None:
            day = default_date(e, reported, now)
            if day is None:
                raise CheckinError("This challenge week hasn't started for you yet.")
        if day not in reportable_dates(e, now):
            if day > local_date(now, get_zone(e.timezone)):
                raise CheckinError("You can't report a future date.")
            raise CheckinError("That date isn't part of your challenge week (or is before you joined).")
        goals = await self.r.enrollments.goals(e.id)
        stored = await self.r.checkins.entries(e.id)
        payload = await self.r.drafts.load(e.guild_id, e.user_id, DRAFT_KIND, self._scope(e.id, day))
        if payload is not None:
            draft = CheckinDraft.from_payload(payload, day)
        else:  # start from what was already published (corrections), including its proof mapping
            draft = CheckinDraft({x.goal_key: x for x in stored if x.day == day})
            by_id = {g.goal_id: g.lineage_key for g in goals}
            draft.proof = [ProofItem(ev.attachment_id, ev.message_id, ev.channel_id, by_id[ev.goal_id])
                           for ev in await self.r.evidence.for_enrollment(e.id) if ev.local_date == day]
        report = next((rp for rp in reports if rp.local_date == day), None)
        return Editor(e, goals, day, draft, stored, report, now)

    async def photo_editor(self, guild_id: int, user_id: int, now: datetime, tz) -> Editor | None:
        """The check-in a photo belongs to (Use as Proof): the one they're working on, else the one **Check in** would
        open now. Never a forgotten draft from another day (owner 2026-12-29: photos landed on one from 3 weeks before)."""
        row = await self.r.db.fetchone(
            "SELECT scope_key, updated_at FROM drafts WHERE guild_id = ? AND user_id = ? AND kind = ? "
            "ORDER BY updated_at DESC LIMIT 1", (guild_id, user_id, DRAFT_KIND))
        today = local_date(now, tz)
        if row is not None and now - datetime.fromisoformat(row["updated_at"]) <= WORKING_ON_IT:
            eid, day = row["scope_key"].split(":")
            if date.fromisoformat(day) >= today - timedelta(days=6):
                try:
                    return await self.open(int(eid), user_id, now, date.fromisoformat(day))
                except CheckinError:
                    pass
        e = await self.r.enrollments.for_member_week(guild_id, user_id, WeekId.of(today))
        if e is None:                        # Monday morning: last week's Sunday may still be open
            e = await self.r.enrollments.for_member_week(guild_id, user_id, WeekId.of(today - timedelta(days=1)))
        try:
            return await self.open(e.id, user_id, now) if e is not None else None
        except CheckinError:
            return None

    async def save(self, ed: Editor) -> Editor:
        e = ed.enrollment
        await self.r.drafts.save(e.guild_id, e.user_id, DRAFT_KIND, self._scope(e.id, ed.day), ed.draft.to_payload(), ed.now)
        return ed

    async def discard(self, ed: Editor) -> None:
        e = ed.enrollment
        await self.r.drafts.delete(e.guild_id, e.user_id, DRAFT_KIND, self._scope(e.id, ed.day))

    # ------------------------------------------------------------------ marking

    def _validate(self, ed: Editor, goal: GoalDef, status: EntryStatus, amount: Decimal | None) -> list[str]:
        others = [x for x in ed.others() if not (x.goal_key == goal.lineage_key and x.day == ed.day)]
        return validate_entry(goal, ed.day, status, amount, week=ed.week, today_local=local_date(ed.now, ed.tz),
                              first_allowed=ed.enrollment.first_allowed_date, existing=others)

    async def mark(self, ed: Editor, keys: list[str], status: EntryStatus, amount: Decimal | None = None) -> list[str]:
        """Set status for the selected goals. Returns per-goal problems; valid ones are applied."""
        problems: list[str] = []
        by_key = {g.lineage_key: g for g in ed.goals}
        for key in keys:
            g = by_key.get(key)
            if g is None:
                continue
            amt = amount
            if status == EntryStatus.DONE and g.is_quantity and amt is None:
                amt = Decimal(1) if g.type.value == "flexible" else None
                if amt is None:
                    problems.append(f"{g.title}: use **Enter Amount** for numeric goals.")
                    continue
            errs = self._validate(ed, g, status, amt)
            if errs:
                problems += [f"{g.title}: {x}" for x in errs]
                continue
            ed.draft.entries[key] = Entry(key, ed.day, status, normalize_amount(g, status, amt))
            if status != EntryStatus.DONE:
                self._release(ed, [key])
        await self.save(ed)
        return problems

    async def set_amounts(self, ed: Editor, amounts: dict[str, Decimal]) -> list[str]:
        problems: list[str] = []
        for key, amt in amounts.items():
            status = EntryStatus.DONE if amt > 0 else EntryStatus.MISSED
            problems += await self.mark(ed, [key], status, amt if amt > 0 else None)
        return problems

    async def clear(self, ed: Editor, keys: list[str]) -> None:
        for k in keys:
            ed.draft.entries.pop(k, None)
        self._release(ed, keys)
        await self.save(ed)

    async def zero_progress(self, ed: Editor) -> None:
        """Explicit 'nothing done today': presence with no completed goals."""
        others = [x for x in ed.stored if x.day != ed.day]
        open_goals = [g for g in ed.goals if not ed.done_before(g)]
        ed.draft.entries = {x.goal_key: x for x in zero_progress_entries(open_goals, ed.day, ed.week, others)}
        ed.draft.proof = []
        await self.save(ed)

    async def mark_remaining(self, ed: Editor, status: EntryStatus) -> list[str]:
        """Mark every unspecified eligible goal. Skip falls back to Missed where it is not allowed."""
        notes: list[str] = []
        for g in ed.unspecified():
            st = status
            if st == EntryStatus.SKIP and not can_skip(g, ed.day, ed.week, ed.others()):
                st = EntryStatus.MISSED
                notes.append(f"{g.title}: can't be done later this week, marked Missed.")
            ed.draft.entries[g.lineage_key] = Entry(g.lineage_key, ed.day, st, Decimal(0))
        await self.save(ed)
        return notes

    # ------------------------------------------------------------------ proof

    async def offer_photos(self, ed: Editor, attachments: list[Attachment]) -> list[str]:
        """Add photos from one of the member's posts and auto-map them to goals still lacking proof, in goal order."""
        notes: list[str] = []
        used = await self.r.evidence.used_attachment_ids([a.attachment_id for a in attachments])
        mine_now = {p.attachment_id for p in ed.draft.proof}
        fresh = []
        for a in attachments:
            if a.attachment_id in mine_now or any(p.attachment_id == a.attachment_id for p in ed.draft.pool):
                continue
            prior = used.get(a.attachment_id)
            mine_before = prior and prior[1] == ed.day and prior[0] in {g.goal_id for g in ed.goals}
            if prior and not mine_before:
                notes.append(f"{a.filename or 'A photo'} is already proof for another goal or date, so it was skipped.")
                continue
            fresh.append(a)
        ed.draft.pool += fresh
        await self.match_photos(ed)
        return notes

    async def match_photos(self, ed: Editor) -> None:
        """Waiting photos go to the Done goals that still need one, in goal order (photos may come before the goals)."""
        for g in ed.missing_proof():
            if not ed.draft.pool:
                break
            a = ed.draft.pool.pop(0)
            ed.draft.proof.append(ProofItem(a.attachment_id, a.message_id, a.channel_id, g.lineage_key, a.filename))
        await self.save(ed)

    @staticmethod
    def _release(ed: Editor, keys: list[str]) -> None:
        """A goal that isn't Done any more gives its photo back; it waits for the next goal."""
        for p in [p for p in ed.draft.proof if p.goal_key in keys]:
            ed.draft.proof.remove(p)
            ed.draft.pool.append(Attachment(p.attachment_id, p.message_id, p.channel_id, p.filename))

    async def assign_photo(self, ed: Editor, goal_key: str, attachment_id: int) -> None:
        """Adjust: put a specific photo on a goal (swapping out whatever it had)."""
        available = {p.attachment_id: Attachment(p.attachment_id, p.message_id, p.channel_id, p.filename)
                     for p in ed.draft.proof}
        available.update({a.attachment_id: a for a in ed.draft.pool})
        if attachment_id not in available:
            raise CheckinError("That photo is no longer available. Use **Use as Proof** on your photo post again.")
        if goal_key not in ed.positive_keys():
            raise CheckinError("Only goals marked Done need a photo.")
        released = [p for p in ed.draft.proof if p.goal_key == goal_key or p.attachment_id == attachment_id]
        ed.draft.proof = [p for p in ed.draft.proof if p not in released]
        a = available[attachment_id]
        ed.draft.proof.append(ProofItem(a.attachment_id, a.message_id, a.channel_id, goal_key, a.filename))
        pool_ids = {x.attachment_id for x in ed.draft.pool}
        ed.draft.pool = [x for x in ed.draft.pool if x.attachment_id != attachment_id]
        for p in released:
            if p.attachment_id != attachment_id and p.attachment_id not in pool_ids:
                ed.draft.pool.append(available[p.attachment_id])
        await self.save(ed)

    async def clear_proof(self, ed: Editor) -> None:
        ed.draft.proof = []
        ed.draft.pool = []
        await self.save(ed)

    # ------------------------------------------------------------------ publish

    def blockers(self, ed: Editor) -> list[str]:
        out: list[str] = []
        if not ed.draft.entries:
            out.append(f"Mark at least one goal, or tap **⚓ {messages.AFLOAT}** if nothing got done.")
        unspecified = ed.unspecified()
        if unspecified and ed.draft.entries:
            names = ", ".join(g.title for g in unspecified[:5]) + ("…" if len(unspecified) > 5 else "")
            out.append(f"Not marked yet: {names}. Mark them, or use **Mark remaining…**.")
        missing = ed.missing_proof()
        if missing:
            names = ", ".join(g.title for g in missing[:5]) + ("…" if len(missing) > 5 else "")
            out.append(f"Photo needed for: {names}. Post your photos in your channel, then right-click/long-press "
                       "the post → Apps → **Use as Proof**.")
        return out

    async def publish(self, ed: Editor) -> PublishResult:
        problems = self.blockers(ed)
        if problems:
            raise CheckinError("\n".join(problems))
        by_key = {g.lineage_key: g for g in ed.goals}
        for x in ed.draft.entries.values():
            errs = self._validate(ed, by_key[x.goal_key], x.status, x.amount if x.status == EntryStatus.DONE else None)
            if errs:
                raise CheckinError(f"{by_key[x.goal_key].title}: {errs[0]}")
        e = ed.enrollment
        on_time = is_on_time(ed.now, ed.day, ed.tz, strict=ed.enrollment.strict)
        goal_ids = {g.lineage_key: g.goal_id for g in ed.goals}
        evidence = [Evidence(p.attachment_id, p.message_id, p.channel_id, goal_ids[p.goal_key], ed.day)
                    for p in ed.draft.proof if p.goal_key in ed.positive_keys()]
        report, created = await self.r.checkins.publish(
            enrollment_id=e.id, local_date=ed.day, required=ed.required, submitted_at=ed.now, on_time=on_time,
            entries=list(ed.draft.entries.values()), goal_ids=goal_ids,
        )
        await self.r.evidence.replace_for_date(guild_id=e.guild_id, user_id=e.user_id, local_date=ed.day,
                                               goal_ids=[goal_ids[k] for k in ed.draft.entries], items=evidence,
                                               now=ed.now)
        if not created:
            await self.r.audit.record(guild_id=e.guild_id, actor_id=e.user_id, action="checkin.correction",
                                      target=f"{e.week}:{ed.day}", now=ed.now,
                                      after={k: [str(x.status), format(x.amount, "f")] for k, x in ed.draft.entries.items()})
        await self.discard(ed)
        return PublishResult(report, created, await self.r.checkins.entries(e.id), evidence)
