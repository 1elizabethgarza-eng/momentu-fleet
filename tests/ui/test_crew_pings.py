"""⚡ Crew pings: the role is pinged when a person starts or finishes their quick goals, and 🔕 turns it off."""

from datetime import timedelta
from types import SimpleNamespace

import discord
import pytest
from test_flows import GUILD, USER, ids
from test_phase3_flows import SUN_9AM, posts, tick_at
from test_quick_cards import QUICK, add, bot, cards, press  # noqa: F401

from momentum_fleet.ui import crew_pings, quick_ui
from momentum_fleet.ui.reminder_ui import panel_view

ROLE = SimpleNamespace(id=4242, name="⚡ Crew pings")


class Member:
    def __init__(self, uid, roles=()):
        self.id, self.roles, self.refuse = uid, list(roles), False

    async def add_roles(self, r, reason=None):
        if self.refuse:
            raise discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Missing Permissions")
        self.roles.append(r)

    async def remove_roles(self, r, reason=None):
        self.roles = [x for x in self.roles if x.id != r.id]


@pytest.fixture
def role(bot):  # noqa: F811
    bot.get_guild = lambda _gid: SimpleNamespace(roles=[SimpleNamespace(id=1, name="Mods"), ROLE])
    return ROLE


def texts(bot):  # noqa: F811
    return [m for m in posts(bot, QUICK) if m.embed is None]


def pings(m):
    return m.allowed_mentions is not None and [r.id for r in (m.allowed_mentions.roles or [])] == [ROLE.id]


async def test_start_pings_once_and_counts_up(bot, role):  # noqa: F811
    await add(bot, "Workout")
    (start,) = texts(bot)
    assert start.content.startswith("⚡ **") and start.content.endswith("** started **1 quick goal** today 👀\n-# <@&4242>")
    assert pings(start) and not start.silent
    await add(bot, "Read")
    await add(bot, "Walk")
    (start,) = texts(bot)                                       # the same line, updated without a new ping
    assert "started **3 quick goals** today 👀" in start.content and start.content.endswith("<@&4242>")
    assert posts(bot, QUICK)[-1].embed is not None              # the card stays below it


async def test_finishing_all_pings_once(bot, role):  # noqa: F811
    await add(bot, "A")
    await add(bot, "B")
    cid = ids(cards(bot)[0].view)[0].rsplit(":", 1)[1]
    await press(bot, f"mf:qg:tick:{cid}", values=["1", "2"])
    fin = texts(bot)[-1]
    assert fin.content.startswith("🏆 ") and "· 2/2 quick goals · 100%! Cheer your crew mate 🎉" in fin.content
    assert pings(fin)
    await add(bot, "C")                                         # a new round the same day…
    await press(bot, f"mf:qg:tick:{cid}", values=["1", "2", "3"])
    last = texts(bot)[-1]
    assert "🏆" in last.content and "Cheer" not in last.content and not pings(last)   # …celebrates without a ping


async def test_finish_my_day_pings_but_the_automatic_result_does_not(bot, role):  # noqa: F811
    for what in ("A", "B", "C"):
        await add(bot, what)
    cid = ids(cards(bot)[0].view)[0].rsplit(":", 1)[1]
    await press(bot, f"mf:qg:tick:{cid}", values=["1", "2"])
    await press(bot, f"mf:qg:fiy:{cid}")
    fin = texts(bot)[-1]
    assert fin.content.startswith("🏁 ") and "· 2/3 quick goals · 67%! Cheer your crew mate 🎉" in fin.content
    assert pings(fin)
    await add(bot, "Read", user=USER + 1)
    other = cards(bot)[-1]
    oid = ids(other.view)[0].rsplit(":", 1)[1]
    await press(bot, f"mf:qg:tick:{oid}", values=[], user=USER + 1)
    bot.clock.set(SUN_9AM + timedelta(hours=23))
    assert await quick_ui.day_end(bot) == 1                     # nobody did it: no ping
    auto = texts(bot)[-1]
    assert auto.content.endswith("· 0/1 quick goals · 0%") and not pings(auto)


async def test_without_the_role_nobody_is_pinged(bot):  # noqa: F811
    await add(bot, "A")
    (start,) = texts(bot)
    assert "<@&" not in start.content and not start.allowed_mentions.roles


async def test_turning_pings_off_and_on(bot, role, monkeypatch):  # noqa: F811
    assert "mf:qg:ping" in ids(panel_view())
    me = Member(USER, [ROLE])
    monkeypatch.setattr("test_flows.FakeInteraction.user", me, raising=False)
    i = await press(bot, "mf:qg:ping", user=USER)
    i.user = me
    await crew_pings.toggle(bot, i, [])
    assert ROLE not in me.roles and "off" in i.last() and await bot.repos.members.pings_off(GUILD, USER)
    await crew_pings.give(bot, GUILD, me)                       # the refresh doesn't give it back
    assert ROLE not in me.roles
    await crew_pings.toggle(bot, i, [])
    assert ROLE in me.roles and not await bot.repos.members.pings_off(GUILD, USER)


async def test_everyone_gets_the_role(bot, role):  # noqa: F811
    m = Member(77)
    await crew_pings.give(bot, GUILD, m)
    assert m.roles == [ROLE]
    await crew_pings.give(bot, GUILD, m)
    assert m.roles == [ROLE]                                    # once
    m2 = Member(78)
    m2.refuse = True
    await crew_pings.give(bot, GUILD, m2)                       # no permission: just logged
    assert m2.roles == []


async def test_the_panel_moves_down_only_when_someone_uses_quick_goals(bot):  # noqa: F811
    from momentum_fleet.ui.reminder_ui import post_panel
    s = await bot.repos.guilds.get(GUILD)
    s.channels["quick_goals"] = QUICK
    await bot.repos.guilds.save(s, SUN_9AM)
    await post_panel(bot, bot.channels[QUICK], silent=True)
    for hour in range(0, 48, 3):                                # two days and mornings: the bot posts nothing by itself
        await tick_at(bot, SUN_9AM + timedelta(hours=hour))
    assert len(posts(bot, QUICK)) == 1
    await add(bot, "Workout")
    last = posts(bot, QUICK)
    assert ids(last[-1].view) == ["mf:qg:new", "mf:qg:ping"] and last[-1].silent    # the panel, at the bottom
    assert last[-2].embed is not None and len([m for m in last if m.view and "mf:qg:new" in ids(m.view)]) == 1
