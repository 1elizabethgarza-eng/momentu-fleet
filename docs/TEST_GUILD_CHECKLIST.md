# Test-guild checklist (manual, before any real-server use)

Run on **Android**, **iOS** and **desktop**. Note anything misaligned or confusing.

## Setup (owner)
- [ ] Create a test server and a separate test bot. Invite it with the `bot` and `applications.commands` scopes.
- [ ] Bot permissions on the bot channels: View Channel, Send Messages, Embed Links, Read Message History.
      In personal channels and read-rules, also Pin Messages and Attach Files. No Manage Channels or Manage Roles.
- [ ] Put the token in `.env` yourself and fill in the IDs in `config.toml`. Keep `DRY_RUN=true`.
- [ ] `/admin status` shows no problems. Use `/admin configure` and `/admin bind-member` for every test member.

## Weekly setup
- [ ] `/setup` with time zone autocomplete. Ambiguous names (CST, IST) are rejected.
- [ ] `/admin post-setup-panel` posts one panel; **Set Up My Week** opens a private wizard.
- [ ] Start Fresh, then add one goal of each type (habit, flexible, numeric, one-time), then a group, then edit,
      move up/down and remove a goal.
- [ ] Mon–Fri / Every Day / Custom days. A habit on a rest day asks for an explicit choice.
- [ ] Close the wizard and reopen it: the draft is still there. Restart the bot and reopen: still there.
- [ ] Confirm on Sunday: the tracker appears Monday 12:00 AM local. Confirm on Monday morning: it appears at once.
- [ ] Next week: **Repeat Last Week** copies goals and schedule, with no progress.

## Tracker layout (check on each phone)
- [ ] Weekday header (🇲🇹🇼… letters) lines up with the squares. If not, note it; the fallback is plain `M T W T F S S`.
- [ ] Profiles with **4, 10, 15 and 25 goals** (and 50 for paging): readable, ◀ ▶ pages work, the link stays the same.
- [ ] Legend and the Daily Reflection text appear under every tracker.
- [ ] Another member pressing **Update Today's Goals** gets the friendly "not yours" message.

## Check-in and proof
- [ ] The editor defaults to today. After 11:59 PM, Monday's report is marked late and keeps Monday's date.
- [ ] Done / Missed / Skip, Enter Amount (50 → 70 gives 70, not 120), Undo, Zero-progress, Mark remaining.
- [ ] Skip is rejected for a scheduled habit.
- [ ] Proof option B: post 2 photos, long-press → Apps → **Use as Proof**, check auto-mapping, then Adjust.
- [ ] Count taps and time for each proof option (see PROOF_FLOW.md).
- [ ] Publish: one daily summary appears with the date and on-time/late. A correction edits the same summary.
- [ ] A late report says "Late report" and keeps the original date.
- [ ] View Goal Details and View History work for the owner and for other members.

## Resilience
- [ ] Restart the bot during a draft, during proof mapping, and before Monday 00:00: nothing is lost or duplicated.
- [ ] Buttons on old messages still work after a restart.

## Accountability (Phase 3) — keep DRY_RUN=1 for all of these first
- [ ] `/admin status` shows **DRY_RUN: ON**.
- [ ] Sunday 09:00 local: a member not yet registered gets one private registration reminder; a registered or paused member gets none.
- [ ] 8:00 PM local on the day: one private "clock is ticking" reminder for an unreported day; none if already reported.
- [ ] Miss one day, then check the next day's 8:00 PM reminder: it ends with the ⚠️ **Heads up** line (a second miss
      posts a public warning). No such line after a late report of the missed day, and never in Strict mode.
- [ ] Miss three days in a row: `/admin dry-run` lists stages 1, 2, 3 marked 🧪, and nothing appears in daily-status or by DM.
- [ ] Daily status board: the board for **today** appears at midnight (board time zone) and fills in through the day.
- [ ] ⚔️ Strict mode: in the setup Review, **Turn on Strict mode** shows "Strict mode: ON"; turning it off and on again works;
      after confirming, reopening setup shows it. **Repeat Last Week** starts with Strict mode off.
- [ ] ⚔️ Strict mode: Monday 9:00 AM local, one private "STRICT MODE IS ON" DM (none for non-strict members).
- [ ] ⚔️ Strict mode: miss one required day: `/admin dry-run` lists only stage 3 🧪 (no stage 1 or 2), and nothing is posted.
- [ ] ⚔️ badge next to the strict member on the status board and leaderboard previews.
- [ ] `/admin preview-board` and `/admin preview-weekly` show the board and leaderboard privately, including the Challenge Not Completed section.
- [ ] `/pause` (or the pause panel): plan, preview, confirm, Change dates, I'm back. On the return date at 09:00, exactly one welcome-back DM arrives with **Open Weekly Setup**.
- [ ] A pause that overlaps a joined week appears in `/admin pause-review`; Approve / Withdraw week / Deny each DM the member.
- [ ] Stop the bot for 15+ minutes across a midnight deadline, restart, and check `/admin reconcile` lists the outage; try both decisions.
- [ ] `/admin backup-status` lists a daily and a weekly backup after the first minute.
- [ ] Only after the owner approves: set DRY_RUN=0 and confirm the stage-2 warning pings only the named member.

## Community and mindset (Phase 4)
- [ ] Sunday 08:00 Chicago: the theme post appears once in main-board with the colour square, quote, theme line and principle.
- [ ] `/admin post-rules`: rules are posted and pinned in read-rules; posting again pins the new one and unpins the old one.
- [ ] **Get Started** as a new member: the intro comes first (see Introductions below), then time zone (try a typo first), then Proof/Honor, then **Set Up My Week**.
- [ ] `/admin post-mindset-panel`: four buttons; each exercise is private, readable on a phone in 3–5 minutes, and **Choose One Small Action** works.
- [ ] Receipts show the reactions hint under the approved Daily Reflection footer; try the 🎉 💪 ❤️ reactions.
- [ ] Reflection prompts stay off until `/admin setting reflection_prompts on`; then Monday, Wednesday and Sunday 09:00 posts appear.
- [ ] `/admin theme` changes a future week; a started week is refused.
- [ ] `/mydata` → Export gives a private JSON file. Request deletion, then try Anonymize/Delete/Deny on a **test account only** in `/admin data-requests`.

## Admin corrections
- [ ] `/admin correct-report` on a **test account**: set a goal result, remove it, mark a late report on time, and excuse a date. Each shows a before/after preview, needs Confirm, refreshes the tracker and receipt, and DMs the member with the reason.
- [ ] Excusing a date inside a lost run reinstates the week; excusing an unrelated date does not. The old CHALLENGE LOST post must be removed by hand if wanted.

## Accountability buddies
- [ ] `/admin post-rules`: rule 6 (Your accountability buddy 🤝) shows and the post stays under Discord's limit.
- [ ] **Get Started** as a new member ends with "Where should buddy messages go?" (My channel / DM).
- [ ] Setup Review shows the buddy line and a **Big why** button; the saved why shows on the review.
- [ ] `/buddy`: opt out, opt back in, switch channel/DM, set and clear the big why.
- [ ] With two members joined: `/admin pairs-run` pairs the week (or wait for Monday 1 PM); each gets the pairing message with goals, big why, cheer buttons, Opt out and Report.
- [ ] Press a cheer: the buddy gets it; the same cheer again that day says "already sent". Pressing someone else's buttons says they belong to another member.
- [ ] **Report** (a test account): only the alert channel sees it, with the three admin buttons.
- [ ] `/admin pairs` lists the groups; `/admin pairs-swap` and `pairs-move` show a preview and change nothing until Confirm.
- [ ] Choose DM with DMs closed from server members: messages land in the personal channel and `/admin pairs` shows ✉️⚠️.
- [ ] Thursday 9 AM halfway check and Sunday 5 PM thank-you arrive once; a thanks note reaches the buddy.
- [ ] `/admin setting buddies_enabled off` stops pairing the next Monday.

## Introductions (new members)
- [ ] One-time setup: create an **introductions** channel where members can read but not send (the bot needs View, Send, Embed Links). Run `/admin configure role:introductions channel:#introductions`.
- [ ] Give the bot **Manage Channels** on the **My Goals** category. The startup log stops warning about it.
- [ ] With a **test account** that has no channel: **Get Started** opens "Create your intro" (channel name, about you, what you're working on).
- [ ] After submitting: a new channel appears in My Goals with the chosen name; the intro card is pinned there with **Edit intro**; the same card is in introductions; main-board says welcome with a link; the alert channel says "New member".
- [ ] **Continue** goes on to time zone, mode and buddy messages as before.
- [ ] **Edit intro** (or `/intro`) updates both cards. Pressing someone else's Edit button is refused.
- [ ] Without Manage Channels: the intro is saved, admins are alerted, and **Get Started** later offers **Create my channel** (no retyping).
- [ ] Existing members (you and your friend): `/intro` adds a card to your channel and introductions, with no welcome post.

## Catch-up, recovery, reminders, badges and Momentum Weekly (needs migration 0008)
- [ ] Back up the live DB first; the startup log shows migration 0008 applied.
- [ ] Skip a day, then open the check-in date list: the day shows ❌ "needs check-in", today shows ⏳; after publishing, **Next missing day** opens the missed one.
- [ ] A first strike DM (DRY_RUN: `/admin dry-run`) carries Full Comeback / One Thing / Mindset Reset. One Thing offers your goals; Mindset Reset opens privately; someone else's Full Comeback is refused.
- [ ] `/reminders` with no choice shows the current time; pick 6 PM and the next reminder comes at 6 PM your time; pick Off and no daily reminder comes.
- [ ] After two full weeks in a row, your tracker shows 🔥 2-week check-in streak and 🏆 Best so far; a 100% week shows ✨ Perfect week!
- [ ] Tuesday: `/admin preview-recap` shows Momentum Weekly for last week (counts, top progress, Strong Comebacks, Mindset Minute). With DRY_RUN off it posts once at 9 AM Central in the leaderboard channel, without pinging anyone.
- [ ] (Migration 0009) `/reminders where: My goals channel`: the next reminder lands in your goals channel, pinging only you. Switch back to Direct message; then, with a test account whose DMs from server members are off, its reminder still shows up in its goals channel.

## Podcast voice notes (step 1, migration 0010)
- [ ] Create a **momentum-podcast** text channel (bot needs View, Send, Embed Links, Attach Files, Read History). Run `/admin configure role:podcast channel:#momentum-podcast`.
- [ ] `/admin post-voice-call` posts the call with **Add my voice note** (it also posts by itself Thursday 9 AM Central).
- [ ] On your phone: record a voice memo, tap the button, attach it. You see "saved … isn't shared yet" with **I agree, share it**, **Replace**, **Remove**.
- [ ] Tap **I agree**; tap **Add my voice note** again: it shows your note with Replace / Remove (no new form).
- [ ] A PDF or a 2-minute recording is refused with a friendly message.
- [ ] `/admin voice-notes` lists everyone's notes and attaches only the ones members agreed to share.
- [ ] `/mydata` → Download includes your voice note file; an approved deletion removes it.

## Podcast thread answers (migration 0012)
- [ ] Developer Portal → Bot → turn on **Message Content Intent**. Then set `voice_thread = true` in config.toml and restart.
- [ ] weekly-leaderboard: the bot has **Create Public Threads** and **Send Messages in Threads**.
- [ ] `/admin post-voice-call`: the call shows the question and a thread "🎙️ Drop your voice note here" opens with the 1️⃣ 2️⃣ 3️⃣ steps.
- [ ] In the thread, hold the mic and send a voice message: ✅ appears; `/admin voice-notes` attaches it.
- [ ] Send a text answer: ✅ appears and it replaces the voice one; `/admin voice-notes` shows the text.
- [ ] A 151-word text or a long recording gets a friendly reply and isn't saved; a Reply to someone gets no ✅.
- [ ] Delete your message: the answer disappears from `/admin voice-notes`.

## Intro cards as labelled lines (migration 0011)
- [ ] New member: the intro form has Name (required), City/country/age, Main goal, a "What do you hope to get out of this group?" pick list (up to 3) and Anything else.
- [ ] The card header shows the country flag (try "Austin, TX", "Monterrey, México", "UK"); with no country it shows a friendly emoji instead of 👋.
- [ ] Lines show only for what was filled in: 📍 From, 🎯 Main goal, 🙌 Here for, 💬 More about me, 🏠 Goals channel.
- [ ] Existing cards keep their old look until the member taps **Edit intro** (their old text is already filled in).

## Who's in on the setup card
- [ ] The Sunday "Set Up My Week" card ends with "🔥 WHO'S IN · Wxx: nobody yet. Be the first! ⚓".
- [ ] After a member confirms their goals, the same card (no new post) shows the count and their name; nobody is pinged.

## Inactive goals category
- [ ] Create a category "📦 Inactive goals" at the bottom; give the bot View, Send, Embed, Read History, Pin, Attach Files and **Manage Channels** there. Run `/admin configure role:inactive_category channel:📦 Inactive goals`.
- [ ] Once a day, goals channels with no week joined and no check-in for 30 days move there (paused members stay put). Nothing is deleted; the member still sees their channel.
- [ ] When that member joins a week again, their channel moves back to My Goals.
