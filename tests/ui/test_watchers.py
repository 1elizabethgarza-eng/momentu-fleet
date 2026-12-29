"""👀 Watching from the Dock (owner 2026-12-12): server members without a goals channel, in one edited message."""

import dataclasses
from types import SimpleNamespace

import pytest
from test_flows import GUILD, USER
from test_phase3_flows import make_bot, posts

from momentum_fleet.bot import make_intents
from momentum_fleet.ui import watchers

DOCK = 950


def person(uid, name, bot=False):
    return SimpleNamespace(id=uid, display_name=name, bot=bot)


@pytest.fixture
async def live(tmp_path):
    b = await make_bot(tmp_path, dry_run=False, extra_channels={"watchers": DOCK})
    b.cfg = dataclasses.replace(b.cfg, server_members=True)
    b.guild = SimpleNamespace(id=GUILD, members=[person(USER, "Ana"), person(5, "zoe_*"), person(6, "Ben"),
                                                 person(7, "Captain", bot=True)])
    b.get_guild = lambda _gid: b.guild
    yield b
    await b.db.close()


async def test_lists_who_is_not_in_the_crew_and_edits_in_place(live):
    assert await watchers.refresh(live)
    (msg,) = posts(live, DOCK)
    assert msg.silent and msg.content.splitlines()[0] == "👀 **Watching from the Dock** · 2"
    assert msg.content.splitlines()[-1] == r"Ben · zoe\_\*"            # not Ana (crew), not the bot; never pinged
    assert not await watchers.refresh(live)                             # nothing changed: no edit
    live.guild.members.append(person(8, "Cy"))
    assert await watchers.refresh(live)
    assert len(posts(live, DOCK)) == 1 and msg.content.splitlines()[0].endswith("· 3")


async def test_off_unless_turned_on(live):
    live.cfg = dataclasses.replace(live.cfg, server_members=False)
    assert not await watchers.refresh(live) and posts(live, DOCK) == []
    assert make_intents().members is False and make_intents(server_members=True).members is True


async def test_points_to_start_here(live):
    s = await live.repos.guilds.get(GUILD)
    s.channels["read_rules"] = 4242
    await live.repos.guilds.save(s, live.clock.now())
    assert await watchers.refresh(live)
    assert "**Get Started** in <#4242>" in posts(live, DOCK)[0].content
    assert "in start-here to" in watchers.render([])
