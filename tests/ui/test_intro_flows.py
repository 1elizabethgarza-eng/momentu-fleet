"""New-member introductions: Get Started → intro → own channel, cards, welcome, edit (fake Discord, no network)."""

from types import SimpleNamespace

import discord
import pytest
from test_buddy_flows import ALERT, SUN_9AM, A, MentionChannel, make_bot
from test_flows import GUILD, FakeInteraction, ids

from momentum_fleet.domain.intros import FALLBACK_EMOJI, channel_slug, unique_name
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


FIELDS = {"where": "Houston,  Texas, 38", "goal": "Gym and reading.", "extra": "Mom of two."}


async def press_form(bot, custom_id, *, user=NEW, display="Liz", hopes=("accountability", "friends"), **fields):
    i = FakeInteraction(custom_id, user=user, modal=True, fields={**FIELDS, **fields})
    i.data["components"].append({"type": 18, "component": {"type": 3, "custom_id": "hopes", "values": list(hopes)}})
    i.user.display_name = display
    assert await dispatch(bot, i)
    return i


async def submit_intro(bot, user=NEW, name="Liz G!!", display="lizzy_2024", **fields):
    return await press_form(bot, "mf:in:new", user=user, display=display, name=name, **fields)


def field_ids(modal):
    return [getattr(f, "custom_id", None) or f.component.custom_id for f in modal.children]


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
    assert field_ids(kw["modal"]) == ["name", "where", "goal", "hopes", "extra"]
    assert [f.required for f in kw["modal"].children if hasattr(f, "required")] == [True, False, False, False]
    assert [o.value for o in kw["modal"].children[3].component.options] == [
        "accountability", "consistency", "motivation", "friends", "back_on_track"]
    assert kw["modal"].children[0].default == "Liz"                 # pre-filled with their Discord name
    assert kw["modal"].children[0].placeholder == txt.NAME_PLACEHOLDER

    i = await submit_intro(bot)
    (ch,) = bot.guild.created
    assert ch.name == "liz-g"
    assert (await bot.repos.members.get(GUILD, NEW)).personal_channel_id == ch.id
    assert "Your channel" in i.last() and ids(i.followups[-1]["view"]) == ["mf:gs:open"]

    card, nudge = msgs(bot, ch.id)
    assert ids(nudge.view) == ["mf:su:open"] and not nudge.content and not nudge.pinned   # ⚓ Set My Goals
    assert ids(card.view) == [f"mf:in:ed:{NEW}", f"mf:mo:list:{NEW}", f"mf:rg:list:{NEW}",
                              f"mf:em:open:{NEW}", f"mf:in:int:{NEW}"]   # ✏️, 🎯, 🏁, 😀 My Emoji, ❤️ My interests
    assert card.pinned and card.embed.title == "🇺🇸 Meet Liz G!!"
    assert card.embed.description.splitlines() == [
        "📍 **From:** Houston, Texas, 38", "🎯 **Main goal:** Gym and reading.",
        "🙌 **Here for:** 🤝 Accountability, 💬 Making friends", "💬 **More about me:** Mom of two.",
        f"🏠 **Goals channel:** <#{ch.id}>"]
    assert card.allowed_mentions.users is False and not card.allowed_mentions.everyone    # name shows, no ping
    (copy,) = msgs(bot, INTROS)
    assert copy.embed.description == card.embed.description and not copy.pinned
    (welcome,) = msgs(bot, BOARD)
    assert "**Welcome to Momentum Crew, Liz G!!!**" in welcome.content and copy.jump_url in welcome.content
    # Names, never tags: a tag shows as "@unknown-user" to anyone whose app hasn't loaded them (owner 2026-12-20).
    assert not any("<@" in (m.content or "") for c in (ch.id, INTROS, BOARD, ALERT) for m in msgs(bot, c))
    assert not card.content and not copy.content
    assert any("New member" in m.content and f"<#{ch.id}>" in m.content for m in msgs(bot, ALERT))

    i = await press(bot, "mf:gs:open")                               # Continue → the time zone pick list
    assert ids(i.view()) == ["mf:gs:tzs", "mf:gs:other"]


async def test_same_name_gets_a_number_and_name_is_required(bot):
    await submit_intro(bot, NEW, "liz goals")
    await submit_intro(bot, OTHER, "Liz-Goals", display="Liz B")
    i = await submit_intro(bot, 62, "  ", display="Sam Rivera")
    assert "tell us your name" in i.last()
    assert [c.name for c in bot.guild.created] == ["liz-goals", "liz-goals-2"]


async def test_optional_fields_can_be_skipped_and_header_falls_back_to_an_emoji(bot):
    await submit_intro(bot, name="Sam", where="", goal="", extra="", hopes=())
    card = msgs(bot, bot.guild.created[0].id)[0]
    assert card.embed.title in {f"{e} Meet Sam" for e in FALLBACK_EMOJI}
    assert card.embed.description == f"🏠 **Goals channel:** <#{bot.guild.created[0].id}>"


async def test_only_the_member_can_edit_and_both_cards_update(bot):
    await submit_intro(bot)
    i = await press(bot, f"mf:in:ed:{NEW}", user=OTHER)
    assert i.last() == txt.NOT_YOURS
    i = await press(bot, f"mf:in:ed:{NEW}")
    modal = i.response.calls[0][1]["modal"]
    assert modal.custom_id == f"mf:in:edm:{NEW}" and field_ids(modal) == ["name", "where", "goal", "hopes", "extra"]
    assert modal.children[0].default == "Liz G!!" and modal.children[1].default == "Houston, Texas, 38"
    assert [o.default for o in modal.children[3].component.options] == [True, False, False, True, False]
    i = await press_form(bot, f"mf:in:edm:{NEW}", name="Liz G!!", where="Monterrey, México", goal="Running a 10K.")
    assert i.last() == txt.EDIT_SAVED
    card = msgs(bot, bot.guild.created[0].id)[0]
    copy = msgs(bot, INTROS)[0]
    assert "Running a 10K." in card.embed.description and "Running a 10K." in copy.embed.description
    assert card.embed.title == copy.embed.title == "🇲🇽 Meet Liz G!!"     # new country, new flag
    assert bot.guild.created[0].name == "liz-g"                       # the channel keeps its name
    assert len(msgs(bot, BOARD)) == 1                                # editing never re-welcomes


async def test_replaced_channel_gets_a_fresh_pinned_card_on_edit(bot):
    await submit_intro(bot)
    old = bot.guild.created[0]
    del bot.channels[old.id]                                          # member deleted their channel
    new = MentionChannel(990, "liz-new")
    bot.channels[new.id] = new
    await bot.repos.members.bind_channel(GUILD, NEW, new.id, SUN_9AM)  # /admin bind-member
    await press_form(bot, f"mf:in:edm:{NEW}", name="Liz G!!")
    (card,) = msgs(bot, new.id)
    assert card.pinned and card.embed.title == "🇺🇸 Meet Liz G!!" and f"<#{new.id}>" in card.embed.description
    assert len(msgs(bot, INTROS)) == 1 and len(msgs(bot, BOARD)) == 1   # no duplicate intro, no re-welcome
    await press_form(bot, f"mf:in:edm:{NEW}", name="Liz G!!")
    assert len(msgs(bot, new.id)) == 1                                # only once


async def test_deleted_introductions_card_is_posted_again_on_edit(bot):
    await submit_intro(bot)
    intros = bot.channels[INTROS]
    intros.messages.clear()                                           # someone deleted the card in #introductions

    class Gone:
        async def edit(self, **_kw):
            raise discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), "Unknown Message")

    intros.get_partial_message = lambda mid: intros.messages.get(mid) or Gone()
    await press_form(bot, f"mf:in:edm:{NEW}", name="Liz G!!", goal="Balance.")
    (copy,) = msgs(bot, INTROS)
    assert "Balance." in copy.embed.description and len(msgs(bot, BOARD)) == 1    # back, no re-welcome
    assert len(msgs(bot, bot.guild.created[0].id)) == 2                  # card + Set My Goals, not duplicated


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
    assert ids(i.view()) == ["mf:gs:tzs", "mf:gs:other"]
    await press_form(bot, "mf:in:add", user=A, name="Liz", where="Chicago, USA", goal="Everything.")
    card = msgs(bot, 500 + A)[-1]
    assert card.pinned and card.embed.title == "🇺🇸 Meet Liz"
    assert len(msgs(bot, INTROS)) == 1 and msgs(bot, BOARD) == [] and not bot.guild.created


async def test_data_deletion_removes_intro_and_cards(bot):
    await submit_intro(bot)
    ch = bot.guild.created[0].id
    data = await bot.privacy_svc.export(NEW, SUN_9AM)
    assert data["introduction"][0]["main_goal"] == "Gym and reading."
    assert data["introduction"][0]["hopes"] == "accountability,friends"
    rid = await bot.privacy_svc.request_deletion(NEW, SUN_9AM)
    await press(bot, f"mf:dr:ok:{rid}:delete", user=1)
    assert await bot.repos.intros.get(GUILD, NEW) is None
    assert msgs(bot, INTROS) == [] and msgs(bot, ch) == []
    assert len(msgs(bot, BOARD)) == 1                                # the welcome post stays


async def test_set_my_goals_button_goes_away_once_goals_are_set(bot):
    from momentum_fleet.ui.intro_ui import GOALS_NUDGE, delete_goals_nudge
    await submit_intro(bot)
    ch = bot.guild.created[0].id
    assert len(msgs(bot, ch)) == 2 and await bot.repos.messages.get(GUILD, GOALS_NUDGE, str(NEW))
    await delete_goals_nudge(bot, GUILD, NEW)       # what publish_tracker does when their first card is posted
    (card,) = msgs(bot, ch)
    assert card.pinned and await bot.repos.messages.get(GUILD, GOALS_NUDGE, str(NEW)) is None
    await delete_goals_nudge(bot, GUILD, NEW)       # nothing left: no error


async def test_my_intro_button_shows_the_card_privately(bot):
    from momentum_fleet.ui.publisher import tracker_view
    assert f"mf:in:show:{NEW}" in ids(tracker_view(1, 0, 1, intro_user=NEW))      # 🪪 My intro, next to 🎨 Color
    i = await press(bot, f"mf:in:show:{NEW}", user=NEW)
    assert txt.NO_INTRO_YET in i.last()
    await submit_intro(bot)
    i = await press(bot, f"mf:in:show:{NEW}", user=NEW)
    kind, kw = i.response.calls[0]
    assert kind == "send" and kw["ephemeral"] and kw["embed"].title == "🇺🇸 Meet Liz G!!"
    assert ids(kw["view"]) == [f"mf:in:ed:{NEW}", f"mf:mo:list:{NEW}", f"mf:rg:list:{NEW}", f"mf:em:open:{NEW}",
                               f"mf:in:int:{NEW}"]
    i = await press(bot, f"mf:in:show:{NEW}", user=A)                              # someone else: read only
    kind, kw = i.response.calls[0]
    assert kw["ephemeral"] and kw["embed"].title == "🇺🇸 Meet Liz G!!" and kw.get("view") is None
