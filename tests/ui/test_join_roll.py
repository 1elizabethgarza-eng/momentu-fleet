"""Who's in: the weekly setup card shows, by name, who already joined (updated as people join)."""

from test_flows import PERSONAL, SETUP_CH, USER, W1, enroll_via_ui
from test_phase3_flows import make_bot, posts

from momentum_fleet.ui import join_roll
from momentum_fleet.ui.panels import post_setup_panel


def test_lines():
    assert "Be the first" in join_roll.lines(W1, [])[0]
    head, names = join_roll.lines(W1, [(1, 501), (2, None)])
    assert "WHO'S IN · W01: 2" in head and names == "⚓ <@1> 👉 <#501> · <@2>"     # tap the link: their goals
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
        assert f"<@{USER}> 👉 <#{PERSONAL}>" in card.embed.description   # name + link to their goals channel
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
