# Momentum Fleet: feature review audit and plan

Answers the owner's "Feature Review & Implementation Planning" document (2026-12-05). Audit only: no code,
data, channels, hosting or paid services were changed for this report. Nothing below is built until the owner
approves it.

**Evidence levels used below**
- **Code:** verified by reading the code, and covered by the automated tests (332 passing on 2026-12-06).
- **Discord:** also seen working in the live server on 2026-12-06. Tested there so far: Get Started, intro and
  channel creation, the time zone list, weekly setup with the group dropdown, numeric goals, the Big why, and
  Confirm & Join.
- **Not on Discord yet:** check-ins with photos, warnings, the status board, the leaderboard, and removals.
  These start with the first live week (W50, from Monday 2026-12-07).

## 1. Feature matrix

| # | Item | Status | Evidence (files) | Notes |
|---|---|---|---|---|
| 2a | Sign-up opens Sun 12:00 AM and closes Mon 11:59 AM, local time | ✅ Implemented (Code + Discord) | `domain/calendar.py` `registration_opens/closes` | Shown on the setup card, which says "open until Mon … 11:59 AM". |
| 2b | One shared Sunday announcement in new-week-goals at a set time | ✅ Implemented (Code) | `scheduler/loop.py`, `scheduler/jobs.py`; config `announcement_*` (default Sun 08:00 Chicago) | Has a 6-hour grace after downtime. |
| 2c | Private Sunday 9 AM local reminder, only to members who haven't joined | ✅ Implemented (Code) | `accountability_svc.queue_registration_reminders` | Skips paused members. A welcome-back message replaces it. |
| 2d | Daily deadline 11:59 PM the same local day | ✅ Implemented (Code + Discord wording) | `calendar.checkin_deadline`, `REMINDER_TIME = 8 PM` | No leftover "next-day noon" text found. |
| 2e | Weekly totals due Monday at noon | ⚠️ Conflict | `calendar.week_finalize_instant` | The week finalizes at Monday 12:00 AM, which is Sunday's 11:59 PM deadline. See conflict C1. |
| 2f | Regular mode: 1st miss private warning, 2nd public, 3rd removed | ✅ Implemented (Code) | `domain/strikes.py`, `accountability_svc` | The 8 PM reminder warns when the next miss would go public. |
| 2g | Strict mode: first miss means removal, chosen weekly | ✅ Implemented (Code + Discord toggle) | `strikes.STRICT_LOSS_THRESHOLD = 1`; review screen | A Monday 9 AM DM reminds strict members. |
| 2h | A late check-in breaks the streak but keeps the late flag; rest days neutral; no reinstatement | ✅ Implemented (Code) | `strikes.evaluate`, `DailyReport.on_time` | With several days outstanding, see conflict C2. |
| 2i | Proof photos vs Honor text; zero-progress check-in; no duplicate credit | ✅ Implemented (Code) | `checkin_svc` (`zero_progress`, `offer_photos` skips photos already used) | Proof flow not yet tried on Discord. |
| 2j | Keep new-week-goals, daily-check-in-status, weekly-leaderboard, mindset-reset by channel ID | ✅ Implemented (Code + Discord) | `channel_map`, `/admin configure` | Renaming channels is safe. |
| 2k | Exact approved "🚩 Challenge Not Completed" text | ✅ Implemented (Code) | `texts/approved.py`, `render/leaderboard.py` | Unchanged. |
| 2l | Welcome message for a newly invited member | ⚠️ Partly | `bot.make_intents` (no Server Members intent, no join event) | Nothing is sent when someone joins. The welcome on main-board is posted after they tap Get Started and write their intro. See C4. |
| 3 | Intro / profile cards with a separate conversation | 🟡 Partly (built 2026-12-06, Code + Discord) | `ui/intro_ui.py`, migration 0006 | Cards exist: pinned in the member's channel, copied to a read-only introductions channel, editable with no duplicates. Missing: a thread per card for welcomes and replies. See section 3. |
| 4 | Weekly progress in the sidebar ("liz · 12/20 · 60%") | ❌ Not implemented | Score source: `scoring.score_week` (same as the tracker's "Goals Completed") | Progress is only inside channels: the tracker card, and the status board (checked-in only, not %). Possible with debounced channel renames. See section 4. |
| 5 | Catching up on 2–3 missed days | 🟡 Partly (Code) | `checkin_ui` "📅 Change date", `/checkin day:`; `checkin_svc.reportable_dates` | Each date has its own editor, draft, statuses and photos, and nothing counts twice. The date list only marks "published", not missing or rest, and doesn't jump to the next missing day after publishing. |
| 5b | Check-ins after removal; never reinstated | ✅ Implemented (Code) | `checkin_svc.open` blocks only `WITHDRAWN`; loss is permanent | Automatic reminders stop after removal (by design, see C3). |
| 6 | Recovery Mode actions inside existing warnings | ❌ Not implemented | Warning texts in `texts/approved.py`; Mindset Reset in `community_ui` | The approved line "Adjust your goals, not your commitment. Your comeback starts now." already exists in the removal text. The buttons are not built. |
| 6b | 🔥 Strong Comebacks section in the weekly report | ❌ Not implemented | Data exists (`strike_event`, reports, scores) | Needs thresholds approved (Q5). |
| 7 | Members choose their own reminder time or turn reminders off | ❌ Not implemented | Fixed 8 PM in `calendar.REMINDER_TIME`; skipped once reported (`unless_reported`) | Time zones and daylight saving are already handled (`zoneinfo`, tested in `test_calendar`). Needs one new stored setting. |
| 8 | The Momentum Weekly (recap, spotlight, voice) | ❌ Not implemented | — | Exploratory. See section 8. |
| 9 | Visual extras: per-goal bars, weekday grid, podium, streaks, badges | 🟡 Partly (Code) | Tracker: weekday grid, per-goal cells, progress bar, %. Leaderboard: 🥇🥈🥉, ties, group average, ⭐ top | Not built: streaks, badges, personal records, head-to-head, a live in-progress ranking. The leaderboard posts once, after the week. |
| 9b | Richer card layouts (Components V2) | ✅ Possible | discord.py 2.7.1 has `LayoutView`, `Container`, `Section`, `MediaGallery`, `FileUpload` | Not needed to rebuild working cards. Useful for a podcast form and richer recaps. |
| 10 | Sound identity | ❌ Not implemented; mostly a Discord limit | — | No bot work needed to test. See section 10. |
| — | Just-for-me week after sign-up closes | ✅ Built 2026-12-06 (Code) | migration 0007, `setup_ui` | Can be seen on Discord from Monday noon. |

## 2. Conflicts and decisions needed

**C1. Weekly totals deadline.** Your document says weekly totals are due Monday at noon. The bot closes each
member's week at Monday 12:00 AM, which is the same as Sunday's 11:59 PM check-in deadline. Monday noon is also
when next week's sign-up closes. Pick one:
- **Keep it as built (recommended):** the last day works like every other day, and results post Monday
  morning.
- **Change it:** allow late entries for last week until Monday noon, then post results. This delays the
  leaderboard to Monday afternoon.

**C2. Several missed days at once (Regular mode).** Only the newest unbroken run of missed required days counts,
and rest days are skipped. Example: you miss Mon and Tue, then check in late for **Tue**. The run is broken, so
no public warning on Wed, even though Mon is still missing. If you check in late for **Mon** instead, Tue still
counts as one miss. Warnings already sent are never taken back. This matches the approved "late report rescues"
rule. Confirm, or say if reporting any one late day should count.

**C3. Removed members and reminders.** Members removed from the week can keep checking in. The bot no longer
sends them the 8 PM reminder. Recovery Mode (section 6) would be the gentle way back in. Keep reminders off after
removal?

**C4. Welcome when someone joins.** The bot has no "member joined" event, because it uses the smallest set of
Discord permissions and no Server Members intent. Today, new people see the start-here channel and tap Get
Started; the welcome on main-board follows their intro. Options:
- **Free and simple (recommended):** turn on Discord's own **Server Settings → Onboarding / Welcome Screen**
  pointing at start-here. No code needed.
- **Bot welcome:** turn on the privileged Server Members intent in the Developer Portal and add a short "Welcome!
  Tap Get Started" message. Small code change.

**C5. Test mode hides some results.** While `DRY_RUN=true`:
- The weekly leaderboard is not posted.
- Removals are recorded but not acted on. Members see a "would have been removed" preview.

So W50 on the test server won't show a real leaderboard. Turn DRY_RUN off for one test week before launch?

## 3. Intro cards and their conversation: recommendation

What exists today (built 2026-12-06):
- One card per member, with their name, about, working-on and channel link.
- It's pinned in their own channel and copied to a read-only introductions channel.
- **Edit intro** updates every copy, so there are no duplicates.
- A welcome on main-board links to it.

Discord offers three ways to add a conversation per card:

| Option | Mobile experience | Setup | Verdict |
|---|---|---|---|
| **A. Card + a thread on it (recommended)** | Tapping "💬 N replies" under the card opens that person's thread. The channel stays a clean list of cards. | The channel stays closed for posting; allow **Send Messages in Threads**. The bot needs **Create Public Threads**. | Smallest change. Reuses the card and edit flow. Old threads stay attached to their card. |
| B. Forum channel, one post per member | A grid of posts with titles; good for browsing, and you can search posts and add tags. | New forum channel; the bot creates the post and keeps it updated. | Nicest directory, but moving existing intros means re-creating them. Worth it later if the directory grows large. |
| C. Replies in the feed (old way) | Intros get buried. | — | This is the problem you described. |

**Recommendation: A.**
1. When the intro is posted in introductions, the bot opens a thread named "Welcome Liz 👋".
2. The main-board welcome links to that thread.
3. Members can't post in the channel itself, but can reply inside threads.

Effort: small. No data migration. Existing intro cards would get a thread with one admin command, if you approve
that later.

## 4. Progress in the sidebar

Facts:
- The sidebar shows only channel names, so a card inside a channel can't count as sidebar visibility.
- The bot can rename each member's own goals channel, since it already has Manage Channels on My Goals.
- Discord allows about **2 renames per channel every 10 minutes**. Beyond that the rename waits.
- Emoji are allowed in names. Spaces become dashes and letters become lowercase. Some symbols like `/` and `%`
  may be removed, which needs a quick test.

Example names on mobile (one test needed for exact characters):
- `liz・12of20・60pct`
- `liz・🟩🟩🟩⬜⬜・60`
- `liz-60` (shortest, easiest to read)

Plan:
- Rename at most once every 10 minutes per member, combining several check-ins into one rename.
- Use the tracker's numbers (Goals Completed / total), so the score is never calculated twice.
- Reset to `liz` or `liz・0` each Monday.

Risks: names get long on small screens, so keep the bar to 5 squares. A rename never notifies anyone.

Effort: medium. Test first with two channels.

**This is progress, not ranking.** Removed members still show progress. Their channel can carry a 🚩 only if you
want that (Q3).

## 5. Catching up on missed days

What exists today:
- **📅 Change date** shows this week's dates up to today. Each date has its own Done / Missed / Skip screen,
  amounts and photos.
- Late check-ins are flagged late.
- A photo already used for another date is skipped with a note.
- Totals update with no double counting.

Small improvements:
1. **Label each date.** The date list would say what each day still needs:
   - "Tue Dec 8 · ❌ needs check-in"
   - "Wed · ✅ done"
   - "Thu · 💤 rest"
2. **Go to the next missing day.** After publishing a late day, show a **Next missing day ▶** button, so 2–3 days
   take one session.
3. **Reminder buttons for each missed day.** The 8 PM reminder and warnings get a button for each missing date.

Effort: small. No data change.

## 6. Recovery Mode and Strong Comebacks

No new notifications. Buttons are added to messages the bot already sends: the private warning, the public
warning, the removal DM, and Strict removal.
- **🔥 Full Comeback** opens today's check-in.
- **🎯 One Thing** opens today's check-in, with one goal chosen as "today's one thing". It's only a focus label:
  the weekly total and missed goals stay the same.
- **💭 Mindset Reset** opens the existing private exercise, with nothing saved.

The approved line "Adjust your goals, not your commitment. Your comeback starts now." is added where it fits.

**🔥 Strong Comebacks** would be a new section in the weekly report, after the main results and separate from
ranking. The original Challenge Not Completed section stays unchanged.

Proposed criteria, for you to decide (Q5): after the member's last miss or removal, they checked in **on time
for every remaining required day (at least 3)**. An optional "Comeback of the Week" could go to the longest such
run, with ties shared.

Effort: medium.

## 7. Choosing your own reminder time

Today, reminders are fixed:
- 8 PM same-day reminder, only if not checked in yet
- Sunday 9 AM sign-up reminder
- Monday 9 AM Strict reminder

Proposal:
- In `/setup` (or a new **⏰ Reminders** button), a member picks a time for the optional daily reminder:
  6 PM, 7 PM, 8 PM (default), 9 PM, 10 PM, or Off.
- Warnings, removals and deadlines can't be turned off. They stay the same for everyone.
- Stored with the member's time zone, so daylight saving is handled.

Effort: medium. Needs one database addition (a new column). Choices to approve: Q6.

## 8. The Momentum Weekly

What is realistic, cheapest first:
1. **Written recap, automatic, no cost.** Every Tuesday the bot posts a forum post in a new "momentum-weekly"
   forum. It has:
   - Group stats: members, average progress, check-ins, Strong Comebacks
   - Top progress
   - A Mindset Minute from a short list you approve
   - A thread for discussion

   Uses only verified bot data. Effort: medium.
2. **Member contributions, private and optional.** On Sunday, a DM with **Share / Skip** buttons.
   - "Share" opens a form with guiding questions.
   - The member can type a reflection, or attach a voice clip (the library supports file upload in forms; needs
     a Discord test).
   - Nothing is published without a second **Publish my reflection** consent tap.
   - It never affects scoring.

   Effort: medium to large.
3. **Audio episode, manual (recommended to start).** You or a volunteer record the episode on your phone and
   attach the MP3 to the forum post. It plays inside Discord on phone and desktop. No cost.
4. **Automated narration (later, costs money).** Text-to-speech needs an outside service. That's a small monthly
   cost, and members' words are sent to that company, so it needs consent. Never imitate a member's voice.
5. **Playing in a voice channel.** The bot would need extra audio software and more server power, and members
   can't reliably listen in the background on every phone. Recommend a **live listening hangout**: someone in a
   voice channel plays the MP3 or the soundboard by hand.

The bot never records live voice conversations.

## 9. Visual extras

Already there:
- Tracker weekday grid with per-goal cells, a progress bar and %
- Leaderboard medals, shared ties, group average, ⭐ top progress
- Status board sections
- The ⚔️ Strict badge

Worth adding:
- **Streak badge** on the tracker, e.g. "🔥 3 weeks in a row with every check-in". Small.
- **Personal record line**: "Best week: 92%". Small.
- **Perfect week ✨** in the report. Small.
- **Mid-week live ranking**: an hourly-updated "progress so far" message, clearly labelled *not official*.
  Medium. Optional.

Skip for now: head-to-head challenges, and anything based on reactions or chat volume. No new points or scoring
changes without your approval.

## 10. Sound identity

Discord limits (to confirm on your Samsung):
- Bots can't set notification sounds for a server or channel.
- On Android, Discord's notification sounds are set per notification *category* in phone settings, not per
  Discord channel.
- iPhone doesn't allow custom Discord sounds.

What's possible:
- Members can download an optional sound pack and set it themselves.
- The server **Soundboard** in voice channels: short clips like applause or a fanfare, played by people in voice.

Test plan:
1. Make 2 short original sounds.
2. Try them on your Samsung.
3. Write down exactly what worked.

No bot work needed.

## 11. Suggested order

| Order | Item | Effort | Data change | Cost | Depends on |
|---|---|---|---|---|---|
| 0 | **Cloud hosting** (paused, waiting on you) | medium | copy the database file | ~$4–7/month server | Your choice of provider. None of the items below block it, and hosting first keeps W50 reminders reliable. |
| 1 | Decide C1–C5 | — | — | — | — |
| 2 | Intro threads (section 3) | small | none | none | Thread permissions |
| 3 | Catch-up improvements (section 5) | small | none | none | — |
| 4 | Recovery buttons (section 6) | medium | none | none | — |
| 5 | Sidebar progress (section 4) | medium | none | none | Rename test |
| 6 | Reminder time (section 7) | medium | 1 column | none | Q6 |
| 7 | Strong Comebacks + streak / record badges (sections 6, 9) | medium | none | none | Q5 |
| 8 | Weekly written recap forum (section 8, step 1) | medium | none | none | Forum channel |
| 9 | Member contributions, then audio (section 8, steps 2–4) | large | 1 table | TTS optional | Consent wording |
| — | Sound identity (section 10) | your test | — | none | Samsung test |

## 12. How the screens would look (mobile)

Sidebar (section 4):
```
📁 MY GOALS
  # liz・🟩🟩🟩⬜⬜・60
  # neil・🟩🟩🟩🟩⬜・82
```

Private warning with recovery buttons (section 6):
```
⏰ You missed your check-in for Tue, Dec 8.
A missed day doesn't mean the week is lost.
[🔥 Full Comeback] [🎯 One Thing] [💭 Mindset Reset]
```

Catch-up date list (section 5):
```
Which date are you reporting?  ▾
  Wed, Dec 9 · ⏳ today
  Tue, Dec 8 · ❌ needs check-in
  Mon, Dec 7 · ✅ done
```

Reminder setting (section 7):
```
⏰ Daily reminder (only if you haven't checked in)
  [8:00 PM ▾]   [Turn off]
Warnings and deadlines always stay on.
```

## 13. Test plan (test server only, DRY_RUN on)

Automated tests (fake clock) for each change:
- **Time zones:** Chicago, Phoenix (no daylight saving), London, Manila.
- **Daylight saving:** the Sunday 2027-03-14 change, and the week boundary around it.
- **Rest days:** a rest day in the middle of a missed run.
- **Duplicates:** the same photo on two dates, and publishing the same date twice.
- **Both modes:** Regular 1st, 2nd and 3rd miss; Strict 1st miss.
- **After removal:** check-ins still work, there's no reinstatement, and Strong Comebacks counts correctly.
- **Late join:** the just-for-me week.

Live checks on Discord:
- W50 with you and one friend: proof and honor check-ins, a deliberate miss, a late catch-up, the board.
- One week with DRY_RUN off before launch, so the leaderboard and removals really post (C5).

## 14. Questions for you

1. **C1:** Last week's entries close Sunday 11:59 PM (as built), or Monday noon?
2. **C2:** Keep "only the newest run of missed days counts", or should any late day reset the count?
3. **Sidebar:** Show a 🚩 on a removed member's channel name, or progress only? Which style: bar, numbers, or %?
4. **C4:** Discord's own welcome screen (free, no code), or a bot welcome (needs the Server Members setting)?
5. **Strong Comebacks:** Is "on time for every remaining required day, at least 3" right? Do you want a Comeback
   of the Week?
6. **Reminders:** Are 6, 7, 8, 9, 10 PM and Off the right choices? Should the Sunday sign-up reminder also be
   adjustable?
7. **Momentum Weekly:** Start with the free written recap plus a manual MP3? Is Tuesday 9 AM Central the time?
8. **C5:** Run one week with DRY_RUN off before launch?
