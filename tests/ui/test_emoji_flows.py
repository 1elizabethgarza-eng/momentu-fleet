"""😀 My Emoji on the intro card (owner request 2026-12-12)."""

import pytest
from test_flows import GUILD, OTHER, USER, bot, enroll_via_ui, ids, press  # noqa: F401  (bot is a fixture)

from momentum_fleet.render import twemoji
from momentum_fleet.ui import emoji_ui


@pytest.fixture(autouse=True)
def pictures(monkeypatch):
    """Pretend every single emoji has a Twemoji picture (the files are bundled with the bot)."""
    monkeypatch.setattr(twemoji, "has", lambda e: len(e) <= 2 and not e.isascii())


async def test_pick_type_default_and_owner_only(bot):  # noqa: F811
    eid = await enroll_via_ui(bot)
    i = await press(bot, f"mf:em:open:{USER}", user=OTHER)
    assert i.last() == emoji_ui.NOT_YOURS
    i = await press(bot, f"mf:em:open:{USER}")
    assert ids(i.view()) == [f"mf:em:pick:{USER}", f"mf:em:type:{USER}", f"mf:em:def:{USER}"]
    i = await press(bot, f"mf:em:pick:{USER}", values=["🦋"])
    assert "🦋" in i.last() and await bot.repos.members.personal_emoji(GUILD, USER) == "🦋"
    wd = await bot.tracker_svc.week_data(eid, bot.clock.now())
    assert bot.publisher.context(wd).emoji == "🦋"                          # top left of the check-in card
    i = await press(bot, f"mf:em:typem:{USER}", modal=True, fields={"emoji": "hello"})
    assert i.last() == emoji_ui.NOT_ONE
    i = await press(bot, f"mf:em:typem:{USER}", modal=True, fields={"emoji": "💀"})
    assert i.last() == emoji_ui.NOT_AVAILABLE                               # blocked
    i = await press(bot, f"mf:em:typem:{USER}", modal=True, fields={"emoji": " 🐢 "})
    assert await bot.repos.members.personal_emoji(GUILD, USER) == "🐢"
    await press(bot, f"mf:em:def:{USER}")
    assert await bot.repos.members.personal_emoji(GUILD, USER) is None


async def test_admin_block_list(bot):  # noqa: F811
    from datetime import UTC, datetime
    now = datetime(2027, 1, 3, tzinfo=UTC)
    await bot.repos.members.set_emoji_rule(GUILD, "🦋", True, now)
    i = await press(bot, f"mf:em:pick:{USER}", values=["🦋"])
    assert i.last() == emoji_ui.NOT_AVAILABLE
    await bot.repos.members.set_emoji_rule(GUILD, "🦋", False, now)
    await press(bot, f"mf:em:pick:{USER}", values=["🦋"])
    assert await bot.repos.members.personal_emoji(GUILD, USER) == "🦋"
