# Accountability Buddy simulation results

Ten members over three weeks (Jan 4–24, 2027), using the real services, scheduler and outbox with a fake clock and a fake Discord. Re-run with `$env:BUDDY_SIM_WRITE = "1"` then `python -m pytest tests/ui/test_buddy_sim.py`.

**Members:** Ana ⚔️, Ben ⚔️, Cris ⚔️, Dee, Eli, Fay, Gus, Hal, Ivy (LA), Jo (LA)  
⚔️ = Strict mode. Everyone else is in Chicago and in normal mode.

## Result

✅ **All checks passed.**

- Pairing ran once a week at Monday 1 PM Los Angeles time (3 PM Chicago), after everyone's registration closed; everyone who joined was in exactly one group of 2 or 3.
- Hal (opted out) got no buddy messages in week 1 and was paired again after opting back in.
- No Strict pair (and no pair at all) was together three weeks in a row.
- Every week had a Strict pair (the third Strict member joined the normal pool).
- Nobody got the pairing, halfway or thank-you prompt twice in a week.
- Each normal-mode miss sent one cheer nudge to the buddy at 9 AM the next morning.
- Ana's Strict miss removed her from week 1; her partner joined another group the next morning.
- Dee's buddy messages came by DM; Eli's DMs were closed, so they went to Eli's channel instead.
- Fay's private report reached the admin alert channel only.
- Every channel post pinged only that member (no @everyone, no roles, no one else).

## Groups each week

| Week | At pairing | End of week |
|---|---|---|
| 2027-W01 | ⚔️ Ana + Ben; Cris + Dee; Eli + Fay; Gus + Ivy + Jo | Ben + Cris + Dee; Eli + Fay; Ivy + Jo |
| 2027-W02 | ⚔️ Ana + Cris; Ben + Eli; Dee + Gus; Fay + Ivy; Hal + Jo | Ana + Eli + Fay; ⚔️ Ben + Cris; Dee + Gus + Ivy; Hal + Jo |
| 2027-W03 | ⚔️ Ana + Ben; Cris + Dee; Eli + Gus; Fay + Hal; Ivy + Jo | ⚔️ Ana + Ben; Cris + Dee; Eli + Gus; Fay + Hal; Ivy + Jo |

## Messages sent

| Message | Personal channel | DM |
|---|---|---|
| changed | 8 | 0 |
| cheer | 7 | 0 |
| halfway | 24 | 4 |
| moved after buddy left | 1 | 0 |
| new member joined | 2 | 2 |
| nudge | 2 | 0 |
| paired | 25 | 4 |
| strict out | 1 | 0 |
| thanks prompt | 22 | 5 |
| thanks received | 3 | 0 |

## What happened, in order

- Sun Jan 03 09:00 AM CT · Hal opts out. Dee and Eli choose DMs (Eli's DMs are closed). Fay and Ivy add a big why.
- Sun Jan 03 10:00 AM CT · All 10 members join 2027-W01 (Ana, Ben, Cris in Strict mode).
- Mon Jan 04 03:00 PM CT · Pairing for 2027-W01: ⚔️ Ana + Ben; Cris + Dee; Eli + Fay; Gus + Ivy + Jo
- Tue Jan 05 12:00 PM CT · Ben, Gus and Ivy tap Cheer; Gus also sends a High five.
- Thu Jan 07 10:00 AM CT · Gus pauses Fri–Sun (back Monday); an admin approves.
- Sun Jan 10 09:00 AM CT · Hal opts back in for week 2.
- Sun Jan 10 10:00 AM CT · All 10 members join 2027-W02 (Ana, Ben, Cris in Strict mode).
- Sun Jan 10 06:00 PM CT · Fay, Eli and Jo send thanks (two with a note).
- Mon Jan 11 03:00 PM CT · Pairing for 2027-W02: ⚔️ Ana + Cris; Ben + Eli; Dee + Gus; Fay + Ivy; Hal + Jo
- Mon Jan 11 04:00 PM CT · Admin swaps Ana and Ben (preview, then Confirm).
- Mon Jan 11 04:00 PM CT · Fay sends a private report asking for a switch (only the alert channel sees it).
- Mon Jan 11 05:00 PM CT · Admin moves Fay to Ana's pair; Ivy left behind.
- Sun Jan 17 09:00 AM CT · Eli opens DMs again.
- Sun Jan 17 10:00 AM CT · All 10 members join 2027-W03 (Ana, Ben, Cris in Strict mode).
- Mon Jan 18 03:00 PM CT · Pairing for 2027-W03: ⚔️ Ana + Ben; Cris + Dee; Eli + Gus; Fay + Hal; Ivy + Jo

## `/admin pairs` for week 2 (end of week)

> **Buddies · 2027-W02** (4 group(s))
> 1. ⚔️ Ben (moved: admin) · Cris
> 2. Ana (moved: admin) · Eli ✉️ · Fay (moved: admin)
> 3. Dee ✉️ · Gus · Ivy (moved: admin)
> 4. Hal · Jo
> **Open reports:** #1 Fay (2027-W02): Can I switch?
> _✉️ = gets buddy messages by DM · ⚠️ = DMs closed, using their channel_
