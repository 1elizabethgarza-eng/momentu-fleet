"""Weekly podcast texts (owner request 2026-12-06). NOT approved copy: the owner may revise."""

# One question per week, in this order, then it starts over (owner choice 2026-12-06). All look back on the week,
# because the episode comes out the following Tuesday.
PROMPTS = (
    "What's one win from this week, big or small?",
    "What was hard this week, and how did you handle it?",
    "Who in the fleet do you want to shout out this week, and why? 🙌",
    "How did you manage this week? What kept you going?",
    "What challenge did you push through this week?",
    "What tip helped you stay on track this week?",
    "Who or what motivated you this week?",
    "What did you learn about yourself this week?",
)

VOICE_CALL = (
    "🎙️ **Momentum Podcast · {week}**\n"
    "💬 **{prompt}**\n"
    "🎧 Record a voice memo (⏱️ up to 60 sec), then tap **Add my voice note** 👇\n"
    "🔒 Only admins hear it before the episode."
)
ADD_BUTTON = "🎙️ Add my voice note"

MODAL_TITLE = "Add my voice note"
FILE_LABEL = "Your voice note (up to 60 seconds)"
FILE_HELP = "Record a voice memo on your phone, then attach it here."
TOPIC_LABEL = "What's it about? (optional)"
TOPIC_PLACEHOLDER = "e.g. my comeback, a morning routine tip"

CONSENT = (
    "🎧 Got it! **{filename}** is saved for the **{week}** episode, but it isn't shared yet.\n"
    "If you agree, your voice note may be played in the Momentum Fleet podcast, posted in this server, and your "
    "name may be said before it. You can remove it until the episode is published."
)
AGREE = "✅ I agree, share it"
REPLACE = "🔁 Replace"
REMOVE = "🗑️ Remove"

SHARED = ("✅ Thank you! Your voice note is in for the **{week}** episode. You can replace or remove it with "
          "**Add my voice note** until the episode is published.")
REMOVED = "🗑️ Your voice note was removed and deleted."
EXISTING = {
    "draft": "🎧 You uploaded a voice note for **{week}** but haven't agreed to share it yet.",
    "shared": "🎧 Your voice note for **{week}** is in. Replace it or remove it below.",
    "used": "🎧 Your voice note is in the published **{week}** episode. Thanks for sharing!",
}
NOT_YOURS = "That voice note belongs to someone else. 🙂"
GONE = "That voice note isn't there anymore. Tap **Add my voice note** to upload one."
NO_FILE = "Attach your voice note (a voice memo from your phone) and try again."
SAVE_FAILED = "Sorry, the voice note couldn't be saved. Please try again in a minute."

# ------------------------------------------------------------------ the "Drop your voice note here" thread
VOICE_CALL_THREAD = (
    "🎙️ **Momentum Podcast · {week}**\n"
    "💬 **{prompt}**\n"
    "👇 Answer in the thread: 🎤 voice or ✍️ text"
)
THREAD_NAME = "🎙️ Drop your voice note here"
THREAD_HOWTO = (
    "💬 **{prompt}**\n"
    "1️⃣ 🎤 Hold the mic & talk (⏱️ 60 sec) or ✍️ type (📝 150 words)\n"
    "2️⃣ ✅ = saved for the podcast!\n"
    "3️⃣ 🔁 Post again to replace · 🗑️ Delete to take it back\n"
    "🎙️ Answers only, please: one per person.\n"
    "-# 🎧 Posting here = OK to use it in this week's podcast."
)
THREAD_SAVED_REACTION = "✅"
THREAD_TOO_LONG_TEXT = ("{member} that's {words} words. Please keep it to **150 words** so the host can read it "
                        "out, then post it again. 🙂")
THREAD_TOO_LONG_VOICE = ("{member} that voice message is {secs} seconds. Please keep it to **60 seconds** and "
                         "post it again. 🙂")
THREAD_NOT_AUDIO = "{member} only voice messages or text are used in the podcast. Hold the 🎤 mic button to record."
THREAD_CLOSED = "{member} this thread is closed: that episode is already being made. Watch for Thursday's new thread!"
THREAD_FAILED_ADMIN = ("⚠️ I couldn't open the podcast thread ({error}). Give the bot **Create Public Threads** and "
                       "**Send Messages in Threads** in the podcast channel. Members can still use the upload button.")

# ------------------------------------------------------------------ the weekly show post (owner 2026-12-08)
# One post a week in the Podcast Lounge, written like a host, rotating through these 8 (then starting over). It is a
# chill show about tips, songs, routines and motivation; "how was your week" lives in the weekly review instead.
SHOWS = (
    ("🎙️ **Welcome back to the Podcast Lounge!** Grab your coffee, it's mic time. ☕",
     "💡 A tip or app that's helping you?", "🎧 A song that gets you moving?",
     "🙌 A shout-out for someone in the fleet?"),
    ("🎙️ **Podcast Lounge is LIVE!** Mics on, fleet! 🎧",
     "⏰ Your best morning routine trick?", "📚 A book, video or podcast worth sharing?",
     "😂 Something funny that happened lately?"),
    ("🎙️ **Welcome to the show!** Pull up a chair, crew! 🪑",
     "🔥 What keeps you motivated?", "🛠️ A tool or trick that saves you time?",
     "💬 Advice you'd give someone just starting?"),
    ("🎙️ **It's Podcast Lounge time!** Glad you're here! 👋",
     "🌱 A habit you want to build next?", "🍎 Your go-to healthy snack or meal?", "🎯 A dream goal for this year?"),
    ("🎙️ **Back on air!** Fleet, the mic is yours! 🎤",
     "🧠 A mindset that changed how you work?", "📱 Your favorite app right now?",
     "✨ Something small that makes your day better?"),
    ("🎙️ **Welcome to the Lounge!** New episode, new stories! 📖",
     "⚡ How do you beat a lazy day?", "🎶 Your hype song?", "🤝 Who inspires you, and why?"),
    ("🎙️ **Podcast Lounge, here we go!** Hey hey, crew! 🚀",
     "🌙 Your best night routine tip?", "🏃 Favorite way to move your body?",
     "💡 One thing you wish you'd learned sooner?"),
    ("🎙️ **Welcome back, fleet!** Let's hear it! 🔊",
     "🧭 What's your \"why\"?", "🧰 Your #1 productivity hack?", "🎉 How do you celebrate your wins?"),
)
SHOW_CLOSE = ("🎤 Drop a voice note or ✍️ a text anytime before next Thursday's episode. "
              "No rush, we're listening all week! 🎧")


def show_post(index: int) -> str:
    hello, *questions = SHOWS[index % len(SHOWS)]
    return "\n".join([hello, *questions, SHOW_CLOSE])


# ------------------------------------------------------------------ open channel + weekly invites (no AI, 2026-12-06)
VOICE_CALL_OPEN = (
    "🎙️ **Podcast Lounge · {week}**\n"
    "💬 **{prompt}**\n"
    "🎤 Drop a voice note or ✍️ a short text right here, anytime this week!\n"
    "🔥 React and cheer each other on 👇"
)
INVITE = (
    "🎙️ **You've been invited to the Podcast Lounge!** ✨\n"
    "Share how your week is going: drop a 🎤 voice note or ✍️ text in <#{channel}> anytime this week.\n"
    "💬 Answer one (or both):\n"
    "1️⃣ {q1}\n"
    "2️⃣ {q2}\n"
    "🎧 Your answer stays in the lounge as part of our weekly podcast, for everyone to listen back to."
)
