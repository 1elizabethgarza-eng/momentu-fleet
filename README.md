# Momentum Fleet bot

One Discord bot for the Momentum Fleet accountability community: weekly goal setup, compact trackers, daily
check-ins with optional proof, reminders and warnings, a daily status board, the weekly leaderboard, pauses,
Mindset Reset and member data tools. Python 3.13, discord.py, SQLite. No web server, no AI calls, no image
processing.

Specs: [`docs/spec/`](docs/spec/). Privacy defaults: [`docs/PRIVACY.md`](docs/PRIVACY.md). Test server setup: [`docs/TEST_SERVER_SETUP.md`](docs/TEST_SERVER_SETUP.md). Pilot plan:
[`docs/PILOT_PLAN.md`](docs/PILOT_PLAN.md). Known limitations: [`docs/KNOWN_LIMITATIONS.md`](docs/KNOWN_LIMITATIONS.md).

> **Safety switches.** `DRY_RUN=true` (the default) computes warnings and removals but posts nothing punitive
> or public (no strike messages, status boards or leaderboards). Always test in a **separate test server with
> a separate test bot** first. Never point a test bot at the real Momentum Fleet server.

---

## 1. Set up on Windows

Use a folder **outside OneDrive** for the virtual environment and the database (OneDrive sync can corrupt a live
SQLite file). The code itself may stay in OneDrive.

```powershell
py -3.13 -m venv $HOME\MomentumFleetRuntime\venv
& $HOME\MomentumFleetRuntime\venv\Scripts\Activate.ps1
cd "$HOME\OneDrive\Documents\Momentum Fleet V2"
pip install -r requirements.txt
pip install -e . --no-deps
```

Copy the two templates and fill them in:

```powershell
Copy-Item .env.example .env
Copy-Item config.example.toml config.toml
```

* `.env`: the bot token (you paste it yourself; never share it or commit it), `ENV=test`,
  `DB_PATH=C:\Users\<you>\MomentumFleetRuntime\data\momentum_fleet_test.sqlite3`, `DRY_RUN=true`.
* `config.toml`: the server ID, admin role ID(s) and channel IDs (see section 3).

Check the configuration without connecting to Discord, then start the bot:

```powershell
python -m momentum_fleet --check
python -m momentum_fleet
```

Stop it with `Ctrl+C`. Logs go to `logs\` next to the database (tokens, image URLs and message bodies are never
logged).

## 2. Create and invite the bot

1. In the [Discord Developer Portal](https://discord.com/developers/applications) create an application
   (use a separate **test** application for the test server), open **Bot**, and copy the token into `.env`.
2. **Privileged intents: leave all of them off.** (Only the optional "Use My Photo Post" proof button needs the
   Message Content intent; it is disabled by default. See `docs/PROOF_FLOW.md`.)
3. **OAuth2 → URL Generator**: scopes `bot` and `applications.commands`. Bot permissions:
   View Channels, Send Messages, Embed Links, Attach Files, Read Message History, Pin Messages.
   The bot never needs Administrator, Manage Channels, Manage Roles or Manage Messages.
4. Open the generated URL and add the bot to the **test** server.

## 3. Copy IDs and map channels

Discord: **User Settings → Advanced → Developer Mode** on. Right-click the server, a role or a channel →
**Copy ID**. Names, emojis and separators don't matter; the bot only uses numeric IDs.

Channels (already created/renamed by the owner — nothing to rename):

| config key | channel |
|---|---|
| `main_board` | 🔔 main-board |
| `read_rules` | 📜 read-rules |
| `pause_vacation` | ⏸️ pause-vacation-button |
| `daily_status` | Accountability / daily-check-in-status |
| `new_week_goals` | Accountability / new-week-goals |
| `weekly_leaderboard` | Accountability / weekly-leaderboard |
| `mindset_reset` | Lounge / mindset-reset |
| `my_goals_category` | My Goals (category) |

After the first start the mapping lives in the database; change it with `/admin configure`. Then link each
member to their personal channel with `/admin bind-member`, and run `/admin status` to see any missing
permission.

First-time panels (run once each, in a test server first): `/admin post-rules`, `/admin post-mindset-panel`,
and `/admin post-pause-panel` (run inside pause-vacation-button). The weekly setup announcement and the theme
post go out automatically every Sunday at 08:00 America/Chicago.

## 4. Commands

Members: `/setup`, `/timezone`, `/weekly-setup`, `/checkin`, `/tracker`, `/history`, `/pause`, `/resume`,
`/mydata`, `/help`, and the message menu **Apps → Use as Proof**. Everyday actions are buttons.

Admins (role-gated, audited): `/admin configure | setting | bind-member | status | post-setup-panel |
post-rules | post-mindset-panel | post-pause-panel | rebuild-tracker | theme | pause-review | correct-report |
reconcile | data-requests | preview-board | preview-weekly | dry-run | backup-status`.

## 5. Edit the weekly themes

Edit [`themes.toml`](themes.toml) (name, colour square, accent colour, quote, theme line, optional reflection
question) and restart the bot. Themes rotate weekly from `rotation_anchor`; pin a theme to a week under
`[overrides]` or with `/admin theme`. A week's theme is frozen once used, so edits never change past trackers.

## 6. Backups, restore and rollback

* The bot writes a verified backup every day to `backups\daily` (7 kept) and `backups\weekly` (4 kept), next to
  the database. `/admin backup-status` lists them.
* **Restore:** stop the bot, rename the current database (keep it), copy the chosen backup to `DB_PATH`, start
  the bot. Messages posted after the backup time are not in it; run `/admin rebuild-tracker` for any tracker
  that looks out of date.
* **Rollback the code:** stop the bot, `git checkout <previous commit>`, restore the backup taken before the
  upgrade if the newer version applied a database migration, start the bot.
* Upgrades apply new database migrations automatically at start-up; take a manual copy of the database first.

## 7. Development

```powershell
pip install -r requirements-dev.txt
python -m pytest -q          # full test suite (fake clock, temp SQLite, fake Discord)
python -m ruff check .
python tests/sim/simulate.py --members 30 --weeks 3 --write   # pilot-size simulation -> docs/SIMULATION_RESULTS.md
```
