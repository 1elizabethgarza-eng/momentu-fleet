"""🖼️ My picture: a picture just for this server, under 🎨 My look (owner 2026-12-20)."""

import io
from types import SimpleNamespace

from PIL import Image
from test_checkin_post import HookChannel, enroll, named  # noqa: F401
from test_flows import GUILD, OTHER, PERSONAL, USER, FakeInteraction, bot, ids, press  # noqa: F401

from momentum_fleet.render import layout
from momentum_fleet.ui import names, podcast_ui
from momentum_fleet.ui.router import dispatch


def photo(size=(1200, 800)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, "orange").save(out, "PNG")
    return out.getvalue()


async def upload(b, data, monkeypatch):
    async def fetch(interaction, att):
        return data
    monkeypatch.setattr(podcast_ui, "fetch_attachment", fetch)
    i = FakeInteraction("mf:pic:up", modal=True, fields={})
    i.data["components"] = [{"type": 18, "component": {"type": 19, "custom_id": "photo", "values": ["7"]}}]
    i.data["resolved"] = {"attachments": {"7": {"id": "7", "filename": "a.png", "size": len(data)}}}
    assert await dispatch(b, i)
    return i


def card(b):
    return list(b.channels[PERSONAL].messages.values())[0]


async def test_upload_shows_on_the_card_and_remove_goes_back(named, monkeypatch):  # noqa: F811
    eid = await enroll(named)
    i = await press(named, f"mf:trk:color:{eid}", user=OTHER, ephemeral=False)
    assert "belongs to another member" in i.last()
    i = await press(named, f"mf:trk:color:{eid}", ephemeral=False)
    assert "mf:pic:open" in ids(i.view())
    i = await press(named, "mf:pic:open")
    assert ids(i.view()) == ["mf:pic:add"] and "Discord picture doesn't change" in i.last()      # nothing to remove yet
    i = await press(named, "mf:pic:add")
    assert i.response.calls[0][1]["modal"].custom_id == "mf:pic:up"

    i = await upload(named, photo(), monkeypatch)
    assert "saved" in i.last()
    (hook,) = named.channels[PERSONAL].hooks
    with Image.open(io.BytesIO(hook.image)) as im:
        assert im.size == (512, 512) and im.format == "JPEG"
    url = await named.repos.members.picture(GUILD, USER)
    assert url and layout.AVATARS[USER] == url and card(named).embeds[0].thumbnail.url == url

    # the regular look-up of names and pictures keeps it, also after a restart
    async def fetch_member(uid):
        return SimpleNamespace(display_name="Ana", display_avatar=SimpleNamespace(
            replace=lambda size: SimpleNamespace(url="https://cdn/discord.png")))
    named.get_guild = lambda gid: SimpleNamespace(fetch_member=fetch_member, icon=None)
    monkeypatch.setattr(names, "_checked", {})
    layout.AVATARS.pop(USER)
    await names.refresh_names(named, named.clock.now())
    assert layout.AVATARS[USER] == url

    i = await press(named, "mf:pic:open")
    assert ids(i.view()) == ["mf:pic:add", "mf:pic:del"]
    i = FakeInteraction("mf:pic:del")
    i.user.display_avatar = (await fetch_member(USER)).display_avatar
    assert await dispatch(named, i)
    assert await named.repos.members.picture(GUILD, USER) is None and hook.avatar is None
    assert card(named).embeds[0].thumbnail.url == "https://cdn/discord.png"


async def test_a_bad_photo_or_no_permission_changes_nothing(named, monkeypatch):  # noqa: F811
    await enroll(named)
    assert "couldn't use that photo" in (await upload(named, b"nope", monkeypatch)).last()
    named.channels[PERSONAL].hooks[0].refuse = True
    assert "Nothing changed" in (await upload(named, photo(), monkeypatch)).last()
    assert await named.repos.members.picture(GUILD, USER) is None
    assert layout.AVATARS[USER] == "https://cdn/ana.png"


async def test_deleted_webhook_is_replaced(named, monkeypatch):  # noqa: F811
    await enroll(named)
    named.channels[PERSONAL].hooks[0].gone = True
    assert "saved" in (await upload(named, photo(), monkeypatch)).last()
    assert len(named.channels[PERSONAL].hooks) == 2


async def test_category_button_is_short(named):  # noqa: F811
    await press(named, "mf:su:open", ephemeral=False)
    i = await press(named, "mf:su:fresh")
    (b,) = [x for x in i.view().children if x.custom_id == "mf:su:grp"]
    assert (str(b.emoji), b.label) == ("➕", "Category")
