from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from momentum_fleet.domain.calendar import WeekId, get_zone
from momentum_fleet.domain.checkin import Entry, EntryStatus
from momentum_fleet.domain.goals import ALL_DAYS, WEEKDAYS, flexible, habit, numeric, one_time, parse_days
from momentum_fleet.domain.themes import load_library
from momentum_fleet.render import layout, tracker
from momentum_fleet.render.details import render_details
from momentum_fleet.render.receipt import render_receipt
from momentum_fleet.render.setup_summary import render_setup

ROOT = Path(__file__).resolve().parents[2]
W = WeekId(2026, 50)  # Mon 2026-12-07
D = W.days()
CHI = get_zone("America/Chicago")
WED_EVENING = datetime(2026, 12, 10, 3, 0, tzinfo=UTC)  # Wed 21:00 Chicago
THEME = load_library(ROOT / "themes.toml").by_name("Courage")


def mockup():
    goals = [
        flexible("gym", "Gym", 4, emoji="🏋", group="Morning Routine", sort=0),
        habit("read", "Reading", WEEKDAYS, emoji="📚", group="Morning Routine", sort=1),
        habit("water", "Water", WEEKDAYS, emoji="💧", group="Morning Routine", sort=2),
        habit("med", "Meditation", WEEKDAYS, emoji="🧘", group="Night Routine", sort=3),
        numeric("pages", "Book pages", 300, "pages", emoji="📖", group="Night Routine", sort=4),
    ]
    E = EntryStatus
    entries = [
        Entry("gym", D[0], E.DONE, Decimal(1)), Entry("gym", D[1], E.SKIP), Entry("gym", D[2], E.DONE, Decimal(1)),
        Entry("read", D[0], E.DONE, Decimal(1)), Entry("read", D[1], E.MISSED), Entry("read", D[2], E.DONE, Decimal(1)),
        *[Entry("water", D[i], E.DONE, Decimal(1)) for i in range(3)],
        *[Entry("med", D[i], E.DONE, Decimal(1)) for i in range(3)],
        Entry("pages", D[0], E.DONE, Decimal(100)), Entry("pages", D[1], E.SKIP), Entry("pages", D[2], E.DONE, Decimal(100)),
    ]
    return goals, entries


def ctx(goals, entries, now=WED_EVENING, required=None):
    req = frozenset(required if required is not None else D[:5])
    return tracker.TrackerContext(W, THEME, goals, entries, CHI, now, req, tracker.reported(entries))


def test_mockup_tracker_rows_and_totals():
    goals, entries = mockup()
    r = tracker.render(ctx(goals, entries))
    lines = r.description.split("\n")
    assert r.title == "⚓ Week 50 · Wednesday" and r.color == THEME.accent_int   # member's today
    assert "COURAGE" not in r.description and "Pending" not in r.description      # no theme line, no legend
    assert "🟧⏩🟧⬛⬛⬛⬛  2/4 · 🏋 Gym" in lines
    assert "🟧❌🟧⬛⬛➖➖  2/5 · 📚 Reading" in lines
    assert "🟧⏩🟧⬛⬛⬛⬛  200/300 · 📖 Book pages" in lines
    assert "**Morning Routine**" in lines and "**Night Routine**" in lines
    # (2/4 + 2/5 + 3/5 + 3/5 + 200/300) / 5 = 55.33% -> 55% (not the mockup's illustrative 56%)
    assert "🟧🟧🟧⬛⬛  55% · **My Progress**" in lines and r.footer == "⚓ Momentum Crew"
    assert r.description.endswith("**My Progress**") and "Share how today went" not in r.description
    after = tracker.render(ctx(goals, entries, now=datetime(2026, 12, 15, 3, 0, tzinfo=UTC)))
    assert after.title == "⚓ Week 50"                                            # week over: no day


def test_unreported_after_deadline_and_never_future():
    goals = [habit("g", "Gym", WEEKDAYS)]
    fri_evening = datetime(2026, 12, 12, 3, 0, tzinfo=UTC)  # Fri 21:00: Mon-Wed past deadline, Thu due Fri noon
    r = tracker.render(ctx(goals, [Entry("g", D[0], EntryStatus.DONE, Decimal(1))], now=fri_evening))
    assert "🟧❔❔❔⬛➖➖  1/5 · Gym" in r.description


def test_weekday_header_never_forms_flags():
    header = tracker.weekday_header(tracker.HEADER_EMOJI)
    assert "\U0001F1F9\U0001F1FC" not in header  # T+W would render as the Taiwan flag
    assert header.count(tracker.INVISIBLE_SEPARATOR) == 6
    assert tracker.weekday_header(tracker.HEADER_PLAIN) == "M T W T F S S"
    assert tracker.weekday_header() == " ".join("ＭＴＷＴＦＳＳ")      # default: white letters (owner 2026-12-09)


def profile(n):
    kinds = [
        lambda i: habit(f"k{i}", f"Habit goal number {i} 💪", WEEKDAYS, emoji="🏋️‍♀️", group=f"Group {i // 5}"),
        lambda i: flexible(f"k{i}", f"Flexible {i} with a long title here", 3, emoji="📚", group=f"Group {i // 5}"),
        lambda i: numeric(f"k{i}", f"Pages {i}", 1250, "pages", emoji="📖", group=f"Group {i // 5}"),
        lambda i: one_time(f"k{i}", f"Task {i}", due_day=4, emoji="✅"),
    ]
    goals = [kinds[i % 4](i).with_sort(i) for i in range(n)]
    entries = [Entry(g.lineage_key, d, EntryStatus.DONE, Decimal(1)) for g in goals for d in D[:3] if g.eligible_on(d)]
    return goals, entries


@pytest.mark.parametrize("n", [4, 10, 15, 25, 50])
def test_goal_profiles_fit_discord_limits(n):
    goals, entries = profile(n)
    c = ctx(goals, entries)
    first = tracker.render(c)
    assert first.page_count == -(-n // tracker.TRACKER_PAGE_SIZE)
    for p in range(first.page_count):
        r = tracker.render(c, page=p)
        assert layout.discord_len(r.description) <= layout.EMBED_DESCRIPTION_MAX
        assert layout.discord_len(r.description) + layout.discord_len(r.title) <= layout.EMBED_TOTAL_MAX
        assert r.description.endswith("**My Progress**")
    for page in render_details(goals, entries, W):
        assert layout.discord_len(page) <= layout.EMBED_DESCRIPTION_MAX
    text, pages = render_setup(week=W, theme=THEME, tz=CHI, goals=goals, groups=[], active_days=WEEKDAYS)
    assert layout.discord_len(text) <= layout.EMBED_DESCRIPTION_MAX and pages >= 1


def test_receipt_states_date_and_timing():
    goals, entries = mockup()
    text = render_receipt(member_mention="<@1>", week=W, day=D[2], required=True, on_time=False, theme=THEME,
                          goals=goals, all_entries=entries)
    assert text == "⏰ <@1> · Late · 5/5 goals · Wed, Dec 9"
    rest = render_receipt(member_mention="<@1>", week=W, day=D[5], required=False, on_time=True, theme=THEME,
                          goals=goals, all_entries=[])
    assert rest == "🌿 <@1> · Rest day · 0/0 goals"
    on_time = render_receipt(member_mention="<@1>", week=W, day=D[2], required=True, on_time=True, theme=THEME,
                             goals=goals, all_entries=entries)
    assert on_time == "✅ <@1> · On time · 5/5 goals"
    fixed = render_receipt(member_mention="<@1>", week=W, day=D[2], required=True, on_time=True, theme=THEME,
                           goals=goals, all_entries=entries, corrected=True)
    assert fixed == "✅ <@1> · On time · 5/5 goals · ✏️ corrected"


def test_details_show_full_title_and_daily_amounts():
    goals, entries = mockup()
    long = flexible("x", "A very long goal title that is truncated in the tracker", 2, description="Why it matters")
    text = "\n".join(render_details([*goals, long], entries, W))
    assert "A very long goal title that is truncated in the tracker" in text and "> Why it matters" in text
    assert "Daily: Mon 100, Wed 100" in text


def test_split_text_respects_limit():
    chunks = layout.split_text(["x" * 1500, "y" * 1500, "z" * 10], 2000)
    assert len(chunks) == 2 and all(len(c) <= 2000 for c in chunks)


@pytest.mark.parametrize("text, days", [
    ("Mon-Fri", WEEKDAYS), ("every day", ALL_DAYS), ("weekends", frozenset({5, 6})),
    ("Mon, Wed, Fri", frozenset({0, 2, 4})), ("tue thu", frozenset({1, 3})), ("Sat–Sun", frozenset({5, 6})),
])
def test_parse_days(text, days):
    assert parse_days(text) == days


@pytest.mark.parametrize("bad", ["Funday", "Fri-Mon", ","])
def test_parse_days_rejects(bad):
    with pytest.raises(ValueError):
        parse_days(bad)



def test_setup_card_labels_the_registration_deadline_clearly():
    theme = load_library(ROOT / "themes.toml").themes[0]
    text, _ = render_setup(week=WeekId(2027, 2), theme=theme, tz=CHI, goals=[], groups=[], active_days=WEEKDAYS)
    assert "Registration closes: Mon, Jan 11 · 11:59 AM" in text and "Deadline:" not in text


def test_one_time_due_day_shown_on_setup_card_and_tracker():
    from momentum_fleet.render.setup_summary import target_text
    laundry = one_time("k1", "Laundry", due_day=2)
    assert target_text(laundry) == "once · due Wed"
    assert target_text(one_time("k2", "Taxes", due_day=4, strict=True)) == "once · due Fri (strict)"
    assert target_text(one_time("k3", "Call mom")) == "once"
    assert laundry.due_text() == "due Wed" and habit("k4", "Gym", WEEKDAYS).due_text() == ""


def test_tracker_shows_badge_line_before_legend():
    import dataclasses
    goals, entries = mockup()
    c = dataclasses.replace(ctx(goals, entries), badges="🔥 3-week check-in streak")
    lines = tracker.render(c).description.split("\n")
    i = lines.index("🔥 3-week check-in streak")
    assert lines[i - 1].endswith("**My Progress**") and i == len(lines) - 1
    assert "🔥" not in tracker.render(ctx(goals, entries)).description


def test_board_lists_late_joiners_with_everyone():
    """Owner 2026-12-09: the board is a status of who checked in; "just for me" members are listed like everyone."""
    from datetime import date

    from momentum_fleet.render.status_board import BoardRow, BoardStatus, render_board
    rows = [BoardRow(1, BoardStatus.CHECKED_IN), BoardRow(2, BoardStatus.PENDING),
            BoardRow(7, BoardStatus.CHECKED_IN, personal=True), BoardRow(9, BoardStatus.REST, personal=True)]
    lines = render_board(date(2027, 1, 5), rows, board_tz_label="America/Chicago")[0].splitlines()
    assert lines == ["## Tuesday Check-ins · 2/3", "-# Jan 5 · Everyone with a goals card",
                     "✅ <@1>", "✅ <@7>", "⏳ <@2>", "😴 <@9>"]


def test_board_marks_one_per_missed_check_in():
    """Owner 2026-12-12: ⏳ still has time, 👀 per missed check-in, one 🛟 once out (12-19), ⭐ out with every missed day
    made up. Late check-ins take marks off (the caller counts misses)."""
    from datetime import date

    from momentum_fleet.render.status_board import BoardRow, BoardStatus, render_board
    rows = [BoardRow(1, BoardStatus.CHECKED_IN), BoardRow(2, BoardStatus.COMEBACK),
            BoardRow(3, BoardStatus.LOST, misses=4), BoardRow(4, BoardStatus.OVERDUE, misses=2),
            BoardRow(5, BoardStatus.PENDING, misses=1), BoardRow(6, BoardStatus.CHECKED_IN, misses=1),
            BoardRow(8, BoardStatus.OVERDUE, misses=1)]
    lines = render_board(date(2027, 1, 5), rows, board_tz_label="America/Chicago")[0].splitlines()
    assert lines == ["## Tuesday Check-ins · 2/5", "-# Jan 5 · Everyone with a goals card",
                     "✅👀 <@6>", "✅ <@1>", "⏳👀 <@5>",
                     "👀👀 <@4>", "👀 <@8>", "🛟 <@3>", "⭐ <@2>"]


def test_board_shows_quick_goals():
    """Owner 2026-12-28: "⚡ 8/10" by day, 💯 for all of them, "unfinished" in red at the end of the list at night."""
    from datetime import date

    from momentum_fleet.render.status_board import BoardRow, BoardStatus, render_board
    ok = BoardStatus.CHECKED_IN
    rows = [BoardRow(1, ok, quick=(8, 10), quick_over=True), BoardRow(2, ok, quick=(5, 5), quick_over=True),
            BoardRow(3, ok), BoardRow(4, BoardStatus.PENDING, quick=(2, 6)),
            BoardRow(5, BoardStatus.LOST, misses=3), BoardRow(6, BoardStatus.PENDING, quick=(0, 1), quick_over=True)]
    lines = render_board(date(2027, 1, 5), rows, board_tz_label="America/Chicago")[0].splitlines()
    assert lines == ["## Tuesday Check-ins · 3/5", "-# Jan 5 · ⚡ quick goals",
                     "✅ <@2> · ⚡ 💯", "✅ <@3>", "⏳ <@4> · ⚡ 2/6", "🛟 <@5>",
                     "✅ <@1> · 🔴 **8/10 unfinished**", "⏳ <@6> · 🔴 **0/1 unfinished**"]
    linked = render_board(date(2027, 1, 5), rows, board_tz_label="America/Chicago", quick_channel=77)[0].splitlines()
    assert linked[1] == "-# Jan 5 · <#77>" and linked[2:] == lines[2:]        # one tap to quick-goals
    none = render_board(date(2027, 1, 5), rows[2:3], board_tz_label="America/Chicago", quick_channel=77)[0].splitlines()
    assert none[1] == "-# Jan 5 · Everyone with a goals card"                 # nobody set any: no link


def test_known_names_show_as_plain_text():
    """Owner 2026-12-09: muted mentions showed as "@Unknown User"; a known name is shown in bold instead."""
    from momentum_fleet.render import layout
    layout.NAMES[77] = "Steffi_*"
    try:
        assert layout.mention(77) == r"**Steffi\_\***"
        assert layout.mention(78) == "<@78>"       # not looked up yet: still a mention
        assert layout.mention(-1) == "_former member_"
    finally:
        layout.NAMES.pop(77)



def test_only_check_in_days_get_letters_and_squares_and_once_a_week_gets_one_box():
    """Owner 2026-12-12: Mon–Fri shows five letters and five squares; once-a-week goals get a single box."""
    import dataclasses
    goals, entries = mockup()
    goals = [*goals, flexible("mom", "Call mom", 1, emoji="📞"), one_time("dentist", "Book dentist", emoji="🦷")]
    entries = [*entries, Entry("mom", D[1], EntryStatus.DONE, Decimal(1))]
    lines = tracker.render(dataclasses.replace(ctx(goals, entries), active_days=WEEKDAYS)).description.split("\n")
    assert lines[0] == tracker.weekday_header(days=WEEKDAYS) and lines[0].count("Ｔ") == 2   # M T W T F
    assert "🟧❌🟧⬛⬛  2/5 · 📚 Reading" in lines                                       # no weekend squares
    assert f"{THEME.square}  1/1 · 📞 Call mom" in lines and "⬛  0/1 · 🦷 Book dentist" in lines
    every_day = tracker.render(ctx(goals, entries)).description.split("\n")
    assert every_day[0] == tracker.weekday_header() and "🟧❌🟧⬛⬛➖➖  2/5 · 📚 Reading" in every_day


def test_proof_card_says_photos_first_from_week_51():
    """Owner 2026-12-13: Proof members see "post your photos first, then check in" on their goals card."""
    from momentum_fleet.render import tracker as tr
    assert tr.PHOTOS_FIRST.startswith("-# 📷 Post today's photos first") and str(tr.PHOTO_LINKING_FROM) == "2026-W51"


def test_a_habit_kept_on_a_rest_day_gets_its_box():
    """Owner 2026-12-20: Mon–Thu check-ins with Mon–Fri habits ("✅ Keep them") showed 0/5 with 4 boxes."""
    import dataclasses
    mon_thu = frozenset({0, 1, 2, 3})
    goals = [habit("water", "Water", WEEKDAYS, emoji="🚰"), flexible("gym", "Gym", 1, emoji="🏋")]
    lines = tracker.render(dataclasses.replace(ctx(goals, [], required=D[:4]), active_days=mon_thu)).description
    lines = lines.split("\n")
    assert lines[0] == tracker.weekday_header(days=WEEKDAYS)                    # Friday's letter is back
    (water,) = [x for x in lines if "Water" in x]
    assert water.split("  ")[0].count("⬛") + water.split("  ")[0].count("❔") == 5 and "0/5" in water
    only = [habit("read", "Read", mon_thu)]                                     # nothing on a rest day: as before
    assert tracker.render(dataclasses.replace(ctx(only, [], required=D[:4]), active_days=mon_thu)).description \
        .split("\n")[0] == tracker.weekday_header(days=mon_thu)
