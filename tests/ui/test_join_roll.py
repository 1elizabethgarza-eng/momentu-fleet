"""Who's in: the weekly setup card shows, by name, who already joined (updated as people join)."""

from test_flows import GUILD, PERSONAL, SETUP_CH, USER, W1, enroll_via_ui
from test_phase3_flows import BOARD_CH, make_bot, posts

from momentum_fleet.ui import join_roll
from momentum_fleet.ui.panels import post_setup_panel


def test_lines():
    assert "Be the first" in join_roll.lines(W1, [])[0]
    head, names = join_roll.lines(W1, [(1, 501), (2, None)])
    assert "WHO'S IN · W01: 2" in head and names == "⚓ <@1> <#501>  ·  ⚓ <@2>"     # tap the link: their goals
    _, many = join_roll.lines(W1, [(u, 500 + u) for u in range(1, 100)])
    assert many.endswith("➕ 39 more")


async def test_card_shows_who_joined(tmp_path):
    bot = await make_bot(tmp_path, dry_run=True)
    try:
        await post_setup_panel(bot, W1)
        card = posts(bot, SETUP_CH)[0]
        assert "Be the first" in card.embed.description and "SET YOUR WEEKLY GOALS" in card.embed.description

        await enroll_via_ui(bot)
        assert len(posts(bot, SETUP_CH)) == 1                         # the same card, edited: no new post
        assert "WHO'S IN · W01: 1" in card.embed.description
        assert f"⚓ <@{USER}> <#{PERSONAL}>" in card.embed.description   # name + link to their goals channel
        assert card.edits[-1]["view"] is not None                     # the Set Up My Week button stays
    finally:
        await bot.db.close()


async def test_joining_before_the_card_is_posted(tmp_path):
    bot = await make_bot(tmp_path, dry_run=True)
    try:
        await enroll_via_ui(bot)                                      # no card yet: nothing to edit, no error
        assert posts(bot, SETUP_CH) == []
        await post_setup_panel(bot, W1)
        assert f"<@{USER}>" in posts(bot, SETUP_CH)[0].embed.description
    finally:
        await bot.db.close()


async def test_whos_in_list_in_weekly_leaderboard(tmp_path):
    """Owner request 2026-12-07: a Who's In list in weekly-leaderboard, posted Sunday and edited as people join."""
    bot = await make_bot(tmp_path, dry_run=True)
    try:
        await post_setup_panel(bot, W1)                               # Sunday announcement
        (board,) = posts(bot, BOARD_CH)
        assert board.content.startswith("🤝 **WHO'S IN THIS WEEK · W01**") and "Be the first" in board.content
        assert board.silent                                           # shows up, buzzes nobody
        await enroll_via_ui(bot)
        assert len(posts(bot, BOARD_CH)) == 1                         # the same message, edited
        assert f"⚓ <@{USER}> <#{PERSONAL}>" in board.content and "W01: 1" in board.content
        await bot.repos.members.set_personal_emoji(GUILD, USER, "🌸", bot.clock.now())
        await join_roll.refresh(bot, W1)
        assert f"🌸 <@{USER}> <#{PERSONAL}>" in board.content                # owner 2026-12-14: their own emoji
        assert "1 more person and the first boat sets sail" in board.content   # owner 2026-12-14
    finally:
        await bot.db.close()


def test_potential_boats_line():
    """Owner 2026-12-14: the Who's In list counts the boats forming, same sizes as Monday's boats."""
    assert join_roll.boats_line(0) == ""
    assert join_roll.boats_line(2).startswith("⛵ **Potential boats this week: 1** (1 boat of 2 people)")
    assert "**Potential boats this week: 2** (2 boats of 2 people)" in join_roll.boats_line(4)
    assert "**Potential boats this week: 2** (1 boat of 3 people + 1 boat of 2 people)" in join_roll.boats_line(5)
    assert "**Potential boats this week: 3** (1 boat of 3 people + 2 boats of 2 people)" in join_roll.boats_line(7)
    assert "**Potential boats this week: 3** (3 boats of 3 people)" in join_roll.boats_line(9)
    assert "can still change" in join_roll.boats_line(4)
    assert join_roll.board_text(W1, []).count("⛵") == 0


async def test_whos_in_list_posted_on_first_join_and_reposted_if_deleted(tmp_path):
    bot = await make_bot(tmp_path, dry_run=True)
    try:
        await enroll_via_ui(bot)                                      # joined before the Sunday post
        (board,) = posts(bot, BOARD_CH)
        assert f"<@{USER}>" in board.content
        del bot.channels[BOARD_CH].messages[board.id]                 # someone deleted it
        await join_roll.refresh(bot, W1)
        assert len(posts(bot, BOARD_CH)) == 1 and f"<@{USER}>" in posts(bot, BOARD_CH)[0].content
    finally:
        await bot.db.close()
