"""Community, mindset and privacy text written for the bot (addendum §9–§10). NOT approved copy: owner may revise.

Mindset Reset exercises are original, short (3–5 minutes), optional and private. They make no medical or
therapeutic claims and never require any belief. Nothing a member does with them is stored or logged.
"""

from .approved import PRINCIPLE

# ------------------------------------------------------------------ read-rules

RULES = (
    "📜 **MOMENTUM CREW — HOW IT WORKS**\n\n"
    f"*{PRINCIPLE}*\n\n"
    "**1. Join each week (your choice).** Registration is open from **Sunday 12:00 AM to Monday 11:59 AM**, "
    "your local time. Tap **Set Up My Week** in **this-week** or on your goals card. "
    "Sunday is sign-up day; your week starts Monday (eager to get going Sunday? Use **quick-goals** for that day). "
    "Missed sign-up? **Set Up My Week** offers a 🌱 just-for-me week: your own tracker for the rest of the "
    "week, outside the challenge. Were you in last week's challenge? Write your short review first; "
    "one sentence is enough.\n"
    "**2. Check in every required day.** Each day's check-in is due **by noon the next day**, your "
    "local time (⚔️ Strict: by 11:59 PM the same day). A zero-progress check-in is valid and welcome.\n"
    "**3. Proof or Honor.** Proof members share a photo for each 📷 goal they check off, in their channel; "
    "Honor members don't. All goals are 📷 unless you untick some under **📷 Photo goals** when you set your week.\n"
    "**4. Three missed check-ins in a row** end your challenge for that week. A late report still counts as "
    "showing up. Rest days never count against you. **⚔️ Strict mode** (optional, chosen each week in your "
    "setup): one missed check-in ends that week's challenge.\n"
    "**5. Be a teammate.** Cheer people on with reactions and replies. Encouragement, never ridicule.\n"
    "**6. Your boat ⛵** Every Monday around 1 PM you're put on a boat of three (sometimes two) "
    "from this week's members. Tap **⛵ My Boat** on your card to see your boat-mates' goals and big why. "
    "Two days a week it's your day on deck ⚓: cheer them on. ⚔️ Strict members share a boat. Boats stay the same all "
    "week: if you drop out, your boat-mates see 🛟 next to your name.\n"
    "**7. Need a break?** Use the **Pause** button below.\n\n"
    "Tap **Get Started** to introduce yourself, get your own goals channel, and set your time zone and mode."
)

# 🎉 Fridays on real-fun-things, one a week in turn. Open on purpose: wins, photos, memes, fun plans; every third one is
# a celebration, for the old #celebrate-wins (owner 2026-12-29)
WINS = (
    "😄 **It's Friday!**\nWhat's your good news this week?",
    "😊 **What made you smile this week?**\nA photo, a meme, a little win... anything goes!",
    "🎉 **Celebrate your wins!**\nWhat went well this week? Big or small, let's cheer for each other!",
    "😂 **Meme Friday!**\nDrop a meme that sums up your week.",
    "🥳 **Any fun plans coming up?**\nTell us about them, or share something good from your week.",
    "🎉 **Time to celebrate!**\nName one thing you're proud of this week. Showing up counts too! 💛",
    "📸 **Photo Friday!**\nShow us one photo from your week: your view, your food, your pet, anything.",
    "🎶 **What song got you through this week?**\nShare it here so we can all listen.",
    "🎉 **Celebrate a crew mate!**\nWho did something great this week? Cheer for them here. 🙌",
    "🍲 **What did you eat this week that was really good?**\nA photo or a recipe is a bonus!",
    "🎬 **Watching or reading anything good?**\nTell us, someone here may need a new favorite.",
    "🎉 **Something to celebrate?**\nA birthday, a trip, a new job, a finished project... tell us!",
    "🛋️ **Anything new?**\nA new plant, a new haircut, a tidy corner at home... show us!",
    "🌍 **What's it like where you are?**\nShare a photo or a little story from your part of the world.",
    "🎉 **Win of the week?**\nShare yours, even a tiny one. Tiny wins count!",
    "💛 **What are you thankful for this week?**\nBig or tiny, tell us here.",
)
# Under every one, so nobody wonders if theirs fits (owner 2026-12-29: "all the positive stuff", in few words)
GOOD_STUFF = "-# ✨ All the good stuff goes here: wins, trips, plans, new things, memes."

GET_STARTED_DONE = (
    "✅ **You're set up.** Time zone: **{timezone}** · Mode: **{mode}**.\n"
    "Next: join this week's challenge with **Set Up My Week**. You can change these any time with **/setup**."
)
GET_STARTED_PICK_ZONE = (
    "🕒 **What's your time zone?** Pick the one that shows your current time. Not listed? Tap "
    "**Other (type a city)**."
)
# (label, IANA zone) for the Get Started pick list. At most 25 (a Discord select limit).
COMMON_ZONES = (
    ("Pacific Time (Los Angeles, San Diego, Seattle)", "America/Los_Angeles"),
    ("Mountain Time (Denver, Salt Lake City)", "America/Denver"),
    ("Arizona (Phoenix)", "America/Phoenix"),
    ("Central Time (Chicago, Dallas, Houston, San Antonio)", "America/Chicago"),
    ("Eastern Time (New York, Miami, Atlanta)", "America/New_York"),
    ("Alaska (Anchorage)", "America/Anchorage"),
    ("Hawaii (Honolulu)", "Pacific/Honolulu"),
    ("Mexico (Mexico City, Monterrey, Guadalajara)", "America/Mexico_City"),
    ("Tijuana / Baja California", "America/Tijuana"),
    ("Puerto Rico", "America/Puerto_Rico"),
    ("Colombia / Peru (Bogotá, Lima)", "America/Bogota"),
    ("Argentina (Buenos Aires)", "America/Argentina/Buenos_Aires"),
    ("Brazil (São Paulo)", "America/Sao_Paulo"),
    ("UK / Ireland (London)", "Europe/London"),
    ("Spain / Central Europe (Madrid, Paris, Berlin)", "Europe/Madrid"),
    ("India (Delhi, Mumbai)", "Asia/Kolkata"),
    ("Philippines (Manila)", "Asia/Manila"),
    ("Australia East (Sydney, Melbourne)", "Australia/Sydney"),
)
GET_STARTED_UNKNOWN_ZONE = (
    "I couldn't find the time zone **{text}**. Use a city-based name like `America/Chicago`, `Europe/London` "
    "or `Asia/Kolkata`.{suggestions}"
)
GET_STARTED_PICK_MODE = (
    "Time zone: **{timezone}**. Now choose how you'll check in:\n"
    "• **Proof** — a photo for each 📷 goal you check off, in your channel (you pick which goals are 📷).\n"
    "• **Honor** — your word is enough; no photos.\n"
    "You can change this later; changes apply from your next week."
)

# ------------------------------------------------------------------ receipts (native reactions, addendum §9)

REACTIONS_HINT = "React to cheer them on: 🎉 Celebrate · 💪 Keep Going · ❤️ I Relate · 💬 reply to talk"

# ------------------------------------------------------------------ main-board theme post and reflection prompts

REFLECTION_MONDAY = "🧭 **New week, new mindset: {name}.** {square}\n*{quote}*\n{line}"
REFLECTION_WEDNESDAY = "💭 **Midweek reflection (optional)**\n{question}\nShare in the chat if you like — no pressure."
REFLECTION_SUNDAY = (
    "🌅 **Sunday reflection (optional)**\n"
    "Looking back on this {name} week: what are you proud of, and what will you carry into next week?\n"
    "Share in the chat if you like — no pressure."
)

# ------------------------------------------------------------------ mindset-reset

MINDSET_PANEL = (
    "🧘 **MINDSET RESET**\n"
    "A private, optional 3–5 minute exercise for a hard moment. Only you see it; nothing is saved or scored.\n"
    "Choose what fits right now:"
)

SUPPORT_NOTE = (
    "_If you feel distressed or this exercise makes things harder, stop. It's okay. Reach out to someone you "
    "trust or a qualified professional. If you are in danger, contact your local emergency number._"
)

MINDSET = {
    "overwhelmed": (
        "I'm overwhelmed",
        "🌊 **When everything feels like too much** (about 4 minutes)\n\n"
        "**1. Pause and notice.** Name what you feel in one or two words: *tense, rushed, scattered*. "
        "Just noticing it is a step.\n"
        "**2. Allow it.** You don't have to fix this feeling right now. It's a normal response to a full plate.\n"
        "**3. Breathe slowly.** For about a minute, breathe in gently, and let each out-breath be a little "
        "longer than the in-breath. Keep it comfortable.\n"
        "**4. Shrink the view.** You don't need to handle everything. What is the *one* thing that matters most "
        "in the next hour?\n"
        "**5. Picture the first move.** Imagine yourself doing just the first two minutes of it.\n"
        "**6. Take one small step**, even if the feeling is still there. The feeling can come along.",
    ),
    "stuck": (
        "I'm feeling stuck",
        "🧩 **When you can't get moving** (about 4 minutes)\n\n"
        "**1. Notice.** Where do you feel stuck: starting, deciding, or continuing?\n"
        "**2. Accept it without judgment.** Being stuck doesn't mean you're failing. It means something "
        "feels unclear or too big.\n"
        "**3. Breathe.** Take five slow, comfortable breaths. Let your shoulders drop.\n"
        "**4. Change the question.** Instead of *\"How do I finish this?\"*, ask *\"What's the smallest next "
        "step I could do in five minutes?\"*\n"
        "**5. See it done.** Picture yourself completing that tiny step and how it feels afterward.\n"
        "**6. Take one small step: start for five minutes**, even if you still feel stuck. You're "
        "allowed to stop after that. Often, you won't want to.",
    ),
    "discouraged": (
        "I'm discouraged",
        "🌱 **When progress feels invisible** (about 4 minutes)\n\n"
        "**1. Name the feeling.** *Disappointed, tired, frustrated.* Notice it without arguing with it.\n"
        "**2. Be kind to yourself.** Talk to yourself the way you'd talk to a teammate who's having a rough "
        "week.\n"
        "**3. Breathe slowly** for a minute, letting each breath out be unhurried.\n"
        "**4. Look for evidence.** Write down or think of three things you did show up for recently, however "
        "small. Progress, not perfection.\n"
        "**5. Picture next week's you** looking back at today. What would they thank you for doing now?\n"
        "**6. Take one small step**, even while discouraged. Showing up on a hard day counts double.",
    ),
    "fresh": (
        "I need a fresh start",
        "🌅 **Starting again** (about 3 minutes)\n\n"
        "**1. Acknowledge what happened.** Missed days, a lost week, a long break: name it plainly, without "
        "blame.\n"
        "**2. Let it be in the past.** Yesterday doesn't decide today. A setback is a chance to choose your "
        "next step.\n"
        "**3. Breathe** three slow, comfortable breaths, as a small reset.\n"
        "**4. Choose a realistic restart.** Fewer, smaller goals are better than an ambitious plan you can't "
        "keep.\n"
        "**5. Picture the first day back** going simply and well.\n"
        "**6. Take one small step today.** Coming back is a victory on its own.",
    ),
    "slipping": (   # owner 2026-12-12; the goal types are placeholders until the owner's coaching list
        "My goal keeps slipping",
        "🎯 **When a goal keeps slipping** (about 5 minutes)\n\n"
        "**1. Look at it plainly.** Which goal, and for how many weeks? Just the facts, no blame.\n"
        "**2. Ask what kind of goal it is.** Something you repeat (a routine), something that must get done (an "
        "obligation), or something new you're building (a stretch)? Routines need a cue, obligations need a time "
        "slot, and stretches need a smaller first step.\n"
        "**3. Find what really gets in the way:** time, energy, forgetting, it's too big, or something else has to "
        "happen first.\n"
        "**4. Fix the root, not just the number.**\n"
        "⏰ Time → fewer days or a set time\n"
        "🔋 Energy → a smaller version still counts\n"
        "🧠 Forgetting → tie it to something you already do (\"after coffee\")\n"
        "🏔️ Too big → start where you are, not where you wish you were\n"
        "🚧 Something else comes first → that might be this week's real goal\n"
        "**5. Picture a version you could hit 4 days out of 5.**\n"
        "**6. Take one small step:** adjust the goal when you set up your week. A goal you hit builds more momentum "
        "than one you miss.",
    ),
}

SMALL_ACTIONS = (
    "Drink a glass of water",
    "Stand up and stretch for one minute",
    "Write down one next step",
    "Do two minutes of a task I've been avoiding",
    "Tidy one small spot near me",
    "Send an encouraging message to a teammate",
)
SMALL_ACTION_CHOSEN = "👍 **{action}.** If you can, do it now. No timer, no pressure. Let me know if you did it."
SMALL_ACTION_DONE = "🎉 **You took a step.** That's what showing up looks like. Well done."
SMALL_ACTION_LATER = "That's okay. The step will still be there when you're ready. Be kind to yourself."

# ------------------------------------------------------------------ /mydata

MYDATA_INTRO = (
    "🔒 **Your Momentum Crew data**\n"
    "• **Export** sends you a private file with your settings, weekly goals, check-ins, scores and pause "
    "history. Photos stay in Discord; only links to your proof posts are included.\n"
    "• **Request deletion** asks an admin to remove your data. The admin chooses between *anonymizing* "
    "(your past results stay in group history without your name) and *deleting* (your records are removed "
    "and past leaderboards no longer include you). Backups roll over within about 4 weeks.\n"
    "Your messages and photos in Discord are never deleted by the bot."
)
DELETION_CONFIRM = (
    "Are you sure you want to ask for your Momentum Crew data to be removed? You'll stop receiving "
    "reminders once an admin completes it. You can join again later as a new member."
)
DELETION_REQUESTED = "Your request was sent to the admins. You'll get a private message when it's handled."
DELETION_ALREADY = "You already have a deletion request waiting for an admin."
DELETION_DONE = {
    "anonymize": "Your Momentum Crew data was anonymized. Your past results remain in group history without "
                 "your name. Thank you for sailing with us. ⚓",
    "delete": "Your Momentum Crew data was deleted. Thank you for sailing with us. ⚓",
    "deny": "An admin reviewed your data request and did not complete it. Please contact an admin for details.",
}
