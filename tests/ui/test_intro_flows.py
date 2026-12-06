"""New-member introductions: Get Started → intro → own channel, cards, welcome, edit (fake Discord, no network)."""

from types import SimpleNamespace

import discord
import pytest
from test_buddy_flows import ALERT, SUN_9AM, A, MentionChannel, make_bot
from test_flows import GUILD, FakeInteraction, ids

from momentum_fleet.domain.intros import channel_slug, unique_name
from momentum_fleet.texts import intros as txt
from momentum_fleet.ui.router import dispatch

NEW, OTHER = 60, 61
BOARD, INTROS, CATEGORY = 710, 720, 730


class FakeGuild:
    def __init__(self, bot):
        self.bot, self.forbid, self.created = bot, False, []
        self.category = SimpleNamespace(id=CATEGORY, name="My Goals")

    @property
    def channels(self):
        return list(self.bot.channels.values())

    def get_channel(self, cid):
        return self.category if cid == CATEGORY else self.bot.channels.get(cid)

    async def create_text_channel(self, name, *, category=None, topic=None, reason=None):
        if self.forbid:
            raise discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Missing Permissions")
        assert category is self.category
        ch = MentionChannel(900 + len(self.created), name)
        self.bot.channels[ch.id] = ch
        self.created.append(ch)
        return ch


@pytest.fixture
async def bot(tmp_path):
    b = await make_bot(tmp_path, users=())
    s = await b.repos.guilds.get(GUILD)
    s.channels.update(main_board=BOARD, introductions=INTROS, my_goals_category=CATEGORY)
    await b.repos.guilds.save(s, SUN_9AM)
    for cid, name in ((BOARD, "main-board"), (INTROS, "introductions")):
        b.channels[cid] = MentionChannel(cid, name)
    b.channels[ALERT] = MentionChannel(ALERT, "alerts")
    b.guild = FakeGuild(b)
    b.get_guild = lambda _gid: b.guild
    yield b
    await b.db.close()


async def press(bot, custom_id, user=NEW, name="Liz", **kw):
    i = FakeInteraction(custom_id, user=user, **kw)
    i.user.display_name = name
    assert await dispatch(bot, i)
    return i


async def submit_intro(bot, user=NEW, name="Liz G!!", display="lizzy_2024"):
    return await press(bot, "mf:in:new", user=user, name=display, modal=True,
                       fields={"name": name, "about": "Mom of two  from Texas.", "work": "Gym and reading."})


def msgs(bot, cid):
    return list(bot.channels[cid].messages.values())


def test_channel_names():
    assert channel_slug("Liz Goals!!") == "liz-goals"
    assert channel_slug("  María  José / Fit ") == "maría-josé-fit"
    assert channel_slug("!!!", fallback="liz") == "liz" and channel_slug("") == "my-goals"
    assert unique_name("liz-goals", ["general", "liz-goals", "liz-goals-2"]) == "liz-goals-3"
    assert unique_name("liz-goals", ["general"]) == "liz-goals"


async def test_new_member_intro_creates_channel_cards_and_welcome(bot):
    i = await press(bot, "mf:gs:open")
    kind, kw = i.response.calls[0]
    assert kind == "modal" and kw["modal"].custom_id == "mf:in:new"
    assert [f.custom_id for f in kw["modal"].children] == ["name", "about", "work"]
    assert kw["modal"].children[0].default == "Liz"                 # pre-filled with their Discord name
    assert kw["modal"].children[0].placeholder == txt.NAME_PLACEHOLDER

    i = await submit_intro(bot)
    (ch,) = bot.guild.created
    assert ch.name == "liz-g"
    assert (await bot.repos.members.get(GUILD, NEW)).personal_channel_id == ch.id
    assert "Your channel" in i.last() and ids(i.followups[-1]["view"]) == ["mf:gs:open"]

    (card,) = msgs(bot, ch.id)
    assert card.pinned and card.embed.title == "👋 Meet Liz G!!" and ids(card.view) == [f"mf:in:ed:{NEW}"]
    assert "Mom of two from Texas." in card.embed.description and f"<#{ch.id}>" in card.embed.description
    assert card.allowed_mentions.users is False and not card.allowed_mentions.everyone    # name shows, no ping
    (copy,) = msgs(bot, INTROS)
    assert copy.embed.description == card.embed.description and not copy.pinned
    (welcome,) = msgs(bot, BOARD)
    assert f"Welcome to Momentum Fleet, <@{NEW}>" in welcome.content and copy.jump_url in welcome.content
    assert [u.id for u in welcome.allowed_mentions.users] == [NEW]
    assert any("New member" in m.content and f"<#{ch.id}>" in m.content for m in msgs(bot, ALERT))

    i = await press(bot, "mf:gs:open")                               # Continue → the usual time zone step
    assert i.response.calls[0][1]["modal"].custom_id == "mf:gs:tz"


async def test_same_name_gets_a_number_and_empty_name_uses_display_name(bot):
    await submit_intro(bot, NEW, "liz goals")
    await submit_intro(bot, OTHER, "Liz-Goals", display="Liz B")
    await submit_intro(bot, 62, "", display="Sam Rivera")
    assert [c.name for c in bot.guild.created] == ["liz-goals", "liz-goals-2", "sam-rivera"]


async def test_only_the_member_can_edit_and_both_cards_update(bot):
    await submit_intro(bot)
    i = await press(bot, f"mf:in:ed:{NEW}", user=OTHER)
    assert i.last() == txt.NOT_YOURS
    i = await press(bot, f"mf:in:ed:{NEW}")
    modal = i.response.calls[0][1]["modal"]
    assert modal.custom_id == f"mf:in:edm:{NEW}" and [f.custom_id for f in modal.children] == ["about", "work"]
    assert modal.children[0].default == "Mom of two from Texas."
    i = await press(bot, f"mf:in:edm:{NEW}", modal=True, fields={"about": "Mom of two.", "work": "Running a 10K."})
    assert i.last() == txt.EDIT_SAVED
    card = msgs(bot, bot.guild.created[0].id)[0]
    copy = msgs(bot, INTROS)[0]
    assert "Running a 10K." in card.embed.description and "Running a 10K." in copy.embed.description
    assert card.embed.title == copy.embed.title == "👋 Meet Liz G!!"     # keeps the chosen name
    assert len(msgs(bot, BOARD)) == 1                                # editing never re-welcomes


async def test_channel_creation_fails_then_retry_keeps_the_intro(bot):
    bot.guild.forbid = True
    i = await submit_intro(bot)
    assert i.last() == txt.CHANNEL_FAILED and not bot.guild.created
    assert any("couldn't create their channel" in m.content for m in msgs(bot, ALERT))
    assert msgs(bot, INTROS) == [] and msgs(bot, BOARD) == []
    i = await press(bot, "mf:gs:open")                               # intro saved: no retyping
    assert txt.CREATE_RETRY in i.last() and ids(i.view()) == ["mf:in:mk"]
    bot.guild.forbid = False
    await press(bot, "mf:in:mk")
    assert [c.name for c in bot.guild.created] == ["liz-g"]
    assert len(msgs(bot, INTROS)) == 1 and len(msgs(bot, BOARD)) == 1


async def test_existing_member_skips_intro_and_can_add_one_without_welcome(bot):
    await bot.repos.db.execute_rowcount("DELETE FROM member_prefs_history WHERE user_id = ?", (A,))
    i = await press(bot, "mf:gs:open", user=A)                       # A already has a channel
    assert i.response.calls[0][1]["modal"].custom_id == "mf:gs:tz"
    await press(bot, "mf:in:add", user=A, modal=True, fields={"about": "Founder.", "work": "Everything."})
    card = msgs(bot, 500 + A)[-1]
    assert card.pinned and card.embed.title == "👋 Meet Liz"
    assert len(msgs(bot, INTROS)) == 1 and msgs(bot, BOARD) == [] and not bot.guild.created


async def test_data_deletion_removes_intro_and_cards(bot):
    await submit_intro(bot)
    ch = bot.guild.created[0].id
    data = await bot.privacy_svc.export(NEW, SUN_9AM)
    assert data["introduction"][0]["working_on"] == "Gym and reading."
    rid = await bot.privacy_svc.request_deletion(NEW, SUN_9AM)
    await press(bot, f"mf:dr:ok:{rid}:delete", user=1)
    assert await bot.repos.intros.get(GUILD, NEW) is None
    assert msgs(bot, INTROS) == [] and msgs(bot, ch) == []
    assert len(msgs(bot, BOARD)) == 1                                # the welcome post stays
