"""Public reminders in quick-goals (owner request 2026-12-06). NOT approved copy: the owner may revise."""

PANEL = (
    "⏰ **REMINDERS**\n"
    "Need a nudge? Tap **Add a goal**, say what and when, and I'll tag you right here when it's time. 🔔\n"
    "Everyone sees it, so the fleet can cheer you on! 💪"
)
SET_BUTTON = "Add a goal"           # button names: owner choice 2026-12-06
MINE_BUTTON = "Up next"

MODAL_TITLE = "Add a goal"
WHEN_LABEL = "When?"
WHEN_PLACEHOLDER = "45m · 1h 30m · 3pm · 15:30"
WHAT_LABEL = "What's the goal?"
WHAT_PLACEHOLDER = "e.g. finish my workout, read 20 pages"

ANNOUNCE = "⏰ {member} set a reminder: **{what}** · <t:{ts}:t> (<t:{ts}:R>) 💪"
DUE = "⏰ {member} it's time: **{what}**! You've got this! 🔥"
SAVED = "✅ Reminder set for <t:{ts}:t> (<t:{ts}:R>). I'll tag you in this channel."
TOO_MANY = "You already have {n} reminders waiting. Cancel one with **Up next** first. 🙂"
NO_WHAT = "Tell me what the goal is. 🙂"

NONE = "Nothing up next. Tap **Add a goal** to set one. ⏰"
LIST_HEAD = "⏰ **Up next for you:**"
CANCEL_PLACEHOLDER = "Cancel a reminder…"
CANCELLED = "🗑️ Cancelled: **{what}**."
GONE = "That reminder already went off or was cancelled."
