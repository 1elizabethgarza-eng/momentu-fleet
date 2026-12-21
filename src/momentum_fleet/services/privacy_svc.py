"""Member data export and admin-reviewed deletion / anonymization (addendum §10).

* Export: everything stored about one member, as JSON. Proof photos stay in Discord: only message links.
* Anonymize: progress history stays (so group history and past rankings keep their numbers), re-keyed to a
  negative placeholder id; Discord ids, proof references, goal wording, prefs, pauses and drafts are removed.
* Delete: every row about the member is removed; past weeks are recomputed without them.
Neither touches messages or photos in Discord. Backups age out on the normal 7-daily / 4-weekly rotation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..db.repos import Repos
from ..db.repos.common import ts

EXPORT_VERSION = 1


class PrivacyError(ValueError):
    pass


@dataclass(frozen=True)
class DataRequest:
    id: int
    guild_id: int
    user_id: int
    status: str
    created_at: str


def anonymous_id(request_id: int) -> int:
    """Placeholder user id for anonymized history: negative, so it can never collide with a Discord id."""
    return -request_id


def is_anonymous(user_id: int) -> bool:
    return user_id < 0


class PrivacyService:
    def __init__(self, repos: Repos, guild_id: int) -> None:
        self.r = repos
        self.db = repos.db
        self.guild_id = guild_id

    # ------------------------------------------------------------------ export

    async def _rows(self, sql: str, params: tuple) -> list[dict[str, Any]]:
        return [dict(r) for r in await self.db.fetchall(sql, params)]

    async def export(self, user_id: int, now: datetime) -> dict[str, Any]:
        g, u = self.guild_id, user_id
        member = await self._rows("SELECT user_id, personal_channel_id, personal_emoji, picture_url, created_at "
                                  "FROM members WHERE guild_id = ? AND user_id = ?", (g, u))
        weeks = []
        for e in await self._rows("SELECT * FROM enrollment WHERE guild_id = ? AND user_id = ? ORDER BY iso_week",
                                  (g, u)):
            eid = e["id"]
            goals = await self._rows("SELECT id, title, description, emoji, type, target, unit, eligible_days, "
                                     "due_day FROM goal_snapshot WHERE enrollment_id = ? ORDER BY sort", (eid,))
            entries = await self._rows("SELECT ge.goal_id, ge.local_date, ge.status, ge.amount FROM goal_entry ge "
                                       "JOIN goal_snapshot gs ON gs.id = ge.goal_id WHERE gs.enrollment_id = ? "
                                       "ORDER BY ge.local_date", (eid,))
            reports = await self._rows("SELECT local_date, required, first_valid_submitted_at, on_time "
                                       "FROM daily_report WHERE enrollment_id = ? ORDER BY local_date", (eid,))
            proof = await self._rows("SELECT ev.goal_id, ev.local_date, ev.channel_id, ev.message_id, ev.unavailable "
                                     "FROM evidence ev JOIN goal_snapshot gs ON gs.id = ev.goal_id "
                                     "WHERE gs.enrollment_id = ? ORDER BY ev.local_date", (eid,))
            for p in proof:
                p["link"] = f"https://discord.com/channels/{g}/{p.pop('channel_id')}/{p.pop('message_id')}"
            scores = await self._rows("SELECT kind, payload_json FROM weekly_score_snapshot WHERE enrollment_id = ?",
                                      (eid,))
            weeks.append({
                "week": e["iso_week"], "status": e["status"], "timezone": e["timezone"], "mode": e["mode"],
                "active_days": e["active_days"], "confirmed_at": e["confirmed_at"], "goals": goals,
                "check_ins": reports, "entries": entries, "proof_links": proof, "score_snapshots": scores,
                "exempt_dates": await self._rows("SELECT local_date, reason FROM exempt_date WHERE enrollment_id = ?",
                                                 (eid,)),
                "warnings": await self._rows("SELECT local_date, stage, dry_run FROM strike_event "
                                             "WHERE enrollment_id = ?", (eid,)),
            })
        return {
            "export_version": EXPORT_VERSION, "generated_at": now.isoformat(), "guild_id": g, "user_id": u,
            "member": member[0] if member else None,
            "preferences": await self._rows("SELECT effective_week, timezone, mode, created_at FROM "
                                            "member_prefs_history WHERE guild_id = ? AND user_id = ? "
                                            "ORDER BY effective_week", (g, u)),
            "weeks": weeks,
            "pauses": await self._rows("SELECT start_date, return_date, status, created_at FROM pause "
                                       "WHERE guild_id = ? AND user_id = ?", (g, u)),
            "data_requests": await self._rows("SELECT status, created_at, decided_at FROM data_request "
                                              "WHERE guild_id = ? AND user_id = ?", (g, u)),
            "buddy_settings": await self._rows("SELECT opted_out, delivery, big_why, updated_at FROM buddy_profile "
                                               "WHERE guild_id = ? AND user_id = ?", (g, u)),
            "buddy_weeks": await self._rows(
                "SELECT bm.iso_week, bm.status, bm.reason, (SELECT group_concat(o.user_id) FROM buddy_member o "
                "WHERE o.group_id = bm.group_id AND o.user_id != bm.user_id) AS buddies FROM buddy_member bm "
                "WHERE bm.guild_id = ? AND bm.user_id = ? ORDER BY bm.iso_week", (g, u)),
            "introduction": await self._rows("SELECT channel_name, name, location, main_goal, hopes, extra, "
                                             "interests, loves, created_at, updated_at "
                                             "FROM member_intro WHERE guild_id = ? AND user_id = ?", (g, u)),
            "voice_notes": await self._rows("SELECT iso_week, kind, filename, text_body, topic, status, consent_at, "
                                            "created_at "
                                            "FROM voice_note WHERE guild_id = ? AND user_id = ? ORDER BY iso_week",
                                            (g, u)),
            "buddy_reports_made": await self._rows("SELECT iso_week, note, status, created_at FROM buddy_report "
                                                   "WHERE guild_id = ? AND reporter_id = ?", (g, u)),
            "not_stored": "Mindset Reset use, pause reasons, chat messages, check-in photos and which cheers you sent "
                          "are never stored by the bot. Photos you add to quick goals are kept for 7 days.",
        }

    # ------------------------------------------------------------------ requests

    async def request_deletion(self, user_id: int, now: datetime) -> int:
        if await self.db.fetchone("SELECT id FROM data_request WHERE guild_id = ? AND user_id = ? AND "
                                  "status = 'pending'", (self.guild_id, user_id)):
            raise PrivacyError("already pending")
        async with self.db.transaction():
            rid = await self.db.execute("INSERT INTO data_request (guild_id, user_id, status, created_at) "
                                        "VALUES (?, ?, 'pending', ?)", (self.guild_id, user_id, ts(now)))
        await self.r.audit.record(guild_id=self.guild_id, actor_id=user_id, action="data.request",
                                  target=str(rid), now=now)
        return rid

    async def get(self, request_id: int) -> DataRequest | None:
        row = await self.db.fetchone("SELECT * FROM data_request WHERE id = ?", (request_id,))
        return DataRequest(row["id"], row["guild_id"], row["user_id"], row["status"], row["created_at"]) if row else None

    async def pending(self) -> list[DataRequest]:
        rows = await self.db.fetchall("SELECT * FROM data_request WHERE guild_id = ? AND status = 'pending' "
                                      "ORDER BY created_at", (self.guild_id,))
        return [DataRequest(r["id"], r["guild_id"], r["user_id"], r["status"], r["created_at"]) for r in rows]

    async def decide(self, request_id: int, action: str, actor_id: int, now: datetime) -> int:
        """action: anonymize | delete | deny. Returns the member's user id (for the confirmation DM)."""
        if action not in ("anonymize", "delete", "deny"):
            raise PrivacyError("Unknown action.")
        req = await self.get(request_id)
        if req is None or req.guild_id != self.guild_id or req.status != "pending":
            raise PrivacyError("That request was already handled.")
        uid = req.user_id
        async with self.db.transaction():
            if action == "anonymize":
                await self._anonymize(uid, anonymous_id(request_id), now)
            elif action == "delete":
                await self._delete(uid)
            if action != "deny":
                await self._forget_side_effects(uid)
            status = {"anonymize": "anonymized", "delete": "deleted", "deny": "denied"}[action]
            await self.db.execute("UPDATE data_request SET status = ?, decided_by = ?, decided_at = ? WHERE id = ?",
                                  (status, actor_id, ts(now), request_id))
        # The audit row names the request, not the member, so the trail survives without identifying them.
        await self.r.audit.record(guild_id=self.guild_id, actor_id=actor_id, action=f"data.{action}",
                                  target=f"request:{request_id}", now=now)
        return uid

    # ------------------------------------------------------------------ internals (inside a transaction)

    async def _forget_side_effects(self, uid: int) -> None:
        g = self.guild_id
        ex = self.db.execute_rowcount
        await ex("DELETE FROM drafts WHERE guild_id = ? AND user_id = ?", (g, uid))
        await ex("DELETE FROM quick_card WHERE guild_id = ? AND user_id = ?", (g, uid))
        await self.r.quick_boards.forget(g, uid)
        await ex("DELETE FROM daily_plan WHERE enrollment_id IN (SELECT id FROM enrollment WHERE guild_id = ? "
                 "AND user_id = ?)", (g, uid))
        await ex("DELETE FROM evidence WHERE guild_id = ? AND user_id = ?", (g, uid))
        await ex("DELETE FROM pause WHERE guild_id = ? AND user_id = ?", (g, uid))  # exception requests cascade
        await ex("DELETE FROM member_prefs_history WHERE guild_id = ? AND user_id = ?", (g, uid))
        await self.r.buddies.forget(g, uid)
        await self.r.intros.forget(g, uid)
        await self.r.voice_notes.forget(g, uid)   # audio files are deleted by the caller
        await ex("UPDATE outbox SET status = 'cancelled', last_error = 'member data removed' "
                 "WHERE guild_id = ? AND status = 'pending' AND (dedupe_key LIKE ? OR payload_json LIKE ? "
                 "OR payload_json LIKE ?)", (g, f"%:{uid}:%", f'%"user_id": {uid},%', f'%"user_id": {uid}}}%'))
        await ex("UPDATE audit_log SET actor_id = 0 WHERE guild_id = ? AND actor_id = ?", (g, uid))
        await ex("UPDATE audit_log SET target = 'removed member' WHERE guild_id = ? AND target LIKE ?",
                 (g, f"{uid}:%"))
        await ex("UPDATE data_request SET user_id = 0 WHERE guild_id = ? AND user_id = ? AND status != 'pending'",
                 (g, uid))
        await ex("DELETE FROM members WHERE guild_id = ? AND user_id = ?", (g, uid))

    async def _anonymize(self, uid: int, anon: int, now: datetime) -> None:
        g = self.guild_id
        ex = self.db.execute_rowcount
        await ex("INSERT OR IGNORE INTO members (guild_id, user_id, personal_channel_id, created_at, updated_at) "
                 "VALUES (?, ?, NULL, ?, ?)", (g, anon, ts(now), ts(now)))
        await ex("UPDATE goal_snapshot SET title = 'Goal ' || (sort + 1), description = '', emoji = '' "
                 "WHERE enrollment_id IN (SELECT id FROM enrollment WHERE guild_id = ? AND user_id = ?)", (g, uid))
        await ex("UPDATE goal_group SET name = 'Group ' || id "
                 "WHERE enrollment_id IN (SELECT id FROM enrollment WHERE guild_id = ? AND user_id = ?)", (g, uid))
        await ex("UPDATE daily_report SET receipt_message_id = NULL "
                 "WHERE enrollment_id IN (SELECT id FROM enrollment WHERE guild_id = ? AND user_id = ?)", (g, uid))
        await ex("DELETE FROM message_ref WHERE guild_id = ? AND kind = 'tracker' AND scope_key IN "
                 "(SELECT CAST(id AS TEXT) FROM enrollment WHERE guild_id = ? AND user_id = ?)", (g, g, uid))
        await ex("UPDATE enrollment SET user_id = ? WHERE guild_id = ? AND user_id = ?", (anon, g, uid))

    async def _delete(self, uid: int) -> None:
        g = self.guild_id
        await self.db.execute_rowcount(
            "DELETE FROM message_ref WHERE guild_id = ? AND kind = 'tracker' AND scope_key IN "
            "(SELECT CAST(id AS TEXT) FROM enrollment WHERE guild_id = ? AND user_id = ?)", (g, g, uid))
        await self.db.execute_rowcount("DELETE FROM enrollment WHERE guild_id = ? AND user_id = ?", (g, uid))
