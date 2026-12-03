"""Non-approved supporting text written for the bot (owner may revise).

Anything here is NOT from the approved copy list; keep it short, friendly and in English.
"""

# Stage-2 variant when there is no further required check-in this week (spec: do not threaten a
# nonexistent third strike).
STRIKE_2_WEEK_ENDING = (
    "⚠️ {member}, you've missed two check-ins in a row. This challenge week is ending, "
    "but you can still report those days late. Even on hard days, showing up is a victory."
)

PAUSE_WELCOME_BACK = (
    "👋 **Welcome back, {name}!**\n\n"
    "Your pause has ended. We're glad you're here.\n"
    "Whenever you're ready, set up your goals and join the weekly challenge."
)
PAUSE_WINDOW_OPEN = "Registration for **{week}** is open until **{closes}** (your local time)."
PAUSE_WINDOW_CLOSED = (
    "Registration for the next challenge week opens **{opens}** (your local time). "
    "You can prepare your goals now — you'll confirm when registration opens."
)

NOT_YOUR_TRACKER = "This tracker belongs to another member — only they can update it. Cheer them on in the chat! 💬"
NOT_ADMIN = "This command is for Momentum Fleet admins."

REGISTRATION_REMINDER = (
    "⚓ **A new challenge week is starting, {member}!**\n"
    "Registration for **{week}** is open until **{closes}** (your local time).\n"
    "Set your goals and join whenever you're ready. Joining is your choice each week."
)
REMINDER_DATE_LINE = "Check-in date: **{date}**"
STRIKE_1_DETAILS = "Missed check-in: **{date}** (deadline was {deadline}, your local time)."
STRIKE_2_NEXT_DEADLINE = "Next required check-in: **{date}**, due by **{deadline}** (their local time)."

ADMIN_CORRECTION_DM = (
    "✏️ **An admin corrected your check-in for {date}.**\n"
    "{summary}\n"
    "Reason: {reason}\n"
    "Questions? Reply to an admin in the server."
)
