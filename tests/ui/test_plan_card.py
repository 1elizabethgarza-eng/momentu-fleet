"""Strict mode plan card (owner request 2026-12-09): % in the summary title, an orange card under 100%, and the
next check-in waits for the plan."""

from datetime import timedelta

from test_flows import MON_9PM, PERSONAL, USER, bot, enroll_via_ui, ids, press  # noqa: F401  (bot is a fixture)

from momentum_fleet.ui import plan_ui


def cards(bot):  # noqa: F811
    return [m for m in bot.channels[PERSONAL].messages.values()
            if m.embed is not None and m.embed.title == plan_ui.TITLE]


async def strict_enroll(bot):  # noqa: F811
    eid = await enroll_via_ui(bot)
    async with bot.db.transaction():
        await bot.db.execute("UPDATE enrollment SET strict = 1, mode = 'honor' WHERE id = ?", (eid,))   # no photos here
    return eid


async def test_under_100_card_then_plan_required_then_cleared(bot):  # noqa: F811
    eid = await strict_enroll(bot)
    bot.clock.set(MON_9PM)
    await press(bot, f"mf:ci:open:{eid}:2027-01-04", ephemeral=False)
    await press(bot, f"mf:ci:zeroc:{eid}:2027-01-04")
    await press(bot, f"mf:ci:pub:{eid}:2027-01-04")
    receipt = [m for m in bot.channels[PERSONAL].messages.values() if (m.content or "").startswith("✅")][0]
    assert receipt.content.startswith(f"✅ <@{USER}> · 0% · 0/")                   # % instead of "On time"
    (card,) = cards(bot)
    assert card.silent and card.embed.color.value == plan_ui.COLOR
    assert card.embed.description == plan_ui.QUESTIONS[0]                         # Monday's question
    assert ids(card.view) == [f"mf:pl:open:{eid}:2027-01-04"]

    bot.clock.set(MON_9PM + timedelta(days=1))
    i = await press(bot, f"mf:ci:open:{eid}:2027-01-05", ephemeral=False)
    assert "Write your plan first" in i.last()                                    # no plan, no next check-in
    assert ids(i.view()) == [f"mf:pl:open:{eid}:2027-01-04"]                      # button works even if card deleted

    i = await press(bot, f"mf:pl:open:{eid}:2027-01-04", user=43, ephemeral=False)
    assert "another member" in i.last()
    i = await press(bot, f"mf:pl:open:{eid}:2027-01-04", ephemeral=False)
    assert i.response.calls[0][0] == "modal"
    await press(bot, f"mf:pl:save:{eid}:2027-01-04", modal=True, fields={"plan": "Gym at 6 AM."})
    assert "> Gym at 6 AM." in card.embed.description and len(cards(bot)) == 1   # written into the card, silently

    ed = await bot.checkin_svc.open(eid, USER, bot.clock.now())
    keys = {g.title: g.lineage_key for g in ed.goals}
    d = "2027-01-05"
    await press(bot, f"mf:ci:open:{eid}:{d}", ephemeral=False)
    await press(bot, f"mf:ci:sel:{eid}:{d}:0", values=[keys["Gym"], keys["Book pages"]])
    await press(bot, f"mf:ci:st:{eid}:{d}:done")
    await press(bot, f"mf:ci:amtm:{eid}:{d}", modal=True, fields={keys["Book pages"]: "45"})
    i = await press(bot, f"mf:ci:pub:{eid}:{d}")
    assert "Check-in published" in i.last()
    assert not cards(bot)                                                          # old card gone, 100%: no new one
    assert any((m.content or "").startswith(f"✅ <@{USER}> · 100% · 2/2") for m in bot.channels[PERSONAL].messages.values())


async def test_no_card_without_strict(bot):  # noqa: F811
    eid = await enroll_via_ui(bot)
    bot.clock.set(MON_9PM)
    await press(bot, f"mf:ci:open:{eid}:2027-01-04", ephemeral=False)
    await press(bot, f"mf:ci:zeroc:{eid}:2027-01-04")
    await press(bot, f"mf:ci:pub:{eid}:2027-01-04")
    assert not cards(bot)
    assert any((m.content or "").startswith(f"✅ <@{USER}> · On time ·") for m in bot.channels[PERSONAL].messages.values())


async def test_skip_is_not_a_miss(bot):  # noqa: F811
    eid = await strict_enroll(bot)
    bot.clock.set(MON_9PM)
    ed = await bot.checkin_svc.open(eid, USER, bot.clock.now())
    keys = {g.title: g.lineage_key for g in ed.goals}
    d = "2027-01-04"
    await press(bot, f"mf:ci:open:{eid}:{d}", ephemeral=False)
    await press(bot, f"mf:ci:sel:{eid}:{d}:0", values=[keys["Gym"]])
    await press(bot, f"mf:ci:st:{eid}:{d}:done")
    await press(bot, f"mf:ci:sel:{eid}:{d}:0", values=[keys["Book pages"]])
    await press(bot, f"mf:ci:st:{eid}:{d}:skip")
    i = await press(bot, f"mf:ci:pub:{eid}:{d}")
    assert "Check-in published" in i.last()
    assert any((m.content or "").startswith(f"✅ <@{USER}> · 100% · 1/1 goals")
               for m in bot.channels[PERSONAL].messages.values())
    assert not cards(bot)                                     # skipped "Book pages" isn't a miss


async def test_week_signature_with_real_discord_ids(bot):  # noqa: F811
    """Real Discord IDs are ~1e18: summing several overflowed SQLite (live bug 2026-12-09)."""
    eid = await enroll_via_ui(bot)
    big = [1574281148702654584 - k for k in range(8)]   # 8 real-size IDs: their sum passes 2**63
    for uid in big:
        await bot.repos.members.ensure(1000, uid, bot.clock.now())
    async with bot.db.transaction():
        await bot.db.execute("UPDATE enrollment SET user_id = ? WHERE id = ?", (big[0], eid))
        cols = [r[1] for r in await bot.db.fetchall("PRAGMA table_info(enrollment)") if r[1] not in ("id", "user_id")]
        for uid in big[1:]:
            await bot.db.execute(f"INSERT INTO enrollment (user_id, {', '.join(cols)}) SELECT ?, {', '.join(cols)} "
                                 "FROM enrollment WHERE id = ?", (uid, eid))
    e = await bot.repos.enrollments.get(eid)
    assert await bot.repos.checkins.week_signature(e.guild_id, str(e.week))
