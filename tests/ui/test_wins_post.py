"""🎉 Friday on main-board: share your wins (owner 2026-12-28; #celebrate-wins is hidden now)."""

from test_buddy_flows import GUILD, OWNER, SUN_9AM, MentionChannel, bot, chi, tick_at

from momentum_fleet.texts.community import WINS

__all__ = ["bot"]
BOARD = 810


async def wins(bot):  # noqa: F811
    return [m for m in bot.channels[BOARD].messages.values() if m.content in WINS]


async def test_one_quiet_post_every_friday_at_noon(bot):  # noqa: F811
    bot.channels[BOARD] = MentionChannel(BOARD, "main-board")
    await bot.admin_svc.set_channel(GUILD, OWNER, "main_board", BOARD, SUN_9AM)
    await tick_at(bot, chi(2027, 1, 7, 12))                 # Thursday
    await tick_at(bot, chi(2027, 1, 8, 11, 59))
    assert not await wins(bot)
    for minute in (0, 1, 30):
        await tick_at(bot, chi(2027, 1, 8, 12, minute))
    [first] = await wins(bot)
    assert first.silent and not first.allowed_mentions.users and not first.allowed_mentions.everyone
    await tick_at(bot, chi(2027, 1, 9, 12))                 # Saturday
    assert len(await wins(bot)) == 1
    await tick_at(bot, chi(2027, 1, 15, 12))
    assert len({m.content for m in await wins(bot)}) == 2   # another text the next week


async def test_never_late_at_night_after_downtime(bot):  # noqa: F811
    bot.channels[BOARD] = MentionChannel(BOARD, "main-board")
    await bot.admin_svc.set_channel(GUILD, OWNER, "main_board", BOARD, SUN_9AM)
    await tick_at(bot, chi(2027, 1, 8, 18))
    assert not await wins(bot)
