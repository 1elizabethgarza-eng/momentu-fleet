"""💌 My reminders (owner 2026-12-19): the bot's private messages go to a thread only the member is in."""

import dataclasses
from types import SimpleNamespace

import discord
import pytest
from test_buddy_flows import GUILD, MON, W1, A, MentionChannel, channel_texts, chi, make_bot, press, tick_at
from test_flows import ids

from momentum_fleet import config
from momentum_fleet.ui import notify, private_thread
from momentum_fleet.ui.publisher import NoChannelError


class Thread(MentionChannel):
    def __init__(self, cid, name, **kw):
        super().__init__(cid, name)
        self.kw, self.users = kw, []

    async def add_user(self, user):
        self.users.append(user.id)


class Home(MentionChannel):
    """A goals channel that can open threads and, like Discord, adds a notice when a message is pinned."""

    def __init__(self, bot, cid, name):
        super().__init__(cid, name)
        self.bot, self.threads, self.refuse = bot, [], False

    async def create_thread(self, *, name, **kw):
        if self.refuse:
            raise discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Missing Permissions")
        t = Thread(self.id + 100_000 + len(self.threads), name, **kw)
        self.threads.append(t)
        self.bot.channels[t.id] = t
        return t

    async def send(self, *args, **kw):
        m = await super().send(*args, **kw)
        m.type, m.reference = discord.MessageType.default, None

        async def pin(reason=None):
            m.pinned = True
            notice = await super(Home, self).send("")
            notice.type = discord.MessageType.pins_add
            notice.reference = SimpleNamespace(message_id=m.id)
        m.pin = pin
        return m

    async def history(self, *, limit, after):
        for m in [m for m in self.messages.values() if m.id > after.id][:limit]:
            yield m


@pytest.fixture
async def bot(tmp_path):
    b = await make_bot(tmp_path)
    b.cfg = dataclasses.replace(b.cfg, reminder_threads=frozenset({A}))
    for u in (41, 42, 43, 44):
        b.channels[500 + u] = Home(b, 500 + u, f"goals-{u}")

    async def names(user_ids):
        return {u: f"Name{u}" for u in user_ids}
    b.worker.display_names = names
    yield b
    await b.db.close()


def home(bot, u=A):
    return bot.channels[500 + u]


def thread_msgs(bot):
    return list(home(bot).threads[0].messages.values())


async def test_only_the_pilot_member_gets_a_private_thread(bot):
    await tick_at(bot, chi(2027, 1, 4, 13))
    [t] = home(bot).threads
    assert t.kw["type"] is discord.ChannelType.private_thread and t.kw["invitable"] is False
    assert t.name == "💌 My reminders" and t.users == [A]          # nobody else is added
    welcome, boat = thread_msgs(bot)
    assert "private corner" in welcome.content and welcome.silent
    assert "Welcome aboard!" in boat.content and boat.silent and ids(boat.view) == [f"mf:msg:skip:{A}"]
    assert not any("Welcome aboard!" in x for x in channel_texts(bot, A))
    for u in (42, 43, 44):                                              # everyone else: as before
        assert not home(bot, u).threads
        assert any("Welcome aboard!" in x for x in channel_texts(bot, u))


async def deck(bot):
    """Tick to A's first day on deck; returns (weekday, A's buddy)."""
    await tick_at(bot, chi(2027, 1, 4, 13))
    (buddy,) = await bot.repos.buddies.buddies_of(GUILD, W1, A)
    day = (await bot.buddy_svc.turns(W1, tuple(sorted((A, buddy)))))[A][0]
    await tick_at(bot, chi(2027, 1, 4 + day, 18))
    return day, buddy


async def test_nobody_else_is_tagged_and_the_thread_is_reused(bot):
    _, buddy = await deck(bot)
    assert len(home(bot).threads) == 1
    for m in thread_msgs(bot):
        assert set(private_thread._MENTION.findall(m.content)) <= {str(A)}
    [turn] = [m for m in thread_msgs(bot) if "day on deck!" in m.content]
    assert f"**[Name{buddy}](https://discord.com/channels/{GUILD}/{500 + buddy})**" in turn.content
    assert len(turn.view.children) == 5 and all(b.style is discord.ButtonStyle.secondary for b in turn.view.children)


async def test_cheer_and_answer_in_the_thread_then_public_in_the_channel(bot):
    day, buddy = await deck(bot)
    bot.cfg = dataclasses.replace(bot.cfg, reminder_threads=frozenset({A, buddy}))
    await press(bot, f"mf:bd:dk:{W1}:{A}:{day}:five", A)
    got = list(home(bot, buddy).threads[0].messages.values())[-1]
    assert f"🙌 **Name{A}** sent you a high five!" in got.content
    assert ids(got.view) == [f"mf:bd:bk:{W1}:{buddy}:{A}:{day}", f"mf:msg:skip:{buddy}"]
    assert not any("high five" in t for t in channel_texts(bot, buddy))
    await press(bot, f"mf:bd:bk:{W1}:{buddy}:{A}:{day}", buddy)
    assert channel_texts(bot, A)[-1].startswith("🙌 ") and "high-fived!" in channel_texts(bot, A)[-1]
    assert not any("high-fived!" in m.content for m in thread_msgs(bot))


async def test_cheers_are_plain_text_in_the_thread(bot):
    await tick_at(bot, chi(2027, 1, 4, 13))
    (buddy,) = await bot.repos.buddies.buddies_of(GUILD, W1, A)
    await press(bot, f"mf:bd:ch:{W1}:{buddy}:five", buddy)
    cheer = thread_msgs(bot)[-1]
    assert f"**Name{buddy}**" in cheer.content and not cheer.view
    await press(bot, f"mf:bd:ch:{W1}:{A}:five", A)                      # the buddy isn't in the pilot: unchanged
    assert len(list(home(bot, buddy).messages.values())[-1].view.children) == 5


async def test_a_note_goes_to_the_channel_not_the_thread(bot):
    day, buddy = await deck(bot)
    bot.cfg = dataclasses.replace(bot.cfg, reminder_threads=frozenset({A, buddy}))
    await press(bot, f"mf:bd:ntm:{W1}:{A}:{day}", A, modal=True, fields={f"note{buddy}": "Go team"})
    assert channel_texts(bot, buddy)[-1].endswith("Go team")
    assert not any("Go team" in m.content for t in home(bot, buddy).threads for m in t.messages.values())


async def test_reminder_is_deleted_from_the_thread_once_done(bot):
    day, _ = await deck(bot)
    await press(bot, f"mf:bd:dk:{W1}:{A}:{day}:row", A)
    assert not any("day on deck!" in m.content for m in thread_msgs(bot))


async def test_reminder_sent_before_the_thread_was_on_is_deleted_from_the_channel(bot):
    pilot = bot.cfg
    bot.cfg = dataclasses.replace(pilot, reminder_threads=frozenset())
    day, _ = await deck(bot)
    assert any("day on deck!" in x for x in channel_texts(bot, A))
    bot.cfg = pilot
    await private_thread.destination(bot, GUILD, A)
    await press(bot, f"mf:bd:dk:{W1}:{A}:{day}:row", A)
    assert not any("day on deck!" in x for x in channel_texts(bot, A))


async def test_falls_back_to_the_channel_when_threads_are_refused(bot):
    home(bot).refuse = True
    await notify.to_goals_channel(bot, A, "⏰ Your check-in is due")
    assert any("check-in is due" in x for x in channel_texts(bot, A))


async def test_a_deleted_thread_is_opened_again(bot):
    await notify.to_goals_channel(bot, A, "one")
    gone = home(bot).threads[0]
    del bot.channels[gone.id]

    async def fetch(cid):
        raise discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), "Unknown Channel")
    bot.fetch_channel = fetch
    await notify.to_goals_channel(bot, A, "two")
    assert len(home(bot).threads) == 2 and "two" in list(home(bot).threads[1].messages.values())[-1].content


async def test_a_hiccup_after_opening_never_opens_a_second_thread(bot):
    real = Thread.add_user

    async def fails(self, user):
        raise discord.HTTPException(SimpleNamespace(status=500, reason="Oops"), "try later")
    Thread.add_user = fails
    try:
        await notify.to_goals_channel(bot, A, "one")
    finally:
        Thread.add_user = real
    assert any("one" in x for x in channel_texts(bot, A))               # still delivered
    await notify.to_goals_channel(bot, A, "two")
    assert len(home(bot).threads) == 1 and "two" in thread_msgs(bot)[-1].content


async def test_dismiss_clears_the_message_and_is_never_doubled(bot):
    await notify.to_goals_channel(bot, A, "one")
    assert [b.label for b in thread_msgs(bot)[-1].view.children] == ["Dismiss"]
    for label in ("Dismiss", "Skip"):                                   # "Skip": queued before the rename
        await notify.to_goals_channel(bot, 42, "out", [["🔥 Check Back In", "mf:rc:back:1"], [label, "mf:rc:skip:1"]])
        back, dismiss = list(home(bot, 42).messages.values())[-1].view.children
        assert dismiss.label == label and dismiss.style is discord.ButtonStyle.secondary


async def test_pending_messages_are_cancelled_without_a_channel(bot):
    now = bot.clock.now()
    for k in ("sent", "pending"):
        await bot.repos.outbox.enqueue(dedupe_key=k, kind="dm", guild_id=GUILD, payload={}, due=now, now=now)
    item = await bot.repos.outbox.get("sent")
    await bot.repos.outbox.mark_sent(item.id, now, 123)

    async def nowhere(*a):
        raise NoChannelError("no channel")
    bot.publisher.personal_channel = nowhere
    await notify.delete_sent(bot, A, ["sent", "pending"])
    assert (await bot.repos.outbox.get("pending")).status == "cancelled"


async def test_goals_card_stays_in_the_channel_without_a_pin_notice(bot):
    for u in (A, 42):
        e = await bot.repos.enrollments.for_member_week(GUILD, u, W1)
        await bot.publisher.publish_tracker(e.id)

    def notices(u):
        return [m for m in home(bot, u).messages.values() if m.type is discord.MessageType.pins_add]
    assert any(m.pinned for m in home(bot).messages.values())
    assert not notices(A) and notices(42)
    assert not home(bot).threads and MON


@pytest.mark.parametrize(("value", "members", "everyone"), [("[5, 6]", {5, 6}, False), ("true", set(), True),
                                                           ("false", set(), False)])
def test_setting(tmp_path, value, members, everyone):
    cfg = load(tmp_path, value)
    assert cfg.reminder_threads == members and cfg.reminder_threads_all is everyone


def test_bad_setting_is_refused(tmp_path):
    with pytest.raises(config.ConfigError, match="reminder_threads"):
        load(tmp_path, '["Liz"]')


def load(tmp_path, value):
    (tmp_path / ".env").write_text("DISCORD_TOKEN=x\nCONFIG_PATH=config.toml\n", encoding="utf-8")
    (tmp_path / "config.toml").write_text(f"[guild]\nid = 77\n[features]\nreminder_threads = {value}\n",
                                          encoding="utf-8")
    return config.load(tmp_path, environ={})
