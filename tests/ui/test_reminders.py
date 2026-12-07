"""Public reminders in quick-goals: a panel button, several per member, announced, then a tag when it's time."""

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
    b.channels[QUICK] = MentionChannel(QUICK, "quick-goals")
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
    assert panel.pinned and ids(panel.view) == ["mf:rem:new", "mf:rem:mine"]
    i = await press(bot, "mf:rem:new")
    assert i.response.calls[0][0] == "modal"

    i = await set_reminder(bot, "30m", "Finish my **workout**")
    assert "Reminder set" in i.last()
    await set_reminder(bot, "1h", "Read 20 pages")
    announce = posts(bot, QUICK)[1:]
    assert len(announce) == 2 and f"<@{USER}> set a reminder: **Finish my workout**" in announce[0].content
    assert announce[0].allowed_mentions.users is False                     # announced publicly, no ping yet

    await tick_at(bot, SUN_9AM + timedelta(minutes=31))
    due = posts(bot, QUICK)[-1]
    assert f"<@{USER}> it's time: **Finish my workout**" in due.content
    assert [u.id for u in due.allowed_mentions.users] == [USER]           # tags only that member
    await tick_at(bot, SUN_9AM + timedelta(minutes=32))
    assert len(posts(bot, QUICK)) == 4                                     # once only; the 1h one still waits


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
    assert not any("it's time" in m.content for m in posts(bot, QUICK))
    assert (await press(bot, "mf:rem:mine")).last() == txt.NONE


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

    async def send(self, content=None, *, embed=None, view=None, allowed_mentions=None, silent=False):
        m = await super().send(content, embed=embed, view=view, allowed_mentions=allowed_mentions)
        m.silent = silent
        return m

    @property
    def last_message_id(self):
        return max(self.messages, default=None)


async def test_panel_comes_back_to_the_bottom_each_morning_silently(tmp_path):
    from momentum_fleet.domain.calendar import get_zone, local_instant
    b = await make_bot(tmp_path, dry_run=True, extra_channels={"quick_goals": QUICK})
    try:
        ch = b.channels[QUICK] = QuickChannel(QUICK, "quick-goals")
        await post_panel(b, ch)
        monday_6am = local_instant(datetime(2027, 1, 4).date(), datetime.min.time().replace(hour=6), get_zone(
            "America/Chicago"))
        await tick_at(b, monday_6am + timedelta(minutes=1))
        assert len(posts(b, QUICK)) == 1                                   # nobody wrote since: left alone

        await ch.send("my goals today: gym, read")                          # the channel moves on
        await tick_at(b, monday_6am + timedelta(days=1, minutes=1))
        msgs = posts(b, QUICK)
        assert [m.content for m in msgs][-1] == txt.PANEL and msgs[-1].silent and msgs[-1].pinned
        assert sum(m.content == txt.PANEL for m in msgs) == 1              # the old panel was deleted
        await tick_at(b, monday_6am + timedelta(days=1, minutes=5))
        assert len(posts(b, QUICK)) == 2                                   # once a day
    finally:
        await b.db.close()
