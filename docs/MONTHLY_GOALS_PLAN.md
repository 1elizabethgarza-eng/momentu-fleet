# Monthly goals (owner request 2026-12-09)

Built, not deployed until the owner types "Yes, deploy it".

## What members get

- **A monthly total** such as "200 calls", "20 workouts" or "12 posts", done on the days they choose
  (for example Mon, Wed, Thu, or every day).
- **The bot splits it automatically.** Each week the goal shows on the goals card as a normal number goal, with
  that week's share. At check-in they enter how many they did that day. The card line adds the month,
  for example "130/200 this month · ~10/day".
- **The split is smart:** what's left of the month is spread over the chosen days that are left. After a slow
  week the next week's share goes up a little; after a strong week it eases off.
- **Weeks that cross two months:** every day counts for the month it's in, and the week's share adds up both parts.
- **Forgotten days** use the normal catch-up: any day of the current week can still be checked in (late) or
  corrected, and the month total catches up.

## How they set it up

- **The offer:** after a member's first week ends, they get one friendly message in their goals channel at 8 AM:
  "🎯 Set a monthly goal" or "No thanks". No thanks deletes the message.
- **The form** asks for: the goal (with an emoji if they like), the monthly target ("200 calls"), the days
  ("Mon, Wed, Thu", blank = every day) and an optional category (it groups the goal on the card).
- **The goal joins the next week's card**, so the current week never changes halfway through. If next week is
  already set up and still editable, it's added there right away.
- **Edit any time:** the intro card has 🎯 Monthly goals (owner only). It lists their goals with Edit,
  ⬆ Up / ⬇ Down (order) and Remove, plus ➕ Add. A target changed mid-month applies to the whole month.

## The intro card

- A **🎯 This month** section lists each goal with a progress bar in the member's 🎨 color:
  `📞 Calls 🟩🟩🟩🟩🟩🟩⬛⬛⬛⬛ 130/200`.
- **📊 Bars** (owner only) switches between bars and plain numbers. The numbers are always shown; nothing is private.

## Month end (the 1st, 8 AM their time)

- One message with how each goal went and three buttons per goal: **Keep**, **Raise → X**, **Lower → Y**.
- At 100% or more the message suggests raising (about +10%).
- At about 60% or less it gently suggests a smaller goal (about 25% above what they actually did), because
  steady wins beat missing a big number. For example: "You made 110 of 200. Want to try 140 next month?"
- No answer keeps the same target.

## 📊 Monthly (on the goals card)

- Private to the member: the month so far ("Calls: 85 of 200, on pace for 190"), plus 1, 3 and 6 month
  buttons. Each button sends a bar chart image: one bar per month, a dotted target line and the best month.

## Not in this version

- **"Reach a number"** goals (weight, running speed, routine under 20 minutes): logging a measurement and
  showing a trend line. Wait to see how many members want it.
- Linking a monthly goal to an existing weekly goal (for example "Gym"): for now a monthly goal is its own line.
