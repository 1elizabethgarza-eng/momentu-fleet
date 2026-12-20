"""Personal emoji rules (owner request 2026-12-12)."""

from momentum_fleet.domain import emojis


def test_twemoji_file_names():
    assert emojis.twemoji_code("🦋") == "1f98b"
    assert emojis.twemoji_code("🏔️") == "1f3d4"                      # U+FE0F dropped without a joiner
    assert emojis.twemoji_code("👩‍💻") == "1f469-200d-1f4bb"
    assert emojis.twemoji_code("🏳️‍🌈") == "1f3f3-fe0f-200d-1f308"   # kept inside a joined sequence


def test_blocked_list_with_admin_changes():
    assert all(emojis.is_blocked(x, {}) for x in ("🛟", "💀", "☠"))   # 🛟 is the card's "out" icon
    assert not emojis.is_blocked("🦋", {})
    assert emojis.is_blocked("🦋", {"🦋": True})
    assert not emojis.is_blocked("💩", {"💩": False})                    # an admin allowed it


def test_picks_are_unique_and_not_blocked():
    assert len(set(emojis.PICKS)) == len(emojis.PICKS) == 20
    assert not any(emojis.is_blocked(e, {}) for e in emojis.PICKS)
