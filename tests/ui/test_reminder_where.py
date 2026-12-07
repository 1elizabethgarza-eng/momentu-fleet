"""Reminders for members with DMs closed (owner request 2026-12-06): fall back to the goals channel, or choose it."""

from types import SimpleNamespace

import discord
import pytest
from test_flows import PERSONAL, USER, W1, FakeInteraction, enroll_via_ui
from test_phase3_flows import chi, dms, make_bot, posts, tick_at


@pytest.fixture
async def live(tmp_path):
    b = await make_bot(tmp_path, dry_run=False)
    yield b
    await b.db.close()


def close_dms(bot):
    async def refuse(*_, **__):
        raise discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Cannot send messages to this user")
    bot.fake_users[USER].send = refuse


def reminders_in_channel(bot):
    return [m for m in posts(bot, PERSONAL) if m.content and "THE CLOCK IS TICKING" in m.content]


async def test_closed_dms_send_the_reminder_to_the_goals_channel(live):
    eid = await enroll_via_ui(live)
    close_dms(live)
    await tick_at(live, chi(2027, 1, 4, 20))
    got = reminders_in_channel(live)
    assert len(got) == 1 and f"<@{USER}>" in got[0].content
    assert (await live.repos.outbox.get(f"remind:{live.cfg.guild.guild_id}:{USER}:{W1}:2027-01-04")).status == "sent"
    assert eid


async def test_reminders_where_choice(live):
    await enroll_via_ui(live)
    cmd = live.tree.get_command("reminders", guild=live.guild_obj)
    i = FakeInteraction()
    await cmd.callback(i, None, None, None)
    assert "comes by **direct message**" in i.last() and "Saved" not in i.last() and "**6:00 PM**" in i.last()
    i = FakeInteraction()
    await cmd.callback(i, None, SimpleNamespace(value="channel"), None)
    assert "Saved" in i.last() and "goes to **your goals channel**" in i.last() and "8:00 PM" in i.last()
    await tick_at(live, chi(2027, 1, 4, 20))
    assert len(reminders_in_channel(live)) == 1 and live.fake_users[USER].dms == []


async def test_data_deletion_notice_never_goes_to_a_channel(live):
    from momentum_fleet.ui import notify
    close_dms(live)
    with pytest.raises(discord.Forbidden):
        await notify.send_private(live, USER, "Your data was deleted.", private_only=True)
    assert posts(live, PERSONAL) == []


def final_warnings(bot):
    return [m for m in posts(bot, PERSONAL) if m.content and "to stay in this week's challenge" in m.content]


async def test_morning_reminder_and_final_warning_at_chosen_times(live):
    """Owner request 2026-12-07: reminder times during the day too, and a chosen time for the final warning."""
    await enroll_via_ui(live)
    cmd = live.tree.get_command("reminders", guild=live.guild_obj)
    i = FakeInteraction()
    await cmd.callback(i, SimpleNamespace(value="07:00"), None, SimpleNamespace(value="12:00"))
    assert "Saved" in i.last() and "**7:00 AM**" in i.last() and "**12:00 PM**" in i.last()
    await tick_at(live, chi(2027, 1, 4, 7))                       # Mon 7 AM: daily reminder
    assert len(dms(live)) == 1
    await tick_at(live, chi(2027, 1, 5, 0))                       # Mon missed: notice in their channel
    await tick_at(live, chi(2027, 1, 5, 7))
    await tick_at(live, chi(2027, 1, 6, 0))                       # Tue missed: public warning
    await tick_at(live, chi(2027, 1, 6, 7))                       # Wed: one more miss removes them
    assert len(dms(live)) == 2 and final_warnings(live) == []     # no daily reminder; warning waits for noon
    await tick_at(live, chi(2027, 1, 6, 11, 59))
    assert final_warnings(live) == []
    await tick_at(live, chi(2027, 1, 6, 12))
    (warn,) = final_warnings(live)
    assert "Wed, Jan 6" in warn.content and f"<@{USER}>" in warn.content
    await tick_at(live, chi(2027, 1, 6, 13))
    assert len(final_warnings(live)) == 1                         # once


async def test_final_warning_comes_even_with_the_daily_reminder_off(live):
    await enroll_via_ui(live)
    cmd = live.tree.get_command("reminders", guild=live.guild_obj)
    await cmd.callback(FakeInteraction(), SimpleNamespace(value="off"), None, None)
    for day in (4, 5):
        await tick_at(live, chi(2027, 1, day, 20))
        await tick_at(live, chi(2027, 1, day + 1, 0))
    await tick_at(live, chi(2027, 1, 6, 18))                      # default 6 PM
    assert dms(live) == [] and len(final_warnings(live)) == 1
