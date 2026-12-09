"""'Just for me' weeks: after sign-up closes, a member can still set goals for the rest of the week."""

from datetime import UTC, date, datetime

from test_flows import GUILD, PERSONAL, USER, W1, bot, ids, press  # noqa: F401  (bot is a fixture)

from momentum_fleet.texts import messages

TUE_10AM = datetime(2027, 1, 5, 16, 0, tzinfo=UTC)    # Tuesday 10:00 Chicago: W01 sign-up is closed


async def test_late_member_gets_a_just_for_me_week(bot):  # noqa: F811
    bot.clock.set(TUE_10AM)
    i = await press(bot, "mf:su:open", ephemeral=False)
    assert "sign-up has closed" in i.last() and "Sun, Jan 10" in i.last()
    assert ids(i.view()) == ["mf:su:solo", "mf:su:next"]

    i = await press(bot, "mf:su:next")                                 # plan next week instead
    assert "mf:su:fresh" in ids(i.view()) and "opens" in i.last()
    i = await press(bot, "mf:su:open", ephemeral=False)                # nothing saved yet: the card again
    assert ids(i.view()) == ["mf:su:solo", "mf:su:next"]

    i = await press(bot, "mf:su:solo")
    assert "mf:su:fresh" in ids(i.view())                              # repeat / fresh, for this week
    i = await press(bot, "mf:su:fresh")
    assert messages.PERSONAL_WINDOW in i.last()
    await press(bot, "mf:su:addm:habit", modal=True,
                fields={"title": "Water", "emoji": "", "group": "", "spec": "Mon-Fri", "description": ""})
    i = await press(bot, "mf:su:review")
    assert messages.PERSONAL_REVIEW in i.last()
    assert "mf:su:confirm" in ids(i.view()) and "mf:su:strict:1" in ids(i.view())   # late joiners too (2026-12-09)
    i = await press(bot, "mf:su:strict:1")
    assert messages.STRICT_PERSONAL_ON in i.last()
    i = await press(bot, "mf:su:strict:0")

    i = await press(bot, "mf:su:confirm")
    assert "just-for-me week is set" in i.last() and f"<#{PERSONAL}>" in i.last()
    e = await bot.repos.enrollments.for_member_week(GUILD, USER, W1)
    assert e.personal and not e.strict and e.first_allowed_date == date(2027, 1, 5)
    tracker = next(iter(bot.channels[PERSONAL].messages.values()))     # posted right away
    assert "🌱 Just for me" in tracker.embed.title and tracker.pinned

    assert await bot.repos.enrollments.for_week(GUILD, W1) == []      # outside the challenge
    assert [x.id for x in await bot.repos.enrollments.for_week(GUILD, W1, include_personal=True)] == [e.id]

    i = await press(bot, "mf:su:open", ephemeral=False)                # now Set Up My Week is for next week
    assert "sign-up has closed" not in i.last() and "mf:su:fresh" in ids(i.view())


async def test_discarding_a_just_for_me_draft_returns_to_the_card(bot):  # noqa: F811
    bot.clock.set(TUE_10AM)
    await press(bot, "mf:su:solo")
    await press(bot, "mf:su:fresh")
    await press(bot, "mf:su:discc")
    i = await press(bot, "mf:su:open", ephemeral=False)
    assert ids(i.view()) == ["mf:su:solo", "mf:su:next"]
    i = await press(bot, "mf:su:solo")                                 # changed their mind before starting
    assert ids(i.view())[-1] == "mf:su:next"
    i = await press(bot, "mf:su:next")
    assert "mf:su:fresh" in ids(i.view()) and messages.PERSONAL_WINDOW not in i.last()
    ctx = await bot.setup_svc.context(GUILD, USER, bot.clock.now())
    assert not ctx.personal and ctx.week == W1.next()


async def test_no_card_while_sign_up_is_open(bot):  # noqa: F811
    i = await press(bot, "mf:su:open", ephemeral=False)                # Sunday: the normal screen
    assert "sign-up has closed" not in i.last() and "mf:su:solo" not in ids(i.view())
