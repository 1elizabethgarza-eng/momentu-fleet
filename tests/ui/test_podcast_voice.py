"""Weekly podcast, step 1: members add a voice note (owner request 2026-12-06)."""

import json
from pathlib import Path

import pytest
from test_flows import USER, W1, FakeInteraction, ids, press
from test_phase3_flows import chi, make_bot, posts, tick_at

from momentum_fleet.domain import podcast as rules
from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.texts import podcast as txt
from momentum_fleet.ui import podcast_ui
from momentum_fleet.ui.router import dispatch

PODCAST_CH = 950
OTHER = 4242
THU_10AM = chi(2027, 1, 7, 10)   # Thursday of W1


@pytest.fixture
async def bot(tmp_path, monkeypatch):
    b = await make_bot(tmp_path, dry_run=True, extra_channels={"podcast": PODCAST_CH})

    async def fake_fetch(_interaction, data):
        return b"OggS" + b"x" * (int(data.get("size", 100)) - 4)
    monkeypatch.setattr(podcast_ui, "fetch_attachment", fake_fetch)
    b.clock.set(THU_10AM)
    yield b
    await b.db.close()


async def submit(bot, *, user=USER, filename="memo.m4a", content_type="audio/mp4", size=200_000, duration=42.0,
                 topic=""):
    i = FakeInteraction("mf:pod:up", user=user, modal=True, fields={"topic": topic})
    i.data["components"].append({"type": 18, "component": {"type": 19, "custom_id": "file", "values": ["777"]}})
    i.data["resolved"] = {"attachments": {"777": {"id": "777", "filename": filename, "content_type": content_type,
                                                  "size": size, "duration_secs": duration, "url": "https://x"}}}
    await dispatch(bot, i)
    return i


def test_episode_week_and_file_rules():
    assert rules.episode_week(chi(2027, 1, 11, 20)) == W1                # Monday evening: last week's episode
    assert rules.episode_week(chi(2027, 1, 12, 8)) == WeekId(2027, 2)    # from Tuesday: the new week
    assert rules.episode_week(chi(2027, 1, 10, 23)) == W1                # Sunday night
    assert "isn't audio" in rules.problem("notes.pdf", "application/pdf", 10, None)
    assert "too big" in rules.problem("a.mp3", "audio/mpeg", rules.MAX_BYTES + 1, None)
    assert "75 seconds" in rules.problem("a.ogg", "audio/ogg", 1000, 75.2)
    assert rules.problem("voice-message.ogg", "", 1000, 59.9) is None    # extension is enough


async def test_add_upload_agree_replace_and_remove(bot):
    i = await press(bot, "mf:pod:add")
    assert i.response.calls[0][0] == "modal"                            # no note yet: the upload form opens

    i = await submit(bot, topic="My comeback")
    assert "isn't shared yet" in i.last() and "memo.m4a" in i.last()
    note = await bot.repos.voice_notes.for_member_week(bot.cfg.guild.guild_id, USER, W1)
    assert note.status == "draft" and note.topic == "My comeback" and Path(note.file_path).exists()
    view = i.followups[-1]["view"]
    assert ids(view) == [f"mf:pod:ok:{note.id}", "mf:pod:new", f"mf:pod:del:{note.id}"]

    assert "belongs to someone else" in (await press(bot, f"mf:pod:ok:{note.id}", user=OTHER)).last()
    i = await press(bot, f"mf:pod:ok:{note.id}")
    assert "Your voice note is in" in i.last()
    assert (await bot.repos.voice_notes.get(note.id)).status == "shared"

    i = await press(bot, "mf:pod:add")                                   # already has one: options, no form
    assert "is in" in i.last() and ids(i.view()) == ["mf:pod:new", f"mf:pod:del:{note.id}"]

    bot.clock.set(chi(2027, 1, 8, 9))
    await submit(bot, filename="take2.ogg", content_type="audio/ogg", size=150_000)   # replace
    again = await bot.repos.voice_notes.for_member_week(bot.cfg.guild.guild_id, USER, W1)
    assert again.id == note.id and again.status == "draft" and again.filename == "take2.ogg"
    assert not Path(note.file_path).exists() and Path(again.file_path).exists()

    i = await press(bot, f"mf:pod:del:{note.id}")
    assert "removed and deleted" in i.last()
    assert await bot.repos.voice_notes.get(note.id) is None and not Path(again.file_path).exists()


async def test_bad_files_are_refused_and_not_saved(bot):
    assert "isn't audio" in (await submit(bot, filename="a.png", content_type="image/png")).last()
    assert "60 seconds or less" in (await submit(bot, duration=95)).last()
    assert await bot.repos.voice_notes.for_member_week(bot.cfg.guild.guild_id, USER, W1) is None
    folder = podcast_ui.voice_dir(bot)
    assert not folder.exists() or list(folder.iterdir()) == []


async def test_thursday_call_posted_once_with_the_button(bot, monkeypatch):
    monkeypatch.setattr("momentum_fleet.scheduler.loop.PODCAST_ON", True)   # switched off 2026-12-12
    await tick_at(bot, chi(2027, 1, 7, 8, 59))
    assert posts(bot, PODCAST_CH) == []
    await tick_at(bot, chi(2027, 1, 7, 9, 1))
    await tick_at(bot, chi(2027, 1, 7, 9, 2))
    calls = posts(bot, PODCAST_CH)
    assert len(calls) == 1 and "Podcast Lounge" in calls[0].content
    assert calls[0].view is None                       # open channel: no upload button


async def test_no_call_without_a_podcast_channel(tmp_path):
    b = await make_bot(tmp_path, dry_run=True)
    try:
        await tick_at(b, chi(2027, 1, 7, 9, 1))
        assert not any(key.startswith("voicecall") for key in [
            r["dedupe_key"] for r in await b.db.fetchall("SELECT dedupe_key FROM outbox")])
    finally:
        await b.db.close()


async def test_admin_list_attaches_only_shared_notes(bot):
    await submit(bot)                                                    # USER: draft (not agreed)
    other = await submit(bot, user=OTHER, filename="tip.mp3", content_type="audio/mpeg", topic="Morning tip")
    note = await bot.repos.voice_notes.for_member_week(bot.cfg.guild.guild_id, OTHER, W1)
    await press(bot, f"mf:pod:ok:{note.id}", user=OTHER)
    assert other
    cmd = bot.tree.get_command("admin", guild=bot.guild_obj).get_command("voice-notes")
    i = FakeInteraction(user=1)
    await cmd.callback(i, None)
    kw = i.response.calls[0][1]
    assert f"<@{USER}> · uploaded, not agreed" in kw["content"] and "“Morning tip”" in kw["content"]
    assert len(kw["files"]) == 1 and kw["files"][0].filename.startswith(f"{OTHER}_")


async def test_post_voice_call_command(bot):
    cmd = bot.tree.get_command("admin", guild=bot.guild_obj).get_command("post-voice-call")
    i = FakeInteraction(user=1)
    await cmd.callback(i)
    assert "posted" in i.last() and len(posts(bot, PODCAST_CH)) == 1


async def test_mydata_export_and_deletion_cover_voice_notes(bot):
    await submit(bot)
    note = await bot.repos.voice_notes.for_member_week(bot.cfg.guild.guild_id, USER, W1)
    i = await press(bot, "mf:md:exp")
    kw = i.response.calls[0][1]
    data = json.loads(kw["files"][0].fp.read().decode("utf-8"))
    assert data["voice_notes"][0]["iso_week"] == str(W1) and len(kw["files"]) == 2
    for f in kw["files"]:
        f.close()                       # discord.py closes sent files; the fake transport doesn't
    rid = await bot.privacy_svc.request_deletion(USER, bot.clock.now())
    await press(bot, f"mf:dr:ok:{rid}:delete", user=1)
    assert await bot.repos.voice_notes.get(note.id) is None and not Path(note.file_path).exists()


def test_weekly_question_rotates_through_all_eight():
    from momentum_fleet.domain.calendar import WeekId as W
    weeks = [W.of(W(2026, 50).monday + __import__("datetime").timedelta(weeks=n)) for n in range(9)]
    picks = [rules.prompt_index(w, len(txt.PROMPTS)) for w in weeks]
    assert sorted(picks[:8]) == list(range(8)) and picks[8] == picks[0]       # all eight, then it starts over
    text = podcast_ui.call_text(W1)
    assert "💬 **" + txt.PROMPTS[rules.prompt_index(W1, 8)] in text
    assert "60 sec" in text


async def test_podcast_call_is_off(bot):
    """Owner 2026-12-12: no more podcast; its channel holds the weekly review cards."""
    from momentum_fleet.scheduler import loop
    assert loop.PODCAST_ON is False
