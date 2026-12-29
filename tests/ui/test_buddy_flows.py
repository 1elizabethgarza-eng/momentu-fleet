"""Accountability buddies end to end: scheduler worker + router with a fake Discord transport (no network)."""

import dataclasses
from datetime import UTC, date, datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import discord
import pytest
from test_flows import GUILD, ROOT, FakeChannel, FakeInteraction, ids

from momentum_fleet.bot import MomentumBot
from momentum_fleet.clock import FakeClock
from momentum_fleet.config import AppConfig
from momentum_fleet.db.connection import Database
from momentum_fleet.db.repos import Repos
from momentum_fleet.db.repos.guilds import GuildSettings
from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.domain.enrollment import EnrollmentStatus, Mode
from momentum_fleet.domain.goals import WEEKDAYS, flexible, habit
from momentum_fleet.render import layout
from momentum_fleet.services.admin_svc import AdminService
from momentum_fleet.services.member_svc import MemberService
from momentum_fleet.texts import buddies as txt
from momentum_fleet.ui import as_member
from momentum_fleet.ui.router import dispatch

W1 = WeekId(2027, 1)
MON = W1.monday
SUN_9AM = datetime(2027, 1, 3, 15, 0, tzinfo=UTC)
ALERT, STATUS = 990, 700
A, B, C, D, E = 41, 42, 43, 44, 45      # E is in Los Angeles
OWNER = 1


def chi(y, m, d, hh, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=ZoneInfo("America/Chicago")).astimezone(UTC)


class MentionChannel(FakeChannel):
    async def send(self, content=None, *, embed=None, embeds=None, view=None, allowed_mentions=None, silent=False,
                   files=None):
        m = await super().send(content, embed=embed, embeds=embeds, view=view, allowed_mentions=allowed_mentions,
                               silent=silent, files=files)
        m.allowed_mentions = allowed_mentions
        return m


class FakeUser:
    def __init__(self, uid, closed=False):
        self.id, self.dms, self.closed = uid, [], closed

    async def send(self, content=None, *, view=None, allowed_mentions=None):
        if self.closed:
            raise discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Cannot send messages")
        msg = SimpleNamespace(id=70_000 + len(self.dms), content=content, view=view)
        self.dms.append(msg)
        return msg


async def make_bot(tmp_path, dry_run=False, users=(A, B, C, D)) -> MomentumBot:
    cfg = AppConfig("unused", "test", tmp_path / "buddy.sqlite3", dry_run,
                    GuildSettings(GUILD, channels={"daily_status": STATUS}, alert_channel_id=ALERT),
                    themes_path=ROOT / "themes.toml")
    b = MomentumBot(cfg, FakeClock(SUN_9AM))
    b.db = await Database.open(cfg.db_path)
    b.repos = Repos.of(b.db)
    b.members_svc, b.admin_svc = MemberService(b.repos), AdminService(b.repos)
    await b.repos.guilds.ensure_seeded(cfg.guild, SUN_9AM)
    b.wire_services()
    b.register_ui()
    b.channels = {ALERT: FakeChannel(ALERT, "alerts"), STATUS: FakeChannel(STATUS, "status")}
    b.fake_users = {}
    for u in (A, B, C, D, E):
        b.channels[500 + u] = MentionChannel(500 + u, f"goals-{u}")
        b.fake_users[u] = FakeUser(u)
        zone = "America/Los_Angeles" if u == E else "America/Chicago"
        await b.repos.members.set_prefs(GUILD, u, zone, Mode.HONOR, WeekId(2026, 53), SUN_9AM)
        await b.repos.members.bind_channel(GUILD, u, 500 + u, SUN_9AM)
    b.get_channel = b.channels.get
    b.get_user = b.fake_users.get
    for u in users:
        await join(b, u, strict=u in getattr(b, "strict_users", ()))
    return b


async def join(bot, user, strict=False, now=SUN_9AM):
    svc = bot.setup_svc
    ctx = await svc.context(GUILD, user, now)
    draft = await svc.start_fresh(ctx, now)
    draft = await svc.add_goal(ctx, draft, habit("", f"Gym {user}", WEEKDAYS), now)
    draft = await svc.add_goal(ctx, draft, flexible("", "Read", 3), now)
    draft = await svc.set_strict(ctx, draft, strict, now)
    return await svc.confirm(ctx, draft, now)


@pytest.fixture
async def bot(tmp_path):
    b = await make_bot(tmp_path)
    yield b
    await b.db.close()


async def tick_at(bot, when):
    bot.clock.set(when)
    await bot.worker.tick()


def text_msgs(bot, uid):
    """Messages in the member's personal channel, without the tracker (an embed with no text)."""
    return [m for m in bot.channels[500 + uid].messages.values() if m.content]


def channel_texts(bot, uid):
    return [m.content for m in text_msgs(bot, uid)]


def last_msg(bot, uid):
    return text_msgs(bot, uid)[-1]


async def press(bot, custom_id, user, **kw):
    i = FakeInteraction(custom_id, user=user, **kw)
    assert await dispatch(bot, i)
    return i


async def group_of(bot, uid, week=W1):
    return sorted([uid, *await bot.repos.buddies.buddies_of(GUILD, week, uid)])


async def report(bot, uid, d, at):
    e = await bot.repos.enrollments.for_member_week(GUILD, uid, W1)
    await bot.repos.checkins.publish(enrollment_id=e.id, local_date=d, required=True, submitted_at=at,
                                     on_time=True, entries=[], goal_ids={})


# ------------------------------------------------------------------ pairing


async def test_monday_pairing_after_registration_closes_and_messages_in_personal_channel(bot):
    await tick_at(bot, chi(2027, 1, 4, 12, 59))
    assert not await bot.repos.buddies.is_paired(GUILD, W1)
    await tick_at(bot, chi(2027, 1, 4, 13, 0))
    groups = await bot.repos.buddies.groups(GUILD, W1)
    assert sorted(len(g.members) for g in groups) == [2, 2]
    days = {u: "Monday and Thursday" if d == (0, 3) else "Tuesday and Friday" for u, d in (await on_deck(bot)).items()}
    for u in (A, B, C, D):
        (buddy,) = await bot.repos.buddies.buddies_of(GUILD, W1, u)
        msg = last_msg(bot, u)
        ch = (await bot.repos.members.get(GUILD, buddy)).personal_channel_id
        assert msg.content == (f"<@{u}> " + txt.PAIRED.format(buddies=f"<@{buddy}>", days=days[u]) + "\n"
                               + txt.PAIRED_HINT.format(channels=f"<#{ch}>"))
        assert msg.silent and msg.allowed_mentions.users[0].id == u          # only the member, no sound
        assert ids(msg.view) == [f"mf:msg:skip:{u}"]          # only the private Skip that hides it (owner 12-14)
        boat = await bot.buddy_svc.boat_text(W1, u)                          # goals and big why: ⛵ My Boat
        assert f"Gym {buddy}" in boat and "Read" in boat
    await tick_at(bot, chi(2027, 1, 4, 14))
    assert len(channel_texts(bot, A)) == 1                     # never twice


async def test_odd_count_makes_a_trio_and_late_zone_delays_pairing(tmp_path):
    b = await make_bot(tmp_path, users=(A, B, C, D, E))
    try:
        await tick_at(b, chi(2027, 1, 4, 13, 30))
        assert not await b.repos.buddies.is_paired(GUILD, W1)    # still 11:30 AM in Los Angeles
        await tick_at(b, chi(2027, 1, 4, 15, 0))
        sizes = sorted(len(g.members) for g in await b.repos.buddies.groups(GUILD, W1))
        assert sizes == [2, 3]
        trio = next(g for g in await b.repos.buddies.groups(GUILD, W1) if len(g.members) == 3)
        assert "Welcome aboard!** This week you're rowing with" in last_msg(b, trio.members[0]).content
        assert " and " in last_msg(b, trio.members[0]).content
    finally:
        await b.db.close()


async def test_buddies_off_means_no_pairing(bot):
    await bot.admin_svc.set_setting(GUILD, OWNER, "buddies_enabled", "off", SUN_9AM)
    await tick_at(bot, chi(2027, 1, 4, 13))
    assert not await bot.repos.buddies.is_paired(GUILD, W1)


async def test_buddies_are_not_optional(bot):
    """Owner 2026-12-09: everyone who joined on time gets a buddy; old Opt out buttons just explain that."""
    i = await press(bot, f"mf:bd:out:{A}", A, ephemeral=False)
    assert "everyone gets one" in i.last()
    await bot.buddy_svc.update(A, bot.clock.now(), opted_out=True)      # an opt-out saved before the change
    await tick_at(bot, chi(2027, 1, 4, 13))
    assert await bot.repos.buddies.slot(GUILD, W1, A) is not None     # still paired
    assert not any("Opt out" in label for label, _ in bot.buddy_svc.member_buttons(W1, A))


# ------------------------------------------------------------------ cheers, DMs, thanks, reports


async def test_cheer_button_reaches_buddy_once_per_kind_per_day_and_only_owner_can_press(bot):
    await tick_at(bot, chi(2027, 1, 4, 13))
    (buddy,) = await bot.repos.buddies.buddies_of(GUILD, W1, A)
    i = await press(bot, f"mf:bd:ch:{W1}:{A}:cheer", A, ephemeral=False)
    assert i.response.calls[0][1]["ephemeral"] and f"Sent 🎉 to <@{buddy}>" in i.last()
    assert f"🎉 <@{A}> is cheering you on!" in last_msg(bot, buddy).content
    i = await press(bot, f"mf:bd:ch:{W1}:{A}:cheer", A, ephemeral=False)
    assert "already sent that one today" in i.last()
    i = await press(bot, f"mf:bd:ch:{W1}:{A}:five", buddy, ephemeral=False)
    assert i.last() == txt.NOT_YOURS


async def test_no_dms_even_for_members_who_chose_them_before(bot):
    """Owner 2026-12-12: everything goes to the member's own channel, quietly."""
    await bot.buddy_svc.update(A, SUN_9AM, delivery="dm")
    await tick_at(bot, chi(2027, 1, 4, 13))
    assert bot.fake_users[A].dms == [] and len(channel_texts(bot, A)) == 1
    assert "✉️" not in "\n".join(await bot.buddy_svc.overview(W1))


async def test_report_is_private_and_reaches_admins_only(bot):
    await tick_at(bot, chi(2027, 1, 4, 13))
    (buddy,) = await bot.repos.buddies.buddies_of(GUILD, W1, A)
    before = len(channel_texts(bot, buddy))
    i = await press(bot, f"mf:bd:repm:{W1}:{A}", A, modal=True, fields={"note": "Not a good match"})
    assert i.response.calls[0][1]["ephemeral"] and "Only admins see this" in i.last()
    (alert,) = bot.channels[ALERT].messages.values()
    assert f"From <@{A}> about <@{buddy}>" in alert.content and "Not a good match" in alert.content
    assert len(channel_texts(bot, buddy)) == before          # the buddy is never told
    rid = (await bot.repos.buddies.reports(GUILD))[0].id
    i = await press(bot, f"mf:bd:ablk:{rid}", OWNER)
    assert "won't be paired again" in i.last()
    assert frozenset((A, buddy)) in await bot.repos.buddies.blocks(GUILD)
    i = await press(bot, f"mf:bd:ablk:{rid}", B)
    assert "Only Momentum Crew admins" in i.last()


# ------------------------------------------------------------------ misses, strict, halfway check


def deck_msgs(bot, uid):
    return [m for m in text_msgs(bot, uid) if "Your day on deck!" in m.content]


async def on_deck(bot, week=W1):
    """Each member's two weekdays."""
    return {u: d for g in await bot.repos.buddies.groups(GUILD, week)
            for u, d in (await bot.buddy_svc.turns(week, g.members)).items()}


async def test_each_boat_mate_gets_their_own_two_days(tmp_path):
    """Owner 2026-12-28: Mon+Thu, Tue+Fri, Wed+Sat at 6 PM, only for that person; Sunday is free."""
    b = await make_bot(tmp_path, users=(A, B, C))
    try:
        got = {A: [], B: [], C: []}
        for day in range(7):
            await tick_at(b, chi(2027, 1, 4 + day, 13 if day == 0 else 17, 59))
            before = {u: {m.id for m in deck_msgs(b, u)} for u in got}
            await tick_at(b, chi(2027, 1, 4 + day, 18))
            await tick_at(b, chi(2027, 1, 4 + day, 18, 5))                   # never twice
            for u in got:
                new = [m for m in deck_msgs(b, u) if m.id not in before[u]]
                assert len(new) <= 1
                got[u] += [day] * len(new)
                for m in new:
                    assert ("Happy Hump Day!" in m.content) == (day == 2)
                    assert not m.silent and all(x.style.name == "secondary" for x in m.view.children)
                    assert ids(m.view) == [*(f"mf:bd:dk:{W1}:{u}:{day}:{k}" for k in ("five", "row", "fist")),
                                           f"mf:bd:nt:{W1}:{u}:{day}", f"mf:msg:skip:{u}"]
                    for mate in {A, B, C} - {u}:                             # names open their channels
                        assert f"(https://discord.com/channels/{GUILD}/{500 + mate})" in m.content
                await report(b, u, date(2027, 1, 4 + day), b.clock.now())
        assert sorted(got.values()) == [[0, 3], [1, 4], [2, 5]]
        await tick_at(b, chi(2027, 1, 10, 21))
        assert not any(deck_msgs(b, u) for u in got)                         # unused ones cleared themselves
        saturday = next(u for u in got if got[u] == [2, 5])
        assert (await b.buddy_svc.turns(W1.next(), (A, B, C)))[saturday] == (0, 3)   # not Saturday twice in a row
    finally:
        await b.db.close()


async def test_high_five_is_private_until_it_is_sent_back(bot):
    await tick_at(bot, chi(2027, 1, 4, 13))
    first = next(u for u, d in (await on_deck(bot)).items() if d == (0, 3))
    (mate,) = await bot.repos.buddies.buddies_of(GUILD, W1, first)
    five = f"mf:bd:dk:{W1}:{first}:0:five"
    assert (await press(bot, five, first)).last() == txt.NOT_TODAY            # before 6 PM
    await tick_at(bot, chi(2027, 1, 4, 18))
    assert (await press(bot, five, mate)).last() == txt.NOT_YOURS
    assert not deck_msgs(bot, mate)
    assert (await press(bot, f"mf:bd:dk:{W1}:{mate}:0:five", mate)).last() == txt.NOT_TODAY
    i = await press(bot, five, first, ephemeral=False)
    assert i.last() == txt.CHEERED.format(emoji="🙌", buddies=f"<@{mate}>")
    assert not deck_msgs(bot, first)                                         # the prompt did its job
    got = last_msg(bot, mate)
    assert got.content == (f"<@{mate}> 🙌 <@{first}> sent you a high five!\n"
                           + txt.BACK_HINT.format(channel=f"<#{500 + first}>"))
    back = f"mf:bd:bk:{W1}:{mate}:{first}:0"
    assert got.silent and ids(got.view) == [back, f"mf:msg:skip:{mate}"]
    assert not any("high-fived!" in t for u in (A, B, C, D) for t in channel_texts(bot, u))
    assert (await press(bot, five, first)).last() == txt.ALREADY
    assert (await press(bot, back, first)).last() == txt.NOT_YOURS
    i = await press(bot, back, mate)
    assert ids(i.response.calls[0][1]["view"]) == [f"mf:msg:skip:{mate}"]     # stays, without the answer button
    assert i.last() == txt.SENT_BACK.format(emoji="🙌", channel=f"<#{500 + first}>") and i.followups[0]["ephemeral"]
    both = last_msg(bot, first)
    assert both.content == f"🙌 <@{first}> and <@{mate}> **high-fived!** Same boat. Same crew."
    assert both.silent and not both.view and [u.id for u in both.allowed_mentions.users] == [first]
    assert not any("high-fived!" in t for t in channel_texts(bot, mate))      # one post, in the first sender's channel
    n = len(channel_texts(bot, first))
    assert (await press(bot, back, mate)).last() == txt.ALREADY_BACK
    assert (await press(bot, f"mf:bd:bk:{W1}:{first}:{mate}:0", first)).last() == txt.NOT_PAIRED    # nothing was sent
    assert len(channel_texts(bot, first)) == n


async def test_a_turn_never_arrives_late_at_night(bot):
    """It makes a sound: after an outage, a turn past 9 PM is skipped, and the next one comes on its day."""
    await tick_at(bot, chi(2027, 1, 4, 13))
    one, two = [u for u, d in (await on_deck(bot)).items() if d == (0, 3)]
    for when in (chi(2027, 1, 4, 21), chi(2027, 1, 5, 3), chi(2027, 1, 5, 17)):
        await tick_at(bot, when)
        assert not deck_msgs(bot, one) and not deck_msgs(bot, two)
    for d in (4, 5, 6, 7):
        await report(bot, one, date(2027, 1, d), chi(2027, 1, d, 23))
    await tick_at(bot, chi(2027, 1, 7, 20, 59))
    assert deck_msgs(bot, one)


async def test_known_names_are_bold_once(bot, monkeypatch):
    await tick_at(bot, chi(2027, 1, 4, 13))
    first = next(u for u, d in (await on_deck(bot)).items() if d == (0, 3))
    (mate,) = await bot.repos.buddies.buddies_of(GUILD, W1, first)
    await tick_at(bot, chi(2027, 1, 4, 18))
    monkeypatch.setitem(layout.NAMES, first, "Liz")
    monkeypatch.setitem(layout.NAMES, mate, "Sue-J")
    await press(bot, f"mf:bd:dk:{W1}:{first}:0:five", first)
    assert "🙌 **Liz** sent you a high five!" in last_msg(bot, mate).content
    await press(bot, f"mf:bd:bk:{W1}:{mate}:{first}:0", mate)
    assert last_msg(bot, first).content == "🙌 **Liz** and **Sue-J** **high-fived!** Same boat. Same crew."


async def test_too_late_to_cheer_or_send_back(bot):
    await tick_at(bot, chi(2027, 1, 4, 13))
    turn = {d: [u for u, x in (await on_deck(bot)).items() if x == d] for d in ((0, 3), (1, 4))}
    one, two = turn[(0, 3)]                                                   # two boats: both on Monday
    (mate,) = await bot.repos.buddies.buddies_of(GUILD, W1, one)
    await tick_at(bot, chi(2027, 1, 4, 18))
    await press(bot, f"mf:bd:dk:{W1}:{one}:0:fist", one)
    bot.clock.set(chi(2027, 1, 5, 21))
    assert (await press(bot, f"mf:bd:dk:{W1}:{two}:0:row", two)).last() == txt.TURN_OVER
    assert mate in turn[(1, 4)]
    bot.clock.set(chi(2027, 1, 11, 12))                                       # Monday noon after the week
    n = len(channel_texts(bot, one))
    assert (await press(bot, f"mf:bd:bk:{W1}:{mate}:{one}:0", mate)).last() == txt.WEEK_OVER
    assert len(channel_texts(bot, one)) == n


async def test_notes_are_public_in_the_boat_mates_channel(tmp_path, monkeypatch):
    """Owner 2026-12-28: with the writer's own name and picture, and the box says everyone can see it."""
    from test_checkin_post import HookChannel
    b = await make_bot(tmp_path, users=(A, B, C))
    monkeypatch.setattr(as_member, "_hooks", {})
    plain_send = FakeChannel.send

    async def send(self, content=None, **kw):                                # remember who may be tagged
        msg = await plain_send(self, content, **kw)
        msg.allowed_mentions = kw.get("allowed_mentions")
        return msg
    monkeypatch.setattr(FakeChannel, "send", send)
    try:
        await tick_at(b, chi(2027, 1, 4, 13))
        me = next(u for u, d in (await on_deck(b)).items() if d == (0, 3))
        x, y = sorted({A, B, C} - {me})
        await tick_at(b, chi(2027, 1, 4, 18))
        [prompt] = deck_msgs(b, me)
        assert "where everyone can see it" in prompt.content
        monkeypatch.setitem(layout.NAMES, me, "Me")
        monkeypatch.setitem(layout.AVATARS, me, "https://cdn/me.png")
        b.cfg = dataclasses.replace(b.cfg, checkins_as_member=True)
        b.channels[500 + x], b.channels[500 + y] = HookChannel(500 + x, "x"), HookChannel(500 + y, "y", allowed=False)
        i = await press(b, f"mf:bd:nt:{W1}:{me}:0", me)
        modal = i.response.calls[0][1]["modal"]
        assert "everyone can see it" in modal.title
        assert [t.custom_id for t in modal.children] == [f"note{x}", f"note{y}"]
        assert not any(t.required for t in modal.children) and all(t.label.endswith("'s channel") for t in modal.children)
        submit = f"mf:bd:ntm:{W1}:{me}:0"
        i = await press(b, submit, me, modal=True, fields={f"note{x}": " ", f"note{y}": ""})
        assert i.last() == txt.NOTE_EMPTY
        i = await press(b, submit, me, modal=True, fields={f"note{x}": "Go\n@everyone!", f"note{y}": "", "note999": "x"})
        assert i.last() == txt.NOTED.format(channels=f"<#{500 + x}>") and deck_msgs(b, me)     # y still waits: it stays
        [note] = b.channels[500 + x].messages.values()
        assert (note.username, note.avatar_url) == ("Me", "https://cdn/me.png")
        assert note.content == f"✍️ <@{x}> Go @everyone!" and not note.view and note.silent
        m = note.allowed_mentions
        assert [u.id for u in m.users] == [x] and not m.everyone and not m.roles
        drop = f"mf:bd:nd:{W1}:{me}:0:{x}"
        assert ids(i.response.calls[0][1]["view"]) == [drop]
        assert (await press(b, drop, x)).last() == txt.NOT_YOURS and note.id in b.channels[500 + x].messages
        assert (await press(b, drop, me)).last() == txt.NOTE_DELETED and not b.channels[500 + x].messages
        assert (await press(b, drop, me)).last() == txt.NOTE_GONE
        assert (await press(b, f"mf:bd:nd:{W1}:{me}:0:{y}", me)).last() == txt.NOTE_GONE         # nothing sent there
        i = await press(b, f"mf:bd:nt:{W1}:{me}:0", me)
        [box] = i.response.calls[0][1]["modal"].children
        assert box.custom_id == f"note{y}" and box.required
        await press(b, submit, me, modal=True, fields={f"note{y}": "Hi"})      # Discord refuses there: the bot posts it
        [note] = b.channels[500 + y].messages.values()
        assert note.content == f"✍️ **Me** wrote to <@{y}>:\n> Hi" and note.silent
        assert [u.id for u in note.allowed_mentions.users] == [y]
        assert (await press(b, f"mf:bd:nd:{W1}:{me}:0:{y}", me)).last() == txt.NOTE_DELETED
        assert not b.channels[500 + y].messages and not deck_msgs(b, me)
        assert (await press(b, submit, me, modal=True, fields={f"note{y}": "More"})).last() == txt.ALREADY
        assert (await press(b, f"mf:bd:bk:{W1}:{x}:{me}:0", x)).last() == txt.NOT_PAIRED       # a note has no "back"
    finally:
        await b.db.close()


async def test_a_note_to_one_and_a_cheer_to_the_other(tmp_path):
    b = await make_bot(tmp_path, users=(A, B, C))
    try:
        await tick_at(b, chi(2027, 1, 4, 13))
        me = next(u for u, d in (await on_deck(b)).items() if d == (0, 3))
        x, y = sorted({A, B, C} - {me})
        await tick_at(b, chi(2027, 1, 4, 18))
        await press(b, f"mf:bd:ntm:{W1}:{me}:0", me, modal=True, fields={f"note{x}": "Hi"})
        note = last_msg(b, x)
        await press(b, f"mf:bd:dk:{W1}:{me}:0:row", me)
        assert "wants to row with you" in last_msg(b, y).content and last_msg(b, x).id == note.id
        assert not deck_msgs(b, me)
        await press(b, f"mf:bd:bk:{W1}:{y}:{me}:0", y)
        assert last_msg(b, me).content == f"🚣 <@{me}> and <@{y}> **are rowing together!** Same boat. Same crew."
    finally:
        await b.db.close()


async def test_no_turn_when_out_or_on_a_pause(bot):
    await tick_at(bot, chi(2027, 1, 4, 13))
    out, paused = [u for u, d in (await on_deck(bot)).items() if d == (1, 4)]
    e = await bot.repos.enrollments.for_member_week(GUILD, out, W1)
    await bot.db.execute("UPDATE enrollment SET status = 'lost' WHERE id = ?", (e.id,))
    now = chi(2027, 1, 4, 14)
    pv = await bot.pause_svc.preview(paused, date(2027, 1, 5), date(2027, 1, 6), now)
    _, requests = await bot.pause_svc.confirm(paused, pv, now)
    for r in requests:
        await bot.pause_svc.decide(r, OWNER, "approve", now)
    await tick_at(bot, chi(2027, 1, 5, 18))
    assert not deck_msgs(bot, out) and not deck_msgs(bot, paused)
    for day in (4, 7):                                                        # still in the challenge
        await report(bot, paused, date(2027, 1, day), chi(2027, 1, day, 19))
    await tick_at(bot, chi(2027, 1, 8, 18))
    assert not deck_msgs(bot, out) and deck_msgs(bot, paused)                 # back from the pause on Friday


async def test_old_buttons_explain_the_change(bot):
    for button in ("ty", "hh"):
        assert (await press(bot, f"mf:bd:{button}:{W1}:{A}", A)).last() == txt.OLD_PROMPT


async def strict_bot(tmp_path, dry_run):
    b = await make_bot(tmp_path, dry_run=dry_run, users=())
    for u in (A, B):
        await join(b, u, strict=True)
    for u in (C, D):
        await join(b, u)
    await tick_at(b, chi(2027, 1, 4, 13))
    assert await group_of(b, A) == [A, B]
    return b


async def test_strict_miss_keeps_the_crew_as_it_is(tmp_path):
    """Owner 2026-12-09: crews stay fixed all week in both modes; the one who lost shows 🛟 on the crew's cards."""
    b = await strict_bot(tmp_path, dry_run=False)
    try:
        assert txt.PAIRED_STRICT in last_msg(b, A).content
        for u in (B, C, D):
            await report(b, u, MON, chi(2027, 1, 4, 20))
        await tick_at(b, chi(2027, 1, 5, 0, 5))                 # A (Strict) missed Monday: challenge lost
        assert (await b.repos.enrollments.for_member_week(GUILD, A, W1)).status == EnrollmentStatus.LOST
        await tick_at(b, chi(2027, 1, 5, 9))
        assert (await b.repos.buddies.slot(GUILD, W1, A)).status == "active"
        assert await group_of(b, B) == [A, B]                  # nobody moved
        assert not any("Your buddy is out" in t for t in channel_texts(b, B))
        # Owner 2026-12-19: only the boat-mate is asked, once, to say hi
        hello = {u: [t for t in channel_texts(b, u) if "A quick hello" in t] for u in (A, B, C, D)}
        assert len(hello[B]) == 1 and f"<@{A}>" in hello[B][0] and "<#" in hello[B][0]
        assert hello[A] == hello[C] == hello[D] == []
        await tick_at(b, chi(2027, 1, 6, 9))
        assert sum("A quick hello" in t for t in channel_texts(b, B)) == 1
    finally:
        await b.db.close()


async def test_strict_miss_in_dry_run_is_only_logged(tmp_path):
    b = await strict_bot(tmp_path, dry_run=True)
    try:
        await tick_at(b, chi(2027, 1, 5, 0, 5))
        assert (await b.repos.buddies.slot(GUILD, W1, A)).status == "active"
        assert await group_of(b, A) == [A, B]
    finally:
        await b.db.close()


async def test_my_boat_shows_their_goals_and_big_why_privately(bot):
    await bot.buddy_svc.update(A, SUN_9AM, big_why="More fun, vacation time and family time")
    i = await press(bot, f"mf:bd:boat:{W1}:{B}", B)
    assert i.last() == txt.NO_BOAT                                           # not paired yet
    await tick_at(bot, chi(2027, 1, 4, 13))
    (buddy,) = await bot.repos.buddies.buddies_of(GUILD, W1, A)
    i = await press(bot, f"mf:bd:boat:{W1}:{buddy}", buddy)
    assert i.response.calls[0][1]["ephemeral"]
    assert "More fun, vacation time and family time" in i.last() and f"Gym {A}" in i.last()
    i = await press(bot, f"mf:bd:boat:{W1}:{buddy}", A)
    assert i.last() == txt.NOT_YOURS


# ------------------------------------------------------------------ admin tools


async def test_admin_swap_with_preview_and_messages(bot):
    await tick_at(bot, chi(2027, 1, 4, 13))
    (a_buddy,) = await bot.repos.buddies.buddies_of(GUILD, W1, A)
    other = next(u for u in (B, C, D) if u != a_buddy)
    plan = await bot.buddy_svc.plan_change("swap", W1, OWNER, A, other)
    assert "Swap" in plan.lines[0]
    assert await group_of(bot, A) == sorted([A, a_buddy])        # preview changes nothing
    i = await press(bot, f"mf:bd:acf:swap:{W1}:{A}:{other}", OWNER)
    assert "Done" in i.last()
    assert other in await group_of(bot, a_buddy)
    assert "Your buddy for this week has changed" in last_msg(bot, A).content
    assert "pairs-swap" not in last_msg(bot, A).content and f"<@{OWNER}>" not in last_msg(bot, A).content
    (new_buddy,) = await bot.repos.buddies.buddies_of(GUILD, W1, A)
    with pytest.raises(Exception, match="already in the same group"):
        await bot.buddy_svc.plan_change("swap", W1, OWNER, A, new_buddy)


async def test_admin_move_makes_trio_and_rehomes_the_one_left(bot):
    await tick_at(bot, chi(2027, 1, 4, 13))
    (a_buddy,) = await bot.repos.buddies.buddies_of(GUILD, W1, A)
    target = next(u for u in (B, C, D) if u != a_buddy)
    plan = await bot.buddy_svc.plan_change("move", W1, OWNER, A, target)
    assert any("left alone" in x for x in plan.lines)
    await bot.buddy_svc.apply_change(plan, chi(2027, 1, 4, 14))
    assert A in await group_of(bot, target) and len(await group_of(bot, target)) == 3     # now a trio
    assert await group_of(bot, a_buddy) == [a_buddy]          # the trio is full: they finish the week solo
    assert (await bot.repos.buddies.slot(GUILD, W1, a_buddy)).status == "active"
    await tick_at(bot, chi(2027, 1, 4, 14, 1))
    assert txt.NOW_SOLO in last_msg(bot, a_buddy).content
    got = last_msg(bot, target).content
    assert "Your buddy for this week has changed" in got and f"<@{A}>" in got


async def test_admin_pairs_overview_and_run_now(tmp_path):
    b = await make_bot(tmp_path)
    try:
        b.clock.set(chi(2027, 1, 4, 10))
        assert "not paired yet" in (await b.buddy_svc.overview(W1))[0]
        i = await press(b, f"mf:bd:arun:{W1}", OWNER)
        assert "Paired" in i.last() and await b.repos.buddies.is_paired(GUILD, W1)
        assert all(channel_texts(b, u) for u in (A, B, C, D))
        i = await press(b, f"mf:bd:arun:{W1}", OWNER)
        assert "already paired" in i.last()
    finally:
        await b.db.close()


# ------------------------------------------------------------------ settings, setup review, privacy


async def test_setup_review_shows_buddy_line_and_big_why_round_trip(tmp_path):
    b = await make_bot(tmp_path, users=())
    try:
        svc = b.setup_svc
        ctx = await svc.context(GUILD, A, SUN_9AM)
        draft = await svc.start_fresh(ctx, SUN_9AM)
        await svc.add_goal(ctx, draft, habit("", "Gym", WEEKDAYS), SUN_9AM)
        i = await press(b, "mf:su:review", A)
        assert "Big why" not in i.last() and "mf:bd:why:su" in ids(i.view())      # the button says it
        assert "mf:bd:why:su" in ids(i.view())
        i = await press(b, "mf:bd:why:su", A)
        assert i.response.calls[0][0] == "modal"
        i = await press(b, "mf:bd:whym:su", A, modal=True, fields={"why": "  More joy  in my life "})
        assert "Big why: *More joy in my life*" in i.last()      # back on the review screen
        assert (await b.repos.buddies.profile(GUILD, A)).big_why == "More joy in my life"
    finally:
        await b.db.close()


async def test_get_started_skips_the_old_buddy_delivery_step(bot):
    await bot.repos.db.execute_rowcount("DELETE FROM member_prefs_history WHERE user_id = ?", (E,))
    i = await press(bot, "mf:gs:mode:honor:America/Chicago", E)
    assert "You're set up" in i.last() and "Where should buddy messages go?" not in i.last()


async def test_privacy_export_and_deletion_cover_buddy_data(bot):
    await bot.buddy_svc.update(A, SUN_9AM, big_why="Family")
    await tick_at(bot, chi(2027, 1, 4, 13))
    data = await bot.privacy_svc.export(A, chi(2027, 1, 4, 14))
    assert data["buddy_settings"][0]["big_why"] == "Family" and data["buddy_weeks"][0]["iso_week"] == str(W1)
    rid = await bot.privacy_svc.request_deletion(A, chi(2027, 1, 4, 14))
    await bot.privacy_svc.decide(rid, "delete", OWNER, chi(2027, 1, 4, 15))
    assert await bot.repos.buddies.slot(GUILD, W1, A) is None
    assert (await bot.repos.buddies.profile(GUILD, A)).big_why == ""


async def test_buddy_settings_command_panel(bot):
    text, view = await __import__("momentum_fleet.ui.buddy_ui", fromlist=["settings_text"]).settings_text(bot, A)
    assert "Buddy settings" in text and ids(view) == ["mf:bd:why:set"]
    i = await press(bot, "mf:bd:dl:dm", A)                                  # an old button: just the settings
    assert "Buddy settings" in i.last()
