"""Owner-approved copy, VERBATIM from docs/spec/Momentum_Fleet_Master_Spec.md.

Do not edit wording here without owner approval. ``tests/unit/test_approved_copy.py`` checks every
paragraph against the spec file. Only the placeholders ({member}, {members}) are filled at runtime.
"""

PRINCIPLE = "You don't have to be perfect. You just have to show up."

# §6.3 — shown below every weekly tracker and every daily receipt.
REFLECTION_TITLE = "💬 Daily Reflection (Optional)"
REFLECTION_BODY = (
    "How was your day? What went well, what challenged you, or what could you improve tomorrow?\n"
    "Share your thoughts in the chat below. 👇"
)
REFLECTION_FOOTER = f"{REFLECTION_TITLE}\n{REFLECTION_BODY}"

# §8.1 — private 8:00 PM same-day reminder (DM); deadline 11:59 PM (owner change 2026-12-04).
# {member} = display name or a safe mention.
CLOCK_IS_TICKING = (
    "⏳ **THE CLOCK IS TICKING, {member}!**\n\n"
    "Your check-in is due by **11:59 PM tonight.**\n\n"
    "You made a commitment to yourself. Don't let the deadline pass without showing up.\n\n"
    "Even if today wasn't perfect, check in. You've still got time! 💪"
)

# §8.2 — third consecutive unreported required date (public, daily-check-in-status).
CHALLENGE_LOST = (
    "🚩 **CHALLENGE LOST**\n\n"
    "Sorry, {member}. You have missed three consecutive required check-ins and have lost this week's "
    "Momentum Fleet Challenge.\n\n"
    "However, you can still keep updating your goals and finish what you committed to this week.\n\n"
    "**You may have lost the challenge, but you can still finish what you started. Don't give up on yourself.**"
)

# §7.2 — weekly leaderboard section, included only when there are removed members.
# {members} = one mention per line.
CHALLENGE_NOT_COMPLETED = (
    "🚩 **Challenge Not Completed**\n\n"
    "The following members did not uphold their commitment to show up this week.\n\n"
    "{members}\n\n"
    "Be honest with yourself. If you keep missing the same goal, lower your target. "
    "Challenge yourself, but set realistic goals.\n\n"
    "Build consistency first, then raise the bar. Aim for at least 70% completion next week.\n\n"
    "**Adjust your goals, not your commitment. Your comeback starts now.**"
)

# §8.2 — the spec labels these "Example"; used as written, with the required date/deadline details appended.
STRIKE_1_PRIVATE = (
    "Remember why you started. Progress isn't about perfection. It's about showing up. "
    "Your check-in is late, but you can still report it."
)
STRIKE_2_PUBLIC = (
    "⚠️ {member}, your spot in the Momentum Fleet Challenge is at risk. Check in today or you'll be "
    "removed from this week's challenge when your next required check-in deadline passes. "
    "Even on hard days, showing up is a victory."
)
