"""📻 Crew News (owner request 2026-12-30): a few minutes to listen to, under Monday's results, with a play button.

Off until ``features.crew_news`` is true and GOOGLE_TTS_KEY is set. No audio (no key, limit reached, Google down) just
means no show that week: the pictures are posted before it. Members can opt out (members.
crew_news_off) never have their name or words in it: they tap Opt out, and the owner gets a message (owner 2026-12-30).
"""

from __future__ import annotations

import io
import logging
from fractions import Fraction
from typing import TYPE_CHECKING

import discord

from ..domain import crew_news as rules
from ..domain.calendar import WeekId
from ..services.voice_svc import VoiceError, speak
from . import components as c
from . import notify
from .review_ui import POST as REVIEW_POST
from .review_ui import QUESTIONS
from .router import reply, route

if TYPE_CHECKING:
    from ..bot import MomentumBot

log = logging.getLogger(__name__)

REF = "crew_news"
TEXT = "📻 **Crew News · Week {n}**\nPress play and hear how our week went."
OUT = "👍 **You're out of Crew News.** Your name and your words won't be in the next ones."
BACK = "📻 **You're back in Crew News.**"
TELL_OUT = "📻 **{name}** opted out of Crew News. It's done, you don't need to do anything."
TELL_BACK = "📻 **{name}** is back in Crew News. It's done, you don't need to do anything."


def _answers(msg) -> dict[str, str]:
    """The answers on a posted review card (review_ui.answers_card), as they read right now."""
    if len(msg.embeds) != 2:
        return {}
    keys, out, key = {f"### {heading}": k for k, _, heading in QUESTIONS}, {}, None
    for line in (msg.embeds[1].description or "").splitlines():
        if line in keys:
            key = keys[line]
        elif key and line.startswith(">"):
            out[key] = (out.get(key, "") + "\n" + line[1:].strip()).strip()
    return out


async def _reviews(bot: MomentumBot, week: WeekId, called: dict[int, str]) -> list[rules.Review]:
    out, gid = [], bot.cfg.guild.guild_id
    for e in await bot.repos.enrollments.for_week(gid, week):
        ref = await bot.repos.messages.get(gid, REVIEW_POST, str(e.id)) if called.get(e.user_id) and not e.personal else None
        if ref is None:
            continue
        try:
            channel = bot.get_channel(ref[0]) or await bot.fetch_channel(ref[0])
            got = _answers(await channel.fetch_message(ref[1]))
        except (discord.HTTPException, KeyError):      # they deleted it: then it isn't in the show either
            continue
        if got:
            out.append(rules.Review(called[e.user_id], **got))
    return out


async def _cheers(bot: MomentumBot, week: WeekId, called: dict[int, str]) -> list[tuple[str, str, str]]:
    """Only cheers that were sent back: the others are private."""
    gid, out, seen = bot.cfg.guild.guild_id, [], set()
    for item in await bot.repos.outbox.sent_prefix(f"buddy:both:{gid}:{week}:"):
        sender, day, buddy = map(int, item.dedupe_key.split(":")[-3:])
        first = await bot.repos.outbox.get(bot.buddy_svc.sent_key(week, sender, day, buddy))
        kind = first.payload.get("kind", "") if first else ""
        pair = (kind, frozenset((sender, buddy)))
        if kind in rules.CHEERS and called.get(sender) and called.get(buddy) and pair not in seen:
            seen.add(pair)
            out.append((kind, called[sender], called[buddy]))
    return out


def _average(rows) -> int | None:
    return round(sum((r.progress for r in rows), Fraction(0)) / len(rows)) if rows else None


async def gather(bot: MomentumBot, week: WeekId) -> rules.Week | None:
    """The week's facts, without anyone who left Crew News; None when nobody had goals."""
    gid, acc, worker = bot.cfg.guild.guild_id, bot.accountability, bot.worker
    made = (await acc.recap_data(week))[0]
    out = await acc.out_rows(week)
    ids = [r.user_id for r in made + out]
    if not ids:
        return None
    off = await bot.repos.members.news_off(gid)
    called = {u: "" if u in off or n == "Member" else rules.spoken_name(n)
              for u, n in (await worker.display_names(ids)).items()}
    before = await worker.last_progress(week, ids)
    progress = {r.user_id: r.progress for r in made}
    boats = []
    for g in await bot.repos.buddies.groups(gid, week):
        crew = [u for u in g.members if u in progress]
        if crew:
            boats.append((sum((progress[u] for u in crew), Fraction(0)) / len(crew), crew))
    boats.sort(key=lambda b: -b[0])
    return rules.Week(
        week.iso_week, len(ids), _average(made), _average((await acc.recap_data(week.prev()))[0]),
        [rules.Boat(1 + sum(p > pct for p, _ in boats), tuple(called[u] for u in crew if called[u]), round(pct))
         for pct, crew in boats],
        [rules.Person(called[r.user_id], round(r.progress), r.total > 0 and r.completed == r.total,
                      round(r.progress - before[r.user_id]) if r.user_id in before else None)
         for r in made if called[r.user_id]],
        await _reviews(bot, week, called), await _cheers(bot, week, called))


async def make(bot: MomentumBot, week: WeekId) -> tuple[str, bytes] | None:
    """(the words, the MP3) for a week. Raises VoiceError when there's no audio."""
    facts = await gather(bot, week)
    if facts is None:
        return None
    text = rules.script(facts)
    return text, await speak(bot.repos, bot.cfg.voice_key, text, bot.clock.now())


def audio_file(week: WeekId, audio: bytes) -> discord.File:
    return discord.File(io.BytesIO(audio), f"crew-news-week-{week.iso_week}.mp3")


def opt_out() -> discord.ui.View:
    v = c.view()
    c.button(v, "Opt out", c.cid("news", "out"))
    return v


async def post(bot: MomentumBot, week: WeekId) -> int:
    """Post the show once, without a sound, in the channel of Monday's results."""
    gid = bot.cfg.guild.guild_id
    ref = await bot.repos.messages.get(gid, REF, str(week))
    if ref is not None:
        return ref[1]
    channel = await notify.channel_for(bot, "weekly_leaderboard")
    show = await make(bot, week)
    if show is None:
        raise notify.SkipDelivery("nobody had goals that week")
    msg = await channel.send(TEXT.format(n=week.iso_week), files=[audio_file(week, show[1])], view=opt_out(), silent=True,
                             allowed_mentions=notify.NO_MENTIONS)
    await bot.repos.messages.put(gid, REF, str(week), channel.id, msg.id, bot.clock.now())
    return msg.id


async def preview(bot: MomentumBot, week: WeekId) -> dict:
    """What /admin preview-weekly sends privately; nothing is posted."""
    try:
        show = await make(bot, week)
    except VoiceError as exc:
        return {"content": f"📻 No audio: {exc}."}
    if show is None:
        return {"content": "📻 Nobody had goals that week."}
    return {"content": "📻 **PREVIEW — not posted**", "files": [audio_file(week, show[1])]}


async def _switch(bot: MomentumBot, interaction: discord.Interaction, off: bool) -> None:
    gid, uid, now = interaction.guild_id or bot.cfg.guild.guild_id, interaction.user.id, bot.clock.now()
    changed = off != (uid in await bot.repos.members.news_off(gid))
    if changed:
        await bot.repos.members.set_news_off(gid, uid, off, now)
    v = c.view()
    if off:
        c.button(v, "Put me back in", c.cid("news", "back"))
    await reply(interaction, OUT if off else BACK, **({"view": v} if off else {}))
    if not changed:                                 # a second tap: the owner knows already
        return
    s = await bot.repos.guilds.get(gid)
    name = (await bot.worker.display_names([uid]))[uid]
    for admin in sorted(s.admin_user_ids) if s else ():
        await bot.repos.outbox.enqueue(
            dedupe_key=f"news-out:{gid}:{uid}:{admin}:{int(off)}:{int(now.timestamp())}", kind="dm", guild_id=gid, due=now, now=now,
            payload={"user_id": admin, "content": (TELL_OUT if off else TELL_BACK).format(name=name)})


@route("news", "out")
async def leave(bot, interaction, args) -> None:
    await _switch(bot, interaction, True)


@route("news", "back")
async def come_back(bot, interaction, args) -> None:
    await _switch(bot, interaction, False)
