"""Introductions as a forum: posts as the member, interests as tags, silent move (fake Discord, no network)."""

import io
from types import SimpleNamespace

import discord
import pytest
from PIL import Image
from test_flows import GUILD, FakeInteraction, ids
from test_intro_flows import BOARD, INTROS, NEW, OTHER, bot, msgs, press, submit_intro  # noqa: F401

from momentum_fleet.domain.intros import INTERESTS, city
from momentum_fleet.render.layout import AVATARS
from momentum_fleet.ui import as_member, intro_forum
from momentum_fleet.ui.router import dispatch

FORUM = 750


def gone():
    return discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), "Unknown")


class Thread:
    def __init__(self, forum, pid, name, tags, shown):
        self.id, self.parent, self.name, self.applied_tags, self.shown = pid, forum, name, list(tags), shown
        self.archived, self.edits, self.deleted = False, [], False

    async def edit(self, **kw):
        assert not self.archived or kw == {"archived": False}
        kw.pop("reason", None)
        self.edits.append(kw)
        for k, v in kw.items():
            setattr(self, k, v)

    async def delete(self, reason=None):
        self.deleted = True
        self.parent.bot.channels.pop(self.id)


class Hook:
    def __init__(self, forum):
        self.id, self.name, self.user, self.token, self.forum = 99, as_member.HOOK_NAME, forum.bot.user, "t", forum
        self.refuse = None

    async def send(self, content, *, username, avatar_url, file, thread_name, wait, applied_tags, allowed_mentions, silent):
        if self.refuse:
            raise self.refuse
        assert wait and silent and not allowed_mentions.everyone and allowed_mentions.users is False     # nobody is pinged
        return self.forum.add(thread_name, applied_tags, content=content, username=username, avatar=avatar_url, file=file)

    async def edit_message(self, mid, *, thread, content, allowed_mentions, attachments=None):
        assert thread.id == mid and not thread.archived
        thread.shown.content = content
        if attachments is not None:
            thread.shown.file = attachments[0]


class Forum:
    type = discord.ChannelType.forum
    mention = f"<#{FORUM}>"

    def __init__(self, bot):  # noqa: F811
        self.id, self.name, self.bot, self.hook, self.posts = FORUM, "introductions", bot, None, []
        self.available_tags = [SimpleNamespace(id=1, name="Newbie")]       # one of the owner's own
        self.allowed = set(intro_forum.NEEDED)

    def permissions_for(self, me):
        return SimpleNamespace(**{n: n in self.allowed for n in intro_forum.NEEDED})

    async def edit(self, *, available_tags, reason=None):
        self.available_tags = [SimpleNamespace(id=n, name=t.name) for n, t in enumerate(available_tags, 1)]
        return self

    async def webhooks(self):
        return [self.hook] if self.hook else []

    async def create_webhook(self, *, name, reason=None):
        self.hook = Hook(self)
        return self.hook

    def add(self, name, tags, **shown):
        pid = 7000 + len(self.posts)
        t = Thread(self, pid, name, tags, SimpleNamespace(id=pid, **shown))
        self.posts.append(t)
        self.bot.channels[pid] = t
        return t.shown

    async def create_thread(self, *, name, content, file, applied_tags, allowed_mentions, silent):
        assert silent
        return SimpleNamespace(message=self.add(name, applied_tags, content=content, username=None, file=file))


@pytest.fixture
async def forum(bot, monkeypatch):  # noqa: F811
    monkeypatch.setattr(as_member, "_hooks", {})
    monkeypatch.setattr(bot, "fetch_channel", _missing)
    f = bot.channels[FORUM] = Forum(bot)
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(buf, "PNG")

    async def cdn(url):
        return buf.getvalue()
    monkeypatch.setattr(bot, "http", SimpleNamespace(get_from_cdn=cdn))
    bot.left = set()

    async def fetch_member(uid):
        if uid in bot.left:
            raise gone()
        return SimpleNamespace(id=uid, display_avatar=SimpleNamespace(url=f"https://cdn.x/avatars/{uid}/a.png?size=1024"))
    bot.guild.fetch_member = fetch_member
    bot.guild.me = SimpleNamespace(id=1)
    for u in (NEW, OTHER):
        AVATARS.pop(u, None)
    return f


async def _missing(cid):
    raise gone()


async def use_forum(bot):  # noqa: F811
    s = await bot.repos.guilds.get(GUILD)
    s.channels["introductions"] = FORUM
    await bot.repos.guilds.save(s, bot.clock.now())


async def pick(bot, *keys, user=NEW, loves=""):  # noqa: F811
    i = FakeInteraction(f"mf:in:intm:{user}", user=user, modal=True, fields={"loves": loves})
    i.data["components"].append({"type": 18, "component": {"type": 3, "custom_id": "interests", "values": list(keys)}})
    i.user.display_name = "x"
    assert await dispatch(bot, i)
    return i


def test_interests_fit_discords_limits():
    assert len(INTERESTS) <= 20 and all(len(name) <= 20 for _, name in INTERESTS.values())
    assert city("Toronto, Canada, 29") == "Toronto" and city("29") == "" and city("") == "" and city(" , Spain") == "Spain"


async def test_new_member_gets_a_post_in_the_forum(bot, forum):  # noqa: F811
    await use_forum(bot)
    await submit_intro(bot)
    (post,) = forum.posts
    assert post.name == "🇺🇸 Liz G!! · Houston" and post.shown.username == "Liz G!!"
    assert "size=512" in post.shown.avatar and post.shown.file.filename == "picture.jpg"
    assert post.shown.content.startswith("🎯 **Main goal:** Gym and reading.") and "<#900>" in post.shown.content
    (welcome,) = msgs(bot, BOARD)
    assert f"/{GUILD}/{post.id}/{post.id}" in welcome.content              # the welcome links to their post
    assert msgs(bot, INTROS) == []
    card = msgs(bot, 900)[0]
    assert f"mf:in:ed:{NEW}" in ids(card.view)                             # they edit from their own channel


async def test_interests_are_tags_and_show_on_the_card(bot, forum):  # noqa: F811
    await use_forum(bot)
    await intro_forum.ensure_tags(forum)
    assert len(forum.available_tags) == 1 + len(INTERESTS) and forum.available_tags[0].name == "Newbie"
    await submit_intro(bot)
    (post,) = forum.posts
    post.applied_tags, post.archived = [forum.available_tags[0]], True      # the owner's tag; and a quiet, closed post
    i = await press(bot, f"mf:in:int:{NEW}")
    select = i.response.calls[0][1]["modal"].children[0].component
    assert select.max_values == 5 and select.min_values == 0 and len(select.options) == len(INTERESTS)
    i = await pick(bot, "pets", "music", "nonsense", loves="my dog  Max\n@everyone")
    assert "updated" in i.last()
    assert [t.name for t in post.applied_tags] == ["Music", "Pets", "Newbie"]
    assert "✨ **Into:** 🐾 Pets, 🎵 Music" in post.shown.content and "my dog Max @everyone" in post.shown.content
    assert "🐾 Pets" in msgs(bot, 900)[0].embed.description
    modal = (await press(bot, f"mf:in:int:{NEW}")).response.calls[0][1]["modal"]
    assert {o.value for o in modal.children[0].component.options if o.default} == {"pets", "music"}
    i = await press(bot, f"mf:in:int:{NEW}", user=OTHER)
    assert "Only the member" in i.last()
    await pick(bot)                                                        # all optional: empty again
    assert [t.name for t in post.applied_tags] == ["Newbie"] and "Into" not in post.shown.content


async def test_a_post_is_only_edited_when_it_changes(bot, forum, monkeypatch):  # noqa: F811
    from momentum_fleet.ui.monthly_ui import refresh_intro
    await use_forum(bot)
    await submit_intro(bot)
    (post,) = forum.posts
    first = post.shown.file
    post.shown.content = "as posted"
    await refresh_intro(bot, GUILD, NEW)
    assert post.shown.content == "as posted" and post.edits == []          # a check-in or goal change doesn't touch it
    await bot.repos.members.set_picture(GUILD, NEW, "https://cdn.x/avatars/9/mine.png?size=256", bot.clock.now())
    await refresh_intro(bot, GUILD, NEW)
    assert post.shown.file is not first and post.shown.content != "as posted"

    async def offline(uid):
        raise discord.HTTPException(SimpleNamespace(status=500, reason="x"), "down")
    await bot.repos.members.set_picture(GUILD, NEW, None, bot.clock.now())
    bot.guild.fetch_member = offline
    mine = post.shown.file
    await pick(bot, "art")
    assert post.shown.file is mine                                         # picture unknown right now: it stays


async def test_without_a_picture_or_webhook(bot, forum):  # noqa: F811
    await use_forum(bot)
    AVATARS[NEW] = "https://cdn.discordapp.com/embed/avatars/3.png"
    (await forum.create_webhook(name=as_member.HOOK_NAME)).refuse = discord.HTTPException(
        SimpleNamespace(status=400, reason="Bad"), "username")
    await submit_intro(bot)
    (post,) = forum.posts
    assert post.shown.username is None and post.shown.file.filename == "momentum-crew.png"     # the bot posts, our boat


async def test_moving_everyone(bot, forum):  # noqa: F811
    await submit_intro(bot)
    await submit_intro(bot, OTHER, "Ana", display="Ana")
    await submit_intro(bot, 63, "Gone", display="Gone")
    bot.left.add(63)
    old = len(msgs(bot, INTROS))
    assert await intro_forum.move(bot, forum, only=OTHER) == (1, [])
    assert [p.shown.username for p in forum.posts] == ["Ana"]
    assert await intro_forum.move(bot, forum) == (1, [])                   # the rest; who left is skipped
    assert await intro_forum.move(bot, forum) == (0, [])                   # safe to run again
    assert [p.shown.username for p in forum.posts] == ["Ana", "Liz G!!"] and len(msgs(bot, INTROS)) == old
    assert len(msgs(bot, BOARD)) == 3                                      # no new welcomes


async def test_deleting_my_data_removes_the_post(bot, forum):  # noqa: F811
    from momentum_fleet.ui.intro_ui import delete_cards
    await use_forum(bot)
    await submit_intro(bot)
    (post,) = forum.posts
    await delete_cards(bot, await bot.repos.intros.get(GUILD, NEW))
    assert post.deleted


async def test_the_admin_command(bot, forum):  # noqa: F811
    await submit_intro(bot)
    cmd = next(g for g in bot.tree.get_commands(guild=bot.guild_obj) if g.name == "admin").get_command("intro-forum")
    i = FakeInteraction(user=NEW)
    i.guild, i.guild_id = bot.guild, GUILD
    forum.allowed.discard("manage_threads")
    await cmd.callback(i, forum, False)
    assert "Manage Posts" in i.last() and not forum.posts
    forum.allowed.add("manage_threads")
    i = FakeInteraction(user=NEW)
    i.guild, i.guild_id = bot.guild, GUILD
    await cmd.callback(i, forum, True)
    assert len(forum.posts) == 1 and (await bot.repos.guilds.get(GUILD)).channel("introductions") == INTROS
    i = FakeInteraction(user=NEW)
    i.guild, i.guild_id = bot.guild, GUILD
    await cmd.callback(i, forum, False)
    assert (await bot.repos.guilds.get(GUILD)).channel("introductions") == FORUM and len(forum.posts) == 1
