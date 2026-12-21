"""Pasted quick goals: one per line, with an optional time at the end (owner 2026-12-20)."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from momentum_fleet.domain.quick_list import day_end, day_of, read_line, read_list

TZ = ZoneInfo("America/Chicago")
NOW = datetime(2027, 1, 3, 13, 0, tzinfo=TZ)


@pytest.mark.parametrize(("line", "what", "due"), [
    ("Laundry 3 pm", "Laundry", "03 15:00"), ("Meet 15:30", "Meet", "03 15:30"), ("Meet 3:30", "Meet", "03 15:30"),
    ("- [ ] Call Mom in 30 min", "Call Mom", "03 13:30"), ("Walk in 1h 30m", "Walk", "03 14:30"),
    ("Email Neil by 5", "Email Neil", "03 17:00"), ("Dishes tonight", "Dishes", "03 21:00"),
    ("Sleep 1am", "Sleep", "04 01:00"), ("Bed by midnight", "Bed", "04 00:00"),
    ("Gym", "Gym", None), ("Read 20 min", "Read 20 min", None), ("Clean 20 min max", "Clean 20 min max", None),
    ("Read chapter 5", "Read chapter 5", None), ("2. Buy 3 apples", "Buy 3 apples", None),
    ("3 loads of laundry", "3 loads of laundry", None), ("3pm", "3pm", None),
])
def test_times_at_the_end_of_the_line(line, what, due):
    i = read_line(line, NOW, TZ)
    assert (i.what, i.due and f"{i.due:%d %H:%M}", i.late) == (what, due, False)


def test_a_time_that_is_gone_means_no_timer():
    i = read_line("Gym 7am", NOW, TZ)
    assert (i.what, i.due, i.late) == ("Gym", None, True)


def test_lists_and_the_4_am_day():
    assert [i.what for i in read_list("Laundry 3 pm\n\n  • Gym\n* **Read**\n", NOW, TZ)] == ["Laundry", "Gym", "Read"]
    late = datetime(2027, 1, 4, 3, 30, tzinfo=TZ)
    assert day_of(late, TZ) == NOW.date() and day_end(late, TZ) == datetime(2027, 1, 4, 4, 0, tzinfo=TZ)
    assert day_of(late.replace(hour=4), TZ) == late.date()
    assert day_of(NOW, TZ) == NOW.date()


@pytest.mark.parametrize(("line", "what", "due"), [
    ("Gym 📷", "Gym", None), ("📷 Gym", "Gym", None), ("Gym 📷 3 pm", "Gym", 15), ("Gym 3 pm 📷", "Gym", 15),
    ("- Gym📸", "Gym", None), ("Gym (photo)", "Gym", None), ("Gym 3 pm (Photo)", "Gym", 15), ("Gym (photo) 3 pm", "Gym", 15),
    ("Gym photo", "Gym", None), ("Gym 3 pm photo", "Gym", 15), ("Gym photo 3 pm", "Gym", 15),
    ("Clean kitchen photo proof", "Clean kitchen", None), ("Gym (photo proof) by 5", "Gym", 17), ("Gym, photo", "Gym", None),
])
def test_photo_proof_in_any_order(line, what, due):
    i = read_line(line, NOW, TZ)
    assert (i.what, i.due and i.due.hour, i.photo) == (what, due, True)


@pytest.mark.parametrize("line", ["Edit photo album", "Take photos", "Send a photo", "Take photo", "Photo",
                                  "Print family photo"])
def test_a_goal_about_photos_is_not_photo_proof(line):
    i = read_line(line, NOW, TZ)
    assert (i.what, i.photo) == (line, False)


def test_only_a_camera_is_no_goal():
    assert read_line("📷", NOW, TZ) is None and read_line("(photo)", NOW, TZ) is None
