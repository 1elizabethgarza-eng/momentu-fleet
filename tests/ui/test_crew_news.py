"""📻 Crew News on Mondays: off by default, once a week, never over the limit, members can be left out (owner 2026-12-30)."""

import base64
import dataclasses
import logging

import aiohttp
import discord
import pytest
from test_boats_post import WEEK_CH, one_channel, posts
from test_buddy_flows import GUILD, W1, A, B, C, D, bot, chi, press, report, tick_at
from test_flows import ids

from momentum_fleet.config import load
from momentum_fleet.services import voice_svc
from momentum_fleet.ui import crew_news, review_ui

__all__ = ["bot"]
CALLED = {A: "Ana ⚓", B: "Ben", C: "Cleo", D: "Dev"}
MONDAY = chi(2027, 1, 11, 12, 10)
KEY = "secret-voice-key"


@pytest.fixture
def google(monkeypatch):
    """Stands in for Google: what it was sent, and what it answers."""
    class Google:
        sent, answer = [], (200, {"audioContent": base64.b64encode(b"ID3 sound").decode()})

        async def ask(self, key, text):
            assert key == KEY
            self.sent.append(text)
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer
    g = Google()
    g.sent = []
    monkeypatch.setattr(voice_svc, "_ask_google", g.ask)
    return g


async def ready(bot, on=True):  # noqa: F811
    await one_channel(bot)
    bot.cfg = dataclasses.replace(bot.cfg, crew_news=on, voice_key=KEY)

    async def names(user_ids):
        return {u: CALLED.get(u, "Member") for u in user_ids}
    bot.worker.display_names = names
    await tick_at(bot, chi(2027, 1, 4, 13))                        # the boats are made
    for d in range(4, 11):
        await report(bot, A, W1.monday.replace(day=d), chi(2027, 1, d, 20))


async def review(bot, uid, **answers):  # noqa: F811
    e = await bot.repos.enrollments.for_member_week(GUILD, uid, W1)
    ch = bot.channels[WEEK_CH]
    m = await ch.send("🏁", embeds=[discord.Embed(description="totals"), review_ui.answers_card(answers, None)])
    await bot.repos.messages.put(GUILD, review_ui.POST, str(e.id), ch.id, m.id, bot.clock.now())
    return m


def shows(bot):  # noqa: F811
    return [m for m in posts(bot) if "Crew News" in (m.content or "")]


def pictures(bot):  # noqa: F811
    return [m for m in posts(bot) if any(f.filename.startswith(("crew-standings", "momentum-weekly")) for f in m.files)]


async def test_monday_show_under_the_pictures_once(bot, google):  # noqa: F811
    await ready(bot)
    await review(bot, A, went_well="I walked every day 🎉", didnt="Early mornings")
    gone = await review(bot, B, best="A secret I deleted")
    await gone.delete()
    for minute in (10, 11, 40):
        await tick_at(bot, MONDAY.replace(minute=minute))
    [m], [text] = shows(bot), google.sent
    assert len(pictures(bot)) == 2 and posts(bot)[-1] is m             # below the results
    assert m.silent and m.content == "📻 **Crew News · Week 1**\nPress play and hear how our week went."
    [mp3] = m.files
    assert mp3.filename == "crew-news-week-1.mp3" and mp3.fp.read() == b"ID3 sound"
    assert ids(m.view) == ["mf:news:out"] and m.view.children[0].label == "Opt out"
    assert "Ana said: I walked every day." in text and "Ana, you are not alone" in text and "secret" not in text
    assert await bot.repos.voice_usage.used("2027-01") == len(text.encode())


async def test_only_cheers_that_were_sent_back(bot, google):  # noqa: F811
    await ready(bot)
    now, g = bot.clock.now(), bot.cfg.guild.guild_id
    svc = bot.buddy_svc
    for sender, buddy, kind, back in ((A, B, "five", True), (C, D, "row", False), (C, A, "note", True)):
        for key, on in ((svc.sent_key(W1, sender, 1, buddy), True), (f"buddy:both:{g}:{W1}:{sender}:1:{buddy}", back)):
            if on:
                await bot.repos.outbox.enqueue(dedupe_key=key, kind="buddy", guild_id=g, due=now, now=now,
                                               payload={"kind": kind, "content": "x", "user_id": buddy})
                await bot.repos.outbox.mark_sent((await bot.repos.outbox.get(key)).id, now, 5)
    text, _ = await crew_news.make(bot, W1)
    assert "Ana and Ben shared a high five." in text and "rowed together" not in text


async def test_leaving_removes_name_and_words(bot, google):  # noqa: F811
    await ready(bot)
    await review(bot, A, went_well="My private win")
    assert "Ana" in (await crew_news.make(bot, W1))[0]
    s = await bot.repos.guilds.get(GUILD)
    s.admin_user_ids = {D}
    await bot.repos.guilds.save(s, bot.clock.now())

    def told():
        return [m.content for m in bot.channels[500 + D].messages.values() if "Crew News" in (m.content or "")]
    i = await press(bot, "mf:news:out", A)
    assert "You're out" in i.last()
    await press(bot, "mf:news:out", A)                                 # twice by accident: still out, one message
    await bot.worker.tick()
    [line] = told()
    assert f"<@{D}>" in line and "opted out" in line and f"<@{A}>" not in line
    text, _ = await crew_news.make(bot, W1)
    assert "Ana" not in text and "private win" not in text and "See you next Monday" in text
    assert "back in" in (await press(bot, "mf:news:back", A)).last()
    await bot.worker.tick()
    assert len(told()) == 2 and "is back" in told()[1]
    assert "My private win" in (await crew_news.make(bot, W1))[0]


@pytest.mark.parametrize("on, key", [(False, KEY), (True, "")])
async def test_off_until_the_owner_turns_it_on(bot, google, on, key):  # noqa: F811
    await ready(bot, on)
    bot.cfg = dataclasses.replace(bot.cfg, voice_key=key)
    await tick_at(bot, MONDAY)
    assert len(pictures(bot)) == 2 and not shows(bot) and not google.sent


@pytest.mark.parametrize("answer", [(403, {"error": {"status": "PERMISSION_DENIED"}}), (200, {}), (200, []),
                                    (200, {"audioContent": "%%"}), TimeoutError(), aiohttp.ClientError("x")])
async def test_no_audio_still_has_the_pictures(bot, google, answer, caplog):  # noqa: F811
    google.answer = answer
    await ready(bot)
    with caplog.at_level(logging.INFO):
        await tick_at(bot, MONDAY)
        await tick_at(bot, MONDAY.replace(minute=30))
    assert len(pictures(bot)) == 2 and not shows(bot) and len(google.sent) == 1        # no paid retries in a loop
    assert "No Crew News this week" in caplog.text and KEY not in caplog.text


async def test_the_bot_stops_itself_at_its_limit(bot, google):  # noqa: F811
    """Owner: "how I can make sure it doesn't cost anything"."""
    await ready(bot)
    usage = bot.repos.voice_usage
    assert await usage.reserve("2027-01", voice_svc.MONTHLY_LIMIT - 10, voice_svc.MONTHLY_LIMIT)
    await tick_at(bot, MONDAY)
    assert not google.sent and not shows(bot) and len(pictures(bot)) == 2
    assert await usage.used("2027-01") == voice_svc.MONTHLY_LIMIT - 10
    assert await usage.reserve("2027-01", 10, voice_svc.MONTHLY_LIMIT)
    assert not await usage.reserve("2027-01", 1, voice_svc.MONTHLY_LIMIT)
    assert await usage.reserve("2027-02", 1, voice_svc.MONTHLY_LIMIT)               # a new month starts at zero


async def test_the_owner_hears_it_first(bot, google):  # noqa: F811
    await ready(bot, on=False)
    got = await crew_news.preview(bot, W1)
    assert "not posted" in got["content"] and got["files"][0].filename.endswith(".mp3") and not shows(bot)
    bot.cfg = dataclasses.replace(bot.cfg, voice_key="")
    assert "key isn't set up yet" in (await crew_news.preview(bot, W1))["content"]
    assert "Nobody had goals" in (await crew_news.preview(bot, W1.prev()))["content"]


def test_settings_keep_the_key_secret(tmp_path):
    (tmp_path / "config.toml").write_text("[guild]\nid = 5\n[features]\ncrew_news = true\n", encoding="utf-8")
    env = {"DISCORD_TOKEN": "t", "DB_PATH": str(tmp_path / "x.sqlite3")}
    cfg = load(tmp_path, env)
    assert cfg.crew_news and not cfg.voice_key and any("GOOGLE_TTS_KEY" in w for w in cfg.warnings)
    cfg = load(tmp_path, {**env, "GOOGLE_TTS_KEY": KEY})
    assert cfg.voice_key == KEY and KEY not in repr(cfg) + str(cfg.warnings)
