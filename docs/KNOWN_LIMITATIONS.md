# Known limitations

* **Discord UI:** button colours are fixed by Discord; the theme colour appears only in squares, progress bars
  and embed accents. Selects show at most 25 options and modals at most 5 fields, so long goal lists page.
  Emoji widths vary by device, so tracker alignment is approximate (verify on real phones).
* **Ephemeral screens expire** after 15 minutes or a restart; drafts are saved, so members reopen and continue.
* **Proof:** the default flow (post photos, then **Apps → Use as Proof**) avoids the privileged Message Content
  intent but takes a few more taps than option A. The bot never checks what a photo shows; the community does.
  If a member deletes a proof post later, it shows as unavailable and is left to admin review.
* **DRY_RUN** still sends private reminder DMs (registration, daily and welcome-back) because they are not
  punitive; it suppresses strike DMs, public warnings, boards and leaderboards.
* **Closed DMs:** if a member blocks DMs, reminders fail quietly and appear in `/admin status`; there is no public
  fallback by design.
* **Bot downtime:** deadlines that pass while the bot is off are held until an admin decides in
  `/admin reconcile`. The weekly announcement, theme and reflection posts are skipped if more than 6 hours late, rather than posted days later.
* **Corrections and reinstatement:** `/admin correct-report` does not delete messages already posted (for example
  an earlier CHALLENGE LOST notice); remove those by hand if needed.
* **Data deletion** removes database records only. Messages and photos already in Discord stay unless removed by
  hand; backups age out within about 4 weeks.
* **Leaderboards** keep updating for 2 weeks after posting (late corrections); older ones are left as posted.
* **One server and one process** by design (no sharding, no second worker). Comfortable for the expected ~30
  members; see `SIMULATION_RESULTS.md` for measured per-tick cost.
* **Reflection prompts** and **Use My Photo Post** are built but off by default.
* Not built (deferred by the plan): Daily Highlights / Community Champion, trend charts, Personal Records,
  Accountability Buddy, Comeback Mode, provisional leaderboards.
