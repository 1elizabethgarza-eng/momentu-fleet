"""Reminders for members with DMs closed (owner request 2026-12-06): fall back to the goals channel, or choose it."""

from types import SimpleNamespace

import discord
import pytest
from test_flows import PERSONAL, USER, W1, FakeInteraction, enroll_via_ui
from test_phase3_flows import chi, make_bot, posts, tick_at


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
    await cmd.callback(i, None, None)
    assert "come by **direct message**" in i.last() and "Saved" not in i.last()
    i = FakeInteraction()
    await cmd.callback(i, None, SimpleNamespace(value="channel"))
    assert "Saved" in i.last() and "go to **your goals channel**" in i.last() and "8:00 PM" in i.last()
    await tick_at(live, chi(2027, 1, 4, 20))
    assert len(reminders_in_channel(live)) == 1 and live.fake_users[USER].dms == []


async def test_data_deletion_notice_never_goes_to_a_channel(live):
    from momentum_fleet.ui import notify
    close_dms(live)
    with pytest.raises(discord.Forbidden):
        await notify.send_private(live, USER, "Your data was deleted.", private_only=True)
    assert posts(live, PERSONAL) == []
