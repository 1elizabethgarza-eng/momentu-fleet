"""Non-approved supporting text written for the bot (owner may revise).

Anything here is NOT from the approved copy list; keep it short, friendly and in English.
"""

# Stage-2 variant when there is no further required check-in this week (spec: do not threaten a
# nonexistent third strike).
STRIKE_2_WEEK_ENDING = (
    "⚠️ {member}, you've missed two check-ins in a row. This challenge week is ending, "
    "but you can still report those days late. Even on hard days, showing up is a victory."
)

# Strict mode loss (one missed required check-in). Same closing as the approved CHALLENGE_LOST text.
STRICT_CHALLENGE_LOST = (
    "🚩 **CHALLENGE LOST** ⚔️ Strict mode\n\n"
    "Sorry, {member}. You chose Strict mode this week and missed a required check-in, so you have lost this "
    "week's Momentum Crew Challenge.\n\n"
    "However, you can still keep updating your goals and finish what you committed to this week.\n\n"
    "**You may have lost the challenge, but you can still finish what you started. Don't give up on yourself.**"
)

# Strict mode (weekly setup review).
STRICT_BADGE = "⚔️"
STRICT_REVIEW_ON = (
    "⚔️ **Strict mode: ON.** If a required check-in isn't in by 11:59 PM, you lose this week's challenge "
    "right away, with no warnings first."
)
STRICT_WEEK_REMINDER = (
    "⚔️ **STRICT MODE IS ON, {member}.**\n\n"
    "You chose Strict mode for **{week}**: if a required check-in isn't in by **11:59 PM**, your local time, "
    "you lose this week's challenge right away, with no warnings first.\n\n"
    "You've got this. Show up every day. 💪"
)
STRICT_WEEK_FIRST_CHECKIN = "\n\nFirst required check-in: **{date}**, due by **{deadline}**."
STRICT_REVIEW_OFF = "⚔️ Strict mode: off. Want a tougher week? Turn it on: one missed check-in ends the challenge."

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
NOT_ADMIN = "This command is for Momentum Crew admins."

REGISTRATION_REMINDER = "⚓ **{week}** is open until {closes}"
PLAN_A_PAUSE = "🏝️ Plan a Pause"
SET_UP_MY_WEEK = "Set Up My Week"
REMINDER_DATE_LINE = "Check-in date: **{date}**"
# Added to the daily reminder when the member already has one missed check-in in a row (normal mode only).
REMINDER_PUBLIC_NEXT = (
    "\n\n⚠️ **Heads up:** you missed your last check-in. If this one is missed too, a warning will be posted "
    "publicly in **daily-check-in-status**. It's a reminder that you didn't keep the promise you made to "
    "yourself. You can still keep it tonight. 💪"
)
STRIKE_1_DETAILS = "Missed check-in: **{date}** (deadline was {deadline}, your local time)."
# Owner 2026-12-07: in the member's own goals channel. 2026-12-09: sent at 8 AM, minimal, deleted on check-in.
MISSED_NOTICE = "📅 {member} · No check-in yesterday (only you were notified)"
# The day one more miss removes them from the challenge, at the member's chosen time (/reminders), in their channel.
FINAL_WARNING = "⚠️ {member}, check in for **{date}** by 11:59 PM tonight to stay in this week's challenge."
STRIKE_2_NEXT_DEADLINE = "Next required check-in: **{date}**, due by **{deadline}** (their local time)."

ADMIN_CORRECTION_DM = (
    "✏️ **An admin corrected your check-in for {date}.**\n"
    "{summary}\n"
    "Reason: {reason}\n"
    "Questions? Reply to an admin in the server."
)


# ------------------------------------------------------------------ "just for me" weeks (owner request 2026-12-06)
# Why: people who join late and say "I'll start next week" often drift away before Sunday. Letting them set a few
# goals right away keeps their excitement going and gets their channel active. It stays outside the challenge.

LATE_SIGNUP = (
    "⏰ **This week's challenge sign-up has closed.**\n"
    "It runs Sunday 12:00 AM to Monday 11:59 AM, your local time.\n\n"
    "🌱 **Don't lose your momentum.** Set up a few goals **just for you** this week. You get your own tracker "
    "and check-ins starting today, so your channel gets going right away.\n"
    "It's outside the challenge: no results, buddy or reminders this week.\n\n"
    "⚓ The next challenge sign-up opens **{opens}** (your local time)."
)
PERSONAL_WINDOW = ("🌱 **Just for me** this week: your tracker and check-ins start today. It's outside the challenge "
                   "(no results, buddy or reminders).")
PERSONAL_REVIEW = "🌱 Just for me: buddies are part of the challenge, so they're off this week."
STRICT_PERSONAL_ON = ("⚔️ **Strict mode: ON.** Miss 100% on a day and you write your plan for tomorrow before your "
                      "next check-in.")
STRICT_PERSONAL_OFF = "⚔️ Strict mode: off. Want a tougher week? Turn it on: miss 100% and you plan tomorrow first."
PERSONAL_DONE = ("🌱 **Your just-for-me week is set!** Your tracker is ready in {where}.\n"
                 "⚓ The next challenge sign-up opens **{opens}** (your local time). See you there!")
PERSONAL_TRACKER_TAG = "🌱 Just for me"
# One line under the goals card and the daily check-in summary (owner 2026-12-07; replaces the spec's
# "Daily Reflection (Optional)" block, which took too much room).
REFLECTION_LINE = "👇 Share how today went in the chat"
CARD_FOOTER = "⚓ Momentum Crew"
# Under the boat-mates on the goals card, until members get used to it (owner 2026-12-12: may remove later).
AVERAGES_NOTE = "-# Crew Goals and Your Boat are averages of everyone still in the challenge."
CREW_COMING = "⛵ Your boat sets sail Monday at {time}"     # {time}: a Discord timestamp, local to each reader
CREW_COMING_SOON = "⛵ Your boat sets sail Monday afternoon"

# ------------------------------------------------------------------ catching up on missed days (owner request 2026-12-06)
CATCH_UP_HINT = "📅 Still open to catch up: **{days}**. Late check-ins count toward your goals; tap **Change date**."
CATCH_UP_NEXT = "📅 {count} more day(s) to catch up: {days}. What you did still counts."

# ------------------------------------------------------------------ recovery mode (owner request 2026-12-06)
# Buttons are added to the warnings the bot already sends; there is no separate Recovery Mode notification.
COMEBACK_LINE = "**Adjust your goals, not your commitment. Your comeback starts now.**"  # approved wording
RECOVERY_LINE = "A missed day doesn't mean the week is lost. Pick a way back in:"
RECOVERY_FULL = "🔥 Full Comeback"
RECOVERY_ONE = "🎯 One Thing"
RECOVERY_MIND = "💭 Mindset Reset"
ONE_THING_PICK = ("🎯 **One Thing.** Pick one goal that matters most today. Get that one done and you've rebuilt "
                  "momentum. Your other goals stay on your week as they are.")
ONE_THING_SET = "🎯 Today's one thing: **{goal}**. Mark it Done when you finish; check in for the rest as usual."
# ------------------------------------------------------------------ noon deadline (owner 2026-12-10)
# Normal mode: a day's check-in is on time until noon the next day. Strict keeps 11:59 PM the same day.
CLOCK_IS_TICKING_NORMAL = (
    "⏳ **THE CLOCK IS TICKING, {member}!**\n\n"
    "Your check-in is due by **noon tomorrow** (11:59 AM).\n\n"
    "You made a commitment to yourself. Don't let the deadline pass without showing up.\n\n"
    "Even if today wasn't perfect, check in. You've still got time! 💪"
)
# One quiet reminder, 2 hours before the deadline, in the member's own channel (owner 2026-12-12). The member's
# @name is added in front when it's posted.
NOON_REMINDER = "⏰ Until noon to check in for **{date}**"
BUDDIES_COUNTING = "🤝 Your buddies are counting on you · check in before noon"
LAST_CHANCE_LINE = ". Missing **{date}** takes you out of this week's challenge."
STRICT_LAST_CHANCE = "⚔️ Last chance · check in for **{date}** by 11:59 PM"
CHECK_IN = "Check In"
OUT_COMEBACK = ("🌊 **You're out of this week's challenge, but your week isn't over.** "
                "Check in for the days you missed. Make them all up for a ⭐.")
OUT_COMEBACK_STRICT = ("🌊 **{date} didn't make it in on time, so you're out of this week's challenge, but your week "
                       "isn't over.** Check in for the days you missed. Make them all up for a ⭐.")
CHECK_BACK_IN = "🔥 Check Back In"
DISMISS = "Dismiss"   # clears a bot message; was "Skip", which sounded like skipping a check-in (owner 2026-12-19)
NOT_YOUR_RECOVERY = "These buttons are for the member this message is about. 🙂"

# ------------------------------------------------------------------ strong comebacks (owner request 2026-12-06)
STRONG_COMEBACKS_TITLE = "🔥 **Strong Comebacks**: fell behind, came back, finished on time"
STRONG_COMEBACK_LINE = "{member} · on time for the last {days} check-ins"

# ------------------------------------------------------------------ /reminders (owner request 2026-12-06)
REMINDER_AT = ("⏰ Your daily reminder comes at **{time}** your local time, only on days you haven't checked in yet. "
               "Warnings and the 11:59 PM deadline stay the same for everyone.")
REMINDER_OFF = ("⏰ Your daily reminder is **off**. Check-ins are still due by 11:59 PM, and missed-check-in "
                "warnings still come. Turn it back on any time with **/reminders**.")
REMINDER_WHERE_DM = ("📬 Your daily reminder comes by **direct message**. If your DMs are closed, "
                     "it goes to your goals channel instead. Change it with **/reminders**.")
REMINDER_WHERE_CHANNEL = "📌 Your daily reminder goes to **your goals channel** (only you are pinged)."
WARNING_AT = ("⚠️ Final warning: **{time}**, only on a day when one more missed check-in would remove you from the "
              "challenge. It replaces the daily reminder that day. Missed check-ins and final warnings always go to "
              "your goals channel.")

# ---------------------------------------- Momentum Weekly (text of the Monday images post; NOT approved copy)
# Owner 2026-12-28: no text above the pictures any more, they carry their own title and week.
RECAP_INTRO = "_A quick look back at last week, straight from the bot's records._"
RECAP_FINISHED = "👥 **{n}** member(s) finished the challenge · group average **{avg}**"
RECAP_NOBODY = "👥 Nobody finished the challenge last week. A fresh start is one Sunday away."
RECAP_CHECKINS = "✅ **{n}** check-in(s) reported"
RECAP_TOP = "⭐ Top progress: {members}"
RECAP_EVERY_DAY = "📅 **{n}** member(s) checked in every required day"
RECAP_STRICT = "⚔️ **{n}** member(s) completed Strict mode"
RECAP_COMEBACKS = "🔥 Strong Comebacks: {members}"
RECAP_LOST = "_{n} member(s) didn't complete the challenge. Every week is a new start._"
WEEKLY_IMAGES_INTRO = "_Last week's results, straight from the bot's records: standings first, then the boats._"
RECAP_FOOTER = "_Full results are in the weekly leaderboard. Keep going: small steps count._"


# The zero-progress check-in (owner 2026-12-28): the daily check-in is the first habit, also on a slow day.
AFLOAT = "Keep your crew afloat"
AFLOAT_ASK = ("Got nothing done today? **Check in anyway.** It counts, and it helps your crew.\n\n"
              "-# Today's habits are marked **Missed**. Goals you can still do this week stay **Skip**.")
AFLOAT_CLEARS = "\n\n⚠️ You marked goals as done today. This clears them."
AFLOAT_READY = "⚓ Almost there! Tap **📣 Publish Check-in** below."
