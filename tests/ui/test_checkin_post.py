"""One post per check-in, with the member's own name and picture (owner 2026-12-20)."""

import dataclasses
from datetime import timedelta
from types import SimpleNamespace

import discord
import pytest
from test_flows import GUILD, MON_9PM, PERSONAL, USER, FakeChannel, bot, enroll_via_ui, ids, press  # noqa: F401

from momentum_fleet.render import layout
from momentum_fleet.ui import as_member


def error(kind, status):
    return kind(SimpleNamespace(status=status, reason="no"), "no")


class Hook:
    def __init__(self, channel, name):
        self.id, self.channel, self.name, self.user, self.token = 9000 + len(channel.hooks), channel, name, None, "t"
        self.refuse, self.gone, self.avatar = False, False, None

    async def edit(self, *, avatar, reason=None):
        if self.gone:
            raise error(discord.NotFound, 404)
        if self.refuse:
            raise error(discord.HTTPException, 400)
        self.image = avatar
        url = f"https://cdn/avatars/{self.id}/{len(avatar)}.png" if avatar else None
        self.avatar = SimpleNamespace(replace=lambda size: SimpleNamespace(url=url)) if avatar else None
        return self

    async def send(self, content, *, username, avatar_url, wait, **kw):
        if self.gone:
            raise error(discord.NotFound, 404)
        if self.refuse:
            raise error(discord.HTTPException, 400)
        m = await FakeChannel.send(self.channel, content, **kw)
        m.username, m.avatar_url, real = username, avatar_url, m.edit

        async def not_yours(**_kw):
            raise error(discord.Forbidden, 403)
        m.edit, m.delete, m.by_hook = not_yours, not_yours, real      # like Discord: only the webhook may change it
        return m

    async def edit_message(self, mid, **kw):
        if mid not in self.channel.messages:
            raise error(discord.NotFound, 404)
        await self.channel.messages[mid].by_hook(**kw)

    async def delete_message(self, mid):
        self.channel.messages.pop(mid)


class HookChannel(FakeChannel):
    def __init__(self, cid, name, allowed=True):
        super().__init__(cid, name)
        self.allowed, self.hooks = allowed, []

    async def webhooks(self):
        if not self.allowed:
            raise error(discord.Forbidden, 403)
        return [h for h in self.hooks if not h.gone]

    async def create_webhook(self, *, name, reason=None):
        self.hooks.append(Hook(self, name))
        return self.hooks[-1]


@pytest.fixture
def named(bot, monkeypatch):  # noqa: F811
    monkeypatch.setitem(layout.NAMES, USER, "Ana")
    monkeypatch.setitem(layout.AVATARS, USER, "https://cdn/ana.png")
    monkeypatch.setattr(as_member, "_hooks", {})
    bot.cfg = dataclasses.replace(bot.cfg, checkins_as_member=True)
    bot.channels[PERSONAL] = HookChannel(PERSONAL, "ana-goals")
    return bot


async def enroll(bot):  # noqa: F811
    eid = await enroll_via_ui(bot)
    async with bot.db.transaction():
        await bot.db.execute("UPDATE enrollment SET mode = 'honor' WHERE id = ?", (eid,))
    return eid


async def check_in(bot, eid, day, n=0):  # noqa: F811
    bot.clock.set(MON_9PM + timedelta(days=n))
    await press(bot, f"mf:ci:open:{eid}:{day}", ephemeral=False)
    await press(bot, f"mf:ci:zeroc:{eid}:{day}")
    i = await press(bot, f"mf:ci:pub:{eid}:{day}")
    return i.last()


def posts(bot):  # noqa: F811
    return list(bot.channels[PERSONAL].messages.values())


async def test_one_post_by_the_bot_and_only_the_newest_stays(bot):  # noqa: F811
    eid = await enroll(bot)
    assert "published" in await check_in(bot, eid, "2027-01-04")
    (first,) = posts(bot)                                             # the Sunday card is gone: one post, not two
    assert first.content.startswith(f"✅ <@{USER}> · On time") and first.embed and first.pinned and not first.silent
    await check_in(bot, eid, "2027-01-05", 1)
    (new,) = posts(bot)
    assert new is not first and new.embed and new.pinned and f"mf:trk:upd:{eid}" in ids(new.view)
    monday, tuesday = await bot.repos.checkins.reports(eid)           # both days are still saved
    assert monday.receipt_message_id is None and tuesday.receipt_message_id == new.id
    text = await check_in(bot, eid, "2027-01-04", 1)                  # correcting Monday: no new post, card updated
    assert "Correction saved" in text and str(new.id) in text
    assert posts(bot) == [new] and "corrected" not in new.content and new.edits


async def test_posted_with_the_members_name_and_picture(named):
    eid = await enroll(named)
    (card,) = posts(named)                                            # the new week's goals card, before any check-in
    assert (card.username, card.avatar_url) == ("Ana", "https://cdn/ana.png") and not card.content
    assert card.pinned and card.embed and f"mf:trk:upd:{eid}" in ids(card.view)
    await check_in(named, eid, "2027-01-04")
    (first,) = posts(named)
    assert (first.username, first.avatar_url) == ("Ana", "https://cdn/ana.png")
    assert first.content.startswith("✅ On time · ") and "Ana" not in first.content     # the name is on top already
    badge, goals = first.embeds                                       # big picture on top, goals at full width below
    assert badge.thumbnail.url == "https://cdn/ana.png" and goals.thumbnail.url is None
    assert await named.publisher.refresh_tracker(eid) and first.pinned
    assert "Correction saved" in await check_in(named, eid, "2027-01-04")
    assert posts(named) == [first] and first.content.endswith("✏️ corrected") and "Ana" not in first.content
    await check_in(named, eid, "2027-01-05", 1)
    (new,) = posts(named)
    assert new is not first and new.username == "Ana" and new.embed and new.pinned
    assert len(named.channels[PERSONAL].hooks) == 1                   # one webhook, reused


@pytest.mark.parametrize("case", ["no permission", "name refused", "name unknown", "switched off"])
async def test_the_bot_posts_when_it_cannot_use_their_name(named, monkeypatch, case):
    ch = named.channels[PERSONAL]
    if case == "no permission":
        ch.allowed = False
    elif case == "name refused":
        (await ch.create_webhook(name=as_member.HOOK_NAME)).refuse = True
    elif case == "name unknown":
        monkeypatch.delitem(layout.NAMES, USER)
    else:
        named.cfg = dataclasses.replace(named.cfg, checkins_as_member=False)
    eid = await enroll(named)
    assert "published" in await check_in(named, eid, "2027-01-04")
    (post,) = posts(named)
    who = f"<@{USER}>" if case == "name unknown" else "**Ana**"
    assert post.content.startswith(f"✅ {who} · On time") and post.embed and post.pinned


async def test_a_deleted_webhook_is_replaced(named):
    eid = await enroll(named)
    await check_in(named, eid, "2027-01-04")
    named.channels[PERSONAL].hooks[0].gone = True
    assert "published" in await check_in(named, eid, "2027-01-05", 1)
    assert len(named.channels[PERSONAL].hooks) == 2 and posts(named)[-1].username == "Ana"


async def test_after_losing_permission_the_next_check_in_still_works(named):
    eid = await enroll(named)
    await check_in(named, eid, "2027-01-04")
    named.channels[PERSONAL].allowed = False
    as_member._hooks.clear()                                          # as after a restart
    assert not await named.publisher.refresh_tracker(eid)             # can't edit it, and nothing breaks
    assert "published" in await check_in(named, eid, "2027-01-05", 1)
    old, new = posts(named)
    assert new.content.startswith("✅ **Ana**") and new.pinned and not old.pinned
    assert (await named.repos.messages.get(GUILD, "tracker", str(eid)))[1] == new.id
