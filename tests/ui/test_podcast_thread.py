"""Podcast answers in the "Drop your voice note here" thread: voice messages or text up to 150 words."""

import dataclasses
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_flows import GUILD, USER, W1, FakeChannel, FakeInteraction, FakeMessage
from test_phase3_flows import chi, make_bot, posts, tick_at

from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.texts import podcast as txt
from momentum_fleet.ui import podcast_ui

PODCAST_CH = 950
OTHER = 4242
THU_10AM = chi(2027, 1, 7, 10)   # Thursday of W1


class FakeThread(FakeChannel):
    pass


class ThreadableMessage(FakeMessage):
    async def create_thread(self, *, name, auto_archive_duration=None):
        t = FakeThread(self.id + 500_000, name)
        t.archive = auto_archive_duration
        self.thread = t
        return t


class CallChannel(FakeChannel):
    async def send(self, content=None, *, embed=None, view=None, allowed_mentions=None, silent=False):
        m = ThreadableMessage(self, content, embed, view)
        self.messages[m.id] = m
        return m


class FakeAttachment:
    def __init__(self, filename="voice-message.ogg", content_type="audio/ogg", size=90_000, duration=30.0):
        self.filename, self.content_type, self.size, self.duration = filename, content_type, size, duration

    async def read(self):
        return b"OggS" + b"x" * (self.size - 4)


class MemberMessage(FakeMessage):
    def __init__(self, channel, content="", attachments=(), author_id=USER, is_bot=False, reference=None):
        super().__init__(channel, content, attachments=attachments, author_id=author_id)
        self.author = SimpleNamespace(id=author_id, bot=is_bot, mention=f"<@{author_id}>")
        self.reference = reference
        self.reactions: list[str] = []
        self.replies: list[str] = []

    async def add_reaction(self, emoji):
        self.reactions.append(emoji)

    async def reply(self, content, **kw):
        self.replies.append(content)


@pytest.fixture
async def bot(tmp_path):
    b = await make_bot(tmp_path, dry_run=True, extra_channels={"podcast": PODCAST_CH})
    b.cfg = dataclasses.replace(b.cfg, voice_thread=True)
    b.channels[PODCAST_CH] = CallChannel(PODCAST_CH, "weekly-leaderboard")
    b.clock.set(THU_10AM)
    yield b
    await b.db.close()


async def open_thread(bot):
    await podcast_ui.post_call(bot, W1)
    call = posts(bot, PODCAST_CH)[-1]
    return call, call.thread


async def say(bot, thread, **kw):
    m = MemberMessage(thread, **kw)
    await podcast_ui.on_thread_message(bot, m)
    return m


async def note(bot, user=USER, week=W1):
    return await bot.repos.voice_notes.for_member_week(GUILD, user, week)


async def test_call_opens_the_thread_with_step_by_step_instructions(bot):
    call, thread = await open_thread(bot)
    q = podcast_ui.call_prompt(W1)
    assert q in call.content and "thread" in call.content and "🎤" in call.content
    assert thread.name == txt.THREAD_NAME and thread.archive == 10080
    howto = list(thread.messages.values())[0].content
    assert q in howto and "1️⃣" in howto and "2️⃣" in howto and "3️⃣" in howto
    assert "150 words" in howto and "60 sec" in howto and "mic" in howto
    assert await bot.repos.messages.scope_for_channel(GUILD, "voice_thread", thread.id) == f"{W1}:{thread.id}"


async def test_thursday_tick_opens_the_thread_once(bot, monkeypatch):
    monkeypatch.setattr("momentum_fleet.scheduler.loop.PODCAST_ON", True)   # switched off 2026-12-12
    await tick_at(bot, chi(2027, 1, 7, 9, 1))
    await tick_at(bot, chi(2027, 1, 7, 9, 2))
    calls = posts(bot, PODCAST_CH)
    assert len(calls) == 1 and calls[0].thread.name == txt.THREAD_NAME


async def test_voice_message_is_saved_shared_and_replaced(bot):
    _, thread = await open_thread(bot)
    m = await say(bot, thread, attachments=[FakeAttachment(duration=42.4)])
    n = await note(bot)
    assert m.reactions == ["✅"] and n.status == "shared" and n.kind == "audio" and n.message_id == m.id
    assert Path(n.file_path).exists() and n.duration_secs == 42.4

    m2 = await say(bot, thread, content="Actually, my win was finally running 5k without stopping!")
    n2 = await note(bot)
    assert m2.reactions == ["✅"] and n2.id == n.id and n2.kind == "text" and "5k" in n2.text_body
    assert not Path(n.file_path).exists() and n2.file_path == ""


async def test_too_long_wrong_files_and_chat_replies(bot):
    _, thread = await open_thread(bot)
    m = await say(bot, thread, content="word " * 151)
    assert "151 words" in m.replies[0] and m.reactions == []
    m = await say(bot, thread, attachments=[FakeAttachment(duration=75)])
    assert "75 seconds" in m.replies[0]
    m = await say(bot, thread, attachments=[FakeAttachment("pic.png", "image/png")])
    assert "only voice messages or text" in m.replies[0]
    m = await say(bot, thread, content="Love this!", reference=SimpleNamespace(message_id=1))
    assert m.replies == [] and m.reactions == []                  # a Reply is chat, not an answer
    m = await say(bot, thread, content="beep", author_id=99, is_bot=True)
    assert m.reactions == []
    assert await note(bot) is None and await note(bot, 99) is None
    folder = podcast_ui.voice_dir(bot)
    assert not folder.exists() or list(folder.iterdir()) == []


async def test_other_channels_are_ignored_and_old_threads_close(bot):
    m = await say(bot, FakeChannel(123, "general"), content="hello")
    assert m.reactions == [] and m.replies == []
    _, thread = await open_thread(bot)
    bot.clock.set(chi(2027, 1, 12, 9))                               # Tuesday: W2 is being collected
    m = await say(bot, thread, content="late answer")
    assert "closed" in m.replies[0] and await note(bot) is None


async def test_deleting_the_message_takes_the_answer_back(bot):
    _, thread = await open_thread(bot)
    m = await say(bot, thread, attachments=[FakeAttachment()])
    path = (await note(bot)).file_path
    await podcast_ui.on_thread_message_deleted(bot, m.id)
    assert await note(bot) is None and not Path(path).exists()
    await podcast_ui.on_thread_message_deleted(bot, 1)            # unknown message: nothing happens


async def test_published_episode_is_closed(bot):
    _, thread = await open_thread(bot)
    await say(bot, thread, content="my answer")
    n = await note(bot)
    await bot.repos.voice_notes.mark_used([n.id], bot.clock.now())
    m = await say(bot, thread, content="new answer")
    assert "closed" in m.replies[0] and (await note(bot)).text_body == "my answer"
    await podcast_ui.on_thread_message_deleted(bot, n.message_id)
    assert await note(bot) is not None                            # the episode is out: it stays


async def test_admin_list_shows_text_answers(bot):
    _, thread = await open_thread(bot)
    await say(bot, thread, content="Consistency beats intensity.")
    await say(bot, thread, attachments=[FakeAttachment()], author_id=OTHER)
    cmd = bot.tree.get_command("admin", guild=bot.guild_obj).get_command("voice-notes")
    i = FakeInteraction(user=1)
    await cmd.callback(i, None)
    kw = i.response.calls[0][1]
    assert "✍️ Consistency beats intensity." in kw["content"]
    assert len(kw["files"]) == 1 and kw["files"][0].filename.startswith(f"{OTHER}_")
    for f in kw["files"]:
        f.close()


async def test_thread_off_keeps_the_plain_call(tmp_path):
    b = await make_bot(tmp_path, dry_run=True, extra_channels={"podcast": PODCAST_CH})
    try:
        b.channels[PODCAST_CH] = CallChannel(PODCAST_CH, "weekly-leaderboard")
        await podcast_ui.post_call(b, WeekId(2027, 1))
        call = posts(b, PODCAST_CH)[0]
        assert not hasattr(call, "thread") and "voice note" in call.content
    finally:
        await b.db.close()
