# Noon deadline, Hump Day Hype and Boats: plan (owner decisions 2026-12-10, by voice)

Status: agreed, NOT built. Build only on the owner's go-ahead; deploy only on a typed "Yes, deploy it".

## 🐪 Hump Day Hype (buddy reminders)
1. The midweek buddy reminder moves to **Wednesday 9 AM** local (was Thursday). Title: "🐪 Hump Day Hype".
2. Its button opens a **modal for the member's own message**, with hint ideas as placeholder text, e.g.
   "You've got this, one check-in at a time!", "Missed you yesterday, let's get back at it today!",
   "Proud of you for showing up this week.", "Rooting for you, the Crew's got your back!"
3. The reminder message **deletes itself** after the message is sent or **Skip** is tapped; otherwise at **1 PM** local.
4. **Remove** the "your buddy could use a cheer" nudge (morning after a missed check-in).

## ⏰ Normal mode deadline (Strict unchanged: 11:59 PM same day, one miss = out)
5. A day's check-in is on time until **12 PM the next day** (local).
6. **Remove** the 8 AM "No check-in yesterday" notice.
7. **10 AM** next day, posted in the **member's own goals channel** (they're pinged; never a DM): "you have until noon".
8. 2nd missed day in a row, 10 AM, also in the **member's own goals channel** (never a DM): "Your buddies are counting on you, don't let them down! You can still
   check in for the days you missed, just get it in before noon."
9. 3rd missed day in a row: out of the challenge at noon, with **no message** (the 💀 on the cards says it). The public
   "CHALLENGE LOST" post in the shared status channel is dropped in **normal mode** (Strict keeps it: see 27). Instead, a kind comeback message goes to the **member's own goals channel** (only they're pinged)
   with buttons **🔥 Check Back In** (opens the check-in; was Full Comeback), **💭 Mindset Reset** and **Skip**.
   🎯 One Thing is dropped. The message **disappears** when they tap Check Back In or Skip. Buttons work only for
   that member. They can keep checking in and earn the 🌟.
   No "adjust your goals" wording (goals can't change midweek). Draft: "You're out of this week's challenge, but your
   week isn't over. Keep checking in: every day you show up earns a 🌟."
10. (A) Remove the **public** "spot at risk" post.
11. (B) Normal mode's warning is always 10 AM. (Superseded by 26: Strict is a fixed 10 PM and /reminders is removed.)

## 📊 Goals card bars (all weekly %), order on the card
12. **My Progress**: the member's weekly %.
13. **Crew Goals**: the **average** of the weekly % of everyone still in the challenge (joined by Monday noon).
14. **Your Boat 🥈 2nd**: the **average** of the boat's weekly %, ranked against the other boats; 🥇🥈🥉 for the top
    three, plain "4th" etc. below (see 30). **Ties share the rank.**
15. Under it, the boat-mates line with ⛵ 👀 ➖ 💀 🌟 stays.
16. (C) Each person's icon follows their own deadline: normal mode shows yesterday until noon, Strict shows today.
17. (D) People out of the challenge (💀) don't count in averages or ranks.

## Naming
18. (E) A buddy group is now a **boat** in all texts (rules, pairing message, Monday image "Buddy groups" → "Boats").
    The people are still "buddies".

## Adjustments (no decision needed)
19. Before noon, Check in opens yesterday if it isn't reported yet (normal mode).
20. Sunday stays open until Monday noon; weekly results are computed after that.
21. Texts with "11:59 PM" say "noon the next day" for normal mode (rules, /help, reminders, member guide).
22. Pending outbox items scheduled under the old rules are cancelled on deploy.

## 🔕 Quiet messages, no DMs (owner decisions 2026-12-12)
23. **No DMs from the bot**, except the data-deletion confirmation (/mydata), which stays the only DM. Everything else
    goes to the **member's own goals channel**. The "DM or channel" choice is removed from /reminders and /buddy.
24. These messages are **silent** (no sound or push notification, like @silent), use **as little text as possible**, and
    each has a **Skip** button that deletes it right away (only that member can use it). Drafts:
    - Daily reminder, normal: "⏳ Check-in for **Thu, Dec 10** · due by noon tomorrow" · Check In · Skip
    - Daily reminder, Strict: "⏳ Check-in for **Thu, Dec 10** · due by 11:59 PM" · Check In · Skip
    - 10 AM, 1st missed day: "⏰ Until noon to check in for **Wed, Dec 9**" · Check In · Skip
    - 10 AM, 2nd missed day: "🤝 Your buddies are counting on you · check in before noon" · Check In · Skip
    - Strict last chance, fixed **10 PM**: "⚔️ Last chance · check in for **Thu, Dec 10** by 11:59 PM" · Check In · Skip
    - Out of the challenge: the comeback message (Check Back In · Mindset Reset · Skip)
    - Sunday join the week: "⚓ **Week 51** is open until Mon 11:59 AM" · Set Up My Week · 🏝️ Plan a Pause · Skip
      (Plan a Pause = the same button as the Pause / Vacation panel, opens the same pause form)
    - Monday Strict on: "⚔️ Strict mode is on this week" · Skip
    - Buddy pairing message (goals + big why): stays as is, plus Skip
    - Cheers, thanks, Hump Day Hype replies from buddies: one short line · Skip
    - Pause answers and admin corrections: one short line · Skip
25. The "final warning time" option in /reminders is removed (normal = 10 AM, Strict = 10 PM, fixed);
    /reminders keeps only the daily reminder time.
26. **One reminder only, 2 hours before the deadline** (owner 2026-12-12): normal mode 10 AM the next day, Strict
    10 PM the same day. The 8 PM daily reminder is removed, and so is the **/reminders** command (time, DM or channel,
    final-warning time: nothing left to choose). Supersedes the daily-reminder lines in 24 and 25.
27. **Strict mode keeps its public post** (owner 2026-12-12, supersedes "both modes" in 9): when a Strict member
    misses, the status channel still shows "🚩 CHALLENGE LOST ⚔️ Strict mode" as today, plus the quiet comeback
    message in their own channel. Normal mode: nothing public, only the 💀 and the comeback message.
28. **Pairing message headline** (owner 2026-12-12): "⛵ **You're on a boat with {buddies} this week. Row together!**"
    replaces "🤝 Your accountability buddy/buddies this week: …". The goals and big why below it stay; Skip is added.
    Strict boats: "⚔️ You're a Strict boat: everyone here chose Strict mode this week."
29. Boat ideas the owner turned down: boat names, hiding the rank until Tuesday (everyone shows 🥇 1st until the
    boats pull apart), and the distance to the boat ahead. The card line stays "⛵ Your Boat 🥈 2nd".
30. **Boats on the Monday image** (owner 2026-12-12, final): **only 1st, 2nd and 3rd get a medal** (🥇 🥈 🥉); from
    4th down a plain number. The 🏆 and the motivational emojis (💪 🔥 🚀…) are dropped. Each boat member's
    **personal emoji** (32) sits before their name: "🥇 🦋 Ana · 🐢 Luis ▓▓▓▓▓▓▓▓░ 92%", "4 Tom · 🌻 Zoe …".
    The daily card's boat line matches: "⛵ Your Boat 🥈 2nd", "⛵ Your Boat 4th".
31. **People on the Monday image** (owner 2026-12-12, final): **only 1st, 2nd and 3rd get a medal**, placed before
    the personal emoji, so the top three stand out; from 4th down a plain number (as today's gray number).
    Everyone's **personal emoji** (32) sits before their name (⚓ if they didn't pick one):
    "🥇 🦋 Ana ▓▓▓▓▓▓▓▓▓ 100%", "4 🌻 Sam ▓▓▓░░░░░░ 43%". Badges (PERFECT, STREAK, COMEBACK) stay.
32. **Personal emoji, optional** (owner 2026-12-12): each member can pick their own emoji, shown on their **intro
    card** (before their name), at the **top left of their daily check-in card** in place of the ⚓
    ("🦋 Ana · Week 51 · Thursday"), and next to their name on **both Monday leaderboards** (30, 31). No pick = ⚓. The boat-mates icon line (⛵ checked in,
    👀 not yet, ➖ day off, 💀, 🌟) stays exactly as it is.
    - Picked from the **intro card only** (owner 2026-12-12: not in Set Up My Week, it shouldn't change often): a new
      **😀 My Emoji** button next to ✏️ Edit intro · 🎯 Monthly goals · 🏁 Number goals (only the card's owner can use
      it). It also shows when they tap **🪪 My intro** on their daily check-in card (that private view already
      carries the intro card's buttons), so it's one tap away every day. The intro form already has Discord's maximum of
      5 fields, so it can't go inside the form itself.
    - The button opens a list of about 20 emojis to choose from, plus **"✏️ Type my own"** (a small form with one field)
      and "⚓ Default" to go back (owner 2026-12-12).
    - Typed emojis: exactly **one standard emoji**, no text or server emojis. A **blocked list** of emojis is refused
      with a short "That one isn't available, pick another" (starting list in the code; admins can add or remove
      emojis with an /admin command).
    - **Change it anytime**, as often as they like, from the same button. The card shows the new emoji at its next
      update; the Monday images use whatever is set when they're made.
    - Saved per member (a new DB column, so a migration and a DB backup before deploy); kept week to week.

## 🔍 Gap check (owner decisions 2026-12-12)
33. **Silent, with the red dot**: every message in a member's own channel includes their @name but is sent silent
    (no sound or push), so they get the red dot only. Supersedes "they're pinged" in 7–9.
34. **Strict comeback timing**: a Strict member who misses is out at midnight; their comeback message (silent, in
    their own channel, telling them they didn't make it on time, with Check Back In · Mindset Reset · Skip) goes out
    the **next morning at 8 AM** local, not in the middle of the night.
35. **Members without a goals channel get no messages at all** (no DM fallback, no admin list).
36. **Monday image emojis** (owner 2026-12-12: yes, option A): the server has no emoji font (today's medals are
    drawn shapes). Bundle **Twemoji** pictures (Discord's own emoji style, so the images match Discord) and draw the
    medals (🥇 🥈 🥉) and everyone's personal emoji into the Monday images. Typed personal emojis must be ones the
    bundled set has a picture for (checked when they pick it). Credit line "Emoji graphics by Twemoji" in the member
    guide. Preview the images on the PC and show the owner before deploy.
37. **Closed** (owner 2026-12-12): personal emojis show on both Monday leaderboards, people and boats (see 30, 31).

## 📅 Monthly check moves earlier (owner decisions 2026-12-12)
38. The monthly goals check is sent on **the Sunday when sign-up opens for the week that contains the 1st of the new
    month**, at **8 AM** local (before the 9 AM "Week is open" reminder), so members can adjust next month's number
    before they set up that week (open until Monday noon). Examples: Sun Dec 27 for January 2027 (Jan 1 is a Friday);
    Sun Jan 31 for February 2027 (Feb 1 is a Monday).
39. Since the month isn't over yet, it shows **progress so far plus the pace** (on_pace) instead of the final number:
    "📅 **January starts this week. Here's your December so far:**" / "📞 Calls: **170/200** so far, on pace for
    **205** 🎉 Want to raise it for January?". The hit / keep / lower wording and the suggestions follow the pace.
    Buttons (Keep · Raise · Lower) set **next month's** number, as today. "No answer keeps the same goal."
40. It still **pings** (starts with their @name, not silent): owner 2026-12-12, it's an important message. Only members
    with monthly goals get it; in their own goals channel.
41. The old month-end check on the 1st (8 AM, until the 3rd) is **removed**: one monthly message only.
42. Build check: a new number set on that Sunday must show up in that week's setup (the week's share of the monthly
    goal), including for a week that has days in both months.

## 🔕 More silence (owner decisions 2026-12-12)
43. The **first post of each new week's check-in card** in the member's channel is sent **silent** (today it isn't).
    The check-in summary stays the one notification for a check-in (owner 2026-12-07), unchanged.
44. The **Monday leaderboard images** in the weekly-leaderboard channel stay **not silent**: the one weekly post the
    owner wants everyone to notice.
45. The **Who's In** list in weekly-leaderboard (posted silently, edited as people join) changes its line
    "Your accountability buddy comes from this list." to boat wording, e.g. "Your boat-mates come from this list."
46. The **Sunday 9 AM "Week is open" reminder** (own channel, silent, Set Up My Week · 🏝️ Plan a Pause · Skip)
    **deletes itself as soon as the member joins that week**, wherever they joined from (owner 2026-12-12). Same if
    they plan a pause that covers the week.

## 🧹 Simpler for members: everything from their own channel (owner decisions 2026-12-12)
47. **Reminders delete themselves once done**: the 10 AM reminder (and Strict's 10 PM last chance) disappears as
    soon as the member checks in for that day, like the Sunday reminder (46) and Hump Day Hype (3). Skip stays for
    deleting it sooner.
48. **"⚓ Set Up Next Week" on the check-in card**: from Sunday 12 AM until Monday noon (registration open), the
    member's current check-in card shows a Set Up Next Week button (opens the same setup as the new-week-goals post).
    It goes away once they've joined or registration closes. The new-week-goals post stays for anyone who prefers it.
49. **"⛵ My Boat" button on the check-in card**: shows privately the boat-mates' goals and big why, any day of the
    week. The Monday pairing message shrinks to its headline only ("⛵ **You're on a boat with @Ana and @Luis this
    week. Row together!**", plus the Strict boat line when it applies) · Skip. Supersedes "goals and big why below it
    stay" in 24 and 28.
50. **The Monday "⚔️ Strict mode is on this week" message is removed** (they chose it; the card shows it).

## Build checks (no decision needed)
51. The "back from pause" message is still a DM in the code: it moves to the member's own channel (rule 23).
52. Member guide and rules: besides the noon wording (21), cover Hump Day Hype, boats, 😀 My Emoji, ⛵ My Boat,
    Set Up Next Week, the monthly check timing and the Twemoji credit. Draft for the owner to approve before posting.
53. Monday morning: last week's Sunday can be checked in until noon while the new week's card is already posted.
    Test that both cards, the reminders and the boards behave.

## 🅿️ Parked (owner 2026-12-12: maybe later, may feel like micromanaging)
- A private nudge in weekly setup when a goal is missed 3 weeks in a row (under 60%), asking what gets in the way
  (time, energy, forgetting, too big, something else comes first, not a priority) with a matching tip and one-tap
  fix. Goal types from the owner's coaching (obligations, routines, …) could tailor the tips. Not part of this build.

## 🧘 Mindset Reset: new exercise (owner 2026-12-12)
54. Add a 5th Mindset Reset button, **"My goal keeps slipping"**, same style as the other four (private, nothing
    saved). It also shows through the 💭 Mindset Reset button on the comeback message. Text as drafted in chat:
    "🎯 **When a goal keeps slipping** (about 5 minutes)": 1 look at it plainly; 2 what kind of goal (routine,
    obligation, stretch: placeholders until the owner sends the coaching list); 3 what gets in the way (time, energy,
    forgetting, too big, something else first); 4 fix the root (fewer days or a set time · smaller version · tie it to
    something you already do · start where you are · that might be the real goal); 5 picture a version you could hit
    4 days out of 5; 6 adjust the goal when you set up your week. Ends with the usual support note. The pinned panel
    in the mindset channel gets edited to show the new button (an edit: no notification).
