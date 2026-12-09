# Number goals: reach a number (owner request 2026-12-09)

Built, not deployed until the owner types "Yes, deploy it".

## What members get

- **A goal to get a number from where it is now to a target**, going up or down:
  weight 185 → 150 lb, a 5K run 30:00 → 25:00 min, push-ups 20 → 50.
- **They log the number on the days they choose**, for example a weigh-in every Monday.
- **Logging the number counts as done** on the weekly card, even if it went the wrong way that week.
  Progress toward the target shows separately.
- **An optional deadline** ("Mar 1"). With one, the bot shows whether they're ahead, on pace or behind, measured
  against a straight line from the day they set it to the deadline.

## How they set it up

- The intro card has **🏁 Number goals** (owner only): a list with Edit, ⬆ Up / ⬇ Down, Remove and ➕ Add. Up to 5.
- **The form:** the goal (emoji first if they like), "where you are now → your target, with unit"
  ("185 to 150 lb", "30:00 to 25:00 min"), the days to log it (blank = every day), "by when?" (optional) and a
  category for the card.
- Times are written as 25:30 (or 1:02:03). For a time goal, a plain number at check-in means minutes.
- Like monthly goals, it **joins next week's card**; if next week is set up and still editable, right away.

## On the cards

- **The weekly card:** a normal yes/no line on the chosen days, plus "182.4 → 150 lb · by Mar 1 · on pace".
- **Check-in:** marking it ✅ Done asks for today's number. They see
  "⚖️ Weight: **182.4 lb** (🔻2.6 since the start)". On reaching the target: "🎉 Target reached!".
- **The intro card:** a **🏁 Number goals** section with a bar in their 🎨 color (📊 Bars switches to numbers).
- **📊 on the goals card** (called "Progress" when they have no monthly goals) lists the numbers, and
  **📉 Number trend** sends a private line chart of their numbers with the target line.

## Not in this version

- No offer message after the first week, and no month-end check: the goal keeps going until they change it.
- After reaching the target, the goal stays (✅) until they edit it to a new target or remove it.
