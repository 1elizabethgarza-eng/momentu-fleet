"""Accountability buddies (docs/ACCOUNTABILITY_BUDDY_PLAN.md): weekly pairing, buddy messages, cheers,
mid-week changes, member settings and admin tools.

Every message is queued in the outbox (kind ``buddy``) under a unique dedupe key, so ticks and restarts never
duplicate anything. The delivery step (scheduler) sends each message to the place the member chose: their
personal channel (default) or DMs, falling back to the channel when DMs are closed.

DRY_RUN: buddy messages are private and encouraging, so they are sent like the other private reminders.
The punitive part (a Strict member losing their buddy after a miss) is only logged, like strikes.
"""

from __future__ import annotations

import logging
from calendar import day_name
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from ..db.repos import Repos
from ..db.repos.buddies import BuddyGroup, BuddyProfile
from ..db.repos.enrollments import Enrollment
from ..domain import buddies as rules
from ..domain.calendar import (
    WeekId,
    get_zone,
    local_date,
    local_instant,
    week_finalize_instant,
)
from ..domain.enrollment import EnrollmentStatus
from ..render.layout import CONTENT_MAX, mention, truncate
from ..texts import buddies as txt
from .accountability_svc import AccountabilityService

log = logging.getLogger(__name__)

GOALS_SHOWN = 8
GOAL_LINE_MAX = 70
NUDGE_LOOKBACK = timedelta(hours=36)   # never send stale nudges after a long restart


class BuddyError(ValueError):
    """A member- or admin-facing reason an action isn't possible."""


def joined(ms: list[str], empty: str) -> str:
    return ms[0] if len(ms) == 1 else ", ".join(ms[:-1]) + " and " + ms[-1] if ms else empty


def names(user_ids: list[int] | tuple[int, ...]) -> str:
    return joined([mention(u) for u in user_ids], "your buddy")


def cheer_buttons(week: WeekId, sender: int) -> list[list[str]]:
    return [[f"{emoji} {label}", f"mf:bd:ch:{week}:{sender}:{key}"] for key, (label, emoji, _) in txt.CHEERS.items()]


def morning(now: datetime, tz) -> datetime:
    """Messages about overnight events go out at 9 AM local (or right away during the day)."""
    lt = now.astimezone(tz)
    if lt.time() < rules.NUDGE_TIME:
        return local_instant(lt.date(), rules.NUDGE_TIME, tz)
    if lt.time() >= time(21, 0):
        return local_instant(lt.date() + timedelta(days=1), rules.NUDGE_TIME, tz)
    return now


@dataclass(frozen=True)
class ChangePlan:
    """A previewed admin change: the new groups and who gets told."""

    kind: str                         # swap | move | out
    week: WeekId
    actor: int
    a: int
    b: int                            # swap partner / move target / 0
    lines: list[str]


class BuddyService:
    def __init__(self, repos: Repos, accountability: AccountabilityService, guild_id: int, dry_run: bool) -> None:
        self.r = repos
        self.acc = accountability
        self.guild_id = guild_id
        self.dry_run = dry_run
        self._dry_logged: set[str] = set()
        self._turns: dict[tuple[str, tuple[int, ...]], dict[int, tuple[int, int]]] = {}

    # ------------------------------------------------------------------ helpers

    async def enabled(self) -> bool:
        s = await self.r.guilds.get(self.guild_id)
        return bool(s and s.buddies_enabled)

    async def current_week(self, now: datetime) -> WeekId:
        s = await self.r.guilds.get(self.guild_id)
        return WeekId.of(local_date(now, get_zone(s.board_timezone if s else "UTC")))

    async def _enrollment(self, week: WeekId, user_id: int) -> Enrollment | None:
        return await self.r.enrollments.for_member_week(self.guild_id, user_id, week)

    async def _tz(self, week: WeekId, user_id: int):
        e = await self._enrollment(week, user_id)
        if e is not None:
            return get_zone(e.timezone)
        prefs = await self.r.members.prefs_for(self.guild_id, user_id, week)
        return get_zone(prefs.timezone if prefs else "UTC")

    async def _queue(self, key: str, user_id: int, content: str, now: datetime, *, due: datetime | None = None,
                     not_after: datetime | None = None, buttons: list[list[str]] | None = None,
                     week: WeekId | None = None, extra: dict | None = None) -> bool:
        payload = {"user_id": user_id, "content": truncate(content, CONTENT_MAX - 30), "buttons": buttons or []}
        if week is not None:
            payload["require_buddy"] = [str(week), user_id]
        payload.update(extra or {})
        return await self.r.outbox.enqueue(dedupe_key=key, kind="buddy", guild_id=self.guild_id, payload=payload,
                                           due=due or now, now=now, not_after=not_after)

    async def goal_lines(self, week: WeekId, user_id: int) -> list[str]:
        e = await self._enrollment(week, user_id)
        if e is None:
            return [txt.NO_GOALS]
        goals = await self.r.enrollments.goals(e.id)
        lines = [truncate(f"• {g.emoji} {g.title}".replace("•  ", "• "), GOAL_LINE_MAX) for g in goals[:GOALS_SHOWN]]
        if len(goals) > GOALS_SHOWN:
            lines.append(txt.GOALS_MORE.format(n=len(goals) - GOALS_SHOWN))
        return lines or [txt.NO_GOALS]

    def member_buttons(self, week: WeekId, user_id: int) -> list[list[str]]:
        return cheer_buttons(week, user_id) + [["Report / ask for a swap", f"mf:bd:rep:{week}:{user_id}"]]

    async def pairing_text(self, week: WeekId, user_id: int, buddies: list[int], strict: bool) -> str:
        """Monday pairing message: the headline only (owner 2026-12-12); goals and big why are on ⛵ My Boat."""
        links = []   # owner 2026-12-14: tap the link to go straight to their channel
        for b in buddies:
            m = await self.r.members.get(self.guild_id, b)
            links.append(f"<#{m.personal_channel_id}>" if m and m.personal_channel_id else mention(b))
        days = (await self.turns(week, tuple(sorted([user_id, *buddies]))))[user_id]
        lines = [txt.PAIRED.format(buddies=names(buddies), days=" and ".join(day_name[d] for d in days))]
        if strict:
            lines.append(txt.PAIRED_STRICT)
        lines.append(txt.PAIRED_HINT.format(channels=joined(links, "their channel")))
        return "\n".join(lines)

    async def boat_text(self, week: WeekId, user_id: int) -> str:
        """⛵ My Boat: the boat-mates' goals and big why (private, any day of the week)."""
        buddies = await self.r.buddies.buddies_of(self.guild_id, week, user_id)
        if not buddies:
            return txt.NO_BOAT
        lines = [txt.BOAT_HEADER.format(buddies=names(buddies)), ""]
        profiles = await self.r.buddies.profiles(self.guild_id, buddies)
        for b in buddies:
            lines.append(txt.GOALS_HEADER.format(name=mention(b)))
            lines += await self.goal_lines(week, b)
            if profiles[b].big_why:
                lines.append(txt.BIG_WHY_OF.format(why=profiles[b].big_why))
            lines.append("")
        return truncate("\n".join(lines).strip(), CONTENT_MAX)

    # ------------------------------------------------------------------ scheduler entry point

    async def tick(self, now: datetime) -> None:
        if not await self.enabled():
            return
        for week in self.acc.weeks_around(now):
            await self.pair_if_due(week, now)
            if not await self.r.buddies.is_paired(self.guild_id, week):
                continue
            # Owner 2026-12-09: crews stay as paired all week, in both modes. Whoever loses, withdraws or pauses
            # stays on their crew's card (🛟 / 😴) and nobody is moved, so handle_departures no longer runs.
            await self.queue_weekly(week, now)

    # ------------------------------------------------------------------ pairing

    async def candidates(self, week: WeekId) -> list[rules.Candidate]:
        es = await self.r.enrollments.for_week(self.guild_id, week, (EnrollmentStatus.ENROLLED,))
        dry_lost = await self.r.strikes.dry_run_lost([e.id for e in es]) if self.dry_run else set()
        # Owner 2026-12-09: everyone in the challenge gets a buddy; there is no opt-out (old opt-outs are ignored).
        return [rules.Candidate(e.user_id, e.strict) for e in es if e.id not in dry_lost]

    async def pairing_due(self, week: WeekId) -> datetime | None:
        es = await self.r.enrollments.for_week(self.guild_id, week, (EnrollmentStatus.ENROLLED,))
        return rules.pairing_instant(week, {get_zone(e.timezone) for e in es})

    async def pair_if_due(self, week: WeekId, now: datetime) -> bool:
        if await self.r.buddies.is_paired(self.guild_id, week):
            return False
        due = await self.pairing_due(week)
        if due is None or now < due:
            return False
        es = await self.r.enrollments.for_week(self.guild_id, week)
        if es and now >= max(week_finalize_instant(week, get_zone(e.timezone)) for e in es):
            return False   # the week is over (e.g. after a long outage): never pair retroactively
        await self.pair_week(week, now)
        return True

    async def pair_week(self, week: WeekId, now: datetime, actor_id: int = 0) -> list[BuddyGroup]:
        """Make and store this week's groups (once) and queue the Monday messages."""
        cands = await self.candidates(week)
        history = rules.History(frozenset(await self.r.buddies.history_pairs(self.guild_id, week.prev())),
                                frozenset(await self.r.buddies.history_pairs(self.guild_id, week.prev().prev())))
        groups = rules.make_groups(cands, history, await self.r.buddies.blocks(self.guild_id),
                                   seed=week.iso_year * 100 + week.iso_week)
        if not await self.r.buddies.save_pairing(self.guild_id, week, groups, now):
            raise BuddyError(f"{week} is already paired. Use `/admin pairs` to see the groups.")
        await self.r.audit.record(guild_id=self.guild_id, actor_id=actor_id, action="buddies.pair", target=str(week),
                                  after=[list(g.members) for g in groups], now=now)
        log.info("Buddy pairing %s: %s", week, [list(g.members) for g in groups])
        stored = await self.r.buddies.groups(self.guild_id, week)
        end = max([week_finalize_instant(week, await self._tz(week, u)) for g in stored for u in g.members] or [now])
        for g in stored:
            for u in g.members:
                others = [m for m in g.members if m != u]
                key = f"buddy:pair:{self.guild_id}:{week}:{u}"
                if not others:
                    await self._queue(key, u, txt.SOLO_WEEK, now, not_after=end)
                    continue
                # Owner 2026-12-14: no buttons on the Monday post; boats are changed by admins only.
                await self._queue(key, u, await self.pairing_text(week, u, others, g.strict), now, not_after=end,
                                  week=week)
        if any(len(g.members) > 1 for g in stored):     # ⛵ the boats, for the whole crew (owner 2026-12-28)
            await self.r.outbox.enqueue(dedupe_key=f"boats:{self.guild_id}:{week}", kind="boats_post",
                                        guild_id=self.guild_id, payload={"week": str(week)}, due=now, now=now,
                                        not_after=end)
        return stored

    # ------------------------------------------------------------------ mid-week departures

    async def handle_departures(self, week: WeekId, now: datetime) -> list[str]:
        """Strict miss -> out for the week; withdrawn or paused for the rest of the week -> out. Partners left
        alone join another group (or finish solo). Returns log lines."""
        out: list[str] = []
        active = [s for s in await self.r.buddies.slots(self.guild_id, week) if s.status == "active"]
        if not active:
            return out
        es = {u: await self._enrollment(week, u) for u in {s.user_id for s in active}}
        live = [e for e in es.values() if e is not None]
        dry_lost = await self.r.strikes.dry_run_lost([e.id for e in live]) if self.dry_run else set()
        weeks = await self.acc.member_weeks(live)
        for s in active:
            e = es[s.user_id]
            reason = ""
            if e is None or e.status == EnrollmentStatus.WITHDRAWN:
                reason = "withdrawn"
            elif e.strict and (e.status == EnrollmentStatus.LOST or e.id in dry_lost):
                reason = "strict_miss"
            else:
                mw = weeks[e.id]
                today = local_date(now, mw.tz)
                if mw.exempt and any(d >= today for d in mw.exempt) and not any(d >= today for d in mw.required):
                    reason = "paused"
            if not reason:
                continue
            if self.dry_run and reason == "strict_miss":
                key = f"{week}:{s.user_id}"
                if key not in self._dry_logged:
                    self._dry_logged.add(key)
                    log.info("DRY_RUN buddy (not applied): <@%s> would lose their buddy for %s (Strict miss)",
                             s.user_id, week)
                    out.append(f"DRY_RUN strict_miss {mention(s.user_id)}")
                continue
            if await self.r.buddies.remove(self.guild_id, week, s.user_id, reason, now):
                out.append(f"{reason} {mention(s.user_id)}")
                await self.r.audit.record(guild_id=self.guild_id, actor_id=0, action=f"buddies.out.{reason}",
                                          target=f"{s.user_id}:{week}", now=now)
                if reason == "strict_miss":
                    tz = await self._tz(week, s.user_id)
                    await self._queue(f"buddy:out:{self.guild_id}:{week}:{s.user_id}", s.user_id,
                                      txt.STRICT_OUT_SELF, now, due=morning(now, tz),
                                      not_after=week_finalize_instant(week, tz))
                await self.rehome(week, s.group_id, now, strict_out=reason == "strict_miss")
        return out

    async def rehome(self, week: WeekId, group_id: int, now: datetime, strict_out: bool = False,
                     reason: str = "rehomed") -> None:
        """If a group is down to one active member, move them into another group (or tell them they're solo)."""
        groups = {g.id: g for g in await self.r.buddies.groups(self.guild_id, week)}
        g = groups.get(group_id)
        if g is None or len(g.members) != 1:
            return
        alone = g.members[0]
        e = await self._enrollment(week, alone)
        tz = await self._tz(week, alone)
        until = week_finalize_instant(week, tz)
        options = {gid: (o.members, o.strict) for gid, o in groups.items() if gid != group_id}
        place = rules.place_alone(bool(e and e.strict), options, await self.r.buddies.blocks(self.guild_id), alone)
        stamp = int(now.timestamp())
        if place.group_id is None:
            await self._queue(f"buddy:solo:{self.guild_id}:{week}:{alone}:{stamp}", alone, txt.NOW_SOLO, now,
                              due=morning(now, tz), not_after=until)
            return
        target = groups[place.group_id]
        await self.r.buddies.move(self.guild_id, week, alone, place.group_id, reason, now)
        text = (txt.CHANGED_STRICT_OUT if strict_out else txt.CHANGED).format(buddies=names(target.members))
        await self._queue(f"buddy:moved:{self.guild_id}:{week}:{alone}:{stamp}", alone, text, now,
                          due=morning(now, tz), not_after=until, buttons=self.member_buttons(week, alone), week=week)
        for m in target.members:
            mtz = await self._tz(week, m)
            await self._queue(f"buddy:joined:{self.guild_id}:{week}:{m}:{alone}:{stamp}", m,
                              txt.JOINED_YOU.format(member=mention(alone)), now, due=morning(now, mtz),
                              not_after=week_finalize_instant(week, mtz), buttons=cheer_buttons(week, m), week=week)

    # ------------------------------------------------------------------ ⚓ your day on deck

    async def turns(self, week: WeekId, members: tuple[int, ...]) -> dict[int, tuple[int, int]]:
        """Each boat-mate's two weekdays this week (owner 2026-12-28)."""
        key = (str(week), members)
        if key not in self._turns:
            last = {}
            for u in members:
                for i, (first, second) in enumerate(rules.TURN_DAYS):
                    for day in (first, second):
                        if await self.r.outbox.get(self.deck_key(week.prev(), u, day)):
                            last[u] = max(i, last.get(u, -1))
            self._turns[key] = rules.turn_days(members, last, week.monday.toordinal() // 7)
        return self._turns[key]

    async def queue_weekly(self, week: WeekId, now: datetime) -> int:
        """⚓ Your day on deck: at 6 PM on their two days, one boat-mate at a time gets the buttons to cheer on the
        others. It deletes itself once everyone got something, else the next day at 9 PM. After an
        outage a turn that would arrive past 9 PM is skipped: it makes a sound, and the crew lives in many time zones."""
        n = 0
        for g in await self.r.buddies.groups(self.guild_id, week):
            if len(g.members) < 2:
                continue
            for u, days in (await self.turns(week, g.members)).items():
                tz = await self._tz(week, u)
                day = next((d for d in days if rules.turn_starts(week, d, tz) <= now < rules.turn_latest(week, d, tz)), None)
                if day is None or await self.r.outbox.get(self.deck_key(week, u, day)):
                    continue
                e = await self._enrollment(week, u)
                if e is None or e.status != EnrollmentStatus.ENROLLED:
                    continue                                     # out of the challenge: no turn
                if week.monday + timedelta(days=day) in (await self.acc.member_weeks([e]))[e.id].exempt:
                    continue                                     # on a pause that day
                key, gone = self.deck_key(week, u, day), rules.turn_ends(week, day, tz)
                buttons = [[ch.button, f"mf:bd:dk:{week}:{u}:{day}:{kind}"] for kind, ch in txt.DECK_CHEERS.items()]
                buttons += [[txt.NOTE_BUTTON, f"mf:bd:nt:{week}:{u}:{day}"], [txt.CLOSE_BUTTON, f"mf:msg:skip:{u}"]]
                text = (txt.DECK_HUMP_DAY if day == 2 else "") + txt.DECK
                if await self._queue(key, u, text, now, not_after=rules.turn_latest(week, day, tz), week=week,
                                     buttons=buttons, extra={"boat": [m for m in g.members if m != u]}):
                    n += 1
                    await self.r.outbox.enqueue(dedupe_key=f"{key}:del", kind="delete_msg", guild_id=self.guild_id,
                                                payload={"user_id": u, "keys": [key]}, due=gone, now=now)
        return n

    # ------------------------------------------------------------------ member actions

    async def cheer(self, week: WeekId, sender: int, kind: str, now: datetime) -> tuple[list[int], list[str]]:
        """Queue one cheer per buddy (one of each kind per buddy per day). Returns (recipients, outbox keys)."""
        if kind not in txt.CHEERS:
            raise BuddyError("Please use one of the cheer buttons.")
        buddies = await self.r.buddies.buddies_of(self.guild_id, week, sender)
        if not buddies:
            raise BuddyError(txt.NOT_PAIRED)
        _, _, line = txt.CHEERS[kind]
        today = local_date(now, await self._tz(week, sender))
        sent, keys = [], []
        for b in buddies:
            key = f"buddy:cheer:{self.guild_id}:{week}:{sender}:{b}:{kind}:{today}"
            btz = await self._tz(week, b)
            if await self._queue(key, b, line.format(sender=mention(sender)), now,
                                 not_after=week_finalize_instant(week, btz) + timedelta(days=1),
                                 buttons=cheer_buttons(week, b), week=week):
                sent.append(b)
                keys.append(key)
        if not sent:
            raise BuddyError(txt.CHEER_ALREADY)
        return sent, keys

    def deck_key(self, week: WeekId, user_id: int, day: int) -> str:
        return f"buddy:deck:{self.guild_id}:{week}:{user_id}:{day}"

    def sent_key(self, week: WeekId, sender: int, day: int, buddy: int) -> str:
        return f"buddy:sent:{self.guild_id}:{week}:{sender}:{day}:{buddy}"

    async def waiting(self, week: WeekId, sender: int, day: int, now: datetime) -> list[int]:
        """The boat-mates who haven't got anything yet from this member's day on deck."""
        if await self.r.outbox.get(self.deck_key(week, sender, day)) is None:
            raise BuddyError(txt.NOT_TODAY)
        if now >= rules.turn_ends(week, day, await self._tz(week, sender)):
            raise BuddyError(txt.TURN_OVER)
        buddies = await self.r.buddies.buddies_of(self.guild_id, week, sender)
        if not buddies:
            raise BuddyError(txt.NOT_PAIRED)
        left = [b for b in buddies if await self.r.outbox.get(self.sent_key(week, sender, day, b)) is None]
        if not left:
            raise BuddyError(txt.ALREADY)
        return left

    async def channel(self, user_id: int) -> str:
        m = await self.r.members.get(self.guild_id, user_id)
        return f"<#{m.personal_channel_id}>" if m and m.personal_channel_id else "their channel"

    async def _send(self, week: WeekId, sender: int, day: int, now: datetime, messages: dict[int, dict]
                    ) -> tuple[list[int], list[str]]:
        sent, keys = [], []
        for b, kw in messages.items():
            key = self.sent_key(week, sender, day, b)
            if await self._queue(key, b, kw.pop("content"), now, week=week, **kw):
                sent.append(b)
                keys.append(key)
        if not sent:                       # tapped twice at once
            raise BuddyError(txt.ALREADY)
        return sent, keys

    async def cheer_boat(self, week: WeekId, sender: int, day: int, kind: str, now: datetime) -> tuple[list[int], list[str]]:
        """One cheer to every boat-mate still waiting for something today. Private until they send it back."""
        cheer = txt.DECK_CHEERS.get(kind)
        if cheer is None:
            raise BuddyError("Please use one of the cheer buttons.")
        hint = txt.BACK_HINT.format(channel=await self.channel(sender))
        text = f"{cheer.received.format(sender=mention(sender))}\n{hint}"
        return await self._send(week, sender, day, now, {
            b: {"content": text, "extra": {"kind": kind},
                "buttons": [[cheer.back, f"mf:bd:bk:{week}:{b}:{sender}:{day}"], [txt.CLOSE_BUTTON, f"mf:msg:skip:{b}"]]}
            for b in await self.waiting(week, sender, day, now)})

    async def note_boat(self, week: WeekId, sender: int, day: int, notes: dict[int, str],
                        now: datetime) -> tuple[list[int], list[str]]:
        """Public notes, each in the channel of the boat-mate it was written for (owner 2026-12-28)."""
        clean = {b: " ".join(notes.get(b, "").split())[:300] for b in await self.waiting(week, sender, day, now)}
        if not any(clean.values()):
            raise BuddyError(txt.NOTE_EMPTY)
        return await self._send(week, sender, day, now, {
            b: {"content": note, "extra": {"kind": "note", "note_from": sender}} for b, note in clean.items() if note})

    async def _received(self, week: WeekId, user_id: int, sender: int, day: int) -> str:
        """What ``sender`` sent this member that day: a cheer's kind, or ``note``."""
        item = await self.r.outbox.get(self.sent_key(week, sender, day, user_id))
        if item is None:
            raise BuddyError(txt.NOT_PAIRED)
        return item.payload["kind"]

    async def send_back(self, week: WeekId, user_id: int, sender: int, day: int, now: datetime) -> tuple[str, str]:
        """The same cheer, back: now both did it, so it shows up in the first sender's channel, for everyone.
        Returns (what to tell the member, outbox key)."""
        kind = await self._received(week, user_id, sender, day)
        if kind not in txt.DECK_CHEERS:
            raise BuddyError(txt.NOT_PAIRED)
        if now >= week_finalize_instant(week, await self._tz(week, sender)):
            raise BuddyError(txt.WEEK_OVER)
        cheer = txt.DECK_CHEERS[kind]
        key = f"buddy:both:{self.guild_id}:{week}:{sender}:{day}:{user_id}"
        text = cheer.both.format(a=mention(sender), b=mention(user_id)) + txt.BOTH_TAIL
        if not await self._queue(key, sender, text, now, extra={"public": True}):
            raise BuddyError(txt.ALREADY_BACK)
        return txt.SENT_BACK.format(emoji=cheer.button.split()[0], channel=await self.channel(sender)), key

    async def report(self, week: WeekId, reporter: int, note: str, now: datetime) -> int:
        buddies = await self.r.buddies.buddies_of(self.guild_id, week, reporter)
        rid = await self.r.buddies.add_report(self.guild_id, week, reporter, buddies, " ".join(note.split()), now)
        await self.r.audit.record(guild_id=self.guild_id, actor_id=reporter, action="buddies.report",
                                  target=f"report:{rid}", now=now)
        return rid

    async def profile(self, user_id: int) -> BuddyProfile:
        return await self.r.buddies.profile(self.guild_id, user_id)

    async def update(self, user_id: int, now: datetime, **changes) -> BuddyProfile:
        if "big_why" in changes and changes["big_why"] is not None:
            changes["big_why"] = " ".join(str(changes["big_why"]).split())[:200]
        await self.r.members.ensure(self.guild_id, user_id, now)
        return await self.r.buddies.update_profile(self.guild_id, user_id, now, **changes)

    # ------------------------------------------------------------------ admin

    async def overview(self, week: WeekId) -> list[str]:
        """Lines for /admin pairs."""
        if not await self.r.buddies.is_paired(self.guild_id, week):
            due = await self.pairing_due(week)
            when = f" Pairing runs {due:%a %b %d %H:%M} UTC." if due else ""
            return [f"**Buddies · {week}:** not paired yet.{when}"]
        slots = await self.r.buddies.slots(self.guild_id, week)
        groups = await self.r.buddies.groups(self.guild_id, week)
        lines = [f"**Buddies · {week}** ({len(groups)} group(s))"]
        moved = {s.user_id: s.reason for s in slots if s.status == "active" and s.moved}
        for i, g in enumerate(groups, 1):
            tags = []
            for u in g.members:
                t = mention(u)
                if u in moved:
                    t += f" (moved: {moved[u]})"
                tags.append(t)
            lines.append(f"{i}. {'⚔️ ' if g.strict else ''}{' · '.join(tags)}")
        removed = [s for s in slots if s.status == "removed"]
        if removed:
            lines.append("**Out this week:** " + ", ".join(f"{mention(s.user_id)} ({s.reason})" for s in removed))
        blocks = await self.r.buddies.blocks(self.guild_id)
        if blocks:
            lines.append("**Don't pair again:** " + ", ".join(" & ".join(mention(u) for u in sorted(b)) for b in blocks))
        reports = await self.r.buddies.reports(self.guild_id, status="open")
        if reports:
            lines.append("**Open reports:** " + "; ".join(
                f"#{r.id} {mention(r.reporter_id)} ({r.week})" + (f": {r.note}" if r.note else "") for r in reports))
        return lines

    async def _all_profiles(self) -> dict[int, BuddyProfile]:
        rows = await self.r.db.fetchall("SELECT user_id FROM buddy_profile WHERE guild_id = ?", (self.guild_id,))
        return await self.r.buddies.profiles(self.guild_id, [r["user_id"] for r in rows])

    async def _active_group(self, week: WeekId, user_id: int) -> BuddyGroup:
        s = await self.r.buddies.slot(self.guild_id, week, user_id)
        if s is None or s.status != "active":
            raise BuddyError(f"{mention(user_id)} isn't in a buddy group in {week}.")
        g = next((g for g in await self.r.buddies.groups(self.guild_id, week) if g.id == s.group_id), None)
        assert g is not None
        return g

    async def plan_change(self, kind: str, week: WeekId, actor: int, a: int, b: int = 0) -> ChangePlan:
        ga = await self._active_group(week, a)
        if kind == "swap":
            gb = await self._active_group(week, b)
            if ga.id == gb.id:
                raise BuddyError("Those two are already in the same group.")
            new_a = [b if m == a else m for m in ga.members]
            new_b = [a if m == b else m for m in gb.members]
            lines = [f"**Swap** {mention(a)} ⇄ {mention(b)} for {week}:",
                     f"• {names(sorted(new_a))}", f"• {names(sorted(new_b))}"]
        elif kind == "move":
            gb = await self._active_group(week, b)
            if ga.id == gb.id:
                raise BuddyError("They're already in that group.")
            if len(gb.members) >= rules.MAX_GROUP:
                raise BuddyError("That group already has three members. Use `/admin pairs-swap` instead.")
            left = [m for m in ga.members if m != a]
            lines = [f"**Move** {mention(a)} into the group of {names(gb.members)} for {week}:",
                     f"• New group: {names(sorted([*gb.members, a]))}"]
            if len(left) == 1:
                lines.append(f"• {names(left)} would be left alone, so they'll be placed in another group "
                             "(or finish the week solo if there's none).")
            elif left:
                lines.append(f"• {names(left)} stay together.")
        elif kind == "out":
            left = [m for m in ga.members if m != a]
            lines = [f"**Take** {mention(a)} **out of buddies** for {week}."]
            if len(left) == 1:
                lines.append(f"• {names(left)} will be placed in another group (or finish solo).")
        else:
            raise BuddyError("Unknown change.")
        lines.append("Everyone affected gets a short message. It never says who asked for the change.")
        return ChangePlan(kind, week, actor, a, b, lines)

    async def apply_change(self, plan: ChangePlan, now: datetime) -> None:
        week, a, b = plan.week, plan.a, plan.b
        plan = await self.plan_change(plan.kind, week, plan.actor, a, b)   # re-validate against current state
        ga = await self._active_group(week, a)
        touched: set[int] = set()
        if plan.kind == "swap":
            gb = await self._active_group(week, b)
            await self.r.buddies.move(self.guild_id, week, a, gb.id, "admin", now)
            await self.r.buddies.move(self.guild_id, week, b, ga.id, "admin", now)
            touched = {ga.id, gb.id}
        elif plan.kind == "move":
            gb = await self._active_group(week, b)
            await self.r.buddies.move(self.guild_id, week, a, gb.id, "admin", now)
            touched = {gb.id}
            await self.rehome(week, ga.id, now, reason="admin")
            if len([m for m in ga.members if m != a]) >= 2:
                touched.add(ga.id)
        else:
            await self.r.buddies.remove(self.guild_id, week, a, "admin", now)
            await self.rehome(week, ga.id, now, reason="admin")
            if len([m for m in ga.members if m != a]) >= 2:
                touched.add(ga.id)
        await self.r.audit.record(guild_id=self.guild_id, actor_id=plan.actor, action=f"buddies.{plan.kind}",
                                  target=f"{week}:{a}:{b}", now=now)
        stamp = int(now.timestamp())
        for g in await self.r.buddies.groups(self.guild_id, week):
            if g.id not in touched:
                continue
            for u in g.members:
                others = [m for m in g.members if m != u]
                if not others:
                    continue
                tz = await self._tz(week, u)
                await self._queue(f"buddy:changed:{self.guild_id}:{week}:{u}:{stamp}", u,
                                  txt.CHANGED.format(buddies=names(others)), now,
                                  not_after=week_finalize_instant(week, tz), week=week)

    async def block_report(self, report_id: int, actor_id: int, now: datetime) -> int:
        r = await self.r.buddies.report(report_id)
        if r is None:
            raise BuddyError("That report no longer exists.")
        n = 0
        for b in r.buddy_ids:
            n += await self.r.buddies.block(self.guild_id, r.reporter_id, b, actor_id, now)
        await self.r.buddies.handle_report(report_id, actor_id)
        await self.r.audit.record(guild_id=self.guild_id, actor_id=actor_id, action="buddies.block",
                                  target=f"report:{report_id}", now=now)
        return n
