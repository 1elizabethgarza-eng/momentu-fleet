# Test server setup (Phase 5, step 2–3)

A private test server and a separate test bot, running on your PC with `DRY_RUN=true`. About 20–30 minutes.
**Never share the bot token** (not in chat, not in screenshots); it only goes into `.env` on your computer.

## 1. Create the test server
1. In Discord: **+** (Add a Server) → **Create My Own** → **For me and my friends**. Name it e.g. "Momentum Fleet TEST".
2. Create these channels (names don't need to match exactly; the bot uses IDs):
   - Text channels: `main-board`, `read-rules`, `pause-vacation-button`
   - Category **Accountability** with: `daily-check-in-status`, `new-week-goals`, `weekly-leaderboard`
   - Category **Lounge** with: `mindset-reset`
   - Category **My Goals** with one channel per test member, e.g. `elizabeth-test`
3. Create a role **Fleet Admin** and give it to yourself.
4. Optional: invite a second Discord account (yours or a friend's) as a test member.
5. Allow DMs: right-click the server icon → **Privacy Settings** → **Direct Messages** on (reminders arrive by DM).

## 2. Create the test bot
1. Go to <https://discord.com/developers/applications> → **New Application** → "Momentum Fleet TEST".
2. **Bot** tab:
   - **Reset Token** → **Copy**. Keep it for step 4; don't share it.
   - **Privileged Gateway Intents**: leave all three **off**.
3. **OAuth2 → URL Generator**:
   - Scopes: **bot** and **applications.commands**.
   - Bot permissions: **View Channels**, **Send Messages**, **Embed Links**, **Attach Files**,
     **Read Message History**, **Pin Messages**, and **Manage Channels** (only needed on the My Goals
     category, so the bot can create a new member's personal channel).
   - Open the generated URL, pick the **TEST** server, **Authorize**.

## 3. Copy the IDs
Discord **User Settings → Advanced → Developer Mode** on. Then right-click → **Copy ID** for:
- the server (right-click its icon)
- the **Fleet Admin** role (Server Settings → Roles)
- each of the 7 channels
- the **My Goals** category

## 4. Fill in the settings files
In PowerShell:

```powershell
cd "$HOME\OneDrive\Documents\Momentum Fleet V2"
```
```powershell
Copy-Item .env.example .env
```
```powershell
Copy-Item config.example.toml config.toml
```
```powershell
New-Item -ItemType Directory -Force "$HOME\MomentumFleetRuntime\data"
```

`notepad .env` and set:
```
DISCORD_TOKEN=<paste the token here>
ENV=test
DB_PATH=C:\Users\Elizabeth Garza\MomentumFleetRuntime\data\momentum_fleet_test.sqlite3
DRY_RUN=true
```

`notepad config.toml` and replace the zeros with the IDs from step 3:
- `id` = server ID
- `admin_role_ids = [<Fleet Admin role ID>]`
- each channel ID, and `my_goals_category` = the category ID

Both files are excluded from git.

## 5. Check, then start the bot
Check only (doesn't connect to Discord):
```powershell
$env:PYTHONPATH = "src"; & "$HOME\MomentumFleetRuntime\venv\Scripts\python.exe" -m momentum_fleet --check
```
If it ends with "Database OK", start the bot:
```powershell
$env:PYTHONPATH = "src"; & "$HOME\MomentumFleetRuntime\venv\Scripts\python.exe" -m momentum_fleet
```
Keep that window open; `Ctrl+C`, closing it, or the PC sleeping stops the bot. The bot should appear online, and
typing `/` in the server should list its commands.

## 6. First-time setup in the test server
1. `/admin status`: should say **DRY_RUN: ON** with no problems. Fix any missing permission it lists.
2. `/admin bind-member` for each test member and their My Goals channel.
3. Panels:
   - `/admin post-rules`
   - `/admin post-mindset-panel`
   - `/admin post-pause-panel` (run it inside `pause-vacation-button`)
4. `/admin post-setup-panel` posts the weekly setup button now, without waiting for Sunday.

Then work through [`TEST_GUILD_CHECKLIST.md`](TEST_GUILD_CHECKLIST.md) on phone and desktop.

If something goes wrong, copy the error from the PowerShell window (never the token) and share it.
