"""⛵ This week's boats for the whole crew, and #this-week: one sign-up list with the button (owner 2026-12-28)."""

import discord
from test_buddy_flows import GUILD, OWNER, SUN_9AM, W1, A, B, C, D, E, MentionChannel, bot, chi, join, press, tick_at
from test_flows import ids

from momentum_fleet.ui import join_roll
from momentum_fleet.ui.panels import post_setup_panel

__all__ = ["bot"]
WEEK_CH, SETUP = 800, 600


async def one_channel(bot, setup=WEEK_CH):  # noqa: F811
    bot.channels[WEEK_CH] = MentionChannel(WEEK_CH, "this-week")
    bot.channels[SETUP] = MentionChannel(SETUP, "new-week-goals")
    await bot.admin_svc.set_channel(GUILD, OWNER, "weekly_leaderboard", WEEK_CH, SUN_9AM)
    await bot.admin_svc.set_channel(GUILD, OWNER, "new_week_goals", setup, SUN_9AM)


def posts(bot, cid=WEEK_CH):  # noqa: F811
    return list(bot.channels[cid].messages.values())


def boats(bot):  # noqa: F811
    return [m for m in posts(bot) if "boats are ready" in m.content]


async def test_sunday_list_is_the_sign_up_post(bot):  # noqa: F811
    await one_channel(bot)
    first = await post_setup_panel(bot, W1)
    assert await post_setup_panel(bot, W1) == first                          # never a second one
    [m] = posts(bot)
    theme = await bot.setup_svc.theme_for(GUILD, W1, SUN_9AM)
    assert theme.quote in m.content and "Who's in this week?" in m.content and "W01: 4" in m.content
    assert ids(m.view) == ["mf:su:open"] and m.silent
    await join(bot, E)
    await join_roll.refresh(bot, W1)
    [m] = posts(bot)
    assert "W01: 5" in m.content and ids(m.edits[-1]["view"]) == ["mf:su:open"] and not posts(bot, SETUP)


async def test_boats_take_the_place_of_the_list(bot):  # noqa: F811
    await one_channel(bot)
    await bot.repos.members.set_pings_off(GUILD, B, True, SUN_9AM)
    await post_setup_panel(bot, W1)
    await tick_at(bot, chi(2027, 1, 4, 12, 59))
    assert not boats(bot)
    await tick_at(bot, chi(2027, 1, 4, 13))
    await tick_at(bot, chi(2027, 1, 4, 13, 1))
    [m] = boats(bot)
    assert not any("Who's in" in x.content for x in posts(bot))
    for n, g in enumerate(await bot.repos.buddies.groups(GUILD, W1), 1):
        assert f"**Boat {n}**  " + "  ·  ".join(f"<@{u}>" for u in g.members) in m.content
    assert {u.id for u in m.allowed_mentions.users} == {A, C, D}             # B turned Crew pings off
    assert not m.allowed_mentions.everyone and not m.allowed_mentions.roles and not m.silent
    assert ids(m.view) == ["mf:su:open"] and m.view.children[0].style is discord.ButtonStyle.secondary
    await join_roll.refresh(bot, W1)                                         # a late sign-up doesn't bring the list back
    assert boats(bot) == [m] and not any("Who's in" in x.content for x in posts(bot))


async def test_admin_swap_updates_the_post_without_a_new_one(bot):  # noqa: F811
    await one_channel(bot)
    await tick_at(bot, chi(2027, 1, 4, 13))
    [m] = boats(bot)
    before, n = m.content, len(posts(bot))
    groups = await bot.repos.buddies.groups(GUILD, W1)
    a, b = groups[0].members[0], groups[1].members[0]
    await press(bot, f"mf:bd:acf:swap:{W1}:{a}:{b}", OWNER)
    assert boats(bot) == [m] and len(posts(bot)) == n and m.content != before
    for g in await bot.repos.buddies.groups(GUILD, W1):
        assert "  ·  ".join(f"<@{u}>" for u in g.members) in m.content


async def test_two_channels_still_work_as_before(bot):  # noqa: F811
    await one_channel(bot, SETUP)
    await post_setup_panel(bot, W1)
    [card], [listing] = posts(bot, SETUP), posts(bot)
    assert "SET YOUR WEEKLY GOALS" in card.embed.description and not listing.view
    await tick_at(bot, chi(2027, 1, 4, 13))
    assert boats(bot) and listing not in posts(bot) and card in posts(bot, SETUP)
