"""📻 Crew News (owner request 2026-12-30): the words of the weekly show the crew can listen to on Mondays (pure).

The crew lives in several countries: plain English, no slang, no "good morning", names instead of he/she. A low score or
being out of the challenge is never mentioned; a hard week only in the member's own words, always with a cheer.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field

MAX_BYTES = 4500          # Google reads at most 5,000 bytes in one request; about 5 minutes
QUOTE_MAX = 170
BOATS_NAMED = 3
SHOW_PERCENT = 50         # a boat below this gets its place, not its number
GOOD_SCORE = 70
JUMP = 5                  # points up from the last week that are worth a mention
NOT_A_NAME = frozenset("the and not just its you your who mrs miss mister doctor captain big little old new".split())
CHEERS = {"five": "{a} and {b} shared a high five.", "row": "{a} and {b} rowed together.",
          "fist": "{a} and {b} shared a fist bump."}


@dataclass(frozen=True)
class Person:
    name: str
    percent: int
    all_done: bool = False
    change: int | None = None      # points since their last week


@dataclass(frozen=True)
class Boat:
    place: int
    names: tuple[str, ...]
    percent: int


@dataclass(frozen=True)
class Review:
    name: str
    went_well: str = ""
    best: str = ""
    didnt: str = ""
    change: str = ""


@dataclass(frozen=True)
class Week:
    number: int
    people: int                                 # everyone with goals that week
    average: int | None = None
    average_before: int | None = None
    boats: Sequence[Boat] = ()
    scores: Sequence[Person] = ()               # only who made the challenge
    reviews: Sequence[Review] = ()
    cheers: Sequence[tuple[str, str, str]] = field(default=())   # (kind, name, name): only the ones sent back


def _plain(text: str) -> str:
    """Only what a voice can read: no links, mentions, emoji or formatting."""
    text = re.sub(r"<a?:\w+:\d+>|<[@#][!&]?\d+>|<t:\d+(?::\w)?>|https?://\S+", " ", text)
    text = "".join(ch if unicodedata.category(ch)[0] in "LMNPZ" or ch in "+%$€£=" else " "
                   for ch in unicodedata.normalize("NFKC", text) if ch not in "\ufe0f\u200d\u20e3")
    return " ".join(re.sub(r"[*_~`|>#\\\[\]{}]", " ", text).split())


def spoken_name(name: str) -> str:
    out = " ".join(re.sub(r"[^\w\s'’.-]", " ", _plain(name).replace("_", " ")).split()).strip(" .-'’")
    return out[:40] if any(ch.isalpha() for ch in out) else ""


def _fold(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(ch))


def without(text: str, left: Mapping[int, Collection[str]]) -> str:
    """The text without any sentence that names or tags someone who opted out (user id -> what they're called)."""
    words = set()
    for name in (n for names in left.values() for n in names):
        name = _fold(spoken_name(name))
        first = {name.split(" ")[0], re.split(r"[\W\d_]+", name)[0]}      # "Sue-J" is also "Sue"
        words |= ({w for w in first if len(w) >= 3 and w not in NOT_A_NAME} | {name}) - {""}
    names = "|".join(map(re.escape, sorted(words, key=len, reverse=True)))
    named = re.compile(rf"(?<!\w)(?:{names})(?:s|'s|’s)?(?!\w)") if words else None
    tagged = re.compile("<@!?(?:" + "|".join(map(str, left)) + ")>") if left else None
    kept = [s for s in re.split(r"(?<=[.!?])\s+|\n+", text)
            if not (named and named.search(_fold(s).replace("_", " "))) and not (tagged and tagged.search(s))]
    return "\n".join(kept)


def quote(text: str) -> str:
    """The member's own words, cut at a sentence (or a word) when long, ending like a sentence."""
    text = re.sub(r"\s+([.,!?;:])", r"\1", " ".join(x if x[-1] in ".,!?;:" else x + "."
                                                     for x in map(_plain, text.splitlines()) if x))
    if sum(ch.isalpha() for ch in text) < 2:
        return ""
    if len(text) > QUOTE_MAX:
        cut = text[:QUOTE_MAX]
        end = max(cut.rfind(x) for x in (". ", "! ", "? "))
        text = cut[:end + 1] if end >= 40 else cut[:cut.rfind(" ")].rstrip(" ,;:-") + "."
    return text[0].upper() + text[1:].rstrip(",;:")


def listed(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _pick(options: Sequence[str], week: Week, salt: int = 0) -> str:
    return options[(week.number + salt) % len(options)]


def _boats(week: Week) -> str:
    named = [b for b in week.boats if b.names][:BOATS_NAMED]
    if not named:
        return ""
    out = [_pick(("Now, the boats!", "Let's look at the boats.", "And now, the boat race!"), week)]
    places = {1: "In first place", 2: "In second place", 3: "In third place"}
    said: set[int] = set()
    for b in named:
        start = f"Also {places[b.place][0].lower()}{places[b.place][1:]}" if b.place in said else places.get(b.place)
        if start is None:
            break
        said.add(b.place)
        out.append(f"{start}{f', with {b.percent} percent' if b.percent >= SHOW_PERCENT else ''}: {listed(b.names)}."
                   + (" Congratulations!" if b is named[0] else ""))
    if len(week.boats) > len(named):
        out.append("And well done to every other boat for sailing all week.")
    return " ".join(out)


def _wins(week: Week) -> str:
    scores = sorted(week.scores, key=lambda p: (-p.percent, p.name.lower()))
    out = []
    if scores and scores[0].percent >= GOOD_SCORE:
        top = [p.name for p in scores if p.percent == scores[0].percent]
        out.append(f"The best score of the week was {scores[0].percent} percent, by {listed(top)}!")
    done = [p.name for p in scores if p.all_done]
    if done:
        out.append(f"{listed(done)} finished every single goal.")
    jumps = sorted((p for p in scores if (p.change or 0) >= JUMP), key=lambda p: (-(p.change or 0), p.name.lower()))
    if jumps:
        out.append(f"The biggest jump goes to {jumps[0].name}, up {jumps[0].change} points from last time. "
                   "Whatever you did, keep doing it!")
    return " ".join([_pick(("Let's talk about the wins.", "Time to celebrate.", "Here are this week's wins."), week), *out]
                    ) if out else ""


def _words(week: Week, wins: int, hard: int, focus: int) -> list[str]:
    """What members wrote. Everyone with a review is heard once before anyone is heard twice."""
    n = len(week.reviews)
    turn = [week.reviews[(i + week.number) % n] for i in range(n)]       # not always the same people first
    heard: set[str] = set()

    def choose(has, limit: int) -> list[Review]:
        found = sorted((r for r in turn if has(r)), key=lambda r: r.name in heard)[:limit]
        heard.update(r.name for r in found)
        return found
    out = []
    rows = choose(lambda r: quote(r.best) or quote(r.went_well), wins)
    if rows:
        said = [f"{r.name}'s best moment: {quote(r.best)}" if quote(r.best) else f"{r.name} said: {quote(r.went_well)}"
                for r in rows]
        out.append(" ".join([_pick(("Here is what went well, in your own words.", "Now, some good moments, in your own "
                                    "words."), week), *said]))
    if week.cheers:
        out.append(" ".join(["The crew cheered each other on, too.",
                             *(CHEERS[k].format(a=a, b=b) for k, a, b in week.cheers[:6] if k in CHEERS)]))
    rows = choose(lambda r: quote(r.didnt), hard)
    if rows:
        out.append(" ".join(["Some things were hard, and you were honest about it.",
                             *(f"{r.name} said: {quote(r.didnt)}" for r in rows),
                             f"{listed([r.name for r in rows])}, you are not alone. You showed up, and we are with you."]))
    rows = choose(lambda r: quote(r.change), focus)
    if rows:
        out.append(" ".join(["So, what is next? Here is what some of you are working on this week.",
                             *(f"{r.name}: {quote(r.change)}" for r in rows),
                             "If you see them in the channels, cheer them on!"]))
    return out


def script(week: Week) -> str:
    """The whole show, one paragraph per part. Shorter (fewer quotes) until it fits."""
    who = "One person was" if week.people == 1 else f"{week.people} of you were"
    avg = ""
    if week.average is not None and week.average >= SHOW_PERCENT:
        avg = f" The crew's average was {week.average} percent"
        up = week.average - week.average_before if week.average_before is not None else 0
        avg += f", up {up} {'point' if up == 1 else 'points'} from the week before!" if up > 0 else ". Nice work, everybody."
    start = [_pick(("Hello, crew! Welcome to Crew News, where we look back at our week together.",
                    "Hello, everyone! This is Crew News, the story of our week.",
                    "Welcome aboard! This is Crew News, and here is how our week went."), week)
             + " Wherever you are in the world, get comfortable, and let's sail.",
             f"{who} on board in week {week.number}.{avg}", _boats(week), _wins(week)]
    end = _pick(("That's the news, crew. It's a new week, and a fresh start for everyone. Set your goals, check in, and "
                 "look out for each other. See you next Monday!",
                 "That's all for this week. A new week is here, so choose your goals, and take one small step today. "
                 "See you next Monday!"), week)
    text = ""
    for wins, hard, focus in ((8, 4, 6), (6, 3, 4), (4, 2, 3), (3, 1, 2), (0, 0, 0)):
        words = _words(week, wins, hard, focus) if week.reviews or week.cheers else []
        text = "\n\n".join(p for p in [*start, *words, end] if p)
        if len(text.encode()) <= MAX_BYTES:
            break
    return text
