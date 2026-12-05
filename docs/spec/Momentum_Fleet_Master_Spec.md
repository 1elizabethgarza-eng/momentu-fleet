# Momentum Fleet — Master Product & Engineering Specification
**Version:** 1.0 for Claude Code · December 2, 2026  
**Owner:** Elizabeth · **Member-facing language:** English  
**Target:** January 2027 launch, after testing and approval  
**Status:** Product specification, not an implemented or tested bot.

## 0. Instructions to Claude Code

Act as a senior Python/Discord engineer and product-minded UX designer. Build one maintainable Discord bot for Momentum Fleet, an international accountability community. Do not build a website or a second bot. Make the user experience rich, but the infrastructure small and predictable.

Read this entire document before modifying files. The newer Momentum Fleet requirements supersede the older Momentum Daily/Grok specification. Inspect the existing repository and report what is actually implemented. The old `bot.py` supplied by the owner only connected to Discord; no scheduling, persistence, or check-in business logic was demonstrated. Do not assume the newer Grok bot is available or functional until you inspect its code. Preserve reusable code only if it passes tests; do not blindly merge two implementations.

Start in Plan Mode. Produce a short architecture, proposed file tree, dependency/version choices, assumptions, migration plan, implementation phases, and test matrix. Flag contradictions and any Discord UI constraints. Obtain the owner's approval before changes to a live server, deletion, deployment, paid infrastructure, or any action involving a real bot token. Build and test in a separate test guild first. Do not use production data or send real reminders during tests. Implement in small, tested phases, committing changes with clear messages. Never report a feature as working without corresponding test evidence. If a proposed Discord interaction is unsupported by the installed library, choose the simplest supported native alternative and explain the difference; do not invent APIs.

### Product principles
- Make it easy to show up, hard to disappear, and rewarding to come back.
- You don't have to be perfect. You just have to show up.
- Accountability + Mindset: create sustainable discipline, connection, and personal growth, not just habit statistics.
- Flexibility when setting commitments; consistency when honoring them. A zero-progress check-in is valid and welcome.
- Friendly pressure, public accountability, and encouragement without ridicule. The bot is a teammate, not a therapist or a police officer.
- A fast daily check-in should take roughly one minute for a typical Honor member with 10 simple goals; this is a UX target, not a guaranteed SLA. Proof takes longer because members attach images.
- No AI/LLM calls in the production bot. No OCR, image recognition, continuous image processing, web scraping, external dashboard, or heavy background jobs. Claude Code is the development tool, not the running bot.

## 1. Scope, server structure and configuration

Use the new **Momentum Fleet** server; never modify the old Momentum Daily server by default. Elizabeth is the owner/operator. Neil was an admin of the original group; confirm permissions on the new server rather than assuming his access. Approximate initial membership: 30, across different time zones.

Map Discord channel IDs (not names) to semantic purposes; store guild ID and channel IDs in configuration/database. Resolve and validate at startup, and provide a permission-protected `/admin configure` command or simple config file to change mappings. Emojis, separators, capitalization and channel renames must not break anything. Use numeric IDs for users, roles, messages, and channels throughout. Do not infer identity from channel names or usernames.

| Existing channel/category | Purpose |
|---|---|
| 🔔 main-board | General announcements and weekly mindset/theme + color |
| 👋 introductions | Native member introductions; no automation required |
| 📜 read-rules | Short member rules and onboarding instructions |
| ⏸️ pause-vacation-button | Private pause/vacation controls |
| Accountability / daily-check-in-status | One compact daily status board; public second-miss warning and third-miss challenge-loss notices |
| Accountability / new-week-goals | Weekly registration announcement and entry button |
| Accountability / weekly-leaderboard | Public final weekly rankings, scores, recognition, and Challenge Not Completed section |
| Lounge / quick-goals | Optional spontaneous goals; not part of official scoring unless registered during setup |
| Lounge / rft-real-fun-things | Native social interaction |
| Lounge / resources | Native resource sharing |
| Lounge / mindset-reset | Optional private reset exercises launched from a public panel |
| Lounge / voice lounge | Native voice room; no bot automation |
| My Goals (category) | Persistent individual member channels, e.g. elizabeth-midland-tx; public to community according to server permissions, writable by the member and other members for support; trackers and history live here |

**Already completed by owner:** `daily-goal` renamed to `daily-check-in-status`, `weekly-board` renamed to `weekly-leaderboard`, `new-week-goals` retained, `mindset-reset` created in Lounge, and pause channel renamed `pause-vacation-button`. Do not request these changes again. Emoji/vertical separator for mindset-reset is cosmetic and optional. Confirm actual IDs during installation. No hardcoded IDs from screenshots.

Use one persistent personal channel per participant, not a newly created channel every week. Leave past messages accessible; pin current tracker, unpin only the previous bot tracker when a new one starts. Never delete members' old messages or photos automatically. Grant the bot only the needed permissions (View Channels, Send Messages, Read Message History, Embed Links if used, Add Reactions if used, Manage Messages only if required for pin/unpin in installed API, plus channel management only if automated channel creation is explicitly enabled). Verify current permission names, including pin permission where applicable. Prefer manual channel mapping at first. Allow member text, photo uploads, replies and reactions in their personal channels; only owners may change their trackers.

## 2. Member setup and calendar rules

### 2.1 Onboarding
Provide `/setup` (or an equivalent button) and a brief private wizard:
1. Choose an IANA time zone, e.g. `America/Chicago`, `Europe/London`, `Asia/Kolkata`. Support `/timezone` with autocomplete and confirmation of local time. No ambiguous abbreviations (CST, IST, etc.).
2. Choose **Proof** or **Honor**. Proof = a photo for each goal with positive progress reported for that day; peers verify relevance. Honor = no photo required, but structured check-in still required. Text chatter/reactions alone must not count as a check-in in the new system.
3. Map/create the member's persistent personal channel and provide a link. Member permissions and mapping must be validated.
4. Show a concise explanation of local deadline, active days, three missed active-day check-ins, and opt-in weekly challenge. Do not overwhelm new members with long onboarding messages. Put detailed rules in `read-rules`.

Store effective dates for time-zone/mode changes. Changes apply to the next weekly enrollment by default; do not retroactively move existing deadlines. An admin may correct an obvious setup error, with audit log and visible explanation. Members do not need to re-register their profile every week. Do not assume all users are in Central Time.

### 2.2 Week and deadlines (critical)
- A challenge week is Monday–Sunday in each member's own local calendar. Use ISO year + ISO week (e.g. 2027-W01), never week number alone. Store date and time zone snapshot at registration; derive UTC instants using `zoneinfo` and IANA timezone data. On Windows include `tzdata` if needed.
- Enrollment opens **Sunday 00:00 local time** for the upcoming week and closes **Monday 12:00 local time (exclusive)**. Display the deadline as Monday 11:59 AM (last allowed minute). No mandatory registration for paused members. Sunday may still be an active check-in day for the ending week; keep both weeks separate.
- Post ONE general announcement in `new-week-goals` each Sunday. Proposed default shared announcement: Sunday 08:00 America/Chicago (admin configurable; shared post is not the actual registration opening). Keep a persistent enrollment entry button available before that, so users ahead of Texas can enroll at their own midnight. Public copy must say "your local time." Do not send 30 public registration posts.
- Sunday 09:00 local time: send a single private registration reminder only if an eligible member has not confirmed the upcoming week. Skip paused/opted-out members. No duplicate notifications after restart.
- The Daily check-in for an active date D is due **the same day: before 00:00 on D+1 in the member's registered local time** (owner change, 2026-12-04; previously noon on D+1). Display 11:59 PM. A submission at 23:59:59 on D is on time; at 00:00:00 on D+1 it is late. Sunday check-in, if active, is due Sunday 11:59 PM. Do not create a new daily deadline based on the last message timestamp.
- At **20:00 (8:00 PM) local time on D**, send one private reminder only if that date still requires a check-in and it has not been submitted. Include Check In Now button/link. Do not remind on rest days or after a valid check-in. If the bot was down past deadline, do not send a misleading pre-deadline reminder.
- A valid late check-in still updates goal progress, but never becomes an on-time check-in. Timeliness is determined by initial valid publication timestamp, not when the bot happens to scan messages. For Proof, submission is valid only after required photo mapping is complete. Permit corrections without changing the original on-time/late classification; audit substantive changes.
- Automatically finalize each member's week Monday at noon in their own local time. Post ONE initial final group leaderboard only after the latest local cutoff among enrolled members has passed (not at Texas noon for everyone). Proposed default: publish within 5 minutes of last cutoff; optional provisional standings before then only if clearly labeled. This avoids penalizing people west of Texas. Allow prior-week check-ins after closure and update scores/history as described in §7, with a last-updated timestamp. Weekly registration for the next week does not require a manual review or previous report.

## 3. Sunday Weekly Setup (member UX)

One entry point in `new-week-goals`; member-specific setup is ephemeral/private, with a link to the personal channel if needed. Drafts must persist if a wizard times out or the bot restarts. No public goal draft spam. Confirming creates an enrollment snapshot for that week.

Flow: **Repeat Last Week** (copy definitions, categories, schedule and emojis, NOT progress/photos/strikes) or **Start Fresh** → add/edit goals and groups → choose active check-in days → review → **Confirm & Join Weekly Challenge**. Editing before registration closes is allowed only for commitments not yet logged; if a check-in exists, freeze goal definitions and schedule except audited admin correction. Show enrollment confirmation and link. If confirmed Sunday, publish the new tracker Monday at 00:00 local; if confirmed after midnight Monday, create it immediately. Exactly one tracker per member/week. Do not auto-enroll merely by copying goals or by absence of edits.

Weekly setup mockup (conceptual, not exact Discord rendering):
```
⚓ MOMENTUM FLEET | WEEK 50
🟧 COURAGE WEEK
Courage is taking action even when you don't feel ready.
This week, orange represents courage. Let every square you fill
remind you to act despite your fears.

SET YOUR WEEKLY GOALS
[Repeat Last Week] [Start Fresh]
Morning Routine
🏋 Gym                 4x  [edit via menu]
📚 Reading             5x
Night Routine
💧 Water               5x
[+ Add Goal] [+ Add Goal Group] [Edit / Remove / Reorder]
ACTIVE CHECK-IN DAYS
Mon Tue Wed Thu Fri [Sat off] [Sun off]
[Mon–Fri] [Every Day] [Custom Schedule]
[Review & Confirm]
Deadline: Monday 11:59 AM · Your local time
```

### 3.1 Goal builder
- Each goal has a short display title (recommend 20 characters, Unicode-aware; if needed truncate only in tracker and preserve complete title), optional full description (up to 500 characters), optional emoji (Unicode preferred), optional category/group, target, measurement type/unit, schedule, and sort order.
- Categories are optional, user-named, one compact bold header with no extra blank rows in tracker. Examples: Morning Routine, Night Routine, Tasks, Personal, Work, Health. `Add Goal Group` creates an empty named group then lets the member add goals to it. Support uncategorized goals. The pencil/Edit action can change all fields, not only count. Implement one select/menu for editing goals rather than a permanent button beside each goal. Reorder via simple menu; no drag-and-drop dependency.
- Support at least 25 goals per member, ideally a configurable practical cap (proposed 50); do not enforce a maximum of 10 just to fit a screen. Paginate long lists. Use positive numeric targets; no zero denominator. Enforce sensible per-unit precision and cap numeric input size. Validate dates, duplicate actions, invalid emoji, excessive lengths, and contradictory schedules. Allow numeric progress entry rather than forcing hundreds of clicks.
- Goal types (minimal core):
  1. **Scheduled habit:** one completion per specified goal-day (e.g. drink 2L of water Mon–Fri; target = 5 days). Scheduled date missed = Missed, cannot compensate on a different date. A late report of work actually done on that date is allowed.
  2. **Flexible weekly frequency:** target N sessions or instances within the week (e.g. gym 4 times). Skip/Do Later is allowed while there is remaining opportunity. Allow multiple instances on a date only if the goal is explicitly configured to permit it. A goal can have its own eligible days; default flexible across all seven, with optional restriction. Validate that targets are attainable if limited to one per eligible date.
  3. **One-time task:** target 1, optional due date within week. Before its due date Skip is allowed; after due date only work actually completed on time can satisfy a strict deadline goal (late reporting distinct from late completion). If the goal is flexible, any completion in the week counts.
  4. **Numeric cumulative:** e.g. 300 pages, 55,000 steps, 3 hours. Set unit and target, store exact nonnegative daily increments (use decimal-safe representation; avoid floating errors for hours). A numeric goal can be flexible across the week; a per-day minimum such as 8,000 steps daily should use scheduled habit, not weekly sum, if that is the member's intention.
- Keep advanced per-goal schedule fields optional: default types with sensible settings and helper examples. Do not overload Add Goal with unnecessary fields. Use a short multi-step wizard if the fields exceed native modal constraints. Goal schedule and check-in schedule are separate: check-in rest does not automatically mean the member cannot do a flexible goal. Explain this during review; warn if a daily-required goal falls on a check-in rest day, and require explicit choice to move that goal's schedule or keep it and report later. Never silently remove a goal obligation.
- Active check-in schedule: Mon–Fri, every day, or custom selection of 1–7 days. Reuse last week's schedule only upon confirmation. No active days = do not enroll; use pause instead. A member may report voluntarily on a rest day; that report can count toward eligible goals but cannot increase required check-in denominator or incur a strike. Goals and active days lock for the week as described above.

## 4. Weekly mindset and shared color

One common theme and color for all members each week, culturally inclusive (do not assume holidays or school schedules are the same internationally). The color represents a mindset, not a difficulty rating. Provide editable theme content in a local JSON/YAML file or simple admin editor; use a deterministic rotating calendar with override and no code changes. Owner can choose the theme for any ISO week. Store the week's theme snapshot so historical trackers retain it. No generated AI content.

Suggested initial theme library (owner may edit):
- 🟧 Courage — Courage is taking action even when you don't feel ready.
- 🟪 Consistency — Small steps repeated become lasting change.
- 🟦 Discipline — Keep showing up when motivation fades.
- 🟩 Growth — Focus on progress, not perfection.
- 🟥 Resilience — A setback is a chance to choose your next step.
- 🟨 Purpose — Remember what makes your effort meaningful.

Post theme in `main-board` and on Weekly Setup; compact theme name + color on trackers. Include a shared color square next to the quote and short copy like: "This week, orange represents courage. Let every square you fill remind you to act despite your fears." Filled tracker squares/progress bar share theme color; failed, skipped, pending and rest remain distinct, with a text legend so color alone is never required to understand status. Native Discord button colors are fixed; do not promise arbitrary custom button background colors. Use standard Unicode squares, embed accent where supported, or a simple text progress bar. No image generation on every update.

Optional nonintrusive reflection prompts: Monday introduce theme, Wednesday one short question, Sunday optional reflection. These are not check-in tasks, do not impact score, and should be configurable/off by default until core works. Example Courage: "What have you been avoiding that you could finally face this week?" Purpose: "What makes your goals meaningful to you?"

## 5. Compact weekly tracker (single source of visible progress)

One pinned tracker message per member per week in their personal channel, edited in place. A single compact main view shows roughly 10 goals on a phone if possible, with short titles, seven date columns, right-aligned cumulative count, overall progress, and buttons below. Categories occupy one line only. No per-goal permanent buttons and no long descriptions inline. Fit varies by Discord client/font/accessibility settings; test on Android/iOS, never promise all 10 long rows fit. Use a single message whenever possible; split/paginate when platform limits require it, keeping primary message link stable. History must link to old trackers and daily posts.

Mockup (Wednesday data illustrative; totals shown from actual model in implementation):
```
⚓ MOMENTUM FLEET · W50
🟧 COURAGE WEEK
                   M T W T F S S  TOTAL
Morning Routine
🏋 Gym              🟧⏩🟧⬜⬜⬜⬜  2/4
📚 Reading          🟧❌🟧⬜⬜➖➖  2/5
💧 Water            🟧🟧🟧⬜⬜➖➖  3/5
Night Routine
🧘 Meditation       🟧🟧🟧⬜⬜➖➖  3/5
📖 Book pages       🟧⏩🟧⬜⬜⬜⬜  200/300
[more compact rows]
Weekly Progress      🟧🟧🟧⬜⬜  56%
Goals Completed      0/5
🟧 Done/progress · ❌ Missed · ⏩ Skip · ⬜ Pending · ➖ Rest/N/A
[Update Today's Goals]
[View Goal Details] [View History]
💬 Daily Reflection (Optional)
How was your day? What went well, what challenged you,
or what could you improve tomorrow?
Share your thoughts in the chat below. 👇
```
The sample percentage is rounded from 2/4, 2/5, 3/5, 3/5, 200/300 = 55.3%; renderer must calculate accurate values (55% at integer display), not use the illustrative number. The flexible goals show eligible weekends as pending even if check-in is not required; scheduled weekday-only goals show weekend rest. Clarify legend in details. Future dates pending; past due dates without reports are unreported (do not falsely label goal failure without evidence). Use a distinct symbol such as `·` or `?` for unreported after deadline, if needed. For numeric goals, filled color square means positive progress on that date, not that the entire weekly target is completed; details show daily amount. For one-time or flexible goals already completed, remaining days can be N/A. Do not fill future days automatically.

Implementation preference: native Discord message/embed + persistent View, compact text/monospace where helpful, a shared progress bar from emoji squares. Discord does not render Markdown pipe tables as real tables; test actual alignment, especially with emoji and narrow screens. If alignment is unreliable, choose a compact native alternative that preserves day order and counts, not a brittle pixel-perfect mockup. Use no generated tracker PNGs unless owner explicitly approves after native testing. Respect current character, field, component and select-option limits. Paginate goals and details safely, including 25+ goals and long descriptions. `View Goal Details` is ephemeral to the viewer and accessible to any authorized viewer of the channel, with full titles, descriptions, unit, schedule, category and totals. Only owner/admin may edit.

## 6. Daily check-in flow and Proof

### 6.1 Updating
`Update Today's Goals` opens a private interaction for the tracker owner; others see a friendly no-edit message. Explicitly show the target date and local deadline. If yesterday is still outstanding and within its deadline, default to yesterday or present a prominent choice between yesterday and today (proposed UX: default outstanding yesterday, with clear label and change button). Otherwise default today. Allow selecting an earlier date in current or previous week via date menu/history. Never select a future date or silently record against wrong week. Dates before enrollment may not be added except audited admin corrections. The published text must state the actual check-in date, especially when late; Discord's message timestamp alone is not sufficient for late reports.

Use a compact checklist/select menu with current status, paginate for 25+ goals, and show selected goal detail and relevant controls. For simple goals, offer `✅ Done`, `❌ Missed`, `⏩ Skip / Do Later`. For numeric goals use `Enter Amount` (daily total or increment clearly labeled), optionally +/− for small changes. For flexible multi-instance goals enter daily count. Keep an `Undo/Change` action. Support batch marking selected eligible goals and an explicit `Mark Remaining as ...` confirmation. Do not equate unchecked draft items with completed goals. Display draft summary and a single `Publish Check-in` action. If items remain unspecified, ask to mark as unreported/zero/skip intentionally rather than silently invent data. A clear `Zero-progress Check-in` shortcut counts as presence with no completed goals; mark required scheduled goals missed if the member explicitly confirms none were done; flexible items remain skip/no progress. Rest-day voluntary reporting is allowed, with no punctuality credit or strike.

- Done = reported completion of scheduled habit/one-time task, or actual positive contribution to flexible/numeric goal. Numeric and flexible totals use actual quantity, not just a binary flag.
- Missed = required opportunity not fulfilled; for a strict daily habit it cannot be recovered by doing double the next day. Reporting the fact later does not change actual activity date.
- Skip = intentionally deferred while the goal remains attainable within its permitted window. Not a failure and not a completion; final score uses actual progress. Reject Skip for a scheduled goal-day that cannot be made up; if the user did not do it, use Missed. At week close, unfinished targets remain incomplete regardless of prior Skip.
- Distinguish rest (not a required check-in day or not a scheduled goal-day) from skip and unreported. Do not mark a scheduled goal automatically failed just because its check-in was missed; it can be reported later with the original date.
- Allow editing/submitting a correction on the same day without creating duplicate progress or duplicate presence. Use upsert per goal/date and explicit confirm; retain a revision timestamp and audit. For numeric daily amount, replacing 50 with 70 means 70, not 120. No double counting across clicks/restarts.

### 6.2 Proof: keep images in Discord, with human validation
User decision: Proof members attach **one relevant photograph per goal with positive progress on the check-in date** (including partial reading/numeric progress). Honor members may upload optionally. Zero-progress Proof check-ins need no photo; no one should be discouraged from showing up. Screenshots are acceptable images. Do not require photographic evidence of Missed/Skip. The community, not the bot, checks whether the photos are the right proof. Do not run image analysis or automatically judge people. A member can reply/question a proof; admin can correct a claim with audit. Do not store photos in SQLite or duplicate/download/re-upload them. Store only Discord message ID, channel ID, attachment ID, association to goal/date and minimal metadata. Use message jump links; never rely on long-lived signed attachment URLs. If deleted or inaccessible, show "Proof unavailable" and flag for manual review; no secret recovery.

**Proposed low-resource native workflow (validate in test guild):** after entering progress, Proof sees "Add Proof" inside the update wizard only, not on permanent board. Bot tells them to upload photos as a regular Discord message in their own channel (multiple attachments permitted). Offer `Use My Photo Post` with latest eligible own-message candidate, or paste/select a specific message link. Verify author, channel, guild, timestamp/week context and image attachment metadata. Show mapping: choose one distinct attachment for each positive goal; if exactly one goal/one photo, auto-map with confirmation; if multiple, present ordered list and confirm/adjust mapping (offer bulk mapping in goal order). No automatic association from arbitrary unrelated chat. If platform allows more attachments via multiple messages, allow multiple message links. For delayed reporting, photo post may be recent but user explicitly assigns it to the past date; don't infer evidence date from upload timestamp. No reuse of the same attachment for different goals/dates by default. If distinct attachment count is insufficient, keep draft and explain which goals lack evidence; allow zero-progress or partial reporting if member explicitly revises claims. A later valid publish counts late if deadline passed. Map all photos before declaring a required check-in complete.

If using a modal file-upload alternative, verify support with pinned library first; it must still make photos visible in the personal channel and must not create unnecessary persistent copies or hidden proof. Native user uploads are preferred because peers can see/comment immediately and because this avoids extra image traffic. The implementation must not require separate slash commands for every ordinary goal. Document exact tested flow.

### 6.3 Public daily post and social conversation
After valid Publish, edit weekly tracker, and post one NEW small daily summary in the member's personal channel (date, on-time/late or voluntary, completed/updated goals and compact totals, links to photo post(s) when applicable). For corrections edit that same daily bot message; do not spam or overwrite unrelated conversation. Members can see the photo posts and comment/reply using native Discord chat. Keep proof images and personal prose OUT of the compact tracker. No mandatory Add Note field or permanent Add Note button. The owner approved the exact optional reflection footer:

> 💬 Daily Reflection (Optional)  
> How was your day? What went well, what challenged you, or what could you improve tomorrow?  
> Share your thoughts in the chat below. 👇

Normal Discord text is not counted as structured check-in, so a conversation cannot accidentally satisfy the deadline. Native posts already carry a timestamp; only bot summary needs explicit activity date to disambiguate late reports. Keep chat friendly and unstructured; no sentiment tracking or analyzing private messages.

## 7. Scoring, history, weekly leaderboard

### 7.1 Scoring (must implement exactly)
Each registered official goal has equal weight, regardless of target unit or frequency. Do NOT sum raw pages + workouts + steps. For each goal g, `score_g = min(1, max(0, actual_g / target_g))`. Weekly Progress = `100 * sum(score_g) / number_of_registered_goals`; Goals Completed = number of goals with actual >= target, displayed as X/N. Compute using unrounded values; round only for display. Display one decimal in final leaderboard (integer or one decimal in tracker, consistent). Overachievement may be shown in goal detail but is capped at 100% for scoring. No goals means not registered, no rank, not a zero-percent participant. Any new goal not part of locked registration is optional and excluded from score unless authorized correction; no retrospective target reduction to inflate scores. A target of 70% is aspirational, never a pass/fail rule.

Example: 200/300 pages = 66.666...%, 3/4 gym = 75%, 5/5 meditation = 100%; Weekly Progress = 80.555...% → 80.6%, Goals Completed = 1/3. Reading 290/300 still earns partial progress. Strict scheduled habit numerator = count of distinct eligible goal dates done (not number of clicks); one-time task numerator is 0 or 1; flexible/numeric numerator sums eligible daily quantities. Never use number of goals completed as primary rank; it remains a separate indicator. Keep labels precise: don't show `25/64` as universal weekly progress if goals have mixed units. Count totals per goal only.

Track **required check-ins submitted** (including late), **on-time**, **late**, **unreported**, **rest**, and **optional reports** separately. Constancy = submitted required active-day check-ins / number of required active days; punctuality = on-time required check-ins / number of required active days. A zero-progress report counts as submitted. Rest-day reports do not raise denominator or numerator. If no required active days, N/A not 100%. Show counts and percentages, not a misleading raw number of days for people with different schedules. No combined opaque score mixing punctuality and goal progress.

### 7.2 Weekly leaderboard
- Public `weekly-leaderboard`: rank eligible participants by Weekly Progress descending (equal-weight), show Goals Completed, constancy and punctuality; use on-time percentage as first tie-breaker only if desired (proposed default: equal progress shares rank; deterministic display order by on-time rate then member ID, no hidden bonus). Use compact readable rows, split if Discord limits require. Show group average of eligible members' progress with denominator explicitly stated; do not silently include paused/non-enrolled/lost participants. Optional distinction for all enrolled aggregate if labeled separately. Keep non-enrolled/paused out of lost list.
- Challenge lost is due to three consecutive required active-day missed check-ins, NOT low completion. A member with low progress who keeps reporting remains eligible. A removed participant may continue to update goals and personal history but stays out of ranked competition for that week. No automatic retroactive reinstatement. A documented admin correction is allowed only for genuine technical/error cases, not to waive a normal deadline.
- Generate final report automatically; no member must manually post weekly totals. Optional personal weekly reflection is native chat. Display distinctions (top progress, consistency, punctuality); allow ties. Progress improvement vs prior weeks optional after core, using comparable data and no false interpretation when goals change. Preserve separate report status for people who lost challenge.
- Late check-ins after initial publication update the same report and member history, labeled "Updated ..." and late counts, not duplicate weekly messages. **Proposed decision:** allow historical corrections/late submissions for any enrolled week while its channel and database exist, with clear date selection and audit; if the owner wants a limit, make it a configurable policy. Challenge eligibility remains unchanged except documented admin correction. Debounce recalculations (e.g. 30–60 sec) only when actual data changes. Don't poll all messages or regenerate report repeatedly. A report is a living historical record until edits stop, not a silently immutable score.

Approved copy (latest revision) for the report; include only if there are removed members:

🚩 **Challenge Not Completed**

The following members did not uphold their commitment to show up this week.

@Member
@Member

Be honest with yourself. If you keep missing the same goal, lower your target. Challenge yourself, but set realistic goals.

Build consistency first, then raise the bar. Aim for at least 70% completion next week.

**Adjust your goals, not your commitment. Your comeback starts now.**

Use names/mentions without notifying everyone again when editing leaderboard. Do not publicly list private emotional reasons or sensitive data. The 70% line is advice, not a rule. The owner also discussed suggesting adjustments after 2–3 weeks of repeating a missed goal; use the approved copy above; optional private trend reminder later, not a new penalty.

### 7.3 View History
Provide week selector with paging (current + previous weeks), links to old tracker messages and daily summaries/photo posts. Allow date/goal filter using stored goal IDs; across weeks, reuse a stable goal lineage ID on Repeat Last Week, otherwise explicit choice to link a renamed goal; do not match unrelated goals just by title. If channel/message deleted, show unavailable and retain numeric history. Historical tracker must remain read-only except explicit late/correction workflow. No bulk downloading, image gallery rendering, OCR or external media storage in v1. Optional simple monthly/quarterly trend text/graph in later phase; prefer computed on demand. No need to generate a new graph each day.

## 8. Reminders, strikes, daily status, vacation

### 8.1 Daily reminder
At 8:00 PM local only for a missing required check-in for that same day, DM (no public first warning). Approved style:

⏳ **THE CLOCK IS TICKING, @Member!**

Your check-in is due by **11:59 PM tonight.**

You made a commitment to yourself. Don't let the deadline pass without showing up.

Even if today wasn't perfect, check in. You've still got time! 💪

[Check In Now]

Use a button or link to the correct tracker/date. Short optional rotating versions with same deadline. If DMs disabled, log and expose to admin; do not turn a private first warning into a public notification. In DM, use name or safe mention (no unintended pings). No repeated reminders every scheduler cycle.

### 8.2 Escalation after deadline (three consecutive required active-day check-ins)
After the deadline for each required day expires, record missing status for that date. Rest days are excluded and do not reset a sequence: missing Friday and next required Monday are consecutive active days **within the same challenge week**; a sequence never carries across week boundaries. If not enrolled or on approved pause, no escalation for exempt dates. Use actual check-in dates, never raw channel activity.

- **First consecutive unreported required date:** one private warning (in addition to the earlier pre-deadline reminder if it was sent). Example: "Remember why you started. Progress isn't about perfection. It's about showing up. Your check-in is late, but you can still report it." Include link/date.
- **Second consecutive unreported required date:** one public warning in `daily-check-in-status`, with targeted mention only. Example: "⚠️ @Member, your spot in the Momentum Fleet Challenge is at risk. Check in today or you'll be removed from this week's challenge when your next required check-in deadline passes. Even on hard days, showing up is a victory." Display exact next deadline in local time; if next active day is not tomorrow, do not imply it is. If there is no next required date this week, say the week is ending and encourage late reporting, without threatening a nonexistent third strike.
- **Third consecutive unreported required date:** mark weekly challenge lost once, exclude from ranking, public notice in same channel. Do NOT kick, ban, restrict chat, delete personal channels, or block further goal reporting. Next week is a fresh opt-in with cleared strike state. Stop challenge-loss escalations after removal; proposed default also stop automated deadline reminders for that lost week while allowing voluntary reports, to avoid spam.

Approved public notice:

🚩 **CHALLENGE LOST**

Sorry, @Member. You have missed three consecutive required check-ins and have lost this week's Momentum Fleet Challenge.

However, you can still keep updating your goals and finish what you committed to this week.

**You may have lost the challenge, but you can still finish what you started. Don't give up on yourself.**

**Proposed precise interpretation, since late reports count and owner wants people to return:** strikes represent consecutive required dates whose deadline passed and that are still unreported at evaluation. Count the newest contiguous run of overdue unreported required dates; an intervening valid submitted required date breaks the run (even if late), but its lateness remains recorded. A valid late report before the third unresolved absence can rescue the member by breaking that run. When the third unresolved consecutive date expires and is evaluated, mark lost irrevocably for that week; reporting afterwards still improves personal goal progress, not ranking eligibility. A late report of an unrelated older date cannot automatically clear the newest run. Record warning events idempotently per member/week/date/stage; do not resend an identical warning after restart. Explicitly confirm this interpretation with owner in plan review; alternate stricter rule (three consecutive late/missing deadlines regardless of later submission) is not the default. Avoid penalizing members due to bot downtime: if a deadline passed while submission service was unavailable, log affected dates and offer an admin-reviewed grace/correction before public removal. No retroactive public spam after an outage. For custom schedules with fewer than three required days, challenge loss cannot occur through this rule alone; they can still finish with poor constancy. Do not invent a new elimination rule.

**Strict mode (owner addition, 2026-12-04).** Optional, chosen per week by each member in the Weekly Setup review (off by default; Repeat Last Week never copies it; it can be changed only while the week's goals are still editable). For a strict member the first overdue unreported required date goes straight to the third stage (challenge lost) with no private or public warning first; a report after that deadline cannot rescue it. The public notice is a strict-mode variant of the Challenge Lost text with the same closing. Outage holds and admin corrections apply as in normal mode. At 09:00 local on Monday of that week (or as soon as Strict mode is turned on before Monday's deadline), the member gets one private reminder that Strict mode is on. Strict members carry a ⚔️ badge on the status board and leaderboard, and the leaderboard lists those who completed Strict mode.

### 8.3 Daily Check-in Status board
In `daily-check-in-status`, keep one editable compact status board per reporting date, plus the individual second-/third-stage warning messages only. For a shared date D, report who submitted D, is pending before local cutoff, overdue after local cutoff, rest/paused, and challenge lost. Distinguish late from on-time in Checked In; counts must sum correctly and never double-list members unless lost is a clearly separate annotation. Only enrolled members for that week appear; paused/non-enrolled can be omitted or shown separately if useful. Reference date for shared board = today in admin-configured display timezone (owner change 2026-12-04, with same-day deadlines; previously yesterday) (default America/Chicago), explicitly label calendar date; individual deadlines and notifications always use each user's local time. For a member not yet at that date, show Not Open/Upcoming, not overdue. Handle the end-of-week rollover; permit updates of recent older boards for late check-ins, otherwise history remains accessible. Keep labels clear in international context. Refresh on submissions/status transitions, with debounced edits (not a new message every 15 minutes). No individual public notice for every first missed day.

Example:
```
📋 DAILY CHECK-IN STATUS — Tue, Jan 5 (check-in date)
✅ Checked in (12): ...
   ↳ On time 10 · Late 2
⏳ Pending (8): ...
❌ Overdue (3): ...
💤 Rest / paused (4): ...
🚩 Challenge lost (1): ...
[compact counts and link to member trackers if practical]
```
Do not ping everyone in the board or on edits. If names exceed limits, paginate by category or split into minimal messages; use counts plus paginated names on demand. Optional Daily Highlights after core: a single small section with a few links to member-chosen highlights or automatically selected completed milestones (no AI summarization or scraping emotional prose). Do not rank by volume of messages.

### 8.4 Pause / Vacation Mode
`pause-vacation-button` has a private flow for planning absence (start/end local date, optional private reason not stored by default). Before enrollment, pause or skip a whole week with no penalty. Custom active days cover shorter planned breaks. Once enrolled, no self-service retroactive pause or removing past required days. For unexpected midweek absence, proposed policy: admin-approved prospective exception, effective no earlier than approval/local day and never erasing historical check-in lateness; for full-week withdrawal mark paused/withdrawn and exclude rank with clear label, not challenge lost unless already lost. For partial-week approved exception, exempt affected future check-in dates; original goal targets remain locked unless admin explicitly approves a documented exception. Explain consequences before confirmation. No notifications for exempt dates. Auto-return from pause on end date; next weekly challenge still opt-in. Never disclose private reason in public boards. Confirm policy with owner in plan review; prefer minimal pause functionality in v1.

