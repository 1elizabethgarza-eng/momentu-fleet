"""The shared quick-goals card (owner 2026-12-20): one card, a bar each, private lists, sprints, few pings."""

import dataclasses
from datetime import timedelta
from types import SimpleNamespace

import discord
import pytest
from test_checkin_post import HookChannel
from test_flows import GUILD, USER, FakeInteraction, ids
from test_phase3_flows import SUN_9AM, make_bot, posts, tick_at
from test_reminders import QuickChannel

from momentum_fleet.config import AppConfig
from momentum_fleet.db.repos.quick_cards import QuickGoal
from momentum_fleet.domain.quick_list import day_of
from momentum_fleet.render import layout
from momentum_fleet.texts import reminders as rtxt
from momentum_fleet.ui import as_member, quick_ui
from momentum_fleet.ui.reminder_ui import post_panel
from momentum_fleet.ui.router import dispatch

QUICK = 960
OTHER = 43
AGO = f"<t:{int(SUN_9AM.timestamp())}:R>"     # "2 hours ago", right in every time zone


@pytest.fixture
async def bot(tmp_path):
    b = await make_bot(tmp_path, dry_run=True)
    b.channels[QUICK] = QuickChannel(QUICK, "quick-goals")
    yield b
    await b.db.close()


async def press(bot, custom_id, user=USER, message=None, **kw):
    i = FakeInteraction(custom_id, user=user, **kw)
    i.user.display_name = {USER: "Liz", OTHER: "Soleil"}.get(user, f"M{user}")
    i.channel_id, i.channel = QUICK, bot.channels[QUICK]
    if message is not None:
        i.message = message
    assert await dispatch(bot, i)
    return i


async def add(bot, text, user=USER):
    return await press(bot, "mf:qg:newm", user=user, modal=True, fields={"list": text})


def cards(bot):
    return [m for m in posts(bot, QUICK) if m.embed is not None]


def rings(bot):
    return [m for m in posts(bot, QUICK) if m.embed is None]


async def mine(bot, user=USER):
    zone = await quick_ui.qb.zone_of(bot, GUILD, user)
    return await bot.repos.quick_cards.for_day(GUILD, user, day_of(bot.clock.now(), zone))


async def tick_goals(bot, *goal_ids, user=USER):
    return await press(bot, f"mf:qg:tick:{(await mine(bot, user)).id}", user=user, values=[str(g) for g in goal_ids])


async def test_one_shared_card_updates_in_place(bot):
    await post_panel(bot, bot.channels[QUICK])
    i = await add(bot, "Workout in 30 min\nRead")
    (card,) = posts(bot, QUICK)                                  # the old panel made way for the card
    assert card.embed.title == "🎯 Quick goals" and "🟩" not in card.embed.description
    assert card.embed.description.endswith("\n-# 👋 Anyone can join")
    assert "⬛⬛⬛⬛⬛ **Liz** · 0/2" in card.embed.description and "Workout" not in card.embed.description
    assert ids(card.view) == ["mf:qg:new", "mf:qg:my", "mf:qg:sp:1", "mf:qg:see:1"]
    assert "⬜ Workout · <t:" in i.last() and "⬜ Read" in i.last()   # the private list
    await tick_goals(bot, 1)
    (card,) = posts(bot, QUICK)
    first = card.id
    assert "🟩🟩⬛⬛⬛ **Liz** · 1/2" in card.embed.description
    await add(bot, "Notes", user=OTHER)                           # someone joins: the same card, at the bottom
    (card,) = posts(bot, QUICK)
    assert card.id != first and card.embed.title == "🎯 Working together"
    assert card.content == "" or "joined" in card.content        # above the card, so phones show it
    assert "joined" not in card.embed.description
    await tick_goals(bot, 1, user=OTHER)
    (card,) = posts(bot, QUICK)
    assert "🟨🟨🟨🟨🟨 **Soleil** · 1/1 🎉" in card.embed.description and card.reactions == ["👏"]


async def test_only_your_own_list(bot):
    await add(bot, "Workout")
    i = await press(bot, f"mf:qg:tick:{(await mine(bot)).id}", user=OTHER, values=["1"])
    assert "belong to someone else" in i.last()
    i = await press(bot, "mf:qg:my", user=OTHER)
    assert i.last() == quick_ui.NOT_ON and ids(i.followups[-1]["view"]) == ["mf:qg:ping"]
    i = await press(bot, "mf:qg:see:1", user=OTHER)               # anyone can peek
    assert "**Liz** · 0/1\n⬜ Workout" in i.last() and i.response.calls[0][1]["ephemeral"]


async def test_the_card_becomes_one_line_when_everyone_is_done(bot):
    await add(bot, "A\nB")
    await add(bot, "C", user=OTHER)
    await tick_goals(bot, 1, 2)
    assert len(cards(bot)[0].view.children) == 4                  # Soleil still works
    await tick_goals(bot, 1, user=OTHER)
    m, start = posts(bot, QUICK)
    assert m.embed.description == f"🎉 **2 of you finished 3 goals** · {AGO}" and m.content is None
    assert ids(m.view) == ["mf:qg:see:1"]                         # their names: only their result
    assert start.embed.description == rtxt.PANEL and start.silent and not hasattr(start, "username")
    assert ids(start.view) == ["mf:qg:new", "mf:qg:ping"]         # nobody's name: the way in for everyone
    await tick_goals(bot, 1)                                      # a mis-tap undone: the card is back
    (m,) = posts(bot, QUICK)
    assert "**Liz** · 1/2" in m.embed.description and "**Soleil** · 1/1 🎉" in m.embed.description
    await tick_goals(bot, 1, 2)
    await add(bot, "D", user=77)                                  # someone new: a new card, the start card makes way
    old, new = posts(bot, QUICK)
    assert ids(old.view) == ["mf:qg:see:1"] and "3 goals" in old.embed.description
    assert "**M77** · 0/1" in new.embed.description


async def test_seventh_person_gets_a_second_card(bot):
    for u in range(100, 107):
        await add(bot, "A", user=u)
    a, b = cards(bot)
    assert a.embed.description.count("0/1") == 6 and b.embed.description.count("0/1") == 1


async def test_time_up_rings_once_for_goals_close_together(bot):
    await add(bot, "Call mom in 10 min\nDishes in 12 min\nRead in 40 min")
    await tick_at(bot, SUN_9AM + timedelta(minutes=10))
    await tick_at(bot, SUN_9AM + timedelta(minutes=13))
    (ping,) = rings(bot)
    assert ping.content == f"⏰ <@{USER}> · Call mom · Dishes" and [u.id for u in ping.allowed_mentions.users] == [USER]
    await tick_at(bot, SUN_9AM + timedelta(minutes=26))
    assert not rings(bot)                                         # gone after 15 minutes
    await tick_goals(bot, 3)
    await tick_at(bot, SUN_9AM + timedelta(minutes=41))
    assert not rings(bot)                                         # already done: no ping


async def test_sprint_from_start_to_again(bot):
    await add(bot, "Laundry in 15 min\nRead")
    await add(bot, "Notes", user=OTHER)
    await add(bot, "Emails", user=77)
    i = await press(bot, "mf:qg:sp:1")
    assert ids(i.view()) == ["mf:qg:spgo:1:10", "mf:qg:spgo:1:20", "mf:qg:spgo:1:30"]
    await press(bot, "mf:qg:spgo:1:20")
    i = await press(bot, "mf:qg:sp:1", user=OTHER)
    assert "You're in" in i.last() and ids(i.followups[-1]["view"]) == ["mf:qg:spout:1"]   # only Liz can stop it
    (card,) = cards(bot)
    d = card.embed.description
    assert "🟦" * 10 in d and "**Liz** · 0/2 ⏱️" in d and "**Soleil** · 0/1 ⏱️" in d and "**M77** · 0/1\n" in d + "\n"
    assert card.view.children[2].label == "Join sprint"
    await press(bot, "mf:qg:spgo:1:10", user=77)                  # only one at a time: this joins the running one
    await press(bot, "mf:qg:spout:1", user=77)
    await tick_at(bot, SUN_9AM + timedelta(minutes=16))
    assert not rings(bot) and "🟦🟦⬛" in cards(bot)[0].embed.description   # laundry waits for the end
    await tick_at(bot, SUN_9AM + timedelta(minutes=20))
    (ping,) = rings(bot)
    assert ping.content == f"⏱️ Time's up! <@{USER}> <@{OTHER}>\n⏰ <@{USER}> · Laundry"
    assert {u.id for u in ping.allowed_mentions.users} == {USER, OTHER}
    assert "🟦" not in cards(bot)[0].embed.description
    await press(bot, "mf:qg:spag:1", message=ping)
    assert rings(bot) and "**Liz** · 0/2 ⏱️" in cards(bot)[0].embed.description
    await press(bot, "mf:qg:spdn:1", user=OTHER, message=ping)
    assert not rings(bot)                                         # both answered
    board = await bot.repos.quick_boards.get(1)
    assert board.sprint.minutes == 20 and board.sprint.members == [USER]


async def test_sprint_stop_and_outsiders(bot):
    await add(bot, "A in 5 min")
    assert (await press(bot, "mf:qg:sp:1", user=OTHER)).last() == quick_ui.NOT_ON
    await press(bot, "mf:qg:spgo:1:30")
    await tick_goals(bot, 1)                                      # all done, but the sprint keeps the card open
    assert "🟦" in cards(bot)[0].embed.description
    await press(bot, "mf:qg:spstop:1")
    assert "finished 1 goal ·" in cards(bot)[0].embed.description and not rings(bot)


async def test_quiet_people_fade_and_come_back(bot):
    await add(bot, "A")
    await tick_at(bot, SUN_9AM + timedelta(minutes=59))
    assert not cards(bot)[0].embed.description.startswith("-# ")
    await tick_at(bot, SUN_9AM + timedelta(minutes=61))
    assert cards(bot)[0].embed.description.startswith("-# ⬛")
    await press(bot, "mf:qg:my")
    assert not cards(bot)[0].embed.description.startswith("-# ")


async def test_day_resets_at_4_am_quietly_and_goals_can_come_back(bot):
    await add(bot, "Taxes\nGym")
    await tick_goals(bot, 2)
    await tick_at(bot, SUN_9AM + timedelta(hours=18, minutes=30))   # 3:30 AM: still Sunday for a night owl
    assert len(cards(bot)[0].view.children) == 4
    n = cards(bot)[0].id
    await tick_at(bot, SUN_9AM + timedelta(hours=19, minutes=1))
    (m,) = posts(bot, QUICK)
    assert m.id == n and m.embed.description == f"🎉 **Liz** finished 1 goal · {AGO}\n{rtxt.INVITE}"
    assert ids(m.view) == ["mf:qg:new", "mf:qg:see:1", "mf:qg:ping"]   # an edit: nothing lights up at 4 AM
    bot.clock.set(SUN_9AM + timedelta(days=1))
    i = await press(bot, "mf:qg:my")
    btn = ids(i.followups[-1]["view"])[0]
    assert btn.startswith("mf:qg:carry:")
    i = await press(bot, btn)
    assert "⬜ Taxes" in i.last() and "Gym" not in i.last()
    assert "Bring back" not in " ".join(x.label for x in i.edited[-1]["view"].children if hasattr(x, "label"))
    old, new = cards(bot)
    assert ids(old.view) == ["mf:qg:see:1"] and rtxt.INVITE not in old.embed.description
    assert "**Liz** · 0/1" in new.embed.description


async def test_one_card_across_time_zones(bot):
    """Owner 2026-12-21: people live in different time zones, so whoever starts next joins the open card."""
    await add(bot, "Early")
    await tick_goals(bot, 1)
    await add(bot, "Late", user=OTHER)
    bot.clock.set(SUN_9AM + timedelta(hours=18, minutes=30))      # still Sunday for both
    await add(bot, "Later", user=OTHER)
    board = next(iter(await bot.repos.quick_boards.open(GUILD)))
    board.local_date -= timedelta(days=1)                         # opened while it was yesterday for someone
    await bot.repos.quick_boards.save(board)
    await add(bot, "New", user=77)
    assert len(await bot.repos.quick_boards.open(GUILD)) == 1


async def test_yesterdays_finishers_leave_an_open_card(bot):
    await add(bot, "Early")
    await add(bot, "X", user=OTHER)
    await tick_goals(bot, 1)
    late = await mine(bot, OTHER)                                 # Soleil's day started later than Liz's
    late.local_date += timedelta(days=1)
    async with bot.db.transaction():
        await bot.db.execute("UPDATE quick_card SET local_date = ? WHERE id = ?", (late.local_date.isoformat(), late.id))
    await tick_at(bot, SUN_9AM + timedelta(hours=19, minutes=1))
    (m,) = posts(bot, QUICK)
    assert "**Soleil** · 0/1" in m.embed.description and "Liz" not in m.embed.description


async def test_nobody_finished_anything_leaves_just_the_buttons(bot):
    await add(bot, "Taxes")
    await tick_at(bot, SUN_9AM + timedelta(hours=20))
    (m,) = posts(bot, QUICK)
    assert m.embed.description == rtxt.PANEL
    await add(bot, "Gym")
    assert len(posts(bot, QUICK)) == 1                            # replaced, not piled up


async def test_finish_my_day_and_removing_goals(bot):
    await add(bot, "A\nB\nC")
    await press(bot, f"mf:qg:rm:{(await mine(bot)).id}", values=["3"])
    await tick_goals(bot, 1)
    cid = (await mine(bot)).id
    assert "1/2" in (await press(bot, f"mf:qg:fin:{cid}")).last()
    await press(bot, f"mf:qg:fiy:{cid}")
    assert "finished 1 goal" in cards(bot)[0].embed.description
    assert (await add(bot, "D")).last() == quick_ui.CLOSED
    await add(bot, "X", user=OTHER)
    await press(bot, f"mf:qg:rm:{(await mine(bot, OTHER)).id}", user=OTHER, values=["1"])   # nothing left on it
    assert cards(bot)[-1].embed.description == rtxt.PANEL


async def test_limits_and_notes(bot):
    assert (await add(bot, "  \n ")).last() == quick_ui.NO_WHAT
    i = await add(bot, "Gym 7am\n" + "\n".join(f"T{n}" for n in range(30)))
    assert "No timer" in i.followups[-1]["content"] and "6 didn't fit" in i.followups[-1]["content"]
    assert (await add(bot, "one more")).last() == quick_ui.FULL
    assert "3 pm" in (await press(bot, "mf:qg:times")).last()


async def test_cards_from_before_the_change_move_over(bot):
    old = await bot.channels[QUICK].send(embed=discord.Embed(title="old"))
    card = await bot.repos.quick_cards.create(GUILD, USER, SUN_9AM.date(), "Liz", SUN_9AM)
    card.goals, card.channel_id, card.message_id = [QuickGoal(1, "Notes"), QuickGoal(2, "Gym")], QUICK, old.id
    await bot.repos.quick_cards.save(card, SUN_9AM)
    i = await press(bot, f"mf:qg:done:{card.id}")
    assert "⬜ Notes" in i.last()
    await tick_goals(bot, 1)
    (m,) = posts(bot, QUICK)
    assert "**Liz** · 1/2" in m.embed.description


async def test_deleted_card_message_comes_back_and_sweep(bot):
    await add(bot, "A\nB")
    await cards(bot)[0].delete()
    await tick_goals(bot, 1)
    assert "1/2" in cards(bot)[0].embed.description and cards(bot)[0].silent
    bot.clock.set(SUN_9AM + timedelta(days=4))
    assert await quick_ui.sweep(bot) == 1


async def test_online_dots(bot):
    await add(bot, "A")
    assert "🟢" not in cards(bot)[0].embed.description            # off until the owner turns the setting on
    bot.cfg = AppConfig(**{**{f: getattr(bot.cfg, f) for f in bot.cfg.__dataclass_fields__}, "online_dots": True})
    status = {USER: discord.Status.online}
    bot.get_guild = lambda _g: SimpleNamespace(roles=[], get_member=lambda u: SimpleNamespace(status=status[u]))
    await tick_at(bot, SUN_9AM + timedelta(minutes=1))
    assert cards(bot)[0].embed.description.startswith("🟢 ⬛")
    status[USER] = discord.Status.offline
    await tick_at(bot, SUN_9AM + timedelta(minutes=3))
    assert cards(bot)[0].embed.description.startswith("🟢 ⬛")     # they still feel there for a few minutes
    await tick_at(bot, SUN_9AM + timedelta(minutes=7))
    assert "🟢" not in cards(bot)[0].embed.description


async def test_data_deletion_takes_them_off_the_card(bot):
    await add(bot, "A")
    await add(bot, "B", user=OTHER)
    await press(bot, "mf:qg:spgo:1:10")
    async with bot.db.transaction():
        await bot.privacy_svc._forget_side_effects(USER)
    await tick_at(bot, SUN_9AM + timedelta(minutes=1))
    assert "Liz" not in cards(bot)[0].embed.description and (await bot.repos.quick_boards.get(1)).sprint.members == []


async def test_finishing_an_old_card_still_gets_its_line(bot):
    """Owner 2026-12-20: they ticked everything on their card from before the change and it just disappeared."""
    old = await bot.channels[QUICK].send(embed=discord.Embed(title="old"))
    card = await bot.repos.quick_cards.create(GUILD, USER, SUN_9AM.date(), "Liz", SUN_9AM)
    card.goals, card.channel_id, card.message_id = [QuickGoal(1, "A"), QuickGoal(2, "B")], QUICK, old.id
    await bot.repos.quick_cards.save(card, SUN_9AM)
    await tick_goals(bot, 1, 2)
    m, start = posts(bot, QUICK)
    assert m.embed.description == f"🎉 **Liz** finished 2 goals · {AGO}" and m.silent
    assert ids(m.view) == ["mf:qg:see:1"] and start.embed.description == rtxt.PANEL


async def test_private_list_buttons_fit_on_a_phone(bot):
    await add(bot, "Old one")
    bot.clock.set(SUN_9AM + timedelta(days=1))
    i = await add(bot, "Gym")
    rows = {}
    for b in i.followups[-1]["view"].children[2:]:
        rows.setdefault(b.row, []).append(b.label)
    assert rows == {2: ["Add", "Finish my day"], 3: ["Bring back 1", "Add photo", "Pings"]}


@pytest.fixture
def named(bot, monkeypatch):
    """Owner 2026-12-20: the card is posted with people's names and picture, not the bot's."""
    for uid, name in ((USER, "Liz"), (OTHER, "Soleil"), (77, "Steffi")):
        monkeypatch.setitem(layout.NAMES, uid, name)
        monkeypatch.setitem(layout.AVATARS, uid, f"https://cdn/{uid}.png")
    monkeypatch.setattr(as_member, "_hooks", {})
    bot.cfg = dataclasses.replace(bot.cfg, checkins_as_member=True)
    bot.channels[QUICK] = HookChannel(QUICK, "quick-goals")
    return bot


async def test_the_card_has_the_names_of_who_works(named):
    await add(named, "A\nB")
    (m,) = posts(named, QUICK)
    assert (m.username, m.avatar_url) == ("Liz", f"https://cdn/{USER}.png")
    assert m.content.startswith("⚡ Started quick goals, join in! 👀") and "Liz" not in m.content
    await tick_goals(named, 1)                                    # the webhook edits its own post
    (m,) = posts(named, QUICK)
    assert "**Liz** · 1/2" in m.embed.description and m.username == "Liz"
    await add(named, "C", user=OTHER)
    (m,) = posts(named, QUICK)
    assert (m.username, m.avatar_url) == ("Liz + Soleil", None)   # None: the webhook's own picture, the boat logo
    assert named.channels[QUICK].hooks[0].image[:4] == b"\x89PNG" and m.content.startswith("🤝 **Soleil** joined 👀")
    named.clock.set(SUN_9AM + timedelta(minutes=6))
    await quick_ui.qb.tick(named)
    assert not posts(named, QUICK)[0].content                     # the line goes after a few minutes
    await add(named, "D", user=77)
    (m,) = posts(named, QUICK)
    assert m.username == "Liz + 2 more" and len(named.channels[QUICK].hooks) == 1


async def test_named_card_closes_and_comes_back(named):
    await add(named, "A")
    await tick_goals(named, 1)
    m, start = posts(named, QUICK)
    assert not hasattr(start, "username") and start.embed.description == rtxt.PANEL
    assert m.embed.description == f"🎉 **Liz** finished 1 goal · {AGO}" and m.username == "Liz" and not m.content
    await add(named, "B")
    (m,) = posts(named, QUICK)
    assert "**Liz** · 1/2" in m.embed.description and m.username == "Liz" and not m.content and m.silent


async def test_named_card_falls_back_to_the_bot(named):
    named.channels[QUICK].allowed = False
    await add(named, "A")
    (m,) = posts(named, QUICK)
    assert not hasattr(m, "username") and m.content.startswith("⚡ **Liz** started quick goals 👀")


async def test_deleted_webhook_gets_a_new_card(named):
    await add(named, "A\nB")
    named.channels[QUICK].hooks[0].gone = True
    as_member._hooks.clear()
    await tick_goals(named, 1)
    assert any("**Liz** · 1/2" in m.embed.description for m in posts(named, QUICK))


async def test_a_forgotten_member_leaves_the_top_of_the_card(named):
    await add(named, "A")
    await add(named, "B", user=OTHER)
    async with named.db.transaction():
        await named.db.execute("DELETE FROM quick_card WHERE user_id = ?", (OTHER,))
        await named.repos.quick_boards.forget(GUILD, OTHER)
    await quick_ui.qb.tick(named)
    (m,) = posts(named, QUICK)
    assert m.username == "Liz" and "Soleil" not in m.embed.description
    async with named.db.transaction():
        await named.db.execute("DELETE FROM quick_card WHERE user_id = ?", (USER,))
        await named.repos.quick_boards.forget(GUILD, USER)
    await quick_ui.qb.tick(named)
    (m,) = posts(named, QUICK)
    assert not hasattr(m, "username") and m.embed.description == rtxt.PANEL


def test_the_form_tells_when_unfinished_goals_turn_red():
    """Owner 2026-12-28: the hour is each member's own, so they're told while they add their goals."""
    form = quick_ui._form("mf:qg:newm")
    text = "\n".join(x.content for x in form.children if isinstance(x, discord.ui.TextDisplay))
    assert "clear at 4 AM your time" in text and "shows in red on who-checked-in" in text
