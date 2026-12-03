# Phase 5 — Pilot plan

Every step marked **🔒 owner approval** is done only after the owner says yes in writing. Nothing in this plan
touches the real Momentum Fleet server until step 5.

| # | Step | Who | Gate |
|---|---|---|---|
| 1 | Multi-week fake-clock simulation (30 members, 10 time zones, 3 weeks) | Claude | done — `docs/SIMULATION_RESULTS.md` |
| 2 | Create a **test server** and a **test bot application**; put the test token in `.env` yourself (step-by-step: [`TEST_SERVER_SETUP.md`](TEST_SERVER_SETUP.md)) | Owner | 🔒 |
| 3 | Run the bot on the owner's PC against the test server with `DRY_RUN=true`; walk through `docs/TEST_GUILD_CHECKLIST.md` on Android, iOS and desktop; pick the proof option (`docs/PROOF_FLOW.md`) | Owner + Claude | 🔒 starting the bot with a real token |
| 4 | Small volunteer group (3–6 people) in the **test** server for 1–2 real weeks, `DRY_RUN=true`, then a few days with `DRY_RUN=false` in the test server only | Owner | 🔒 inviting people, 🔒 DRY_RUN off in test |
| 5 | Choose hosting, deploy, connect to the **real** server with a production bot application, `DRY_RUN=true` for the first week | Owner + Claude | 🔒 cost, 🔒 deploy, 🔒 live server |
| 6 | Turn `DRY_RUN=false` in production after reviewing `/admin dry-run` and `/admin preview-weekly` | Owner | 🔒 |

## Before step 5: owner sign-off on defaults
See [`OWNER_SIGNOFF.md`](OWNER_SIGNOFF.md) — rules and wording the owner has not approved yet.

## Hosting options (no purchase without approval)

The bot is one small process with one SQLite file. It needs a machine that stays on, persistent disk for the
database and backups, and outbound internet only (no web server, no open ports).

| Option | Good | Watch out for |
|---|---|---|
| **Small Linux VPS** (any reputable provider, smallest plan) | Cheapest steady cost, full control, local disk for SQLite and backups | Owner (or a helper) applies OS updates; set up the service once (systemd) |
| **Railway with a persistent volume** | Deploys from GitHub, little server maintenance | Usage-based pricing; the database **must** be on the volume, never the container filesystem; check backup retention |
| **Owner's own PC** (pilot only) | Free, already set up | Stops when the PC sleeps or restarts; deadlines during downtime go to `/admin reconcile` |

Prices change, so compare current plans at decision time; either option is expected to be a small monthly cost.
Whichever is chosen: `ENV=production`, an absolute `DB_PATH` on persistent storage, a separate production bot
application and token, and an off-machine copy of the weekly backups.

## What to measure during the pilot
* Check-in time per member (target about one minute for an Honor member with 10 goals).
* Taps per proof check-in for each proof option.
* Any `failed` / `needs_review` deliveries in `/admin status`.
* Whether reminders, warnings and the leaderboard arrive at the right local times for members in different zones.
