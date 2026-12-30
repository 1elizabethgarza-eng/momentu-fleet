"""Who may do what, and which Discord permissions the bot needs where. Pure: no Discord imports."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

BASE = frozenset({"view_channel", "send_messages", "embed_links", "read_message_history"})

# Logical channel -> permissions the bot needs there. Manage Channels only on the My Goals category, to create
# new members' personal channels (owner decision 2026-12-06). The bot never needs Manage Roles.
REQUIRED: dict[str, frozenset[str]] = {
    "main_board": BASE,
    "read_rules": BASE | {"pin_messages"},
    "pause_vacation": BASE,
    "daily_status": BASE,
    "new_week_goals": BASE,
    "weekly_leaderboard": BASE,
    "personal": BASE | {"pin_messages", "attach_files"},
    "introductions": BASE,
    "podcast": BASE | {"attach_files"},
    "quick_goals": BASE | {"pin_messages"},          # the Reminders panel is pinned there
    "watchers": BASE,                                # 👀 Watching from the Dock list (owner 2026-12-12)
    "fun_things": BASE,                              # 😄 real-fun-things: the Friday invite (owner 2026-12-29)
}
REQUIRED["my_goals_category"] = REQUIRED["personal"] | {"manage_channels"}
REQUIRED["inactive_category"] = REQUIRED["my_goals_category"]   # goals channels quiet for 14 days move here
REQUIRED["pause_category"] = REQUIRED["my_goals_category"]      # goals channels of members on a pause move here


def missing(channel_key: str, granted: Iterable[str]) -> list[str]:
    return sorted(REQUIRED[channel_key] - set(granted))


@dataclass(frozen=True)
class Actor:
    user_id: int
    role_ids: frozenset[int]
    is_guild_owner: bool = False


def is_admin(actor: Actor, admin_role_ids: Iterable[int], admin_user_ids: Iterable[int]) -> bool:
    return actor.is_guild_owner or actor.user_id in set(admin_user_ids) or bool(actor.role_ids & set(admin_role_ids))


def can_act_for(actor: Actor, member_user_id: int) -> bool:
    """Members act only on their own data. Admin corrections go through audited /admin commands instead."""
    return actor.user_id == member_user_id
