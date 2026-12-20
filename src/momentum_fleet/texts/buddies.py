"""Accountability buddy texts (owner-agreed plan 2026-12-05). NOT approved copy: the owner may revise.

Tone: encouraging, low pressure. Buddy messages show goals and the big why, never progress or strikes.
"""

CHEERS = {  # key -> (button label, emoji, line the buddy receives)
    "cheer": ("Cheer", "🎉", "🎉 {sender} is cheering you on!"),
    "five": ("High five", "🙌", "🙌 {sender} sent you a high five!"),
    "got": ("You've got this", "💪", "💪 {sender} says: you've got this!"),
    "corner": ("Still in your corner", "❤️", "❤️ {sender} is still in your corner."),
}

# Owner 2026-12-14: a welcome that explains the boat, no buttons (no "skipped" feelings, no extra posts).
PAIRED = (
    "⛵ **Welcome aboard! This week you're rowing with {buddies}.**\n"
    "Your boat's % is the average of everyone's progress on their **own weekly goals**, not how many times "
    "you check in. Help your buddies keep rowing and keep your boat afloat: "
    "the more you do for yourself, the better your boat places in the race! ⛵"
)
PAIRED_HINT = (   # small gray text, always last (owner 2026-12-14)
    "-# Say hi to your crew in {channels} if you'd like, for example: \"Ready to row! 🚣\", "
    "\"Let's keep this boat afloat!\" or \"Rooting for you this week! 💪\". Their goals are on ⛵ My Boat."
)
PAIRED_STRICT = "⚔️ You're a Strict boat: everyone here chose Strict mode this week."
BOAT_HEADER = "⛵ **Your boat this week: {buddies}**"
NO_BOAT = "⛵ You're not on a boat this week. Boats are made every Monday around 1 PM."
GOALS_HEADER = "**{name}'s goals**"
GOALS_MORE = "…and {n} more in their channel."
NO_GOALS = "_(goals not available)_"
BIG_WHY_OF = "💭 Their big why: *{why}*"
SOLO_WEEK = (
    "🤝 **Accountability buddies this week**\n"
    "You're the only member this week, so there's no buddy to pair you with. You've still got this! 💪"
)

# 🐪 Hump Day Hype, Wednesday 6 PM to Thursday 9 PM (owner 2026-12-15): the member writes their own message to their boat.
# To the boat-mates of someone who just went out, once a week per person (owner 2026-12-19: only their boat)
HELLO = "🛟 {name} is out of this week's challenge. A quick hello in {channel} could help them come back. 💛"
HYPE = "🐪 **Hump Day Hype!** Send {buddies} a message to keep them going."
HYPE_BUTTON = "✍️ Write my message"
HYPE_LABEL = "Your message to your boat"
HYPE_HINTS = (
    "You've got this, one check-in at a time!",
    "Missed you yesterday, let's get back at it today!",
    "Proud of you for showing up this week.",
    "Rooting for you, the Crew's got your back!",
)
HYPE_RECEIVED = "🐪 **Hump Day Hype from {sender}:** {note}"
HYPE_SENT = "🐪 Sent to {buddies}!"
HYPE_EMPTY = "Write a few words first. 🙂"
HYPE_ALREADY = "You already sent your Hump Day Hype this week. 💛"


def hype_hint(user_id: int) -> str:
    return HYPE_HINTS[user_id % len(HYPE_HINTS)]


THANKS_PROMPT = (
    "🙏 **The week is wrapping up, {member}.**\n"
    "Before everyone gets new buddies on Monday, thank {buddies} for this week. One tap, or add a short note."
)
THANKS_RECEIVED = "🙏 {sender} says thanks for this week!"
THANKS_NOTE = "> {note}"

CHANGED = "🔄 **Your buddy for this week has changed:** you're now with {buddies}. Say hi! 👋"
CHANGED_STRICT_OUT = (
    "🔄 **Your buddy is out for this week.** You've joined {buddies}. Say hi! 👋"
)
JOINED_YOU = "👋 **{member} joined your boat this week.** Say hi and make them feel welcome!"
NOW_SOLO = (
    "🔄 **Your buddy is out for this week**, and there's no other group to join right now. "
    "Finish the week strong: you've still got this! 💪"
)
STRICT_OUT_SELF = (
    "⚔️ You chose Strict mode and missed a check-in, so you lose your buddy for the rest of this week. "
    "New buddies are paired next Monday."
)

# Settings (/buddy and Get Started)
SETTINGS = (
    "⛵ **Buddy settings**\n"
    "• Buddies: **{status}**\n"
    "• Your big why: {why}\n\n"
    "Every Monday around 1 PM you're put on a boat with buddies from this week's members."
)
STATUS_IN = "on (paired every Monday)"
STATUS_OUT = "off (you won't be paired)"
WHY_NONE = "_not set_"
SAVED = "✅ Saved."
NO_OPT_OUT = ("🤝 Buddies are part of the weekly challenge, so everyone gets one. "
              "Something wrong? Tap **Report / ask for a swap**.")
OPTED_IN = "✅ You're in! You'll get a buddy next Monday."
WHY_SAVED = "✅ Your big why is saved: *{why}*"
WHY_CLEARED = "✅ Your big why was cleared."
WHY_LABEL = "What's your big why? (optional)"
WHY_PLACEHOLDER = "e.g. More fun, vacation time and family time: more joy."
WHY_HELP = (
    "💭 **Big why:** the reason behind your goals. Your buddies see it on ⛵ My Boat. It carries over each week "
    "until you change it."
)
REVIEW_BUDDY_LINE = "⛵ On Monday you'll be put on a boat with buddies who are in your corner this week."
REVIEW_WHY = "💭 Big why: *{why}*"
REVIEW_WHY_NONE = "💭 Big why: _not set_ (optional: your buddies see it on ⛵ My Boat)."

# Buttons and replies
NOT_YOURS = "These buttons belong to another member. 🙂"
NOT_PAIRED = "You don't have a buddy this week."
CHEER_SENT = "Sent {emoji} to {buddies}!"
CHEER_ALREADY = "You already sent that one today. Try another, or come back tomorrow! 🙂"
THANKS_SENT = "🙏 Thanks sent to {buddies}."
THANKS_ALREADY = "You already thanked your buddy this week. 💛"
REPORT_LABEL = "What's going on? (optional, only admins see it)"
REPORT_THANKS = (
    "Thanks for telling us. Only admins see this, and your buddy won't be told. "
    "An admin will take a look soon."
)
REPORT_ADMIN = (
    "🛟 **Buddy report #{id}** · {week}\n"
    "From {reporter} about {buddies}.\n"
    "{note}"
    "Use the buttons below, or `/admin pairs-swap` / `/admin pairs-move`."
)
