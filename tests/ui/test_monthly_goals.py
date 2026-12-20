"""Monthly goals (owner request 2026-12-09, docs/MONTHLY_GOALS_PLAN.md)."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from test_flows import GUILD, OTHER, USER, bot, enroll_via_ui, ids, press  # noqa: F401  (bot is a fixture)

from momentum_fleet.domain import monthly as mo
from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.render.monthly_chart import MonthBar, Panel, render_chart

D = Decimal


# ------------------------------------------------------------------ math


def test_week_share_spreads_what_is_left_over_the_days_left():
    days = frozenset({0, 2, 3})                     # Mon, Wed, Thu: 12 such days in January 2027
    w1 = WeekId(2027, 1)                            # Mon Jan 4: Mon, Wed, Thu = 3 days
    assert mo.week_share(w1, days, lambda _k: D(200), lambda _k, _d: D(0)) == 50
    w2 = w1.next()                                  # a slow first week (20 done): 180 left over 9 days
    assert mo.week_share(w2, days, lambda _k: D(200), lambda _k, _d: D(20)) == 60
    assert mo.week_share(w2, days, lambda _k: D(200), lambda _k, _d: D(90)) == 37      # ahead: it eases off


def test_week_that_crosses_two_months_adds_both_parts():
    week = WeekId.of(date(2027, 3, 29))             # Mon Mar 29 .. Sun Apr 4
    days = frozenset(range(7))
    targets = {"2027-03": D(31), "2027-04": D(30)}  # one a day in each month, on track so far
    done = {"2027-03": D(28), "2027-04": D(0)}
    share = mo.week_share(week, days, lambda k: targets[k], lambda k, _d: done[k])
    assert share == 3 + 4                           # Mar 29-31 and Apr 1-4


def test_month_end_suggestions():
    low = mo.suggest(D(200), D(110))
    assert low.percent == 55 and low.nudge_lower and low.lower_to == 140          # owner's example
    hit = mo.suggest(D(200), D(205))
    assert hit.nudge_raise and hit.raise_to == 220 and not hit.nudge_lower
    ok = mo.suggest(D(200), D(170))
    assert not ok.nudge_lower and not ok.nudge_raise and ok.lower_to < 200 < ok.raise_to


def test_bar_and_pace():
    assert mo.bar(D(130), D(200), "🟩") == "🟩" * 7 + "⬛" * 3
    assert mo.bar(D(0), D(200), "🟩") == "⬛" * 10
    assert mo.on_pace(D(50), D(200), frozenset({0, 2, 3}), date(2027, 1, 7)) == 200   # 3 of 12 days, 50 done


def test_chart_is_a_png():
    png = render_chart([Panel("Phone calls (calls)", [MonthBar("Nov", D(140), D(200)), MonthBar("Dec", D(210), D(200))])])
    assert png.startswith(b"\x89PNG")


# ------------------------------------------------------------------ buttons and the weekly card


FORM = {"goal": "📞 Phone calls", "target": "200 calls", "days": "Mon, Wed, Thu", "category": "Real estate"}


async def test_monthly_goal_joins_next_weeks_card_with_its_share(bot):  # noqa: F811
    i = await press(bot, f"mf:mo:addm:{USER}", modal=True, fields=FORM)
    assert "joins your goals card next week" in i.last()
    [g] = await bot.setup_svc.monthly.goals(GUILD, USER)
    assert (g.emoji, g.title, g.unit, g.days, g.category) == ("📞", "Phone calls", "calls", frozenset({0, 2, 3}),
                                                              "Real estate")
    await press(bot, "mf:su:open", ephemeral=False)
    i = await press(bot, "mf:su:fresh")             # the monthly goal is already in next week's draft
    assert "Phone calls" in i.last() and "No goals yet" not in i.last()
    await press(bot, "mf:su:review")
    i = await press(bot, "mf:su:confirm")
    assert "You're in for 2027-W01" in i.last()
    eid = (await bot.repos.enrollments.for_member_week(GUILD, USER, WeekId(2027, 1))).id
    goal = next(x for x in await bot.repos.enrollments.goals(eid) if x.lineage_key == g.lineage_key)
    assert goal.target == 50 and goal.eligible_days == frozenset({0, 2, 3}) and goal.group == "Real estate"
    wd = await bot.tracker_svc.week_data(eid, bot.clock.now())
    assert wd.month_notes == ((g.lineage_key, "0/200 Jan · ~17/day"),)      # Sun Jan 3: 200 over 12 days
    _, view, _ = bot.publisher.render(wd)
    assert f"mf:mo:view:{USER}" in ids(view)


async def test_monthly_buttons_are_owner_only(bot):  # noqa: F811
    for cid in (f"mf:mo:list:{USER}", f"mf:mo:add:{USER}", f"mf:mo:bars:{USER}", f"mf:mo:view:{USER}"):
        i = await press(bot, cid, user=OTHER)
        assert "another member's monthly goals" in i.last()


async def test_list_edit_order_and_remove(bot):  # noqa: F811
    await press(bot, f"mf:mo:addm:{USER}", modal=True, fields=FORM)
    await press(bot, f"mf:mo:addm:{USER}", modal=True,
                fields={"goal": "Open houses", "target": "4", "days": "Sat", "category": ""})
    a, b = await bot.setup_svc.monthly.goals(GUILD, USER)
    assert b.unit == "times" and b.days == frozenset({5})
    i = await press(bot, f"mf:mo:list:{USER}")
    assert "Phone calls" in i.last() and "200 calls a month" in i.last()
    await press(bot, f"mf:mo:up:{USER}:{b.id}")
    assert [g.title for g in await bot.setup_svc.monthly.goals(GUILD, USER)] == ["Open houses", "Phone calls"]
    await press(bot, f"mf:mo:edm:{USER}:{a.id}", modal=True, fields={**FORM, "target": "150 calls"})
    assert await bot.setup_svc.monthly.target(a, "2027-01") == 150
    await press(bot, f"mf:mo:rm:{USER}:{b.id}")
    assert [g.title for g in await bot.setup_svc.monthly.goals(GUILD, USER)] == ["Phone calls"]


async def test_bad_target_is_explained(bot):  # noqa: F811
    i = await press(bot, f"mf:mo:addm:{USER}", modal=True, fields={**FORM, "target": "lots of calls"})
    assert "should start with a number" in i.last()
    assert await bot.setup_svc.monthly.goals(GUILD, USER) == []


async def test_intro_lines_use_bars_in_their_color_and_switch_to_numbers(bot):  # noqa: F811
    await press(bot, f"mf:mo:addm:{USER}", modal=True, fields=FORM)
    await bot.repos.members.set_card_color(GUILD, USER, "🟪", bot.clock.now())
    lines = await bot.setup_svc.monthly.intro_lines(GUILD, USER, bot.clock.now())
    assert lines[0] == "🎯 **This month · January**" and lines[1] == "📞 Phone calls " + "⬛" * 10 + " 0/200"
    await press(bot, f"mf:mo:bars:{USER}")
    lines = await bot.setup_svc.monthly.intro_lines(GUILD, USER, bot.clock.now())
    assert lines[1] == "📞 Phone calls · 0/200"


async def test_month_end_check_and_keep_raise_lower(bot):  # noqa: F811
    from momentum_fleet.ui.monthly_ui import review_message
    await press(bot, f"mf:mo:addm:{USER}", modal=True, fields=FORM)
    [g] = await bot.setup_svc.monthly.goals(GUILD, USER)
    text, view = await review_message(bot, GUILD, USER, "2027-01", date(2027, 1, 31))
    assert "February starts this week" in text and "0/200" in text and "on pace for **0**" in text
    assert "want to try" in text                                                          # gentle lower nudge
    assert f"mf:mo:set:{USER}:{g.id}:2027-02:200" in ids(view)
    i = await press(bot, f"mf:mo:set:{USER}:{g.id}:2027-02:150")
    assert "150 calls" in i.last() and "February" in i.last()
    assert await bot.setup_svc.monthly.target(g, "2027-02") == 150
    assert await bot.setup_svc.monthly.target(g, "2027-03") == 150                     # it carries on
    assert await bot.setup_svc.monthly.target(g, "2027-01") == 200


def test_monthly_check_goes_out_the_sunday_before_the_week_of_the_1st():
    from momentum_fleet.ui.monthly_ui import check_month
    assert check_month(date(2027, 1, 31)) == "2027-01"     # Sun Jan 31: the week of Mon Feb 1
    assert check_month(date(2027, 2, 28)) == "2027-02"     # Sun Feb 28: the week of Mon Mar 1
    assert check_month(date(2027, 3, 28)) == "2027-03"     # Sun Mar 28: the week of Mon Mar 29 has Apr 1
    assert check_month(date(2027, 3, 21)) is None
    assert check_month(date(2027, 4, 1)) is None           # never on the 1st itself
    assert check_month(date(2027, 1, 30)) is None          # Saturdays never


async def test_monthly_check_is_queued_for_sunday_8am(bot):  # noqa: F811
    from momentum_fleet.ui.monthly_ui import queue
    await press(bot, f"mf:mo:addm:{USER}", modal=True, fields=FORM)
    sun_7am = datetime(2027, 1, 31, 13, 0, tzinfo=UTC)                 # Sun Jan 31, 7 AM Chicago
    await queue(bot, sun_7am)
    assert await bot.repos.outbox.get(f"monthly:review:{GUILD}:{USER}:2027-01") is None
    await queue(bot, sun_7am + timedelta(hours=1))
    item = await bot.repos.outbox.get(f"monthly:review:{GUILD}:{USER}:2027-01")
    assert item.next_attempt_utc == sun_7am + timedelta(hours=1)
    assert item.not_after_utc == datetime(2027, 2, 1, 18, 0, tzinfo=UTC)   # until sign-up closes Monday noon
    await queue(bot, datetime(2027, 2, 1, 14, 0, tzinfo=UTC))           # Feb 1: no old-style check any more
    assert await bot.repos.outbox.get(f"monthly:review:{GUILD}:{USER}:2027-01") is not None


async def test_offer_after_the_first_week_once(bot):  # noqa: F811
    from momentum_fleet.ui.monthly_ui import queue
    await enroll_via_ui(bot)
    await queue(bot, bot.clock.now())                                  # first week not over yet
    assert await bot.repos.outbox.get(f"monthly:offer:{GUILD}:{USER}") is None
    monday = datetime(2027, 1, 11, 6, 0, tzinfo=UTC)                   # Mon Jan 11, midnight Chicago
    await queue(bot, monday)
    item = await bot.repos.outbox.get(f"monthly:offer:{GUILD}:{USER}")
    assert item is not None and item.payload["what"] == "offer"
    assert item.next_attempt_utc == monday + timedelta(hours=8)        # 8 AM Chicago, never at night


async def test_chart_button_sends_an_image(bot):  # noqa: F811
    await press(bot, f"mf:mo:addm:{USER}", modal=True, fields=FORM)
    i = await press(bot, f"mf:mo:chart:{USER}:3")
    kind, kw = i.response.calls[0]
    assert kind == "send" and kw["ephemeral"] and kw["file"].filename == "monthly.png"


async def test_removed_goal_does_not_come_back_with_repeat_last_week(bot):  # noqa: F811
    from momentum_fleet.domain.goals import numeric
    await press(bot, f"mf:mo:addm:{USER}", modal=True, fields=FORM)
    [g] = await bot.setup_svc.monthly.goals(GUILD, USER)
    last_week = [numeric(g.lineage_key, "Phone calls", 50, "calls"), numeric("other", "Pages", 100, "pages")]
    await press(bot, f"mf:mo:rm:{USER}:{g.id}")
    goals, _ = await bot.setup_svc.monthly.apply_to_goals(GUILD, USER, WeekId(2027, 2), last_week, [])
    assert [x.title for x in goals] == ["Pages"]


async def test_intro_cards_get_the_button_once_after_deploy(bot):  # noqa: F811
    from momentum_fleet.ui.monthly_ui import queue
    await queue(bot, bot.clock.now())
    await queue(bot, bot.clock.now())
    item = await bot.repos.outbox.get(f"monthly:intros:{GUILD}:v3")
    assert item is not None and item.payload == {"what": "intros"}


async def test_goals_card_has_a_badge_with_the_picture_above_the_goals(bot):  # noqa: F811
    from momentum_fleet.render import layout
    eid = await enroll_via_ui(bot)
    wd = await bot.tracker_svc.week_data(eid, bot.clock.now())
    layout.AVATARS[USER] = "https://cdn.discordapp.com/avatars/42/x.png?size=128"
    try:
        (badge, goals), view, _ = bot.publisher.render(wd)      # one message, two parts (owner 2026-12-09)
        assert badge.thumbnail.url.endswith("size=128") and badge.title and not badge.description
        assert goals.title is None and goals.thumbnail.url is None and goals.description
        assert badge.color == goals.color
        rows = {}
        for b in view.children:
            rows.setdefault(b.row, []).append(b.label)
        assert rows[0] == ["Check in", "Numbers only"] and rows[1] == ["My intro", "My look"]
        assert rows[2] == ["Goal Details", "History"]
    finally:
        layout.AVATARS.pop(USER)


async def test_goals_cards_are_redrawn_once_after_deploy(bot):  # noqa: F811
    from momentum_fleet.ui.monthly_ui import deliver, queue
    eid = await enroll_via_ui(bot)
    await queue(bot, bot.clock.now())
    item = await bot.repos.outbox.get(f"monthly:trackers:{GUILD}:v4")
    assert item is not None and item.payload == {"what": "trackers"}
    calls = []
    real = bot.publisher.refresh_tracker
    bot.publisher.refresh_tracker = lambda i: calls.append(i) or real(i)
    assert await deliver(bot, item.payload) == 0
    assert calls == [eid]


async def test_quote_for_the_week_on_the_review_and_the_card(bot):  # noqa: F811
    from momentum_fleet.render import layout
    await press(bot, "mf:su:open", ephemeral=False)
    await press(bot, "mf:su:fresh")
    await press(bot, "mf:su:addm:habit", modal=True,
                fields={"title": "Gym", "emoji": "", "group": "", "spec": "Mon-Fri", "description": ""})
    i = await press(bot, "mf:su:review")
    assert "Want a quote for the week?" in i.last() and "mf:su:quote" in ids(i.view())
    i = await press(bot, "mf:su:quote")
    assert i.response.calls[0][1]["modal"].custom_id == "mf:su:quotem"
    i = await press(bot, "mf:su:quotem", modal=True, fields={"quote": "  Small   steps *every* day. "})
    assert r"Your quote for the week: *Small steps \*every\* day.*" in i.last()
    i = await press(bot, "mf:su:confirm")
    eid = (await bot.repos.enrollments.for_member_week(GUILD, USER, WeekId(2027, 1))).id
    wd = await bot.tracker_svc.week_data(eid, bot.clock.now())
    assert wd.quote == "Small steps *every* day."
    (goals,), _, _ = bot.publisher.render(wd)                   # no picture: the quote leads the card
    assert goals.description.startswith("*Small steps \\*every\\* day.*\n\n")
    layout.AVATARS[USER] = "https://cdn.discordapp.com/avatars/42/x.png?size=128"
    try:
        (badge, goals), _, _ = bot.publisher.render(wd)         # with a picture: on the badge, next to it
        assert badge.description == r"*Small steps \*every\* day.*" and "Small steps" not in goals.description
    finally:
        layout.AVATARS.pop(USER)
    assert await bot.repos.members.quote(GUILD, USER, "2027-W02") == ""          # once a week: next week asks again


async def test_last_weeks_quote_button(bot):  # noqa: F811
    now = bot.clock.now()
    await bot.repos.members.set_quote(GUILD, USER, "2026-W50", "Old one.", now)
    await bot.repos.members.set_quote(GUILD, USER, "2026-W52", "Keep going.", now)
    await press(bot, "mf:su:open", ephemeral=False)
    await press(bot, "mf:su:fresh")
    await press(bot, "mf:su:addm:habit", modal=True,
                fields={"title": "Gym", "emoji": "", "group": "", "spec": "Mon-Fri", "description": ""})
    i = await press(bot, "mf:su:review")
    assert "mf:su:quoterep" in ids(i.view())
    i = await press(bot, "mf:su:quoterep")
    assert "Your quote for the week: *Keep going.*" in i.last() and "mf:su:quoterep" not in ids(i.view())
    assert await bot.repos.members.quote(GUILD, USER, "2027-W01") == "Keep going."


# ------------------------------------------------------------------ 📅 Big Picture (owner 2026-12-12)


def test_big_picture_colors_and_months_on_target():
    from momentum_fleet.render.monthly_chart import (
        GREEN,
        RED,
        YearMonth,
        YearRow,
        months_on_target,
        render_big_picture,
        square_color,
    )
    from momentum_fleet.render.weekly_images import ORANGE, SOFT, TRACK
    assert square_color(YearMonth(D(20), D(20)), False) == GREEN
    assert square_color(YearMonth(D(16), D(20)), False) == ORANGE       # 80%+ is close
    assert square_color(YearMonth(D(10), D(20)), False) == RED
    assert square_color(YearMonth(D(5), D(20)), True) == SOFT           # this month is still going
    assert square_color(None, False) == TRACK
    months = [None, YearMonth(D(20), D(20)), YearMonth(D(10), D(20)), YearMonth(D(3), D(15))] + [None] * 8
    row = YearRow("Workouts", "workouts", months, started=D(20), now=D(15))
    assert months_on_target([row], current=3) == (1, 2)                  # March counted, April (current) not yet
    assert (row.done, row.planned) == (D(33), D(55))
    png = render_big_picture(2026, 3, [row] * 10)                         # up to 10 goals fit
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


async def test_big_picture_button_and_the_first_target_of_the_year(bot):  # noqa: F811
    await press(bot, f"mf:mo:addm:{USER}", modal=True, fields=FORM)
    svc = bot.setup_svc.monthly
    bot.clock.set(datetime(2027, 4, 14, 17, 0, tzinfo=UTC))             # mid-April
    today = await svc.today(GUILD, USER, bot.clock.now())
    (g,) = await svc.goals(GUILD, USER)
    await bot.repos.monthly.set_target(g.id, f"{today.year}-01", D(300))     # set in January...
    await bot.repos.monthly.set_target(g.id, mo.month_key(today), D(150))    # ...lowered this month
    (row,) = await svc.year_rows(GUILD, USER, today)
    assert (row.started, row.now) == (D(300), D(150))
    assert row.months[0].target == D(300) and all(m is None for m in row.months[today.month:])   # ahead: empty
    i = await press(bot, f"mf:mo:big:{USER}")
    kind, kw = i.response.calls[0]
    assert kind == "send" and kw["ephemeral"] and kw["file"].filename == "big-picture.png"
    i = await press(bot, f"mf:mo:big:{USER}", user=OTHER)
    assert "another member's monthly goals" in i.last()                  # owner only


async def test_card_footer_uses_the_servers_icon(bot, monkeypatch):  # noqa: F811
    from types import SimpleNamespace
    eid = await enroll_via_ui(bot)
    wd = await bot.tracker_svc.week_data(eid, bot.clock.now())
    (embed,), _, _ = bot.publisher.render(wd)
    assert embed.footer.text == "⚓ Momentum Crew" and embed.footer.icon_url is None     # no icon: the anchor stays
    icon = SimpleNamespace(icon=SimpleNamespace(url="https://cdn.discordapp.com/icons/1/a.png"))
    monkeypatch.setattr(bot, "get_guild", lambda gid: icon)
    (embed,), _, _ = bot.publisher.render(wd)
    assert embed.footer.text == "Momentum Crew" and embed.footer.icon_url.endswith("a.png")   # owner 2026-12-12


async def test_card_footer_shows_the_boat_up_close(bot, monkeypatch):  # noqa: F811
    from types import SimpleNamespace

    import discord

    from momentum_fleet.ui import boat_icon
    made = []

    async def fetch():
        return made

    async def create(*, name, image):
        assert image.startswith(b"\x89PNG") and len(image) < 256 * 1024       # Discord's limit for an emoji
        made.append(SimpleNamespace(name=name, url="https://cdn.discordapp.com/emojis/5.png"))
        return made[-1]
    monkeypatch.setattr(bot, "fetch_application_emojis", fetch)
    monkeypatch.setattr(bot, "create_application_emoji", create)
    await boat_icon.load(bot)
    await boat_icon.load(bot)
    assert len(made) == 1                                                     # made once, found again after a restart
    wd = await bot.tracker_svc.week_data(await enroll_via_ui(bot), bot.clock.now())
    (embed,), _, _ = bot.publisher.render(wd)
    assert embed.footer.text == "Momentum Crew" and embed.footer.icon_url.endswith("emojis/5.png")

    async def broken():
        raise discord.DiscordException("down")
    monkeypatch.setattr(bot, "boat_icon", None)
    monkeypatch.setattr(bot, "fetch_application_emojis", broken)
    await boat_icon.load(bot)                                                  # no crash: the server's icon or ⚓
    assert bot.boat_icon is None


async def test_monthly_goal_is_in_the_photo_list_and_keeps_the_choice(bot):  # noqa: F811
    """Owner 2026-12-20: the review said "Photo goals (0 of 5)" but the gym (a monthly goal) still needed a photo."""
    await press(bot, f"mf:mo:addm:{USER}", modal=True, fields=FORM)
    [g] = await bot.setup_svc.monthly.goals(GUILD, USER)
    await press(bot, "mf:su:open", ephemeral=False)
    await press(bot, "mf:su:fresh")
    await press(bot, "mf:su:addm:habit", modal=True,
                fields={"title": "Gym", "emoji": "", "group": "", "spec": "Mon-Fri", "description": ""})
    i = await press(bot, "mf:su:review")
    (sel,) = [x for x in i.view().children if getattr(x, "custom_id", "") == "mf:su:photo"]
    keys = {o.label: o.value for o in sel.options}
    assert "📷 Phone calls" in keys and "Photo goals (2 of 2)" in i.last()
    i = await press(bot, "mf:su:photo", values=[keys["📷 Gym"]])           # untick the monthly goal
    assert "Photo goals (1 of 2):** Gym." in i.last()
    await press(bot, "mf:su:confirm")
    eid = (await bot.repos.enrollments.for_member_week(GUILD, USER, WeekId(2027, 1))).id
    photo = {x.title: x.photo for x in await bot.repos.enrollments.goals(eid)}
    assert photo == {"Gym": True, "Phone calls": False}
    i = await press(bot, f"mf:mo:edm:{USER}:{g.id}", modal=True, fields={**FORM, "days": "every day"})
    photo = {x.title: x.photo for x in await bot.repos.enrollments.goals(eid)}
    assert photo["Phone calls"] is False                                   # editing it keeps the choice
