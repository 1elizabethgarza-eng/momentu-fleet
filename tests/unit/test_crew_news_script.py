"""📻 Crew News: what the weekly show says, and what it never says (owner 2026-12-30)."""

import pytest

from momentum_fleet.domain.crew_news import (
    MAX_BYTES,
    Boat,
    Person,
    Review,
    Week,
    listed,
    quote,
    script,
    spoken_name,
    without,
)


def week(**kw):
    base = {"number": 1, "people": 8, "average": 79, "average_before": 75,
            "boats": [Boat(1, ("Ana", "Marco"), 84), Boat(2, ("Rosa", "Leo"), 77), Boat(3, ("Theo",), 40),
                      Boat(4, ("Zed",), 12)],
            "scores": [Person("Ana", 92), Person("Rosa", 95, True, 3), Person("Marco", 84, False, 15), Person("Leo", 31)],
            "reviews": [Review("Ana", went_well="I cooked at home 🥗", change="In bed by 10"),
                        Review("Leo", didnt="Getting up early")],
            "cheers": [("five", "Ana", "Rosa"), ("row", "Theo", "Leo")]}
    return Week(**{**base, **kw})


def test_the_show_has_the_week():
    t = script(week())
    for x in ("8 of you were on board in week 1", "79 percent, up 4 points",
              "In first place, with 84 percent: Ana and Marco.",
              "95 percent, by Rosa!", "Rosa finished every single goal", "jump goes to Marco, up 15 points",
              "Ana said: I cooked at home.", "Ana and Rosa shared a high five.", "Theo and Leo rowed together.",
              "Leo said: Getting up early.", "Leo, you are not alone", "Ana: In bed by 10."):
        assert x in t, x


def test_low_numbers_are_never_said():
    t = script(week())
    assert "31" not in t and "12 percent" not in t and "40" not in t and "Zed" not in t
    assert "In third place: Theo." in t and "every other boat" in t
    low = script(week(average=33, average_before=60, scores=[Person("Leo", 31, change=-20)], reviews=[], cheers=[]))
    assert "average" not in low and "31" not in low and "20" not in low
    assert "up" not in script(week(average=70, average_before=75, scores=[])).split("\n\n")[1]


@pytest.mark.parametrize("n", range(1, 7))
def test_neutral_words_every_week(n):
    """Members live in several countries: no time of day, no he or she."""
    t = f" {script(week(number=n)).lower()} "
    for word in ("good morning", "tonight", " he ", " she ", " his ", " her ", " out of the challenge"):
        assert word not in t
    assert t.startswith((" hello", " welcome"))


def test_ties_and_people_left_out():
    t = script(week(boats=[Boat(1, ("Ana",), 80), Boat(1, ("Leo",), 80), Boat(3, (), 70), Boat(4, ("Theo",), 60)]))
    assert "In first place, with 80 percent: Ana. Congratulations! Also in first place, with 80 percent: Leo." in t
    assert "third" not in t and "Theo said" not in t and ": ." not in t
    empty = script(Week(2, 1))
    assert "One person was on board" in empty and "boat" not in empty.split("\n\n")[1]


def test_everyone_who_wrote_is_heard():
    people = [f"Person{chr(65 + i)}" for i in range(10)]
    t = script(week(reviews=[Review(p, best="A good walk", didnt="The rain", change="Sleep") for p in people]))
    assert all(p in t for p in people)


def test_long_weeks_still_fit():
    long = "ñandú día " * 60
    t = script(week(reviews=[Review(f"Name{i}", long, long, long, long) for i in range(30)],
                    boats=[Boat(1, tuple(f"Sailor number {i}" for i in range(3)), 90)] * 13))
    assert len(t.encode()) <= MAX_BYTES and "See you next Monday" in t


def test_only_words_a_voice_can_read():
    assert quote("**Walked** <@123> every day 🎉 <:yay:99> https://x.com/a") == "Walked every day."
    assert quote("first line\nsecond, line!") == "First line. second, line!"
    assert quote("🎉🎉") == quote("") == quote("...") == ""
    cut = quote("One full sentence that is long enough to keep here. " + "word " * 60)
    assert cut == "One full sentence that is long enough to keep here."
    assert len(quote("word " * 100)) <= 171 and quote("word " * 100).endswith("word.")
    assert spoken_name("⚓ Liz ✨") == "Liz" and spoken_name("sue_j | 🌊") == "sue j" and spoken_name("🔥") == ""
    assert listed(["A"]) == "A" and listed(["A", "B", "C"]) == "A, B and C"


def test_no_sentence_names_someone_who_opted_out():
    """Owner 2026-12-30: a friend's review must not bring them back in."""
    left = {7: {"Ana María ✨"}, 8: {"sue-j"}, 9: set()}
    keep = "I walked every day."
    for bad in ("Thanks to Ana!", "ana maria was great.", "I loved ANA's note.", "Sue helped me.", "Sue-J rocks!",
                "Thanks <@7>!", "<@!9> cheered me on."):
        assert without(f"{keep} {bad} I read too.", left).split("\n") == [keep, "I read too."], bad
        assert without(bad, left) == ""
    for fine in ("Banana bread every day.", "I managed an analysis.", "I pursued it.", "<@77> helped."):
        assert without(fine, left) == fine
    assert without("The gym was good.", {1: {"The Rock"}}) and not without("The Rock ran.", {1: {"The Rock"}})
    assert without("Ana.\nTwo lines", {}) == "Ana.\nTwo lines"
