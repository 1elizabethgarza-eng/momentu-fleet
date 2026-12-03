# Momentum Fleet — Data and Privacy (proposed defaults, owner review needed before launch)

Addendum §10. These are defaults for the owner to confirm; nothing here is legal advice.

## What the bot stores
- Member settings: Discord user id, personal channel id, time zone and Proof/Honor mode (with the week each change applies from).
- Weekly challenge records: goals (title, optional description and emoji, type, target), active days, daily check-ins
  (date, on time or late), goal results, scores, warnings, pauses (dates only) and admin decisions.
- Proof **references**: the Discord message and attachment ids a member linked. Images are never downloaded or copied.
- Bot message ids (trackers, receipts, boards) so they can be edited in place.
- An audit log of admin actions and member data requests.

## What the bot never stores
- Mindset Reset use or anything typed or chosen there (no database rows, no audit rows, no log lines).
- Pause reasons, chat messages, reactions, photo contents or image URLs.
- Tokens or private message bodies in logs.

## Retention
- Weekly history is kept while the community runs, so members can look back over months or years.
- Abandoned drafts (unconfirmed setups or check-ins) are deleted after **30 days**. Published records are not.
- Backups: **7 daily + 4 weekly**, rotated automatically. Data removed from the live database disappears from backups
  within about 4 weeks.
- The bot never deletes members' messages or photos in Discord. If a member deletes a photo, it shows as unavailable.

## Member export (`/mydata` → Export my data)
A private JSON file with the member's settings, weeks, goals, check-ins, results, warnings, pauses and data requests.
Proof is listed as links to the member's own Discord posts.

## Deletion requests (`/mydata` → Request deletion → admin review)
An admin reviews each request in `/admin data-requests` and must confirm one of:

| Choice | What happens | Effect on history |
|---|---|---|
| **Anonymize** | Discord ids, proof references, goal wording, settings, pauses and drafts are removed. Scores and check-in dates stay under a placeholder id. | Past and future leaderboards show *former member* in their place; group averages are unchanged. |
| **Delete** | Every record about the member is removed. | Leaderboards that are still updating (last 2 weeks) are recomputed without them; older posted leaderboards in Discord are not edited. |
| **Deny** | Nothing is removed. | None. The member is told privately. |

In both removal cases pending reminders are cancelled and audit entries no longer name the member. The decision itself
is audited by request number. Messages already posted in Discord (receipts, warnings, leaderboards) are not edited or
deleted automatically; an admin can remove them by hand if the member asks.
