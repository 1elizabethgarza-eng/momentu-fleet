"""Quick goals with a due-by time, in quick-goals (owner request 2026-12-06). NOT approved copy: the owner may revise.

A member commits to a goal and a due-by time; when the time is up the bot asks them, publicly, whether they did it.
"""

PANEL = (
    "🎯 **QUICK GOALS**\n"
    "Tap **Add a goal**, say what you'll do and when it's due. When time's up I'll tag you and ask if you did it. 🔔\n"
    "Everyone sees it, so the fleet can cheer you on! 💪"
)
SET_BUTTON = "Add a goal"           # button names: owner choice 2026-12-06
MINE_BUTTON = "Up next"

MODAL_TITLE = "Add a goal"
WHEN_LABEL = "Due by?"
WHEN_PLACEHOLDER = "45m · 1h 30m · 3pm · 15:30"
WHAT_LABEL = "What's the goal?"
WHAT_PLACEHOLDER = "e.g. finish my workout, read 20 pages"

ANNOUNCE = "🎯 {member} committed to: **{what}** · due by <t:{ts}:t> (<t:{ts}:R>) 💪"
DUE = "⏰ {member} time's up for: **{what}**! Did you complete it?"
YES_BUTTON = "Yes"
NO_BUTTON = "Not yet"
AGAIN_BUTTON = "New time"
AGAIN_TITLE = "Set a new time"
DID_IT = "🏆 {member} completed: **{what}**! 🎉 Give them some love! 🙌"
DONE_NOTE = "✅ {member} answered: done with **{what}**."
MISSED_NOTE = "⏳ {member} answered: not done with **{what}**."
MISSED = "💪 {member} didn't finish **{what}** this time. Send some encouragement! 🙌"
NEW_TIME = "🔁 {member} set a new time for: **{what}** · due by <t:{ts}:t> (<t:{ts}:R>) 💪"
NOT_YOURS = "That goal belongs to someone else. 🙂"

SAVED = "✅ Goal set, due by <t:{ts}:t> (<t:{ts}:R>). I'll tag you in this channel when time's up."
TOO_MANY = "You already have {n} goals waiting. Cancel one with **Up next** first. 🙂"
NO_WHAT = "Tell me what the goal is. 🙂"

NONE = "Nothing up next. Tap **Add a goal** to set one. 🎯"
LIST_HEAD = "🎯 **Up next for you:**"
CANCEL_PLACEHOLDER = "Cancel a goal…"
CANCELLED = "🗑️ Cancelled: **{what}**."
GONE = "That goal is already due or was cancelled."
