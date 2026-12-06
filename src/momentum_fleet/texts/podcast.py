"""Weekly podcast texts (owner request 2026-12-06). NOT approved copy: the owner may revise."""

# One question per week, in this order, then it starts over (owner choice 2026-12-06).
PROMPTS = (
    "What's one win from this week, big or small?",
    "What was hard this week, and how did you handle it?",
    "What challenge did you push through?",
    "What are you excited about for next week?",
    "What's one tip that's helping you stay on track?",
    "Who or what motivated you this week?",
    "What did you learn about yourself this week?",
    "If you could tell your past self one thing, what would it be?",
)

VOICE_CALL = (
    "🎙️ **MOMENTUM FLEET PODCAST · voices for {week}**\n"
    "This week's episode is open for your voice! Up to **60 seconds**.\n\n"
    "💬 **This week's question:** {prompt}\n"
    "_(Or just tell us how your week is going.)_\n\n"
    "Record a voice memo on your phone, then tap **Add my voice note**. Only admins hear it before the episode, "
    "and you can replace or remove it until it's published."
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
