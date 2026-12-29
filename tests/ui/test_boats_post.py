"""⛵ This week's boats for the whole crew, and #this-week: one sign-up list with the button (owner 2026-12-28)."""

import discord
from test_buddy_flows import GUILD, OWNER, SUN_9AM, W1, A, B, E, MentionChannel, bot, chi, join, press, report, tick_at
from test_flows import ids

from momentum_fleet.render import weekly_images as wi
from momentum_fleet.ui import join_roll
from momentum_fleet.ui.boats_post import look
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
    return [m for m in posts(bot) if any(f.filename.startswith("boats-") for f in m.files)]


async def test_sunday_list_is_the_sign_up_post(bot):  # noqa: F811
    await one_channel(bot)
    first = await post_setup_panel(bot, W1)
    assert await post_setup_panel(bot, W1) == first                          # never a second one
    [m] = posts(bot)
    theme = await bot.setup_svc.theme_for(GUILD, W1, SUN_9AM)
    assert theme.quote in m.content and "Sign-up is open! · Week 1" in m.content and "4 signed up" in m.content
    assert "<@" not in m.content and "<#" not in m.content                   # short: names are on Monday's picture
    assert ids(m.view) == ["mf:su:open"] and m.silent
    await join(bot, E)
    await join_roll.refresh(bot, W1)
    [m] = posts(bot)
    assert "5 signed up" in m.content and ids(m.edits[-1]["view"]) == ["mf:su:open"] and not posts(bot, SETUP)


async def test_the_sunday_8_am_post_tags_everyone_once(bot):  # noqa: F811
    """Owner 2026-12-29: a ping on Sundays. Someone signed up at 7 AM, so the quiet list is already there."""
    await one_channel(bot)
    await join_roll.refresh(bot, W1)
    [quiet] = posts(bot)
    assert quiet.silent and "@everyone" not in quiet.content
    for minute in (0, 1, 30):
        await tick_at(bot, chi(2027, 1, 3, 8, minute))
    [m] = posts(bot)                                                         # one list, a new post: edits don't ping
    assert m.id != quiet.id and m.content.startswith("@everyone\n## 🤝 Sign-up is open!") and not m.silent
    assert ids(m.view) == ["mf:su:open"]
    assert join_roll.EVERYONE.everyone and not join_roll.EVERYONE.roles and not join_roll.EVERYONE.users
    await join(bot, E)
    await join_roll.refresh(bot, W1)
    assert posts(bot) == [m] and "5 signed up" in m.content


async def test_boats_take_the_place_of_the_list(bot):  # noqa: F811
    await one_channel(bot)
    await post_setup_panel(bot, W1)
    await tick_at(bot, chi(2027, 1, 4, 12, 59))
    assert not boats(bot)
    await tick_at(bot, chi(2027, 1, 4, 13))
    await tick_at(bot, chi(2027, 1, 4, 13, 1))
    [m] = boats(bot)
    assert posts(bot) == [m] and not m.content and m.silent                  # one picture, no text above it
    [pic] = m.files
    assert pic.filename == "boats-2027-W01.png" and pic.fp.read(4) == b"\x89PNG"
    assert pic.description.startswith("This week's boats, week 1: ") and pic.description.count(";") == 1
    assert ids(m.view) == ["mf:su:open"] and m.view.children[0].style is discord.ButtonStyle.secondary
    await join_roll.refresh(bot, W1)                                         # a late sign-up doesn't bring the list back
    assert posts(bot) == [m]


async def test_admin_swap_updates_the_post_without_a_new_one(bot):  # noqa: F811
    await one_channel(bot)
    await tick_at(bot, chi(2027, 1, 4, 13))
    [m] = boats(bot)
    before, n = m.files[0], len(posts(bot))
    groups = await bot.repos.buddies.groups(GUILD, W1)
    a, b = groups[0].members[0], groups[1].members[0]
    await press(bot, f"mf:bd:acf:swap:{W1}:{a}:{b}", OWNER)
    assert boats(bot) == [m] and len(posts(bot)) == n and m.files[0] is not before


async def test_saturday_and_monday_update_the_same_picture(bot):  # noqa: F811
    """No Boat Challenge posts in who-checked-in any more: the picture shows how everyone is doing."""
    await one_channel(bot)
    await tick_at(bot, chi(2027, 1, 4, 13))
    [m] = boats(bot)
    first, seen = m.files[0], [(await look(bot, W1)).stage]
    for d in range(4, 9):
        await report(bot, A, W1.monday.replace(day=d), chi(2027, 1, d, 20))
    await tick_at(bot, chi(2027, 1, 9, 11, 59))              # Friday can still be checked in until Saturday noon
    assert m.files[0] is first
    await tick_at(bot, chi(2027, 1, 9, 12, 5))
    saturday = m.files[0]
    v = await look(bot, W1)
    assert saturday is not first and v.stage == "saturday" and v.marks[A] in "✅⏳" and v.marks[B] == "🛟"
    await tick_at(bot, chi(2027, 1, 9, 12, 20))
    assert m.files[0] is saturday                            # nothing changed: not drawn again
    for d in (9, 10):
        await report(bot, A, W1.monday.replace(day=d), chi(2027, 1, d, 20))
    await tick_at(bot, chi(2027, 1, 11, 12, 10))
    v = await look(bot, W1)
    assert v.stage == "final" and v.marks[A] == "✅" and "⏳" not in v.marks.values() and m.files[0] is not saturday
    assert boats(bot) == [m] and not m.content and seen == [""]
    assert not any("Boat Challenge" in (x.content or "") for ch in bot.channels.values() for x in ch.messages.values())


def test_picture_draws_one_to_many_boats():
    for n in (1, 2, 3, 4, 5, 13):
        crew = [wi.NewBoat(("Ana", "A very long name that never ends at all", "Ben"), ("⚓", "🍀", "not an emoji"),
                           ("✅", "🛟", "") if n % 2 else (), strict=n == 3)] * n
        for stage in ("", "saturday", "final"):
            assert wi.boats_png(W1, crew, stage).startswith(b"\x89PNG")


async def test_two_channels_still_work_as_before(bot):  # noqa: F811
    await one_channel(bot, SETUP)
    await post_setup_panel(bot, W1)
    [card], [listing] = posts(bot, SETUP), posts(bot)
    assert "SET YOUR WEEKLY GOALS" in card.embed.description and not listing.view
    await tick_at(bot, chi(2027, 1, 4, 13))
    assert boats(bot) and listing not in posts(bot) and card in posts(bot, SETUP)


async def test_the_sign_up_post_shows_new_people_the_way_in(bot):  # noqa: F811
    """Owner 2026-12-29: the Sunday ping reaches people who don't have a channel yet."""
    await one_channel(bot)
    await bot.admin_svc.set_channel(GUILD, OWNER, "read_rules", 4242, SUN_9AM)
    await post_setup_panel(bot, W1)
    [m] = posts(bot)
    assert m.content.endswith("👋 **New here?** Tap **Get Started** in <#4242>")
