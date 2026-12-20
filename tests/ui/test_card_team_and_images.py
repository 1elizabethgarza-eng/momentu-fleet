"""Goals card: Numbers only button, 🤝 Your crew / ⚓ Fleet lines; Monday's two weekly images (2026-12-07)."""

from fractions import Fraction

import pytest
from test_buddy_flows import GUILD, W1, A, B, C, D, chi, make_bot, press, report, tick_at
from test_flows import ids

from momentum_fleet.domain.checkin import Entry, EntryStatus
from momentum_fleet.render import weekly_images as wi
from momentum_fleet.ui.publisher import tracker_view

PNG = b"\x89PNG\r\n\x1a\n"


@pytest.fixture
async def bot(tmp_path):
    b = await make_bot(tmp_path)
    yield b
    await b.db.close()


async def card(bot, uid):
    e = await bot.repos.enrollments.for_member_week(GUILD, uid, W1)
    ref = await bot.repos.messages.get(GUILD, "tracker", str(e.id))
    return e, bot.channels[ref[0]].messages[ref[1]]


# ------------------------------------------------------------------ Numbers only


async def test_numbers_only_button_switches_the_card_and_is_saved(bot):
    await tick_at(bot, chi(2027, 1, 4, 9))
    e, msg = await card(bot, A)
    assert f"mf:trk:style:{e.id}" in ids(msg.view) and "⬛" in msg.embed.description     # squares by default
    i = await press(bot, f"mf:trk:style:{e.id}", B, ephemeral=False)
    assert "belongs to another member" in i.last()
    assert not await bot.repos.members.numbers_only(GUILD, A)
    i = await press(bot, f"mf:trk:style:{e.id}", A, ephemeral=False)
    kind, kw = i.response.calls[0]
    text = kw["embeds"][-1].description
    assert kind == "edit" and "Pending" not in text and "M  T  W" not in text
    assert "0/5 · Gym 41" in text.split("\n") and "**My Progress**" in text     # no daily squares before the count
    assert await bot.repos.members.numbers_only(GUILD, A)
    labels = [getattr(x, "label", None) for x in kw["view"].children]
    assert "Show squares" in labels
    i = await press(bot, f"mf:trk:style:{e.id}", A, ephemeral=False)
    assert "⬛" in i.response.calls[0][1]["embeds"][-1].description
    assert not await bot.repos.members.numbers_only(GUILD, A)


async def test_color_button_is_owner_only_and_colors_the_squares(bot):
    """Owner 2026-12-09: 🎨 Color picks the done-square color; the week's color stays on the side bar."""
    await tick_at(bot, chi(2027, 1, 4, 9))
    e, msg = await card(bot, A)
    side = msg.embed.color
    assert f"mf:trk:color:{e.id}" in ids(msg.view)
    i = await press(bot, f"mf:trk:color:{e.id}", B)
    assert "belongs to another member" in i.last()
    i = await press(bot, f"mf:trk:color:{e.id}", A)
    assert f"mf:trk:colset:{e.id}:4" in ids(i.response.calls[0][1]["view"])        # 🟨 Yellow
    await press(bot, f"mf:trk:colset:{e.id}:4", B)
    assert await bot.repos.members.card_color(GUILD, A) is None                       # others can't set it
    await press(bot, f"mf:trk:colset:{e.id}:4", A)
    assert await bot.repos.members.card_color(GUILD, A) == "🟨"
    _, msg = await card(bot, A)
    ctx = bot.tracker_svc.tracker_context(await bot.tracker_svc.week_data(e.id, bot.clock.now()), bot.clock.now())
    assert ctx.theme.square == "🟨" and msg.embed.color == side                       # side bar keeps the week's
    await press(bot, f"mf:trk:colset:{e.id}:week", A)
    assert await bot.repos.members.card_color(GUILD, A) is None


def test_card_view_button_label_follows_the_style():
    def labels(v):
        return [getattr(x, "label", None) for x in v.children]
    assert "Numbers only" in labels(tracker_view(1, 0, 1)) and "Show squares" in labels(tracker_view(1, 0, 1, True))


# ------------------------------------------------------------------ Your crew / Fleet


async def test_crew_goals_then_boat_rank_after_pairing_and_hourly_refresh(bot):
    """Owner 2026-12-10/12: all weekly %. Crew Goals = everyone still in; ⛵ Your Boat = the boat's average, ranked."""
    await tick_at(bot, chi(2027, 1, 4, 12))
    _, msg = await card(bot, A)
    lines = msg.embed.description.split("\n")
    assert "⬛⬛⬛⬛⬛  0% · **Crew Goals**" in lines
    boats = f"⛵ Your boat sets sail Monday at <t:{int(chi(2027, 1, 4, 13).timestamp())}:t>"     # each reader's own time
    assert lines[-1] == boats and msg.embed.title.startswith("⚓ goals-41 · Week 1")
    assert not any(getattr(x, "label", None) == "My Boat" for x in msg.view.children)
    await tick_at(bot, chi(2027, 1, 4, 13))               # Monday 1 PM pairing
    (buddy,) = await bot.repos.buddies.buddies_of(GUILD, W1, A)
    edits = len(msg.edits)
    await tick_at(bot, chi(2027, 1, 4, 13, 30))           # not an hour yet
    assert len(msg.edits) == edits
    await tick_at(bot, chi(2027, 1, 4, 14, 1))
    _, msg = await card(bot, A)
    lines = msg.embed.description.split("\n")
    assert "⬛⬛⬛⬛⬛  0% · **⛵ Your Boat 🥇 1st**" in lines                      # every boat at 0%: tied first
    assert lines[-2] == " · ".join(f"⏳ <#{500 + u}>" + ("" if u == A else " 0%")      # ⏳ not yet (⛵ once in);
                                   for u in sorted([A, buddy]))                         # buddies show their % (owner 12-12)
    assert lines[-1].startswith("-# Crew Goals and Your Boat are averages")            # small gray note
    e_a = await bot.repos.enrollments.for_member_week(GUILD, A, W1)
    assert f"mf:bd:boat:{W1}:{A}" in ids(msg.view)                                    # ⛵ My Boat
    edits = len(msg.edits)
    await tick_at(bot, chi(2027, 1, 4, 15, 2))            # nothing changed: no edit
    assert len(msg.edits) == edits
    other = next(u for u in (A, B, C, D) if u not in (A, buddy))
    e = await bot.repos.enrollments.for_member_week(GUILD, other, W1)   # someone on the other boat checks in
    goal = (await bot.repos.enrollments.goals(e.id))[0]
    await bot.repos.checkins.publish(enrollment_id=e.id, local_date=W1.monday, required=True,
                                     submitted_at=chi(2027, 1, 4, 15), on_time=True,
                                     entries=[Entry(goal.lineage_key, W1.monday, EntryStatus.DONE)],
                                     goal_ids={goal.lineage_key: goal.goal_id})
    await tick_at(bot, chi(2027, 1, 4, 16, 3))
    assert len(msg.edits) == edits + 1
    lines = (await card(bot, A))[1].embed.description.split("\n")
    crew = next(x for x in lines if x.endswith("· **Crew Goals**"))
    assert not crew.startswith("⬛⬛⬛⬛⬛  0%")                                      # their goal counts
    assert any(x.endswith("· **⛵ Your Boat 🥈 2nd**") for x in lines)              # the other boat is ahead
    assert e_a.id


def test_rank_labels():
    from momentum_fleet.services.tracker_svc import rank_label
    assert [rank_label(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22)] == [
        "🥇 1st", "🥈 2nd", "🥉 3rd", "4th", "11th", "12th", "13th", "21st", "22nd"]


async def test_team_lines_skip_just_for_me_weeks(bot):
    e = await bot.repos.enrollments.for_member_week(GUILD, A, W1)
    theme = await bot.setup_svc.theme_for(GUILD, W1, bot.clock.now(), freeze=True)
    now = bot.clock.now()
    assert await bot.tracker_svc.team_lines(e, theme, now)
    from dataclasses import replace
    assert await bot.tracker_svc.team_lines(replace(e, personal=True), theme, now) == ()


# ------------------------------------------------------------------ Monday images


async def test_weekly_post_has_mindset_text_and_two_images(bot):
    await tick_at(bot, chi(2027, 1, 4, 13))
    for d in range(4, 11):
        for u in (A, B, C):
            await report(bot, u, W1.monday.replace(day=d), chi(2027, 1, d, 20))
    text, files, h = await bot.worker.weekly_post(W1, preview=True)
    assert text.splitlines()[1:] == ["## Week 1",
                                     "👥 **Momentum Crew Progress**: everyone's progress on their own weekly goals",
                                     "🧠 🟪 **Consistency** · *Small steps repeated become lasting change.*"]
    assert "PREVIEW" in text
    assert [n for n, _ in files] == ["crew-standings-2027-W01.png", "momentum-weekly-2027-W01.png"]
    assert all(b.startswith(PNG) for _, b in files)
    assert h == (await bot.worker.weekly_post(W1, preview=True))[2]
    assert await bot.accountability.finish_streaks(W1, [A]) == {A: 1}


def test_images_draw_full_empty_and_long_lists():
    people = [wi.PersonRow(i + 1, f"Member {i} 🌸", Fraction(100 - i), perfect=i == 0, streak=i % 4, comeback=i % 3 == 0)
              for i in range(55)]
    assert wi.standings_png(W1, people, 3).startswith(PNG)
    assert wi.standings_png(W1, [], 0, preview=True).startswith(PNG)
    crews = [wi.CrewRow(1, ("Ana", "Neil"), Fraction(94)), wi.CrewRow(2, ("Luz", "Carla", "Mia"), Fraction(86))]
    assert wi.crews_png(W1, "Focus", 5, Fraction(78), wi.BoatRecord(Fraction(95), ("Ana", "Ben"), 50), crews).startswith(PNG)
    assert wi.crews_png(W1, "Focus", 0, None, None, []).startswith(PNG)


def test_so_close_and_headline():
    def who(name, pct, made=True):
        return wi.PersonRow(wi.medal_level(Fraction(pct)), name, Fraction(pct), made=made)
    people = [who("Gold", 93), who("Steffi", 79), who("Liz", 73), who("Soleil", 68), who("Out", 69, made=False)]
    assert wi.so_close(people) == ["Steffi · 1% from silver", "Soleil · 2% from bronze"]
    assert wi.so_close([who("Almost", Fraction(899, 10))]) == ["Almost · 1% from gold"]      # never "0% from"
    assert wi.headline(5, 6) == "5 of 6 made the challenge!"
    assert wi.headline(6, 6) == "The whole crew made the challenge!" and "fresh start" in wi.headline(0, 4)


def test_boat_mates_names_shrink_to_fit():
    from PIL import Image, ImageDraw
    d = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    assert wi._names_font(d, ("Ana", "Ben"), 320) is wi.font(19, True)
    names = ("Josefine", "chloeyoh", "Steffi B")
    f = wi._names_font(d, names, 320)
    assert f is not wi.font(19, True) and sum(d.textlength(n, font=f) + 30 for n in names) <= 320


def test_the_logo_pieces_are_there():
    for name in ("crest", "boat", "wood", "copper"):
        assert wi._asset(name).width > 50


def test_clean_name_drops_emoji_keeps_accents():
    assert wi.clean_name("Luz 🌸 ✨") == "Luz"
    assert wi.clean_name("José María") == "José María"
    assert wi.clean_name("🔥🔥") == "Member"
    assert wi.clean_name("𝕊𝕠𝕝𝕖𝕚𝕝") == "Soleil"          # was "Member" on the pictures (2026-12-20)
