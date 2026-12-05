"""Accountability buddy texts (owner-agreed plan 2026-12-05). NOT approved copy: the owner may revise.

Tone: encouraging, low pressure. Buddy messages show goals and the big why, never progress or strikes.
"""

CHEERS = {  # key -> (button label, emoji, line the buddy receives)
    "cheer": ("Cheer", "🎉", "🎉 {sender} is cheering you on!"),
    "five": ("High five", "🙌", "🙌 {sender} sent you a high five!"),
    "got": ("You've got this", "💪", "💪 {sender} says: you've got this!"),
    "corner": ("Still in your corner", "❤️", "❤️ {sender} is still in your corner."),
}

PAIRED_ONE = "🤝 **Your accountability buddy this week: {buddies}**"
PAIRED_CREW = "🤝 **Your accountability crew this week: {buddies}**"
PAIRED_STRICT = "⚔️ You're a Strict pair: one missed check-in and that member loses their buddy for the week."
GOALS_HEADER = "**{name}'s goals**"
GOALS_MORE = "…and {n} more in their channel."
NO_GOALS = "_(goals not available)_"
BIG_WHY_OF = "💭 Their big why: *{why}*"
PAIRED_NUDGE_ONE = (
    "Your buddy's in your corner this week, and you're in theirs. Say hi today and share the one goal "
    "you're most focused on. Even a quick emoji counts. 💛\n"
    "Tap a button below to cheer them on any day of the week."
)
PAIRED_NUDGE_CREW = (
    "You're a group of three this week. Start a group chat and each share the one goal you're most "
    "focused on. Even a quick emoji counts. 💛\n"
    "Tap a button below to cheer them on any day of the week."
)
PAIRED_FOOTER = (
    "_Don't want a buddy? Tap **Opt out** (takes effect next Monday). "
    "Something wrong? **Report / ask for a swap** is private: only admins see it._"
)

SOLO_WEEK = (
    "🤝 **Accountability buddies this week**\n"
    "You're the only member this week, so there's no buddy to pair you with. You've still got this! 💪"
)

HALFWAY = "👋 **Halfway check, {member}!** The week is half over."
HALFWAY_WHY = "💭 Remember why you started: *{why}*"
HALFWAY_NO_WHY = "💭 {line}"
HALFWAY_BUDDIES = "{buddies} {verb} in your corner. Send a quick cheer: it takes one tap."

NUDGE = (
    "💛 **Your buddy {buddy} could use a cheer today.**\n"
    "A quick tap below lets them know someone's in their corner."
)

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
JOINED_YOU = "👋 **{member} joined your buddy group this week.** Say hi and make them feel welcome!"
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
    "🤝 **Accountability buddy settings**\n"
    "• Buddy: **{status}**\n"
    "• Buddy messages go to: **{where}**\n"
    "• Your big why: {why}\n\n"
    "Every Monday around 1 PM you're paired with a buddy from this week's members."
)
WHERE = {"channel": "your personal channel", "dm": "your DMs"}
STATUS_IN = "on (paired every Monday)"
STATUS_OUT = "off (you won't be paired)"
WHY_NONE = "_not set_"
GET_STARTED_DELIVERY = (
    "🤝 **One more thing: accountability buddies.**\n"
    "Every Monday you're paired with a buddy who's in your corner for the week. "
    "Where should buddy messages go?\n"
    "• **My channel** (recommended): posted in your personal channel. No private chats with strangers needed.\n"
    "• **DM**: sent to you privately.\n"
    "You can change this any time with **/buddy**."
)
SAVED = "✅ Saved."
OPTED_OUT = (
    "✅ You're opted out of buddies from next Monday. This week's buddy (if any) stays. "
    "Opt back in any time with **/buddy**."
)
OPTED_IN = "✅ You're in! You'll get a buddy next Monday."
WHY_SAVED = "✅ Your big why is saved: *{why}*"
WHY_CLEARED = "✅ Your big why was cleared."
WHY_LABEL = "What's your big why? (optional)"
WHY_PLACEHOLDER = "e.g. More fun, vacation time and family time: more joy."
WHY_HELP = (
    "💭 **Big why:** the reason behind your goals. It comes back to you on Thursday, and your buddy sees it "
    "on Monday. It carries over each week until you change it."
)
REVIEW_BUDDY_LINE = "🤝 On Monday you'll get an accountability buddy who's in your corner this week."
REVIEW_WHY = "💭 Big why: *{why}*"
REVIEW_WHY_NONE = "💭 Big why: _not set_ (optional: it reminds you on Thursday why you started)."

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
