"""Member introduction texts (owner request 2026-12-06). NOT approved copy: the owner may revise."""

MODAL_TITLE = "Create your intro"
EDIT_TITLE = "Edit your intro"
NAME_LABEL = "What should we call you? (your channel name)"
NAME_PLACEHOLDER = "e.g. Liz"
ABOUT_LABEL = "About you"
ABOUT_PLACEHOLDER = "Who you are, where you're from, something fun about you."
WORKING_LABEL = "What are you working on?"
WORKING_PLACEHOLDER = "The goals or habits you want to build here."

CARD_TITLE = "👋 Meet {name}"
CARD_ABOUT = "**About me**\n{about}"
CARD_WORKING = "**What I'm working on**\n{working_on}"
CARD_CHANNEL = "📍 Goals channel: {channel}"
CARD_FOOTER = "Tap Edit intro any time to update it."
EDIT_BUTTON = "Edit intro"

WELCOME = ("🎉 **Welcome to Momentum Fleet, {member}!** They just finished their intro: {link}\n"
           "Say hi in {channel} 👋")

CREATED = ("✅ **Your channel {channel} is ready**, and your intro is pinned there and posted in introductions.\n"
           "Next: set your time zone and check-in mode. Tap **Continue**.")
CHANNEL_FAILED = ("Your intro is saved. ✅ I couldn't create your channel just now, so an admin has been told. "
                  "Tap **Get Started** again in a little while (your intro won't be lost).")
CREATE_RETRY = "Your intro is saved. Tap **Create my channel** to finish."
EDIT_SAVED = "✅ Your intro is updated everywhere it's posted."
NO_INTRO_YET = "You don't have an intro yet. Use **/intro** to write one."
NOT_YOURS = "Only the member who wrote this intro can edit it. 🙂"

ADMIN_NEW = "🆕 New member: {member} created {channel} and posted their intro."
ADMIN_FAILED = ("⚠️ {member} wrote their intro but I couldn't create their channel: {error}\n"
                "Give the bot **Manage Channels** on the My Goals category, then ask them to tap Get Started again "
                "(or create a channel and use `/admin bind-member`).")
