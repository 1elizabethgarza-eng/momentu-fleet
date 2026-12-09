"""The 8 AM "📅 No check-in yesterday" notice is deleted once the member checks in (owner request 2026-12-09)."""

from datetime import timedelta

from test_flows import MON_9PM, PERSONAL, USER, bot, enroll_via_ui, press  # noqa: F401  (bot is a fixture)

from momentum_fleet.texts import messages


async def test_notice_deleted_on_next_check_in(bot):  # noqa: F811
    eid = await enroll_via_ui(bot)
    gid = bot.cfg.guild.guild_id
    now = MON_9PM + timedelta(hours=11)                       # Tuesday 8 AM Chicago
    bot.clock.set(now)
    msg = await bot.channels[PERSONAL].send(messages.MISSED_NOTICE.format(member=f"<@{USER}>"))
    key = f"strike:{gid}:{USER}:2027-W01:2027-01-04:1"
    await bot.repos.outbox.enqueue(dedupe_key=key, kind="dm", guild_id=gid, payload={}, due=now, now=now)
    item = await bot.repos.outbox.get(key)
    await bot.repos.outbox.mark_sent(item.id, now, msg.id)
    assert msg.id in bot.channels[PERSONAL].messages

    d = "2027-01-05"
    bot.clock.set(MON_9PM + timedelta(days=1))
    await press(bot, f"mf:ci:open:{eid}:{d}", ephemeral=False)
    await press(bot, f"mf:ci:zeroc:{eid}:{d}")
    await press(bot, f"mf:ci:pub:{eid}:{d}")
    assert msg.id not in bot.channels[PERSONAL].messages        # the notice is gone
