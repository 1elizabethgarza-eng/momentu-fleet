"""Approved copy must match docs/spec/Momentum_Fleet_Master_Spec.md verbatim (paragraph by paragraph)."""

import re
from pathlib import Path

import pytest

from momentum_fleet.texts import approved

SPEC = (Path(__file__).resolve().parents[2] / "docs" / "spec" / "Momentum_Fleet_Master_Spec.md").read_text(
    encoding="utf-8"
)


def _norm(text: str) -> str:
    text = text.replace("> ", "")              # blockquote markers
    text = re.sub(r"[ \t]+\n", "\n", text)       # markdown hard-break trailing spaces
    return re.sub(r"\s+", " ", text).strip()


# Owner 2026-12-09: the server was renamed Momentum Crew; the approved copy keeps its words with the new name.
SPEC_NORM = _norm(SPEC).replace("Momentum Fleet Challenge", "Momentum Crew Challenge")


def _paragraphs(text: str) -> list[str]:
    return [p for p in (s.strip() for s in text.split("\n\n")) if p and "{members}" not in p]


@pytest.mark.parametrize(
    "name,text",
    [
        ("CLOCK_IS_TICKING", approved.CLOCK_IS_TICKING.format(member="@Member")),
        ("CHALLENGE_LOST", approved.CHALLENGE_LOST.format(member="@Member")),
        ("CHALLENGE_NOT_COMPLETED", approved.CHALLENGE_NOT_COMPLETED),
        ("STRIKE_1_PRIVATE", approved.STRIKE_1_PRIVATE),
        ("STRIKE_2_PUBLIC", approved.STRIKE_2_PUBLIC.format(member="@Member")),
        ("REFLECTION_FOOTER", approved.REFLECTION_FOOTER),
        ("PRINCIPLE", approved.PRINCIPLE),
    ],
)
def test_paragraphs_verbatim_in_spec(name, text):
    for para in _paragraphs(text):
        assert _norm(para) in SPEC_NORM, f"{name}: not verbatim in spec: {para!r}"
