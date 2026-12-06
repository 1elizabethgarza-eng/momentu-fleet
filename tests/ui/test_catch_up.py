"""Catching up on missed days (owner request 2026-12-06): statuses in the date list and a Next missing day button."""

from datetime import UTC, datetime

from test_flows import bot, enroll_via_ui, ids, press  # noqa: F401  (bot is a fixture)

WED_10AM = datetime(2027, 1, 6, 16, 0, tzinfo=UTC)    # Wednesday 10:00 Chicago: Mon and Tue were missed


async def test_catching_up_on_two_missed_days(bot):  # noqa: F811
    eid = await enroll_via_ui(bot)
    bot.clock.set(WED_10AM)
    i = await press(bot, f"mf:ci:open:{eid}:2027-01-06", ephemeral=False)
    assert "Still open to catch up: **Mon, Jan 4, Tue, Jan 5**" in i.last()

    i = await press(bot, f"mf:ci:date:{eid}:2027-01-06")
    options = {o.value: (o.label, o.description) for o in i.view().children[0].options}
    assert options["2027-01-04"] == ("❌ Mon, Jan 4", "needs check-in")
    assert options["2027-01-06"] == ("⏳ Wed, Jan 6", "due today by 11:59 PM")

    await press(bot, f"mf:ci:zeroc:{eid}:2027-01-04")
    i = await press(bot, f"mf:ci:pub:{eid}:2027-01-04")
    assert "late report" in i.last() and "1 more day(s) to catch up: Tue, Jan 5" in i.last()
    assert ids(i.edited[-1]["view"]) == [f"mf:ci:open:{eid}:2027-01-05"]

    await press(bot, f"mf:ci:zeroc:{eid}:2027-01-05")
    i = await press(bot, f"mf:ci:pub:{eid}:2027-01-05")
    assert "to catch up" not in i.last() and i.edited[-1]["view"] is None

    i = await press(bot, f"mf:ci:date:{eid}:2027-01-06")
    options = {o.value: (o.label, o.description) for o in i.view().children[0].options}
    assert options["2027-01-04"] == ("✅ Mon, Jan 4", "done (late)")
