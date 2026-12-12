# 🧭 Goal Setting: plan (draft for the owner)

Status: **Step 1 built and deployed 2026-12-12 (1de295d).** Steps 2 and 3 (and the full channel below) are
**skipped** (owner 2026-12-12): the intro card's 🎯 Monthly goals, 🏁 Number goals and 📊 Bars already cover the big
picture; a year goal is broken down on paper or with an AI. Kept below for reference only.

## Step 1 (build first): tips inside the weekly setup

**The whole idea:** adjust up or down. Don't repeat what isn't working; if you always hit 100%, go a tiny bit harder.
Aim for 80–100%.

**Where:** inside **⚓ Set Up My Week**, after **Repeat last week**. No new button on the Sunday messages, no new
channel, nothing to remember. (A separate review screen was dropped: on a phone the setup covers it.)

**How it looks:** each goal from last week gets one small gray note under it:

> 🏋️ **Gym · 4 days**
> -# last week 100% → try 5
> 📖 **Read · 30 pages a day**
> -# last week 45% → try 15
> 💧 **Water · 8 glasses**
> -# last week 85% → keep it
>
> **[✅ Use suggestions]** [Edit a goal] [Confirm]

**Two ways to act, same screen:**
- **✅ Use suggestions:** one tap updates the numbers (Gym 5, Read 15, Water the same); the member sees them before
  confirming. Shown only when at least one goal has a 🔼 or 🔽 tip.
- **Edit a goal:** the usual pop-up box; its title carries the tip ("Last week 45% · try 15") so it stays visible while
  typing.

**The rule for each goal** (owner 2026-12-12: the last 3 weeks the goal ran, like a coach: don't overreact to one week):
- **Step up** only if it hit 100% at least **2 weeks in a row** (most recent weeks): one more day, or about 10–20% more,
  rounded to a friendly number
- **Step down** if the **average is under 60%**: one less day, or about half
- **Otherwise keep it**
- The note shows the average: "-# last 3 weeks 45% → try 15" ("last week" / "last 2 weeks" while there's less history)
- One-time goals and monthly goals get no tip (monthly goals already work out their own weekly share)

**When tips appear** (only in weekly setup, never on the daily check-in):
- Week 1: none. Week 2: uses 1 week (can say try less, not try more). Week 3: 2 weeks (try more possible).
  Week 4 on: the last 3 weeks.
- Current members: their past weeks are already saved, so tips show the first Sunday after it's built.
- A goal counts as "the same goal" across weeks when Repeat last week carried it over (same goal, even if its
  number changed).

**Counting:** the bot counts how many people tap ✅ Use suggestions each week (a number only), so the owner can see
if it helps.

Decided: the last 3 weeks (owner 2026-12-12).

**As built (gaps found and how they're handled):**
- **Scheduled habits** ("Gym Mon/Wed/Fri") get a text tip only ("try one more day" / "try one less day"): the bot
  can't pick *which* day, so ✅ Use Suggestions leaves them alone and the member edits the days.
- **Frequency goals** ("4x a week") step ±1, never above the days available. **Number goals** ("30 pages") step up
  ~15% or down by half, rounded to friendly numbers.
- Suggestions come from the last weeks' numbers, so tapping Use Suggestions twice never keeps shrinking a goal.
- **Sunday setup:** the week that's ending counts as it stands so far (Sunday's check-in may not be in yet). That
  only makes the bot a bit cautious (it may say "keep it" instead of "try more"); it never cuts a goal unfairly.
- Withdrawn weeks are skipped. Monthly goals and number-to-reach goals get no tip.
- The tip also shows on the goal's menu (💡 line) and as the title of the Edit box.
- Button: **💡 Use Suggestions**, next to Review & Confirm, only when something would change.
- **Counting:** each tap writes one line in the bot's log ("goal tips used", with how many goals changed). Ask
  Claude to count them.

## Skipped (owner 2026-12-12), kept for reference

Step 2: 📋 Paste my goals in weekly setup; simpler 😮‍💨 Overwhelmed and 🔄 Restart screens.
Step 3: the full Goal Setting channel below (Quarter, Year, Plan with AI).

---

# Later: the full Goal Setting channel

## The idea in one line

A coach's corner with quick buttons: **plan your week, your quarter or your year, tune your goals until you hit them
80–100%, and reset when it's a hard day.** Free: no AI service, no new accounts.

## How coaches do it (and how we copy it)

Coaches who train athletes plan in layers, and review every week:

| Coach's word | Our word | Time | What you decide |
|---|---|---|---|
| Season | 🏔️ **Year** | 12 months | 1–3 big results that matter most |
| Training block | 🗓️ **Quarter** | ~12 weeks | 1 focus, and the habits that drive it |
| Phase | 📊 **Month** | 4 weeks | a number to reach (monthly goals: already in the bot) |
| Microcycle | 📅 **Week** | 7 days | your weekly goals (weekly setup: already in the bot) |

And every week starts with a **review**: what worked, what didn't, adjust. That's the 80–100% sweet spot:
- 100% with no effort, weeks in a row → too easy: **raise it a little** 🔼
- under 60% → too hard: **make it smaller** 🔽
- in between → **just right, keep it** ✅

## The four kinds of goals (used everywhere in the channel)

| Kind | What it is | Fix when it slips |
|---|---|---|
| 🧱 **Obligation** | Has a set time in your day (work, school run, bills) | It's your **anchor**: stack habits on it |
| 🔁 **Habit** | Repeat it (gym, reading, water) | Stack it: "After I ___, I will ___." (habit stacking, *Atomic Habits*) |
| ✅ **Task** | Do it once (book the dentist) | Make it one clear next step |
| 🏔️ **Goal** | A bigger result (lose 10 lb, save $1,000) | You don't "do" a goal: turn it into a habit or task for this week |

## The panel (pinned in the channel)

> **🧭 GOAL SETTING**
> Plan like a coach: set goals you can hit, then keep adjusting.
>
> **Plan:** 📅 My Week · 🗓️ My Quarter · 🏔️ My Year · 🤖 Plan with AI
> **Hard day:** 😮‍💨 I'm Overwhelmed · 🔄 Restart

Six buttons, two rows. Everything opens privately (only you see it).

## The buttons, step by step

### 📅 My Week (the weekly review: the most used one)
1. Tap → the bot shows **your last 2–4 weeks**, one line per goal, with its advice:
   > 🏋️ Gym 4 days: **100%** three weeks in a row → 🔼 Ready for 5?
   > 📖 Read 30 pages: **45%** → 🔽 Try 15. It's a 🔁 habit: stack it on something you already do.
   > 💧 Water: **85%** → ✅ Just right.
2. Buttons: **⚓ Set up my week** (opens the normal weekly setup) · **📋 Paste my goals**
3. New member, no weeks yet? It explains the sweet spot in 3 lines and offers **⚓ Set up my week**.

### 🗓️ My Quarter (a 12-week block)
1. Tap → one short form (5 boxes):
   - My one focus for the next 12 weeks
   - What it looks like when it's done (a number if you can)
   - My anchor (an obligation I already do daily)
   - The habit I stack on it ("After I ___, I will ___")
   - My first task this week
2. The bot shows it back as a clean **Quarter card**, with buttons:
   **📌 Pin in my channel** · **🎯 Make it a monthly goal** · **⚓ Set up my week**

### 🏔️ My Year (the season)
1. Tap → one short form: **up to 3 big results** for the year + **my big why**.
2. The bot shows a **Year card**, with the tip: *"Pick ONE of these for your next quarter."*
   Buttons: **📌 Pin in my channel** · **🗓️ Plan my quarter**

### 🤖 Plan with AI (free: uses the member's own AI app)
1. Tap → the bot shows a ready-made **coach prompt** to copy (ChatGPT, Claude, Gemini… any app they already use).
2. The prompt teaches the AI our method (four kinds, habit stacking, 80–100%, year → week) and asks it to finish with
   their weekly goals **one per line**, ready to paste.
3. Button: **📋 Paste my goals** (for when they come back).
Nothing is sent anywhere by the bot. Their AI conversation is their own.

### 😮‍💨 I'm Overwhelmed (30 seconds)
> Breathe with me: in 4 · hold 4 · out 6. Three times.
> Now pick **one** thing. Just one.

Buttons: **🎯 Pick my one thing** · **🎧 Guided meditation** (link chosen by the owner; button hidden until then)
Plus the short support note.

### 🔄 Restart
> Missing days doesn't erase you. Today counts.

Buttons: **✅ Check in today** · **⚓ Set up my week** · **⚡ Just quick goals today**

## 📋 Paste my goals (new, in weekly setup too)

Paste several lines; the bot makes one goal from each and shows the review before saving:
```
Gym · 4 days
Read · 15 pages a day
Call mom · once
```
Lines it can't read are listed so they can fix them. Works with or without the AI.

## What goes away
- The old Mindset Reset panel (4 long exercises + "My goal keeps slipping"): replaced by this panel. Its best parts
  move into **My Week** (the slipping fixes) and **Overwhelmed** (the breathing).
- The channel is renamed by the owner in Discord (the bot finds it by ID, so nothing breaks). Name: **🧭 goal-setting**
  (owner to confirm). Rules and guide lines that say "mindset-reset" get updated.

## What gets saved
- Nothing new in the database. Year and Quarter cards are saved only if the member **pins** them in their own channel.
- (Later, if wanted: save yearly/quarterly goals in the bot and show them on the intro card.)

## Build order (small first)
1. Panel + 😮‍💨 Overwhelmed + 🔄 Restart
2. 📋 Paste my goals
3. 📅 My Week (review + advice)
4. 🏔️ My Year + 🗓️ My Quarter cards
5. 🤖 Plan with AI prompt

## Open questions for the owner
1. Channel name: **goal-setting**? Other?
2. Meditation link: which video or app? (Can wait.)
3. My Week advice: how many weeks to look back (2, 3 or 4)?
4. Should Year/Quarter also work for people who aren't in this week's challenge? (Suggested: yes, anyone.)
