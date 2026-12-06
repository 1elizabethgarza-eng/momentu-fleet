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


async def test_recovery_buttons(bot):  # noqa: F811
    eid = await enroll_via_ui(bot)
    bot.clock.set(WED_10AM)
    i = await press(bot, f"mf:rc:full:{eid}", user=999)                # someone else tapped the public post
    assert "for the member this message is about" in i.last()
    i = await press(bot, f"mf:rc:full:{eid}")
    assert i.response.calls[0][1]["ephemeral"] and "Check-in · Wed, Jan 6" in i.response.calls[0][1]["embed"].title

    i = await press(bot, f"mf:rc:one:{eid}")
    pick = i.response.calls[0][1]["view"].children[0]
    assert pick.custom_id == f"mf:rc:onesel:{eid}:2027-01-06" and len(pick.options) == 2
    gym = next(o.value for o in pick.options if "Gym" in o.label)
    i = await press(bot, f"mf:rc:onesel:{eid}:2027-01-06", values=[gym])
    assert "Today's one thing: **🏋 Gym**" in i.last()

    i = await press(bot, f"mf:rc:mind:{eid}", user=999)                # Mindset Reset is fine for anyone
    assert "MINDSET RESET" in i.response.calls[0][1]["content"]


async def test_reminders_command(bot):  # noqa: F811
    from types import SimpleNamespace

    from test_flows import FakeInteraction
    cmd = bot.tree.get_command("reminders", guild=bot.guild_obj)
    i = FakeInteraction()
    await cmd.callback(i, SimpleNamespace(value="21:00"))
    assert "Saved" in i.last() and "9:00 PM" in i.last()
    i = FakeInteraction()
    await cmd.callback(i, None)                                          # just shows the current setting
    assert "9:00 PM" in i.last() and "Saved" not in i.last()
    i = FakeInteraction()
    await cmd.callback(i, SimpleNamespace(value="off"))
    assert "is **off**" in i.last()
