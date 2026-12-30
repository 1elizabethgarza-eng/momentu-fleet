"""🎉 Friday on real-fun-things: share a win, a photo, a meme or a fun plan (owner 2026-12-29)."""

from test_buddy_flows import GUILD, OWNER, SUN_9AM, MentionChannel, bot, chi, tick_at

from momentum_fleet.texts.community import GOOD_STUFF, WINS

__all__ = ["bot"]
BOARD, FUN = 810, 811


async def wins(bot, channel=FUN):  # noqa: F811
    return [m for m in bot.channels[channel].messages.values() if (m.content or "").removesuffix("\n" + GOOD_STUFF) in WINS]


async def test_one_quiet_post_every_friday_at_noon(bot):  # noqa: F811
    bot.channels[FUN] = MentionChannel(FUN, "real-fun-things")
    await bot.admin_svc.set_channel(GUILD, OWNER, "fun_things", FUN, SUN_9AM)
    await tick_at(bot, chi(2027, 1, 7, 12))                 # Thursday
    await tick_at(bot, chi(2027, 1, 8, 11, 59))
    assert not await wins(bot)
    for minute in (0, 1, 30):
        await tick_at(bot, chi(2027, 1, 8, 12, minute))
    [first] = await wins(bot)
    assert first.content.endswith(GOOD_STUFF)
    assert first.silent and not first.allowed_mentions.users and not first.allowed_mentions.everyone
    await tick_at(bot, chi(2027, 1, 9, 12))                 # Saturday
    assert len(await wins(bot)) == 1
    await tick_at(bot, chi(2027, 1, 15, 12))
    assert len({m.content for m in await wins(bot)}) == 2   # another text the next week


async def test_never_late_at_night_after_downtime(bot):  # noqa: F811
    bot.channels[FUN] = MentionChannel(FUN, "real-fun-things")
    await bot.admin_svc.set_channel(GUILD, OWNER, "fun_things", FUN, SUN_9AM)
    await tick_at(bot, chi(2027, 1, 8, 18))
    assert not await wins(bot)


async def test_only_in_one_channel_and_main_board_until_the_new_one_is_set(bot):  # noqa: F811
    for key, cid in (("main_board", BOARD), ("fun_things", FUN)):
        bot.channels[cid] = MentionChannel(cid, key)
        await bot.admin_svc.set_channel(GUILD, OWNER, key, cid, SUN_9AM)
        await tick_at(bot, chi(2027, 1, 8 if key == "main_board" else 15, 12))
    assert len(await wins(bot, BOARD)) == 1 and len(await wins(bot)) == 1


def test_every_third_invite_is_a_celebration():
    assert len(set(WINS)) == len(WINS) == 16
    assert [i for i, text in enumerate(WINS) if text.startswith("🎉")] == [2, 5, 8, 11, 14]
    assert all(len(text) < 200 and "@" not in text for text in WINS)
