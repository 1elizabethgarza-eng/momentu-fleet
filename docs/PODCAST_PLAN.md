# Momentum Fleet Weekly Podcast — plan (draft, 2026-12-06)

Owner idea: instead of only reading a progress card, the group *hears* the week. An AI host talks through last week's
results (7–8 minutes), and members can add short voice notes about their week or a tip. Posted in a podcast
channel. This replaces the written Momentum Weekly as the "story of the week"; the leaderboard stays the place for
exact numbers.

## How a week would go

| When (Central) | What happens |
|---|---|
| Thursday 9 AM | The bot posts in the podcast channel: "🎙️ This week's episode is open for voices" with an **Add my voice note** button. |
| Thu – Sun | Members tap the button, upload a voice note (up to 60 seconds), and tick "I agree my voice is shared in the episode". Only the member and admins can hear it before release. Members can replace or withdraw it until the episode is approved. |
| Monday after the leaderboard | The bot writes the episode script from its own records (finishers, group average, check-ins, top progress, Strong Comebacks, Strict finishers, next week's mindset), with spots for the voice notes. |
| Monday | The script is read aloud by an AI voice, the voice notes are mixed in, and the owner gets a private preview: **Approve & post** / **Skip this week**. |
| Tuesday 9 AM | The approved episode (MP3) is posted in the podcast channel with short written show notes. Members featured are named, never pinged. |

## Episode outline (7–8 minutes, ~1,000–1,100 spoken words)

1. Intro and the week's mindset theme (30 s)
2. The week in numbers: how many joined and finished, group average, check-ins (1 min)
3. Shout-outs: top progress, everyone who checked in every day, Strict finishers (2 min)
4. Strong Comebacks: what coming back after a miss looks like (1–2 min)
5. **Member voices**: each approved note, introduced by the host (up to ~3 min)
6. Mindset Minute for the new week and a reminder that Sunday is sign-up day (1 min)

No ranking talk beyond what the leaderboard already shows; members who didn't complete are never named.

## What it needs

| Piece | Option | Who |
|---|---|---|
| Script writer | Claude (Anthropic API), from the bot's verified numbers only | Owner creates an API key; Claude Code wires it in |
| AI voice | A text-to-speech service (e.g. ElevenLabs, OpenAI or Google) | Owner picks one, creates the account and key |
| Mixing audio | ffmpeg (free, installed on the machine that runs the bot) | Owner approves the install |
| Podcast channel | A new text channel, e.g. **momentum-podcast** | Owner creates it; `/admin configure role:podcast` |
| Running on schedule | The bot must be online Monday/Tuesday | Works on this PC; reliable once the cloud server is set up |

Costs: both services charge by usage (characters of speech, words of script). Check each provider's current price
page before choosing; a weekly 10-minute episode is a small, fixed amount of usage. Keys live only in `.env`, never
in chat or in git.

## Privacy and safety

- Voice notes are personal data: they are included in `/mydata` export and deleted on request.
- Consent is asked on every note, and a note can be withdrawn until the episode is approved.
- Nothing is posted without the owner's **Approve & post**.
- The AI host only uses numbers from the bot's records (no invented stories); voice notes are played as recorded,
  not edited by AI.
- DRY_RUN: the whole pipeline runs and sends the owner the preview, but nothing is posted.

## Build order

1. **Voice notes (no paid services):** podcast channel key, Thursday call-for-voices post, upload with consent,
   replace/withdraw, admin list, `/mydata` coverage, tests.
2. **Script:** episode script from the bot's data (template first; Claude writes the final version once the key is in).
3. **Audio:** AI voice + ffmpeg mixing + owner preview with Approve / Skip.
4. **Posting:** Tuesday post with show notes; written Momentum Weekly turned off (it becomes the show notes).

## Decided (2026-12-06)

- Episodes are **7–8 minutes**, so a month of episodes fits the **ElevenLabs starter plan**. Before subscribing,
  check the plan's current monthly character allowance on ElevenLabs' pricing page: the AI host reads about
  6,000–7,000 characters per episode (voice notes are the members' own audio and use no characters).
- **Step 1 (voice notes) is built**: podcast channel role (optional), Thursday 9 AM call post, upload with
  consent, replace / remove, `/admin post-voice-call`, `/admin voice-notes`, `/mydata` export and deletion.
  Audio files are kept next to the database (`MomentumFleetRuntime/data/voice_notes/`), not in OneDrive or git.

- **Where (2026-12-06):** everything in **weekly-leaderboard** (podcast role = that channel). The Thursday call for
  voice notes posts there, and the approved episode is posted as a **reply under that week's leaderboard**, so
  people see the results and press play in one place. The leaderboard keeps naming who didn't complete (that's
  the push); the episode stays encouraging and doesn't name them.
- **Thread answers (2026-12-06, migration 0012, `voice_thread` in config.toml):** the Thursday call opens a thread
  "🎙️ Drop your voice note here" with step-by-step instructions and the weekly question. Members answer with a
  Discord voice message (hold the mic, up to 60 s) or text up to 150 words (the host reads it out). Posting there
  is the consent (the thread says so); the bot reacts ✅ when saved; a new post replaces the earlier one; deleting
  the message takes it back. The thread is for answers only (no Reply tip); a shout-out question brings cheering into the episode. The upload button stays as a fallback.
  Needs the privileged **Message Content** intent (Developer Portal first, then `voice_thread = true`) and the bot
  needs **Create Public Threads** and **Send Messages in Threads** in the channel.

## Still to decide

1. AI voice service: ElevenLabs, OpenAI or Google (or "decide later" and start with step 1).
2. Use Claude for the script? (needs an Anthropic API key)
3. OK to install ffmpeg on this PC?
4. Channel name (default **momentum-podcast**).
5. Voice note length (default 60 s) and how many per episode (default up to 6).
6. Keep a written version of the recap as show notes? (default yes)
7. **Later idea (owner, 2026-12-06):** move the podcast side (Thursday call, voice answers, the episode) to the
   **voice lounge** channel, so weekly-leaderboard stays clean with just the week's results, and the lounge becomes
   the place to talk by voice. Note: a voice channel's text chat can't hold threads, so answers would be posted
   straight in the lounge chat instead of a "Drop your voice note here" thread (a small code change).

## Change of plan (owner, 2026-12-06): Podcast Lounge, no AI
- No AI script, AI voice or paid services. The podcast is the members' own voice notes and texts, kept in
  **#podcast-lounge**, where everyone can react and chat (the channel can be noisy).
- Thursday 9 AM: an open call with the week's question (no thread, no upload button; `voice_thread = false`).
- The same day, **half the members** (rounded up; those who joined the week, else everyone with a goals channel)
  get a personal invite in their goals channel with two questions. Fair rotation: fewest past invites first.
- `/admin post-voice-call` posts the call and sends that week's invites (once per week).
- Members need **Send Messages** (and Send Voice Messages, Attach Files, Add Reactions) in #podcast-lounge again.
