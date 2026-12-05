# Accountability Buddy — agreed plan (built)

Agreed with the owner on 2026-12-05. Replaces the old bot's automatic partner pairing.
Built on branch `accountability-buddy` (see "As built" at the end for what differs from the plan).

## Who is paired
- Every member who confirmed their weekly goals for the week.
- Members who opted out are left out.

## When
- Registration runs Sunday 12:00 AM – Monday 11:59 AM, each member's local time.
- Pairing runs **Monday 1:00 PM**, one hour after registration closes. With members in several
  timezones it waits until 1:00 PM for the westernmost member (e.g. California → 3 PM Central),
  so nobody who registers at the last minute is left out.

## How
- Random pairs; a group of three when the count is odd.
- Strict members are paired together first (see Strict mode buddies).
- Avoid last week's partner when possible.
- Avoid any pair an admin has marked "don't pair again" (see Report below).

## Strict mode buddies
- Members in Strict mode (⚔️) that week are paired with each other first.
- **No same partner more than two weeks in a row.** If the only Strict option would be a third
  week in a row with the same person, the Strict member is paired with a normal-mode member
  instead. (This overrides the general "avoid last week's partner" rule for the small Strict pool.)
- A single Strict member that week is paired with a normal-mode member (or joins a group of three).
- Strict rules follow the Strict member, whoever they are paired with.
- **One miss in Strict mode = you lose the challenge and your buddy for the week.** You stop
  getting buddy messages and cheers until next Monday. Your partner is not punished: the bot
  moves them into another pair the next morning — a Strict pair if there is one, otherwise a
  normal pair (making a group of three). Their DM: "Your buddy is out for this week. You've
  joined @A and @B — say hi!"
- Next Monday everyone is paired again as usual.

## Missed check-in nudge (normal mode)
- When a normal-mode member misses a check-in, their buddy gets one private prompt the next
  morning: "Your buddy could use a cheer today 💛" with the cheer buttons.
- Nobody is removed from their pair in normal mode. The prompt does not mention strikes or
  warnings (those stay on the status board and the member's own DMs).
- At most one prompt per missed day; none once the member has lost the week.

## Ghost buddy re-pairing
- If a buddy withdraws or pauses for the rest of the week, their partner is moved into
  another pair the next morning (group of three), with the same "you've joined" DM.
- If there is nobody to join, the partner finishes the week solo and is told so kindly.

## Late joiners
- Registration closes Monday 11:59 AM and pairing runs at 1 PM, so nobody can register after
  pairing. Anyone who joins the server mid-week registers on Sunday and is paired the next Monday.
  No extra feature needed; the welcome/setup text should say "You'll get a buddy next Monday."

## Big why (new, part of weekly goal setup)
- One optional question at the end of weekly setup, before Confirm:
  "What's your big why this week?" (e.g. "More fun, vacation time and family time — more joy.")
- Carries over from last week automatically; the member can edit or clear it.
- The bot does not ask for a "why" anywhere today; this is new.
- It comes back in the member's own Thursday halfway check and in their buddy's Monday DM.

## Messages (private DMs only, nothing public)
- **Monday partner DM:** buddy's name, buddy's goals (goals only, never progress), the buddy's
  big why if they set one, a low-pressure nudge ("Your buddy's in your corner this week. Even a
  quick emoji counts."), and buttons:
  - **Cheer buttons** (one tap, usable any day of the week, no typing needed), e.g.
    `🎉 Cheer`, `🙌 High five`, `💪 You've got this`, `❤️ Still in your corner`.
    The buddy gets a short DM such as "🎉 Your buddy is cheering you on!"
    Encouragement only — wording works whether the week is going well or not. No "tough love".
  - `Opt out of partners` and `Report / ask for a swap`.
- **Group of three:** same, listing both buddies, nudge to start a group DM; cheers go to one
  chosen buddy or both.
- **Thursday "halfway check":** "Remember why you started: <your big why>", a reminder that your
  buddy is in your corner, and the same cheer buttons. Without a big why, a general line from
  the approved mindset texts is used.
- **Sunday thank-you:** on Sunday (last day of the week, before Monday's reshuffle) each member
  gets a one-tap `🙏 Thank your buddy` button. The buddy receives "🙏 Your buddy says thanks for
  this week!" An optional **Add a note** box lets the member write more (e.g. "Thanks for pushing
  me on gym days!"); the note is sent with the thanks. One thank-you per buddy per week.
- No Wednesday message (the daily status board already posts every day).
- Opted-out members get no DMs; `Opt back in` takes effect the next Monday.

## Weekly message rhythm (for reference)
- Monday 9 AM: Strict mode reminder (existing, Strict members only).
- Monday 1 PM: buddy DM.
- Every day: status board (existing) — who checked in, pending, overdue.
- Thursday: halfway check with big why.
- Sunday: thank-your-buddy button (optional note).
- After the week closes: leaderboard (existing).

## Safety
- Personal channels are visible to all members in the owner's server, so the buddy DM reveals
  nothing new. The setup Review step therefore shows a friendly line instead of a warning:
  "On Monday you'll get an accountability buddy who's in your corner this week."
- **Private Report / ask for a swap button:** only admins are notified (admin channel); the buddy
  never sees it. The reporter can be removed from this week's pairing quietly, and admins can mark
  the two members "don't pair again".
- Admins can turn the whole feature off.

## Admin: see pairs
- New command `/admin pairs` (admins only, reply visible only to the admin).
- Shows this week's pairs and groups of three, marking ⚔️ Strict pairs, members who opted out,
  members moved mid-week (and why: Strict miss, withdrawn, pause, admin), and any
  "don't pair again" marks.
- Optional `week` choice to look at last week's pairs too.
- Read-only: it changes nothing. Useful when someone says they never got a buddy.

## Admin: change pairs by hand
For requests like "can you put me with so-and-so?" or fixing an awkward match.
- `/admin pairs-swap member_a member_b` — the two members trade places (each takes the other's
  buddy or group).
- `/admin pairs-move member target` — moves a member into the target member's pair, making it a
  group of three (max 3; a full group must be swapped instead).
- Same safety as `/admin correct-report`: the bot shows a **preview** of the new pairs and the
  admin must press **Confirm**. Nothing changes until then.
- If a move would leave someone without a buddy, the preview says so: the bot puts them in another
  pair (as a group of three), or, if every group is full, they finish the week solo and are told
  so kindly.
- Everyone affected gets a short DM: "Your buddy for this week has changed: you're now with @X."
  The DM never says who asked for the change.
- Applies to the current week only; next Monday's pairing runs as usual.
- Every manual change is recorded in the audit log (who changed what, when) and shown in
  `/admin pairs`.
- Changes made with Confirm apply even with `DRY_RUN=true` (they're the admin's own action).

## Where buddy messages go (member's choice)
- Each member chooses where their buddy messages appear:
  - **My channel** (default): posted in the member's own personal channel. No private chats with
    strangers needed; buddies cheer each other in the open, and admins can see it if something
    goes wrong.
  - **DM**: sent privately by the bot.
- Asked once in **Get Started** (after time zone and mode) and changeable any time with **/buddy**.
  Takes effect immediately. Existing members default to My channel.
- This applies to every buddy message: Monday pairing, cheers received, missed check-in nudge,
  Thursday halfway check, Sunday thank-you, "your buddy has changed".
- Throughout this plan, "DM" means "the member's chosen place".
- Report replies are always private (only the person who pressed the button sees them), whatever
  the choice.

## Rules panel update (read-rules)
Add to `RULES` in `src/momentum_fleet/texts/community.py` (stays under Discord's 2,000-character
limit), between rule 5 and 6, renumbering the rest. Re-post with `/admin post-rules`.

> **6. Your accountability buddy 🤝** Every Monday around 1 PM you're paired with a buddy (sometimes
> a group of three) from this week's members. Your buddy's goals and big why show up in your
> channel (or your DMs, if you choose in **/buddy**). Cheer each other on with one tap, any day.
> ⚔️ Strict members are paired together; one miss and you lose your buddy for the week.
> Don't want a buddy? Tap **Opt out**.

Also in setup: the optional "What's your big why this week?" question carries its own one-line
explanation, and the Review step says "On Monday you'll get an accountability buddy who's in your
corner this week." Members whose DMs are off get buddy messages in their personal channel.

## Channel fallback (chose DM, but DMs are turned off)
- Some members choose DM but block DMs from server members. If a buddy DM (Monday pairing, cheers, missed
  check-in nudge, Thursday halfway check, Sunday thank-you, "your buddy has changed") cannot be
  delivered, the bot posts the same message in that member's personal channel instead, with
  the same buttons.
- Only buttons the member can use are shown; nobody else can press them (the bot checks).
- The member's own big why and their buddy's goals are already visible in personal channels,
  so posting there reveals nothing new. Reports (`Report / ask for a swap`) always stay private:
  that button replies only to the member who pressed it.
- `/admin pairs` marks members whose DMs are off, so admins know.

## Test mode
- With `DRY_RUN=true`, pairing and all buddy messages run normally (they're private and kind). The only
  thing held back is the Strict-miss removal: it is logged, and the member keeps their buddy.
- Suggested: run one or two weeks in DRY_RUN and check the pairings before going live.

## Ten-member test run (before launch)
- Extend the existing pilot simulation (the 30-member 3-week run) with a buddy scenario of about
  10 simulated members over 3–4 weeks, using the injectable clock (no real waiting, no Discord).
- Covers: odd and even counts (pairs and a group of three), 2–4 Strict members rotating with no
  same partner more than two weeks in a row, a lone Strict member, a Strict miss and the partner
  being moved, a normal-mode miss sending a cheer prompt, someone leaving the server mid-week, a
  pause, an opt-out, a member with DMs off (channel fallback), mixed timezones (Central and
  California → pairing at 3 PM Central), and a manual swap/move with preview.
- Output: a readable log of each week's pairs and every message that would be sent, saved in
  `docs/` like the existing simulation results, so the owner can review it.
- Then a DRY_RUN week in the real server with the owner and friend.
- **Done:** `tests/ui/test_buddy_sim.py` (10 members, 3 weeks); results in
  `docs/BUDDY_SIMULATION_RESULTS.md`.

## As built (differences and additions)
- **`/buddy`** is the member's settings panel: opt out / back in, where messages go, and the big why.
  The big why can also be set from the weekly setup Review screen.
- **Leaving the server can't be detected** (the bot doesn't use Discord's privileged members intent).
  If a buddy leaves, an admin uses `/admin pairs-move` (or `pairs-swap`) to re-home their partner.
- **`/admin pairs-run`** pairs a week right away, for testing (it refuses if the week is already paired).
- **`/admin setting buddies_enabled off`** turns the whole feature off (on by default).
- **Report buttons** in the admin alert channel: *Don't pair them again*, *Take reporter out this week*, *Mark handled*.
- **History:** "no same partner more than two weeks in a row" counts both the Monday pairing and any
  mid-week group, including a member removed after a Strict miss. Strict members stay in a Strict pair
  whenever one is possible, even if that repeats last week's partner once.
- Messages about overnight events (Strict miss, pause) go out at 9 AM local, not in the night.
- Exported data (`/mydata`) includes buddy settings, which weeks you had buddies, and reports you made.
  Approved data deletion removes them.
