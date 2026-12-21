"""Quick goals in quick-goals: several per member, announced with a due-by time, then a tag asking if it's done."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from test_buddy_flows import MentionChannel
from test_flows import USER, FakeInteraction, ids
from test_phase3_flows import SUN_9AM, make_bot, posts, tick_at

from momentum_fleet.domain.reminders import MAX_PENDING, WhenError, parse_when
from momentum_fleet.texts import reminders as txt
from momentum_fleet.ui.reminder_ui import post_panel
from momentum_fleet.ui.router import dispatch

QUICK = 960
OTHER = 43
CHI = ZoneInfo("America/Chicago")
NOW = datetime(2027, 1, 4, 15, 0, tzinfo=UTC)          # Monday 9:00 AM Chicago


@pytest.mark.parametrize(("text", "minutes"), [
    ("45m", 45), ("45 min", 45), ("in 45 minutes", 45), ("90", 90), ("1h 30m", 90), ("1h30m", 90),
    ("2 hours", 120), ("1.5h", 90), ("1 hora", 60), ("3pm", 6 * 60), ("3:30 PM", 6 * 60 + 30), ("15:30", 6 * 60 + 30),
    ("at 10am", 60), ("8am", 23 * 60),                   # 8 AM already passed today: tomorrow
])
def test_parse_when(text, minutes):
    assert parse_when(text, NOW, CHI) == NOW + timedelta(minutes=minutes)


@pytest.mark.parametrize("text", ["", "soon", "25h", "0", "13pm", "3 bananas"])
def test_parse_when_rejects(text):
    with pytest.raises(WhenError):
        parse_when(text, NOW, CHI)


@pytest.fixture
async def bot(tmp_path):
    b = await make_bot(tmp_path, dry_run=True)
    b.channels[QUICK] = QuickChannel(QUICK, "quick-goals")
    yield b
    await b.db.close()


async def press(bot, custom_id, user=USER, **kw):
    i = FakeInteraction(custom_id, user=user, **kw)
    i.channel_id, i.channel = QUICK, bot.channels[QUICK]
    assert await dispatch(bot, i)
    return i


async def set_reminder(bot, when, what, user=USER):
    return await press(bot, "mf:rem:newm", user=user, modal=True, fields={"when": when, "what": what})


async def test_panel_set_several_announce_then_tag(bot):
    await post_panel(bot, bot.channels[QUICK])          # what /admin configure role:quick_goals does
    (panel,) = posts(bot, QUICK)
    assert panel.pinned and ids(panel.view) == ["mf:qg:new", "mf:qg:ping"]   # cards since 2026-12-08
    i = await press(bot, "mf:rem:new")
    assert i.response.calls[0][0] == "modal"

    i = await set_reminder(bot, "30m", "Finish my **workout**")
    assert "Goal set, due by" in i.last()
    await set_reminder(bot, "1h", "Read 20 pages")
    announce = posts(bot, QUICK)[1:]
    assert len(announce) == 2 and f"<@{USER}> committed to: **Finish my workout** · due by" in announce[0].content
    assert announce[0].allowed_mentions.users is False and announce[0].silent   # seen by all, buzzes nobody

    await tick_at(bot, SUN_9AM + timedelta(minutes=31))
    due = posts(bot, QUICK)[-1]
    assert f"<@{USER}> time's up for: **Finish my workout**! Did you complete it?" in due.content
    assert [u.id for u in due.allowed_mentions.users] == [USER]           # tags only that member
    yes, no, _again = ids(due.view)
    assert yes.startswith(f"mf:rem:yes:{USER}:") and no.startswith(f"mf:rem:no:{USER}:")
    await tick_at(bot, SUN_9AM + timedelta(minutes=32))
    assert len(posts(bot, QUICK)) == 4                                     # once only; the 1h one still waits

    i = await press(bot, yes, user=OTHER, ephemeral=False)
    assert i.last() == txt.NOT_YOURS                                       # only they can answer
    i = await press(bot, yes, ephemeral=False)
    kind, kw = i.response.calls[0]
    assert kind == "edit" and kw["view"] is None                           # the answer replaces the question
    assert kw["content"] == f"✅ <@{USER}> answered: done with **Finish my workout**."
    win = posts(bot, QUICK)[-1]                                            # the win is a NEW post
    assert win.content.startswith(f"🏆 <@{USER}> completed: **Finish my workout**!") and win.silent   # silent: 2026-12-08

    await tick_at(bot, SUN_9AM + timedelta(minutes=61))
    _, no2, _ = ids(posts(bot, QUICK)[-1].view)
    i = await press(bot, no2, ephemeral=False)
    assert i.response.calls[0][1]["content"] == f"⏳ <@{USER}> answered: not done with **Read 20 pages**."
    miss = posts(bot, QUICK)[-1]                                           # a NEW, normal post too
    assert miss.content.startswith(f"💪 <@{USER}> didn't finish **Read 20 pages** this time.") and miss.silent


async def test_new_time_for_the_same_goal(bot):
    await set_reminder(bot, "10m", "Finish report")
    await tick_at(bot, SUN_9AM + timedelta(minutes=11))
    *_, again = ids(posts(bot, QUICK)[-1].view)
    i = await press(bot, again, user=OTHER, ephemeral=False)
    assert i.last() == txt.NOT_YOURS
    i = await press(bot, again, ephemeral=False)
    kind, kw = i.response.calls[0]
    assert kind == "modal" and kw["modal"].custom_id == again.replace(":again:", ":agm:")
    i = await press(bot, kw["modal"].custom_id, modal=True, fields={"when": "30m"}, ephemeral=False)
    kind, kw = i.response.calls[0]
    assert kind == "edit" and kw["view"] is None and "set a new time for: **Finish report**" in kw["content"]
    assert "Goal set" in i.last()
    await tick_at(bot, SUN_9AM + timedelta(minutes=42))
    assert "time's up for: **Finish report**" in posts(bot, QUICK)[-1].content       # asked again later


async def test_list_and_cancel_only_your_own(bot):
    await set_reminder(bot, "30m", "Stretch")
    await set_reminder(bot, "2h", "Call mom", user=OTHER)
    i = await press(bot, "mf:rem:mine")
    assert "Stretch" in i.last() and "Call mom" not in i.last()
    (menu,) = i.view().children
    stamp = menu.options[0].value
    i = await press(bot, "mf:rem:cancel", user=OTHER, values=[stamp])    # someone else's pick: not theirs
    assert i.last() == txt.GONE
    i = await press(bot, "mf:rem:cancel", values=[stamp])
    assert "Cancelled: **Stretch**" in i.last()
    await tick_at(bot, SUN_9AM + timedelta(minutes=40))
    assert not any("time's up" in m.content for m in posts(bot, QUICK))
    assert (await press(bot, "mf:rem:mine")).last() == txt.NONE


async def test_daily_checkin_reminders_are_not_mixed_in(bot):
    await bot.repos.outbox.enqueue(dedupe_key=f"remind:1000:{USER}:2027-W01:2027-01-04", kind="dm", guild_id=1000,
                                   payload={"user_id": USER, "content": "Clock is ticking"}, due=NOW, now=SUN_9AM)
    i = await press(bot, "mf:rem:mine")                                 # the check-in reminder isn't listed
    assert i.last() == txt.NONE
    await set_reminder(bot, "30m", "Stretch")
    assert "Stretch" in (await press(bot, "mf:rem:mine")).last()


async def test_limits_and_bad_input(bot):
    i = await set_reminder(bot, "whenever", "Gym")
    assert "didn't understand" in i.last()
    i = await set_reminder(bot, "10m", "   ")
    assert i.last() == txt.NO_WHAT
    for n in range(MAX_PENDING):
        await set_reminder(bot, f"{10 + n}m", f"Task {n}")
    i = await set_reminder(bot, "5m", "One too many")
    assert "already have 10" in i.last()


class QuickChannel(MentionChannel):
    """Remembers silent sends and its newest message, like Discord's channel.last_message_id."""

    async def send(self, content=None, *, embed=None, embeds=None, view=None, allowed_mentions=None, silent=False):
        return await super().send(content, embed=embed, embeds=embeds, view=view, allowed_mentions=allowed_mentions,
                                  silent=silent)

    @property
    def last_message_id(self):
        return max(self.messages, default=None)


async def test_no_morning_repost_the_panel_follows_quick_goals_instead(tmp_path):
    """Owner 2026-12-20: even a silent post lit quick-goals up as unread at 6 AM; now only people's activity does."""
    from momentum_fleet.domain.calendar import get_zone, local_instant
    b = await make_bot(tmp_path, dry_run=True, extra_channels={"quick_goals": QUICK})
    try:
        ch = b.channels[QUICK] = QuickChannel(QUICK, "quick-goals")
        await post_panel(b, ch)
        await ch.send("my goals today: gym, read")                          # the channel moves on
        monday_6am = local_instant(datetime(2027, 1, 4).date(), datetime.min.time().replace(hour=6), get_zone(
            "America/Chicago"))
        for day in range(3):
            await tick_at(b, monday_6am + timedelta(days=day, minutes=1))
        assert len(posts(b, QUICK)) == 2                                   # the bot posted nothing by itself
        i = FakeInteraction("mf:qg:newm", modal=True, fields={"what": "Workout", "when": ""})
        i.channel_id, i.channel = QUICK, ch
        assert await dispatch(b, i)
        msgs = posts(b, QUICK)
        assert msgs[-1].content == txt.PANEL and msgs[-1].silent and not msgs[-1].pinned  # moves down, unpinned
        assert sum(m.content == txt.PANEL for m in msgs) == 1              # the old panel was deleted
    finally:
        await b.db.close()
