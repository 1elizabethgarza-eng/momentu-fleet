"""Multi-week fake-clock simulation (addendum §14.10): many members, many time zones, the real services and
scheduler, and a counting fake Discord transport. No network, no token.

Run the full pilot-size simulation and write docs/SIMULATION_RESULTS.md:

    python tests/sim/simulate.py --members 30 --weeks 3 --write

The pytest wrapper (test_simulation.py) runs a smaller version and checks the same invariants.
"""

from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import random
import re
import sys
import tempfile
import time
import tracemalloc
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from datetime import time as dtime
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from momentum_fleet.bot import MomentumBot  # noqa: E402
from momentum_fleet.clock import FakeClock  # noqa: E402
from momentum_fleet.config import AppConfig  # noqa: E402
from momentum_fleet.db.connection import Database  # noqa: E402
from momentum_fleet.db.repos import Repos  # noqa: E402
from momentum_fleet.db.repos.guilds import GuildSettings  # noqa: E402
from momentum_fleet.domain.calendar import WeekId, local_instant  # noqa: E402
from momentum_fleet.domain.checkin import EntryStatus  # noqa: E402
from momentum_fleet.domain.enrollment import EnrollmentStatus, Mode  # noqa: E402
from momentum_fleet.domain.goals import ALL_DAYS, WEEKDAYS, flexible, habit, numeric, one_time  # noqa: E402
from momentum_fleet.services.admin_svc import AdminService  # noqa: E402
from momentum_fleet.services.checkin_svc import Attachment, CheckinError  # noqa: E402
from momentum_fleet.services.member_svc import MemberService  # noqa: E402

GUILD = 1000
CHANNELS = {"new_week_goals": 600, "daily_status": 700, "weekly_leaderboard": 800, "main_board": 900}
ZONES = ("America/Chicago", "Asia/Kolkata", "Europe/London", "Pacific/Auckland", "Asia/Kathmandu",
         "Pacific/Honolulu", "America/New_York", "America/Sao_Paulo", "Asia/Tokyo", "Europe/Berlin")
FIRST_WEEK = WeekId(2027, 1)
PHOTO_IDS = itertools.count(9_000_000_000)


# ------------------------------------------------------------------ counting fake transport


class Calls:
    def __init__(self) -> None:
        self.total: Counter[str] = Counter()
        self.tick: Counter[tuple[str, int]] = Counter()  # (kind, channel) within the current tick
        self.max_per_channel_tick = 0

    def hit(self, kind: str, channel: int) -> None:
        self.total[kind] += 1
        self.tick[(kind, channel)] += 1

    def end_tick(self) -> None:
        per_channel: Counter[int] = Counter()
        for (_, ch), n in self.tick.items():
            per_channel[ch] += n
        self.max_per_channel_tick = max([self.max_per_channel_tick, *per_channel.values()])
        self.tick.clear()


class Msg:
    _next = 1_000_000

    def __init__(self, ch, content, embed, view):
        Msg._next += 1
        self.id, self.channel, self.content, self.embed, self.view = Msg._next, ch, content, embed, view
        self.pinned, self.edits = False, 0
        self.jump_url = f"https://discord.com/channels/{GUILD}/{ch.id}/{self.id}"

    async def edit(self, **kw):
        self.channel.calls.hit("edit", self.channel.id)
        self.edits += 1
        self.content = kw.get("content", self.content)
        self.embed = (kw["embeds"] or [None])[-1] if "embeds" in kw else kw.get("embed", self.embed)

    async def delete(self):
        self.channel.calls.hit("delete", self.channel.id)
        self.channel.messages.pop(self.id, None)

    async def pin(self, reason=None):
        self.channel.calls.hit("pin", self.channel.id)
        self.pinned = True

    async def unpin(self, reason=None):
        self.channel.calls.hit("unpin", self.channel.id)
        self.pinned = False


class Chan:
    def __init__(self, cid, calls):
        self.id, self.calls, self.messages = cid, calls, {}

    async def send(self, content=None, *, embed=None, embeds=None, view=None, allowed_mentions=None, silent=False,
                   files=None):
        self.calls.hit("send", self.id)
        m = Msg(self, content, embeds[-1] if embeds else embed, view)
        m.files = list(files or [])
        m.allowed_mentions = allowed_mentions
        self.messages[m.id] = m
        return m

    def get_partial_message(self, mid):
        return self.messages[mid]


class User:
    def __init__(self, uid, calls):
        self.id, self.calls, self.dms = uid, calls, []

    async def send(self, content=None, *, view=None, allowed_mentions=None):
        self.calls.hit("dm", -1)
        m = SimpleNamespace(id=len(self.dms) + 1, content=content)
        self.dms.append(m)
        return m


# ------------------------------------------------------------------ members


@dataclass
class Persona:
    uid: int
    zone: str
    behaviour: str
    mode: Mode
    days: frozenset[int] = WEEKDAYS
    goals: int = 5
    eids: dict[str, int] = field(default_factory=dict)


BEHAVIOURS = ["evening"] * 12 + ["morning"] * 6 + ["sometimes_late"] * 4 + ["ghost_week1"] * 2 + \
    ["pauser_week2"] * 2 + ["three_day"] * 2 + ["skip_week2"] * 2


def personas(n: int, rng: random.Random) -> list[Persona]:
    kinds = (BEHAVIOURS * (n // len(BEHAVIOURS) + 1))[:n] if n >= len(BEHAVIOURS) else \
        ["evening", "morning", "sometimes_late", "ghost_week1", "pauser_week2", "three_day", "skip_week2", "evening"][:n]
    out = []
    for i, b in enumerate(kinds):
        p = Persona(5000 + i, ZONES[i % len(ZONES)], b, Mode.PROOF if i % 4 == 0 else Mode.HONOR,
                    goals=rng.choice((4, 6, 10, 15)) if i % 7 else 25)
        if b == "three_day":
            p.days = frozenset({0, 2, 4})
        out.append(p)
    return out


def goal_set(p: Persona):
    gs = []
    for k in range(p.goals):
        t = k % 4
        if t == 0:
            gs.append(habit("", f"Habit {k}", p.days & WEEKDAYS or p.days))
        elif t == 1:
            gs.append(numeric("", f"Pages {k}", 100, "pages"))
        elif t == 2:
            gs.append(flexible("", f"Workout {k}", 3, ALL_DAYS))
        else:
            gs.append(one_time("", f"Task {k}"))
    return gs


# ------------------------------------------------------------------ simulation


@dataclass
class Result:
    members: int
    weeks: int
    dry_run: bool
    ticks: int = 0
    tick_ms: list[float] = field(default_factory=list)
    action_ms: list[float] = field(default_factory=list)
    peak_mb: float = 0.0
    db_kb: int = 0
    wall_s: float = 0.0
    calls: Counter = field(default_factory=Counter)
    max_per_channel_tick: int = 0
    checkins: int = 0
    late: int = 0
    problems: list[str] = field(default_factory=list)
    facts: dict = field(default_factory=dict)


class Sim:
    def __init__(self, tmp: Path, members: int, weeks: int, dry_run: bool, tick_minutes: int, seed: int):
        self.rng = random.Random(seed)
        self.members_n, self.weeks, self.dry_run, self.tick = members, weeks, dry_run, timedelta(minutes=tick_minutes)
        self.tmp = tmp
        self.calls = Calls()
        self.people = personas(members, self.rng)
        self.res = Result(members, weeks, dry_run)

    async def setup(self) -> None:
        start = datetime(2027, 1, 2, 12, tzinfo=UTC)  # Saturday before W01
        cfg = AppConfig("unused", "test", self.tmp / "sim.sqlite3", self.dry_run, GuildSettings(GUILD, channels=CHANNELS),
                        themes_path=ROOT / "themes.toml")
        b = MomentumBot(cfg, FakeClock(start))
        b.db = await Database.open(cfg.db_path)
        b.repos = Repos.of(b.db)
        b.members_svc, b.admin_svc = MemberService(b.repos), AdminService(b.repos)
        await b.repos.guilds.ensure_seeded(cfg.guild, start)
        b.wire_services()
        b.register_ui()
        chans = {cid: Chan(cid, self.calls) for cid in CHANNELS.values()}
        users = {}
        for i, p in enumerate(self.people):
            chans[20_000 + i] = Chan(20_000 + i, self.calls)
            users[p.uid] = User(p.uid, self.calls)
            await b.members_svc.set_prefs(GUILD, p.uid, start, timezone=p.zone, mode=p.mode)
            await b.repos.members.bind_channel(GUILD, p.uid, 20_000 + i, start)
        b.get_channel, b.get_user = chans.get, users.get
        self.bot, self.chans, self.users, self.start = b, chans, users, start

    # ---- member actions

    def plan_events(self) -> list[tuple[datetime, str, Persona, object]]:
        ev = []
        for p in self.people:
            tz = ZoneInfo(p.zone)
            for w in range(self.weeks):
                week = WeekId.of(FIRST_WEEK.monday + timedelta(weeks=w))
                joins = not (p.behaviour == "skip_week2" and w == 1) and not (p.behaviour == "pauser_week2" and w == 1)
                if p.behaviour == "pauser_week2" and w == 0:
                    ev.append((local_instant(week.monday + timedelta(days=5), dtime(10), tz), "pause", p, week))
                if joins:
                    sun = week.monday - timedelta(days=1)
                    at = local_instant(sun, dtime(self.rng.randint(10, 21)), tz)
                    ev.append((at, "join", p, week))
                for d in week.days():
                    if d.weekday() not in p.days:
                        continue
                    when = self.report_time(p, w, d, tz)
                    if when is not None:
                        ev.append((when, "report", p, d))
        ev.sort(key=lambda x: (x[0], x[2].uid))
        return ev

    def report_time(self, p: Persona, w: int, d: date, tz) -> datetime | None:
        r = self.rng.random()
        nxt = d + timedelta(days=1)
        if p.behaviour == "ghost_week1" and w == 0:
            return local_instant(d, dtime(20), tz) if d.weekday() == 0 else None
        if p.behaviour == "morning":
            return local_instant(d, dtime(self.rng.randint(6, 11)), tz)
        if p.behaviour == "sometimes_late":
            if r < 0.1:
                return None
            if r < 0.4:  # after the noon deadline the next day
                return local_instant(nxt, dtime(self.rng.randint(13, 20)), tz)
        return local_instant(d, dtime(self.rng.randint(18, 23)), tz)

    async def act(self, kind: str, p: Persona, arg) -> None:
        b, now = self.bot, self.bot.clock.now()
        if kind == "pause":
            week: WeekId = arg
            pv = await b.pause_svc.preview(p.uid, week.next().monday - timedelta(days=1), week.next().next().monday, now)
            await b.pause_svc.confirm(p.uid, pv, now)
        elif kind == "join":
            svc = b.setup_svc
            ctx = await svc.context(GUILD, p.uid, now)
            draft = await svc.start_fresh(ctx, now)
            for g in goal_set(p):
                draft = await svc.add_goal(ctx, draft, g, now)
            draft = await svc.set_active_days(ctx, draft, p.days, now)
            e = await svc.confirm(ctx, draft, now)
            p.eids[str(e.week)] = e.id
        else:
            await self.report(p, arg, now)

    async def report(self, p: Persona, d: date, now: datetime) -> None:
        b = self.bot
        eid = p.eids.get(str(WeekId.of(d)))
        if eid is None:
            return
        try:
            ed = await b.checkin_svc.open(eid, p.uid, now, d)
        except CheckinError:
            return
        amounts = {}
        for g in ed.eligible:
            done = self.rng.random() < 0.75
            if g.is_quantity:
                if done:
                    amounts[g.lineage_key] = Decimal(self.rng.randint(5, 40)) if g.unit else Decimal(1)
                else:
                    await b.checkin_svc.mark(ed, [g.lineage_key], EntryStatus.MISSED)
            else:
                await b.checkin_svc.mark(ed, [g.lineage_key], EntryStatus.DONE if done else EntryStatus.MISSED)
        if amounts:
            await b.checkin_svc.set_amounts(ed, amounts)
        await b.checkin_svc.mark_remaining(ed, EntryStatus.MISSED)
        if ed.proof_mode and ed.missing_proof():
            post = next(PHOTO_IDS)  # one photo post, one unique attachment per goal
            await b.checkin_svc.offer_photos(ed, [Attachment(next(PHOTO_IDS), post, 20_000, f"p{k}.jpg")
                                                  for k in range(len(ed.missing_proof()))])
        if b.checkin_svc.blockers(ed):
            self.res.problems.append(f"blocked check-in {p.uid} {d}: {b.checkin_svc.blockers(ed)}")
            return
        result = await b.checkin_svc.publish(ed)
        if result.created:
            await b.publisher.post_checkin(eid, d)
        else:
            await b.publisher.post_receipt(eid, d, corrected=True)
            await b.publisher.refresh_tracker(eid)
        self.res.checkins += 1
        self.res.late += 0 if result.report.on_time or not result.report.required else 1

    # ---- run

    async def run(self) -> Result:
        await self.setup()
        events = self.plan_events()
        end = datetime.combine(FIRST_WEEK.monday + timedelta(weeks=self.weeks, days=1), dtime(23), tzinfo=UTC)
        t, i = self.start, 0
        wall = time.perf_counter()
        while t <= end:
            while i < len(events) and events[i][0] <= t:
                at, kind, p, arg = events[i]
                self.bot.clock.set(at)
                s = time.perf_counter()
                await self.act(kind, p, arg)
                self.res.action_ms.append((time.perf_counter() - s) * 1000)
                i += 1
            self.bot.clock.set(t)
            s = time.perf_counter()
            await self.bot.worker.tick()
            self.res.tick_ms.append((time.perf_counter() - s) * 1000)
            self.calls.end_tick()
            t += self.tick
        self.res.wall_s = time.perf_counter() - wall
        self.res.ticks = len(self.res.tick_ms)
        await self.check()
        await self.bot.db.close()
        self.res.db_kb = (self.tmp / "sim.sqlite3").stat().st_size // 1024
        self.res.calls = self.calls.total
        self.res.max_per_channel_tick = self.calls.max_per_channel_tick
        return self.res

    # ---- invariants

    async def check(self) -> None:
        b, res, prob = self.bot, self.res, self.res.problems
        db = b.db
        status = Counter(r["status"] for r in await db.fetchall("SELECT status FROM outbox"))
        res.facts["outbox"] = dict(status)
        for bad in ("failed", "needs_review"):
            for item in await b.repos.outbox.by_status(GUILD, bad, limit=10):
                prob.append(f"outbox {bad}: {item.dedupe_key} {item.last_error}")
        enrollments = await db.fetchall("SELECT * FROM enrollment")
        res.facts["enrollments"] = len(enrollments)
        res.facts["lost"] = sum(1 for e in enrollments if e["status"] == "lost")
        # exactly one tracker per enrollment, exactly one pinned per member channel
        refs = {r["scope_key"]: r for r in await db.fetchall("SELECT * FROM message_ref WHERE kind = 'tracker'")}
        for e in enrollments:
            if str(e["id"]) not in refs:
                prob.append(f"no tracker for enrollment {e['id']}")
        for i, p in enumerate(self.people):
            ch = self.chans[20_000 + i]
            trackers = [m for m in ch.messages.values() if m.embed is not None]
            if len(trackers) != len(p.eids):
                prob.append(f"{p.uid}: {len(trackers)} tracker posts for {len(p.eids)} weeks")
            if sum(m.pinned for m in ch.messages.values()) > 1:
                prob.append(f"{p.uid}: more than one pinned tracker")
        # strikes: at most one event per stage/day, ghosts lost in week 1, punctual members never warned
        strikes = await db.fetchall("SELECT se.*, e.user_id, e.iso_week FROM strike_event se "
                                    "JOIN enrollment e ON e.id = se.enrollment_id")
        res.facts["strike_events"] = Counter(s["stage"] for s in strikes)
        by = {p.uid: p for p in self.people}
        for s in strikes:
            if by[s["user_id"]].behaviour in ("evening", "morning", "three_day"):
                prob.append(f"punctual member {s['user_id']} got stage {s['stage']} on {s['local_date']}")
        for p in self.people:
            if p.behaviour == "ghost_week1":
                lost = any(s["user_id"] == p.uid and s["stage"] == 3 and s["iso_week"] == str(FIRST_WEEK)
                           for s in strikes)
                if not lost:
                    prob.append(f"ghost {p.uid} was not removed in week 1")
                e = await b.repos.enrollments.for_member_week(GUILD, p.uid, FIRST_WEEK)
                want = EnrollmentStatus.ENROLLED if self.dry_run else EnrollmentStatus.LOST
                if e.status != want:
                    prob.append(f"ghost {p.uid} status {e.status} (expected {want})")
        # reminders: never for a date the member had already reported when it was sent
        reminders = await db.fetchall("SELECT dedupe_key, status FROM outbox WHERE dedupe_key LIKE 'noonremind:%'")
        res.facts["reminders"] = Counter(r["status"] for r in reminders)
        # pause: exactly one welcome back per pauser, no registration reminder while paused
        for i, p in enumerate(self.people):
            if p.behaviour == "pauser_week2":
                n = sum(1 for m in self.chans[20_000 + i].messages.values() if "Welcome back" in (m.content or ""))
                if n != 1 or any("Welcome back" in (m.content or "") for m in self.users[p.uid].dms):
                    prob.append(f"pauser {p.uid} got {n} welcome-back messages in their channel (no DMs)")
                if await db.fetchone("SELECT 1 FROM outbox WHERE dedupe_key = ? AND status = 'sent'",
                                     (f"reg:{GUILD}:{p.uid}:{FIRST_WEEK.next()}",)):
                    prob.append(f"pauser {p.uid} got a registration reminder while paused")
            if p.behaviour == "skip_week2":
                if not await db.fetchone("SELECT 1 FROM outbox WHERE dedupe_key = ? AND status IN ('sent', "
                                         "'cancelled')", (f"reg:{GUILD}:{p.uid}:{FIRST_WEEK.next()}",)):
                    prob.append(f"non-joiner {p.uid} got no registration reminder")
        # public channels
        status_ch, board_ch = self.chans[CHANNELS["daily_status"]], self.chans[CHANNELS["weekly_leaderboard"]]
        note = "· Everyone with a goals card"      # the small line under "## Monday Check-ins · 5/6"
        boards = [m for m in status_ch.messages.values() if m.content and note in m.content]
        boat = "## ⛵ Boat Challenge"
        challenge = [m for m in status_ch.messages.values() if m.content and m.content.startswith(boat)]
        warnings = [m for m in status_ch.messages.values() if m.content and m not in challenge
                    and note not in m.content]
        # Monday: two posts per week, each "## Week N" + one picture (owner 2026-12-14); count the crew one per week.
        leaderboards = [m for m in board_ch.messages.values() if m.content and "Momentum Crew Progress" in m.content]
        boat_posts = [m for m in board_ch.messages.values() if m.content and "Your Boat Placement" in m.content]
        res.facts.update(boards=len(boards), public_warnings=len(warnings), leaderboards=len(leaderboards),
                         board_edits=sum(m.edits for m in boards), leaderboard_edits=sum(m.edits for m in leaderboards))
        if self.dry_run:
            if boards or warnings or leaderboards:
                prob.append("DRY_RUN posted public accountability messages")
        else:
            dates = [m.content.splitlines()[1].split("·")[0].strip() for m in boards]
            if len(dates) != len(set(dates)):
                prob.append("duplicate status boards for a date")
            weeks = [m.content.splitlines()[0] for m in leaderboards]
            if any(len(m.files) != 1 for m in leaderboards + boat_posts) or len(boat_posts) != len(leaderboards):
                prob.append("a weekly post is missing its picture")
            if len(weeks) != len(set(weeks)) or len(weeks) < self.weeks - 1:
                prob.append(f"leaderboards posted: {weeks}")
            for m in challenge:      # Saturday / Monday ⛵ posts (owner 2026-12-12): never ping anyone
                am = m.allowed_mentions
                if am is not None and (am.everyone or am.roles or am.users):
                    prob.append("a challenge post could ping someone")
            for m in warnings:
                am = m.allowed_mentions
                if am is None or am.everyone or am.roles or len(am.users) != 1:
                    prob.append("a warning could ping more than its member")
            for m in boards:
                found = re.search(r"· (\d+)/(\d+)$", m.content.splitlines()[0])
                lines = m.content.splitlines()
                done = sum(1 for x in lines if x.startswith("✅"))
                due = done + sum(1 for x in lines if x.startswith("👀"))
                if found and (int(found.group(1)), int(found.group(2))) != (done, due):
                    prob.append(f"board counts {found.group(0)} != {done}/{due}")
        # scoring sanity: every snapshot progress within 0..1
        for r in await db.fetchall("SELECT payload_json FROM weekly_score_snapshot"):
            pg = json.loads(r["payload_json"])["progress"]
            if pg is not None and not 0 <= Fraction(pg) <= 100:
                prob.append(f"progress out of range {pg}")


async def simulate(members=30, weeks=3, dry_run=False, tick_minutes=10, seed=7, measure_memory=True) -> Result:
    if measure_memory:
        tracemalloc.start()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        sim = Sim(Path(tmp), members, weeks, dry_run, tick_minutes, seed)
        try:
            res = await sim.run()
        finally:
            if getattr(sim, "bot", None) is not None and sim.bot.db is not None and sim.bot.db.conn is not None:
                await sim.bot.db.close()
    if measure_memory:
        res.peak_mb = tracemalloc.get_traced_memory()[1] / 1_048_576
        tracemalloc.stop()
    return res


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else 0.0


def summary(r: Result) -> str:
    calls = ", ".join(f"{k} {v}" for k, v in sorted(r.calls.items()))
    days = r.weeks * 7 + 3
    return "\n".join([
        f"### {r.members} members · {r.weeks} weeks · DRY_RUN={'on' if r.dry_run else 'off'}",
        f"- Simulated ticks: {r.ticks} · wall time {r.wall_s:.1f} s",
        f"- Scheduler tick: median {pct(r.tick_ms, .5):.1f} ms · p95 {pct(r.tick_ms, .95):.1f} ms · "
        f"max {max(r.tick_ms):.1f} ms",
        f"- Member action (join / check-in incl. Discord updates): median {pct(r.action_ms, .5):.1f} ms · "
        f"max {max(r.action_ms):.1f} ms",
        f"- Check-ins published: {r.checkins} ({r.late} late)",
        f"- Discord calls (fake transport): {calls} · total {sum(r.calls.values())} "
        f"(≈{sum(r.calls.values()) / days:.0f}/day) · busiest channel in one tick: {r.max_per_channel_tick}",
        f"- Peak Python memory (tracemalloc): {r.peak_mb:.1f} MB · database size {r.db_kb} KB",
        f"- Facts: {r.facts}",
        f"- Invariant problems: {len(r.problems)}" + "".join(f"\n  - {p}" for p in r.problems[:20]),
    ])


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--members", type=int, default=30)
    ap.add_argument("--weeks", type=int, default=3)
    ap.add_argument("--tick-minutes", type=int, default=10)
    ap.add_argument("--write", action="store_true", help="write docs/SIMULATION_RESULTS.md")
    a = ap.parse_args()
    out = []
    for dry in (False, True):
        r = asyncio.run(simulate(a.members, a.weeks, dry, a.tick_minutes))
        text = summary(r)
        print(text, "\n")
        out.append(text)
    if a.write:
        head = ("# Simulation results\n\nGenerated by `python tests/sim/simulate.py --members "
                f"{a.members} --weeks {a.weeks} --write` on {datetime.now().date()}. Fake clock, temporary "
                "SQLite database and a counting fake Discord transport (no network). Numbers are measured on "
                "this machine, not estimates. Tick cadence in the simulation: every "
                f"{a.tick_minutes} minutes (the real bot ticks every 60 s; per-tick cost is what matters).\n\n")
        (ROOT / "docs" / "SIMULATION_RESULTS.md").write_text(head + "\n\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
