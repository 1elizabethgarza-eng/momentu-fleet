"""Accountability buddies end to end: scheduler worker + router with a fake Discord transport (no network)."""

from datetime import UTC, datetime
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
from momentum_fleet.services.admin_svc import AdminService
from momentum_fleet.services.member_svc import MemberService
from momentum_fleet.texts import buddies as txt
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
    async def send(self, content=None, *, embed=None, embeds=None, view=None, allowed_mentions=None, silent=False):
        m = await super().send(content, embed=embed, embeds=embeds, view=view, allowed_mentions=allowed_mentions,
                               silent=silent)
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
    for u in (A, B, C, D):
        (buddy,) = await bot.repos.buddies.buddies_of(GUILD, W1, u)
        msg = last_msg(bot, u)
        ch = (await bot.repos.members.get(GUILD, buddy)).personal_channel_id
        assert msg.content == (f"<@{u}> " + txt.PAIRED.format(buddies=f"<@{buddy}>") + "\n"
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
        assert "Welcome aboard! This week you're rowing with" in last_msg(b, trio.members[0]).content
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


async def test_sunday_thanks_with_note(bot):
    await tick_at(bot, chi(2027, 1, 4, 13))
    (buddy,) = await bot.repos.buddies.buddies_of(GUILD, W1, A)
    await tick_at(bot, chi(2027, 1, 10, 17))
    assert txt.THANKS_PROMPT.split("{")[0] in last_msg(bot, A).content
    assert ids(last_msg(bot, A).view) == [f"mf:bd:ty:{W1}:{A}", f"mf:msg:skip:{A}"]
    i = await press(bot, f"mf:bd:ty:{W1}:{A}", A, ephemeral=False)
    assert i.response.calls[0][0] == "modal"
    i = await press(bot, f"mf:bd:tym:{W1}:{A}", A, modal=True, fields={"note": "Thanks for pushing me on gym days!"})
    assert "Thanks sent" in i.last()
    got = last_msg(bot, buddy).content
    assert f"🙏 <@{A}> says thanks for this week!" in got and "> Thanks for pushing me on gym days!" in got
    i = await press(bot, f"mf:bd:tym:{W1}:{A}", A, modal=True, fields={"note": ""})
    assert "already thanked" in i.last()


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


async def test_hump_day_hype_on_wednesday_then_gone(bot):
    """Owner 2026-12-15: Wednesday 6 PM, the member writes their own message to their boat; the reminder deletes
    itself once sent (or Thursday 9 PM). What the boat receives has no buttons."""
    await tick_at(bot, chi(2027, 1, 4, 13))
    (buddy,) = await bot.repos.buddies.buddies_of(GUILD, W1, A)
    await tick_at(bot, chi(2027, 1, 6, 17, 59))
    assert not any("Hump Day Hype" in t for t in channel_texts(bot, A))
    await tick_at(bot, chi(2027, 1, 6, 18))
    [hh] = [m for m in text_msgs(bot, A) if "Hump Day Hype" in m.content]
    assert ids(hh.view) == [f"mf:bd:hh:{W1}:{A}", f"mf:msg:skip:{A}"] and hh.silent
    assert all(b.style.name == "secondary" for b in hh.view.children)   # gray, not purple
    i = await press(bot, f"mf:bd:hh:{W1}:{A}", buddy)
    assert i.last() == txt.NOT_YOURS
    i = await press(bot, f"mf:bd:hh:{W1}:{A}", A)
    assert i.response.calls[0][0] == "modal"
    i = await press(bot, f"mf:bd:hhm:{W1}:{A}", A, modal=True, fields={"note": "You've got this, halfway there!"})
    assert txt.HYPE_SENT.format(buddies=f"<@{buddy}>") in i.last()
    assert txt.HYPE_RECEIVED.format(sender=f"<@{A}>", note="You've got this, halfway there!") in last_msg(bot, buddy).content
    assert not last_msg(bot, buddy).view
    assert not any("Hump Day Hype!" in t for t in channel_texts(bot, A))     # the reminder did its job
    await tick_at(bot, chi(2027, 1, 7, 20, 59))                               # one per week, even on Thursday
    i = await press(bot, f"mf:bd:hhm:{W1}:{A}", A, modal=True, fields={"note": "Again"})
    assert txt.HYPE_ALREADY in i.last()
    # B never answered: still there until Thursday 9 PM
    assert any("Hump Day Hype!" in t for t in channel_texts(bot, buddy))
    await tick_at(bot, chi(2027, 1, 7, 21))
    assert not any("Hump Day Hype!" in t for t in channel_texts(bot, buddy))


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
        assert txt.REVIEW_BUDDY_LINE in i.last() and "Big why: _not set_" in i.last()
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
