# Proof flow: options and status

Proof members post **one photo per goal marked Done** for that date. Photos stay as normal posts in the member's
own channel, where others can see and comment on them. The bot stores only message, channel and attachment IDs.
It never downloads, re-uploads or analyzes images.

## How mapping works (all options)
1. In **Update Today's Goals**, the member marks goals. Every goal marked Done with progress above zero needs a photo.
2. Photos are offered to the open check-in, then auto-mapped **in goal order** to the goals that still need one.
3. **Adjust**: pick a goal, then pick which photo shows it (the two swap if needed).
4. Checks: the photo is the member's own, posted in their own channel, in this server, and is an image. Each
   attachment can be used once, for one goal on one date.
5. If photos are missing, **Publish** is blocked and names the goals that still need a photo. The draft is kept.
   The check-in counts only once it is published (late if after the deadline).

## Options
| Option | Taps (approx.) | Privileged intent | Status |
|---|---|---|---|
| **B. Message context menu "Use as Proof"** (long-press the photo post → Apps → Use as Proof) | 3 | none | **Built, default** |
| **A. "Use My Photo Post" button** in the editor (finds the member's latest photo post) | 1 | **Message Content** | Built behind `features.proof_latest_post = false` |
| **C. Modal file upload** | 2 | none | **Not built.** Uploaded files would arrive as interaction attachments, so the bot would have to re-post them to make them visible. That creates copies, which the spec forbids. |

Why A needs the intent: without Message Content, Discord removes attachments from messages the bot fetches.
Context-menu interactions (B) include the selected message's attachments either way.

## To try option A in the test guild (owner approval needed)
1. Developer Portal → your **test** bot → Bot → turn on **Message Content Intent**.
2. In `config.toml`, under `[features]`, set `proof_latest_post = true`, then restart the bot.

## What to compare on Android and iOS
For each option, record: taps from the tracker to "all photos mapped", seconds per check-in, any failures, and
whether a first-time member understood it without help. The owner picks the option from these numbers.
