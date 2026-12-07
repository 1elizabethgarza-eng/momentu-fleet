"""Weekly mindset theme library with deterministic rotation and per-week overrides (master spec §4)."""

from __future__ import annotations

import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path

from .calendar import WeekId

PROGRESS_BAR_CELLS = 5
EMPTY_SQUARE = "⬛"   # dark grey, close to Discord's dark message box (owner request 2026-12-07)


@dataclass(frozen=True)
class Theme:
    name: str
    color: str
    square: str
    accent: str     # "#RRGGBB"
    quote: str
    line: str
    question: str = ""  # optional mid-week reflection question (reflection prompts are off by default)

    @property
    def accent_int(self) -> int:
        return int(self.accent.lstrip("#"), 16)

    def to_dict(self) -> dict[str, str]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, str]) -> Theme:
        return cls(**{k: data[k] for k in ("name", "color", "square", "accent", "quote", "line")},
                   question=data.get("question", ""))


@dataclass(frozen=True)
class ThemeLibrary:
    themes: tuple[Theme, ...]
    anchor: WeekId
    overrides: dict[str, str]  # ISO week string -> theme name

    def by_name(self, name: str) -> Theme:
        for t in self.themes:
            if t.name.casefold() == name.casefold():
                return t
        raise KeyError(f"No theme named {name!r}")

    def for_week(self, week: WeekId, override: str | None = None) -> Theme:
        name = override or self.overrides.get(str(week))
        if name:
            return self.by_name(name)
        index = (week.ordinal() - self.anchor.ordinal()) % len(self.themes)
        return self.themes[index]


def load_library(path: Path) -> ThemeLibrary:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    themes = tuple(Theme.from_dict(t) for t in data.get("theme", []))
    if not themes:
        raise ValueError(f"{path} defines no [[theme]] entries")
    names = [t.name.casefold() for t in themes]
    if len(set(names)) != len(names):
        raise ValueError("Theme names must be unique")
    for t in themes:
        int(t.accent.lstrip("#"), 16)  # validates hex
    lib = ThemeLibrary(themes, WeekId.parse(data.get("rotation_anchor", "2027-W01")), dict(data.get("overrides", {})))
    for wk, name in lib.overrides.items():
        WeekId.parse(wk)
        lib.by_name(name)
    return lib


def progress_bar(percent_0_100: float, theme: Theme, cells: int = PROGRESS_BAR_CELLS) -> str:
    """Emoji bar such as 🟧🟧🟧⬜⬜ (55.3% -> 3 of 5, as in the spec mockup).

    Rounds to the nearest cell, but a bar is only completely full at 100% and only completely
    empty at 0%, so it never overstates or hides progress.
    """
    p = max(0.0, min(100.0, percent_0_100))
    filled = int(p * cells / 100 + 0.5)
    if p < 100:
        filled = min(filled, cells - 1)
    if p > 0:
        filled = max(filled, 1)
    return theme.square * filled + EMPTY_SQUARE * (cells - filled)
