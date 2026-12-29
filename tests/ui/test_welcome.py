"""The last post in start-here (owner 2026-12-29): new people are sent to the top, members pause right there."""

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


def boxes(top):
    return [box["components"] for box in pause_ui.welcome_view(top).to_components()]


def test_new_people_and_the_pause_each_have_their_own_box():
    welcome, pause = boxes(TOP)
    assert [x["type"] for x in welcome] == [10, 1] and [x["type"] for x in pause] == [12, 10, 1]
    assert "takes you to the top" in welcome[0]["content"]
    read, start = welcome[1]["components"]
    assert read["url"] == TOP and (start["custom_id"], start["style"]) == ("mf:gs:open", 3)
    plan, back = pause[2]["components"]
    assert (plan["custom_id"], plan["style"], plan["emoji"]["name"]) == ("mf:pz:open", 1, "⏸️")
    assert (back["custom_id"], back["style"]) == ("mf:pz:back", 3)


def test_the_banner_travels_with_the_post():
    banner = pause_ui.pause_banner()
    assert boxes(TOP)[1][0]["items"][0]["media"]["url"] == f"attachment://{banner.filename}"
    assert banner.fp.read(4) == b"\x89PNG"
    banner.close()


def test_an_empty_channel_has_no_way_up():
    welcome, _ = boxes(None)
    assert [b["label"] for b in welcome[1]["components"]] == ["Get Started"]
    assert "Read this first" not in welcome[0]["content"]


async def test_only_the_crew_can_plan_a_pause(bot):
    i = FakeInteraction("mf:pz:open", user=99887766)
    await dispatch(bot, i)
    assert "not in the crew yet" in i.last()
    i = FakeInteraction("mf:pz:open", user=USER)
    await dispatch(bot, i)
    assert "Pick your first day off" in i.last() and "No reminders while you're away" in i.last()
