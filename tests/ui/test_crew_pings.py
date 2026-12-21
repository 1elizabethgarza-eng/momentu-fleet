"""⚡ Crew pings: the role is pinged when a person joins the quick-goals card, and 🔕 turns it off."""

from datetime import timedelta
from types import SimpleNamespace

import discord
import pytest
from test_flows import GUILD, USER, ids
from test_phase3_flows import SUN_9AM, posts, tick_at
from test_quick_cards import QUICK, add, bot, press, tick_goals  # noqa: F401

from momentum_fleet.ui import crew_pings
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


def pings(m):
    return m.allowed_mentions is not None and [r.id for r in (m.allowed_mentions.roles or [])] == [ROLE.id]


async def test_joining_pings_once_a_day_and_the_ping_goes_away(bot, role):  # noqa: F811
    await add(bot, "Workout")
    (card,) = posts(bot, QUICK)
    assert card.content == "-# <@&4242>" and pings(card) and not card.silent
    assert "⚡ **Liz** started quick goals 👀" in card.embed.description      # the words are inside the card
    await add(bot, "Read")                                      # more goals: an edit, nobody is pinged
    assert posts(bot, QUICK)[-1].id == card.id
    await add(bot, "Notes", user=USER + 1)
    (card,) = posts(bot, QUICK)
    assert pings(card) and "⚡ **Soleil** joined 👀" in card.embed.description
    await tick_at(bot, SUN_9AM + timedelta(minutes=6))
    assert card.content is None and "joined" not in card.embed.description
    await tick_goals(bot, 1, user=USER + 1)                     # finishing doesn't ping
    assert posts(bot, QUICK) == [card]
    await tick_goals(bot, 1, 2)
    await add(bot, "Again")                                     # back the same day: no second ping
    assert not pings(posts(bot, QUICK)[-1]) and posts(bot, QUICK)[-1].silent


async def test_without_the_role_nobody_is_pinged(bot):  # noqa: F811
    await add(bot, "A")
    (card,) = posts(bot, QUICK)
    assert not card.content and not card.allowed_mentions.roles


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
