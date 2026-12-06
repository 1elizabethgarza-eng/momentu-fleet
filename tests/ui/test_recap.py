"""Momentum Weekly: a written recap of last week, posted Tuesday 9 AM Central (not in DRY_RUN)."""

from fractions import Fraction

import pytest
from test_flows import USER, W1, FakeInteraction, enroll_via_ui
from test_phase3_flows import BOARD_CH, chi, make_bot, posts, report, tick_at

from momentum_fleet.domain.themes import Theme
from momentum_fleet.render.leaderboard import LeaderRow
from momentum_fleet.render.recap import render_recap
from momentum_fleet.scheduler.jobs import recap_due

THEME = Theme("Courage", "orange", "🟧", "#FF8800", "Do it scared.", "Small brave steps.")


def test_recap_due_tuesday_9am_with_grace():
    assert recap_due("America/Chicago", chi(2027, 1, 12, 8, 59)) is None
    assert recap_due("America/Chicago", chi(2027, 1, 12, 9)) == (W1, chi(2027, 1, 12, 9))
    assert recap_due("America/Chicago", chi(2027, 1, 12, 15, 1)) is None
    assert recap_due("America/Chicago", chi(2027, 1, 13, 9)) is None


def test_render_recap_counts_and_names_capped():
    rows = [LeaderRow(u, Fraction(100 if u < 13 else 50), 1, 1, Fraction(100), Fraction(100), strict=u == 1)
            for u in range(1, 15)]
    text = render_recap(week=W1, theme=THEME, eligible=rows, lost=2, checkins=61, comebacks=[(20, 4)],
                        next_theme=THEME)
    assert text.startswith("📰 **MOMENTUM WEEKLY · 2027-W01** · 🟧 Courage week")
    assert "**14** member(s) finished the challenge · group average **93%**" in text
    assert "**61** check-in(s) reported" in text and "+2 more" in text and "<@12>" not in text
    assert "**14** member(s) checked in every required day" in text and "**1** member(s) completed Strict" in text
    assert "Strong Comebacks: <@20>" in text and "2 member(s) didn't complete" in text
    assert "*Do it scared.*\nSmall brave steps." in text and len(text) <= 2000
    empty = render_recap(week=W1, theme=THEME, eligible=[], lost=0, checkins=0, comebacks=[], next_theme=None)
    assert "Nobody finished" in empty and "Top progress" not in empty and "Mindset Minute" not in empty


@pytest.mark.parametrize("dry_run", [False, True])
async def test_recap_posted_tuesday_once_unless_dry_run(tmp_path, dry_run):
    bot = await make_bot(tmp_path, dry_run=dry_run)
    try:
        eid = await enroll_via_ui(bot)
        for d in range(4, 9):
            await report(bot, eid, W1.monday.replace(day=d), chi(2027, 1, d, 20))
        await tick_at(bot, chi(2027, 1, 12, 9, 1))
        await tick_at(bot, chi(2027, 1, 12, 9, 2))
        recaps = [m for m in posts(bot, BOARD_CH) if m.content and "MOMENTUM WEEKLY" in m.content]
        if dry_run:
            assert recaps == []
            cmd = bot.tree.get_command("admin", guild=bot.guild_obj).get_command("preview-recap")
            i = FakeInteraction(user=1)
            await cmd.callback(i, "2027-W01")
            assert "PREVIEW" in i.last() and "MOMENTUM WEEKLY · 2027-W01" in i.last()
        else:
            assert len(recaps) == 1
            text = recaps[0].content
            assert "**1** member(s) finished" in text and "**5** check-in(s) reported" in text
            assert f"<@{USER}>" in text and "Mindset Minute" in text
    finally:
        await bot.db.close()
