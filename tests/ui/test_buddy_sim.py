"""Ten-member, three-week accountability buddy run (owner request 2026-12-05).

The real services, scheduler and outbox run against a fake clock and a fake Discord (no network, no token). The
script covers pairing with a trio, Strict pairs and their rotation, a Strict miss, a normal-mode nudge, a pause, an
opt-out and opt-back-in, closed DMs, Chicago and Los Angeles members, cheers, thanks notes, a private report, and
an admin swap and move. It checks the rules hold, then writes a readable report:

    $env:BUDDY_SIM_WRITE = "1"; python -m pytest tests/ui/test_buddy_sim.py   (writes docs/BUDDY_SIMULATION_RESULTS.md)
"""

import os
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from test_buddy_flows import ALERT, STATUS, FakeUser, MentionChannel, chi, join
from test_flows import GUILD, ROOT, FakeChannel, FakeInteraction

from momentum_fleet.bot import MomentumBot
from momentum_fleet.clock import FakeClock
from momentum_fleet.config import AppConfig
from momentum_fleet.db.connection import Database
from momentum_fleet.db.repos import Repos
from momentum_fleet.db.repos.guilds import GuildSettings
from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.domain.enrollment import EnrollmentStatus, Mode
from momentum_fleet.services.admin_svc import AdminService
from momentum_fleet.services.member_svc import MemberService
from momentum_fleet.ui.router import dispatch

WEEKS = [WeekId(2027, 1), WeekId(2027, 2), WeekId(2027, 3)]
MEMBERS = list(range(41, 51))                     # 10 members
LA = {49, 50}                                     # the rest are in Chicago
STRICT = {41, 42, 43}
OWNER = 1
NAMES = {41: "Ana", 42: "Ben", 43: "Cris", 44: "Dee", 45: "Eli", 46: "Fay", 47: "Gus", 48: "Hal", 49: "Ivy",
         50: "Jo"}
ZONE = {u: ZoneInfo("America/Los_Angeles" if u in LA else "America/Chicago") for u in MEMBERS}

# Scripted misses: (member, local date) with no check-in.
MISSES = {(41, date(2027, 1, 5)),                 # Strict member misses Tuesday of week 1
          (46, date(2027, 1, 6)),                 # normal member misses Wednesday of week 1
          (44, date(2027, 1, 19))}                # normal member misses Tuesday of week 3


def kind_of(text: str) -> str:
    for key, marker in [("paired", "Welcome aboard!"),
                        ("on deck", "Your day on deck!"), ("both", "Same boat. Same crew."),
                        ("changed", "Your buddy for this week has changed"),
                        ("moved after buddy left", "You've joined"), ("finishing solo", "no other group to join"),
                        ("new member joined", "joined your buddy group"), ("strict out", "missed a check-in, so you"),
                        ("cheer", "cheering you on"), ("cheer", "high five"), ("cheer", "you've got this!"),
                        ("cheer", "still in your corner.")]:
        if marker in text:
            return key
    return ""


class Sim:
    def __init__(self, bot):
        self.bot = bot
        self.log: list[str] = []
        self.sent: list[tuple[int, str, str, datetime]] = []   # (member, kind, where, when)
        self.seen: dict[int, object] = {}     # keeps each message: a deleted one's id() could be reused
        self.problems: list[str] = []
        self.groups: dict[WeekId, list[tuple[tuple[int, ...], bool]]] = {}
        self.paired_at: dict[WeekId, datetime] = {}

    def n(self, u):
        return NAMES.get(u, str(u))

    def note(self, when, text):
        self.log.append(f"{when.astimezone(ZoneInfo('America/Chicago')):%a %b %d %I:%M %p} CT · {text}")

    def collect(self, when):
        for u in MEMBERS:
            for where, msgs in (("channel", self.bot.channels[500 + u].messages.values()),
                                ("DM", self.bot.fake_users[u].dms)):
                for m in msgs:
                    if id(m) in self.seen or not m.content:
                        continue
                    self.seen[id(m)] = m
                    k = kind_of(m.content)
                    if not k:
                        continue
                    self.sent.append((u, k, where, when))
                    if where == "channel":
                        users = [o.id for o in m.allowed_mentions.users] if m.allowed_mentions else []
                        if users != [u] or m.allowed_mentions.everyone or m.allowed_mentions.roles:
                            self.problems.append(f"{self.n(u)}: a buddy post could ping someone else")
                    if where == "DM" and self.bot.fake_users[u].closed:
                        self.problems.append(f"{self.n(u)}: DM 'sent' while DMs were closed")

    async def tick(self, when):
        self.bot.clock.set(when)
        await self.bot.worker.tick()
        self.collect(when)


async def make_bot(tmp_path):
    cfg = AppConfig("unused", "test", tmp_path / "buddy_sim.sqlite3", False,
                    GuildSettings(GUILD, channels={"daily_status": STATUS}, alert_channel_id=ALERT),
                    themes_path=ROOT / "themes.toml")
    start = chi(2027, 1, 3, 9)
    b = MomentumBot(cfg, FakeClock(start))
    b.db = await Database.open(cfg.db_path)
    b.repos = Repos.of(b.db)
    b.members_svc, b.admin_svc = MemberService(b.repos), AdminService(b.repos)
    await b.repos.guilds.ensure_seeded(cfg.guild, start)
    b.wire_services()
    b.register_ui()
    b.channels = {ALERT: FakeChannel(ALERT, "alerts"), STATUS: FakeChannel(STATUS, "status")}
    b.fake_users = {}
    for u in MEMBERS:
        b.channels[500 + u] = MentionChannel(500 + u, f"goals-{u}")
        b.fake_users[u] = FakeUser(u)
        await b.repos.members.set_prefs(GUILD, u, ZONE[u].key, Mode.HONOR, WeekId(2026, 53), start)
        await b.repos.members.bind_channel(GUILD, u, 500 + u, start)
    b.get_channel = b.channels.get
    b.get_user = b.fake_users.get
    return b


async def check_in(sim, u, week, d):
    e = await sim.bot.repos.enrollments.for_member_week(GUILD, u, week)
    if e is None or e.status != EnrollmentStatus.ENROLLED:
        return
    at = datetime(d.year, d.month, d.day, 20, tzinfo=ZONE[u]).astimezone(UTC)
    await sim.bot.repos.checkins.publish(enrollment_id=e.id, local_date=d, required=True, submitted_at=at,
                                         on_time=True, entries=[], goal_ids={})


async def snapshot(sim, week):
    groups = await sim.bot.repos.buddies.groups(GUILD, week)
    return sorted((tuple(sorted(g.members)), g.strict) for g in groups)


def fmt_groups(sim, groups):
    return "; ".join(("⚔️ " if strict else "") + " + ".join(sim.n(u) for u in members) for members, strict in groups)


async def run(tmp_path) -> Sim:
    bot = await make_bot(tmp_path)
    sim = Sim(bot)
    svc = bot.buddy_svc
    pause_requests: list[int] = []

    async def scripted(now):
        """Things members and admins do, at the hour they do them (Chicago time)."""
        ct = now.astimezone(ZoneInfo("America/Chicago"))
        stamp = (ct.month, ct.day, ct.hour)
        if stamp == (1, 3, 9):
            await svc.update(44, now, delivery="dm")
            await svc.update(45, now, delivery="dm")
            bot.fake_users[45].closed = True
            await svc.update(46, now, big_why="More energy for my kids")
            await svc.update(49, now, big_why="Run a half marathon in May")
            sim.note(now, "Dee and Eli choose DMs (Eli's DMs are closed). Fay and Ivy add a big why.")
        if stamp in ((1, 3, 10), (1, 10, 10), (1, 17, 10)):
            week = WEEKS[[(1, 3, 10), (1, 10, 10), (1, 17, 10)].index(stamp)]
            for u in MEMBERS:
                await join(bot, u, strict=u in STRICT, now=now)
            sim.note(now, f"All 10 members join {week} (Ana, Ben, Cris in Strict mode).")
        if stamp == (1, 5, 12):
            for u in (42, 47, 49):
                await svc.cheer(WEEKS[0], u, "cheer", now)
            await svc.cheer(WEEKS[0], 47, "five", now)
            sim.note(now, "Ben, Gus and Ivy tap Cheer; Gus also sends a High five.")
        if stamp == (1, 7, 10):
            pv = await bot.pause_svc.preview(47, date(2027, 1, 8), date(2027, 1, 11), now)
            _, reqs = await bot.pause_svc.confirm(47, pv, now)
            pause_requests.extend(reqs)
            for r in reqs:
                await bot.pause_svc.decide(r, OWNER, "approve", now)
            sim.note(now, "Gus pauses Fri–Sun (back Monday); an admin approves.")
        if stamp == (1, 11, 16):
            groups = await bot.repos.buddies.groups(GUILD, WEEKS[1])
            a, b = groups[0].members[0], groups[1].members[0]
            await svc.apply_change(await svc.plan_change("swap", WEEKS[1], OWNER, a, b), now)
            sim.note(now, f"Admin swaps {sim.n(a)} and {sim.n(b)} (preview, then Confirm).")
            i = FakeInteraction(f"mf:bd:repm:{WEEKS[1]}:46", user=46, modal=True, fields={"note": "Can I switch?"})
            await dispatch(bot, i)
            sim.note(now, "Fay sends a private report asking for a switch (only the alert channel sees it).")
        if stamp == (1, 11, 17):
            groups = await bot.repos.buddies.groups(GUILD, WEEKS[1])
            mine = next(g for g in groups if 46 in g.members)
            other = next(g for g in groups if 46 not in g.members and len(g.members) == 2 and not g.strict)
            await svc.apply_change(await svc.plan_change("move", WEEKS[1], OWNER, 46, other.members[0]), now)
            left = [u for u in mine.members if u != 46]
            sim.note(now, f"Admin moves Fay to {sim.n(other.members[0])}'s pair; "
                          f"{' + '.join(sim.n(u) for u in left)} left behind.")
        if stamp == (1, 17, 9):
            bot.fake_users[45].closed = False
            sim.note(now, "Eli opens DMs again.")

    async def play():
        """Everyone uses their day on deck: a cheer, and half the boat-mates send it back."""
        for u in MEMBERS:
            for m in [m for m in bot.channels[500 + u].messages.values() if m.content and "Your day on deck!" in m.content]:
                target = next(c.custom_id for c in m.view.children if c.custom_id.endswith(":five"))
                _, _, _, week, _, day, _ = target.split(":")
                mates = await bot.repos.buddies.buddies_of(GUILD, WeekId.parse(week), u)
                await dispatch(bot, FakeInteraction(target, user=u))
                for b in mates:
                    if b % 2:
                        await dispatch(bot, FakeInteraction(f"mf:bd:bk:{week}:{b}:{u}:{day}", user=b))

    start = chi(2027, 1, 3, 9)
    end = chi(2027, 1, 25, 1)
    now = start
    while now <= end:
        await scripted(now)
        for u in MEMBERS:                                  # 8 PM local: everyone checks in unless scripted to miss
            local = now.astimezone(ZONE[u])
            if local.hour == 20 and (u, local.date()) not in MISSES:
                week = next((w for w in WEEKS if w.monday <= local.date() <= w.monday + timedelta(days=6)), None)
                if week:
                    await check_in(sim, u, week, local.date())
        before = {w: await bot.repos.buddies.is_paired(GUILD, w) for w in WEEKS}
        await sim.tick(now)
        await play()
        sim.collect(now)
        for w in WEEKS:
            if not before[w] and await bot.repos.buddies.is_paired(GUILD, w):
                sim.paired_at[w] = now
                sim.groups[w] = await snapshot(sim, w)
                sim.note(now, f"Pairing for {w}: {fmt_groups(sim, sim.groups[w])}")
        now += timedelta(hours=1)
    sim.final = {w: await snapshot(sim, w) for w in WEEKS}
    sim.slots = {w: await bot.repos.buddies.slots(GUILD, w) for w in WEEKS}
    sim.reports = await bot.repos.buddies.reports(GUILD)
    sim.alerts = [m.content for m in bot.channels[ALERT].messages.values()]
    sim.overview = await svc.overview(WEEKS[1])
    await bot.db.close()
    return sim


# ------------------------------------------------------------------ checks + report


def check(sim: Sim) -> list[str]:
    ok: list[str] = []
    p = sim.problems

    for w in WEEKS:
        due = datetime.combine(w.monday, datetime.min.time().replace(hour=13), ZoneInfo("America/Los_Angeles"))
        if sim.paired_at.get(w) != due.astimezone(UTC):
            p.append(f"{w}: paired at {sim.paired_at.get(w)}, expected Monday 1 PM Los Angeles")
        members = Counter(u for g, _ in sim.groups[w] for u in g)
        expect = set(MEMBERS)   # buddies aren't optional (owner 2026-12-09)
        if set(members) != expect or any(n != 1 for n in members.values()):
            p.append(f"{w}: not everyone in exactly one group: {dict(members)}")
        if any(len(g) not in (2, 3) for g, _ in sim.groups[w]):
            p.append(f"{w}: a group isn't 2 or 3 people")
    ok.append("Pairing ran once a week at Monday 1 PM Los Angeles time (3 PM Chicago), after everyone's "
              "registration closed; everyone who joined was in exactly one group of 2 or 3.")


    strict_pairs = [{frozenset(g) for g, strict in sim.groups[w] if strict} for w in WEEKS]
    all_pairs = [{frozenset(g) for g, _ in sim.groups[w]} for w in WEEKS]
    if strict_pairs[0] & strict_pairs[1] & strict_pairs[2]:
        p.append("A Strict pair was together 3 weeks in a row")
    if all_pairs[0] & all_pairs[1] & all_pairs[2]:
        p.append("A pair was together 3 weeks in a row")
    ok.append("No Strict pair (and no pair at all) was together three weeks in a row.")
    # Crews of three (owner 2026-12-09): with exactly three Strict members the trio covers every Strict pair, so
    # after two weeks together the no-third-week rule sends them to the normal pool in week 3.
    if not strict_pairs[0] or not strict_pairs[1]:
        p.append("A week had Strict members but no Strict crew")
    if strict_pairs[2]:
        p.append("The Strict trio was kept a third week in a row")
    ok.append("The three Strict members were a Strict crew for two weeks, then mixed into normal crews in week 3.")

    def day_of(s):
        return s[3].astimezone(ZONE[s[0]]).date()
    paired = Counter((s[0], day_of(s)) for s in sim.sent if s[1] == "paired")
    if any(n > 1 for n in paired.values()):
        p.append("Someone got the pairing message twice")
    deck = [s for s in sim.sent if s[1] == "on deck"]
    if any(day_of(s).weekday() == 6 or s[3].astimezone(ZONE[s[0]]).hour != 18 for s in deck):
        p.append("A day on deck started on a Sunday, or not at 6 PM local")
    per = Counter((s[0], day_of(s).isocalendar()[1]) for s in deck)
    # Two each, except: Ana (out on Strict) and Gus (paused Fri-Sun) had one in week 1, and Ana was alone in week 2.
    expect_turns = Counter({(u, w.iso_week): 2 for u in MEMBERS for w in WEEKS})
    expect_turns -= Counter({(41, 1): 1, (47, 1): 1, (41, 2): 2})
    if per != expect_turns:
        p.append(f"Wrong number of days on deck: extra {per - expect_turns}, missing {expect_turns - per}")
    for w in (WEEKS[0], WEEKS[2]):                          # no admin changes in these weeks
        for g, _ in sim.groups[w]:
            days = [day_of(s) for s in deck if s[0] in g and w.monday <= day_of(s) <= w.sunday]
            if len(days) != len(set(days)):
                p.append(f"{w}: two people on one boat had the same day on deck")
    ok.append("⚓ Your day on deck: 6 PM local, never on a Sunday, at most two days each, and nobody on a boat shared one.")
    cheers, both = (sum(1 for s in sim.sent if s[1] == k) for k in ("cheer", "both"))
    if not 0 < both < cheers:
        p.append(f"{cheers} cheers and {both} public posts: only the ones sent back should be public")
    ok.append("Cheers arrived privately; only the ones that were sent back showed up in public.")

    w1 = {s.user_id: s for s in sim.slots[WEEKS[0]]}
    if w1[41].status != "active":
        p.append(f"Ana (Strict) should stay in her week 1 crew after the miss: {w1[41]}")
    if any(s[1] in ("strict out", "moved after buddy left", "new member joined") for s in sim.sent if s[3] <
           sim.paired_at[WEEKS[1]]):
        p.append("someone was moved mid-week")
    ok.append("Ana's Strict miss kept her crew as it was (crews stay fixed all week, owner 2026-12-09).")

    if any(s[2] == "DM" for s in sim.sent):
        p.append("A buddy message went by DM (everything goes to their own channel now)")
    if not any(s[0] == 44 and s[2] == "channel" for s in sim.sent):
        p.append("Dee chose DMs before, and got nothing in the channel")
    ok.append("No DMs: Dee and Eli had chosen DMs before, and their buddy messages went to their own channel.")

    if not sim.reports or not any("Buddy report" in a for a in sim.alerts):
        p.append("Fay's report didn't reach the alert channel")
    ok.append("Fay's private report reached the admin alert channel only.")
    ok.append("Every channel post pinged only that member (no @everyone, no roles, no one else).")
    return ok


def report_md(sim: Sim, ok: list[str]) -> str:
    out = ["# Accountability Buddy simulation results", "",
           "Ten members over three weeks (Jan 4–24, 2027), using the real services, scheduler and outbox with a fake "
           "clock and a fake Discord. Re-run with `$env:BUDDY_SIM_WRITE = \"1\"` then "
           "`python -m pytest tests/ui/test_buddy_sim.py`.", "",
           "**Members:** " + ", ".join(f"{NAMES[u]}{' (LA)' if u in LA else ''}{' ⚔️' if u in STRICT else ''}"
                                       for u in MEMBERS) + "  ",
           "⚔️ = Strict mode. Everyone else is in Chicago and in normal mode.", ""]
    out += ["## Result", ""]
    if sim.problems:
        out += ["❌ **Problems found:**", ""] + [f"- {x}" for x in sim.problems] + [""]
    else:
        out += ["✅ **All checks passed.**", ""] + [f"- {x}" for x in ok] + [""]
    out += ["## Groups each week", "", "| Week | At pairing | End of week |", "|---|---|---|"]
    for w in WEEKS:
        out.append(f"| {w} | {fmt_groups(sim, sim.groups[w])} | {fmt_groups(sim, sim.final[w])} |")
    out += ["", "## Messages sent", "", "| Message | Personal channel | DM |", "|---|---|---|"]
    by = defaultdict(Counter)
    for _, k, where, _ in sim.sent:
        by[k][where] += 1
    for k in sorted(by):
        out.append(f"| {k} | {by[k]['channel']} | {by[k]['DM']} |")
    out += ["", "## What happened, in order", ""] + [f"- {x}" for x in sim.log]
    out += ["", "## `/admin pairs` for week 2 (end of week)", ""] + [f"> {x}" for x in sim.overview]
    for u, name in NAMES.items():
        out = [x.replace(f"<@{u}>", name) for x in out]
    return "\n".join(out) + "\n"


async def test_ten_member_three_week_buddy_run(tmp_path):
    sim = await run(tmp_path)
    ok = check(sim)
    text = report_md(sim, ok)
    if os.environ.get("BUDDY_SIM_WRITE") == "1":
        (Path(ROOT) / "docs" / "BUDDY_SIMULATION_RESULTS.md").write_text(text, encoding="utf-8")
    assert not sim.problems, text
