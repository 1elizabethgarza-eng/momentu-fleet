"""The last post in start-here (owner 2026-12-29): new people are sent to the top, members pause right there."""

import discord
import pytest
from test_flows import GUILD, USER, FakeInteraction
from test_phase3_flows import make_bot

from momentum_fleet.ui import pause_ui
from momentum_fleet.ui.router import dispatch

TOP = f"https://discord.com/channels/{GUILD}/1/2"


@pytest.fixture
async def bot(tmp_path):
    b = await make_bot(tmp_path, dry_run=True)
    yield b
    await b.db.close()


def test_the_way_up_first_then_get_started_and_pause():
    read, start, plan, back = pause_ui.welcome_view(TOP).children
    assert (read.url, read.row, start.custom_id, start.row) == (TOP, 0, "mf:gs:open", 0)
    assert (plan.custom_id, plan.emoji.name, plan.row, back.custom_id) == ("mf:pz:open", "⏸️", 1, "mf:pz:back")
    green = [b.label for b in (read, start, plan, back) if b.style is discord.ButtonStyle.success]
    assert green == ["Get Started"]
    text = pause_ui.welcome_text(TOP)
    assert "takes you to the top" in text and "Back early?" in text and len(text) < 300


def test_an_empty_channel_has_no_way_up():
    assert [b.label for b in pause_ui.welcome_view(None).children] == ["Get Started", "Plan a Pause", "I'm back"]
    assert "Read this first" not in pause_ui.welcome_text(None)


async def test_only_the_crew_can_plan_a_pause(bot):
    i = FakeInteraction("mf:pz:open", user=99887766)
    await dispatch(bot, i)
    assert "not in the crew yet" in i.last()
    i = FakeInteraction("mf:pz:open", user=USER)
    await dispatch(bot, i)
    assert "Pick your first day off" in i.last() and "No reminders while you're away" in i.last()
