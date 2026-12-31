"""📷 Optional photos on quick goals: hidden from the card, open to anyone curious (owner 2026-12-20)."""

import io
from datetime import timedelta

import pytest
from PIL import Image
from test_flows import GUILD, USER, FakeInteraction, ids
from test_phase3_flows import SUN_9AM, posts
from test_picture import photo
from test_quick_cards import OTHER, QUICK, add, bot, mine, named, press, tick_goals  # noqa: F401

from momentum_fleet.ui import podcast_ui, quick_photos, quick_ui
from momentum_fleet.ui.quick_board import tick as tick_board
from momentum_fleet.ui.router import dispatch


@pytest.fixture
def send(bot, monkeypatch):  # noqa: F811
    async def upload(goal, data=None, user=USER, card_of=USER, old_form=False):
        data = photo((3000, 2000)) if data is None else data

        async def fetch(interaction, att):
            return broken.get(int(att["id"]) - 70, data)
        monkeypatch.setattr(podcast_ui, "fetch_attachment", fetch)
        i = FakeInteraction(f"mf:qg:phup:{(await mine(bot, card_of)).id}", modal=True, fields={}, user=user)
        i.channel_id, i.channel = QUICK, bot.channels[QUICK]
        spots = [goal] if isinstance(goal, int) else goal                            # several at once
        i.data["components"] = [{"type": 18, "component": {"type": 19, "custom_id": f"p{g}", "values": [str(70 + g)]}}
                                for g in spots]
        if old_form:
            i.data["components"] = [{"type": 18, "component": {"type": 3, "custom_id": "goal", "values": [str(goal)]}},
                                    {"type": 18, "component": {"type": 19, "custom_id": "photo",
                                                               "values": [str(70 + goal)]}}]
        i.data["resolved"] = {"attachments": {str(70 + g): {"id": str(70 + g), "filename": "a.png", "size": len(data)}
                                              for g in spots}}
        assert await dispatch(bot, i)
        return i
    broken = upload.broken = {}
    return upload


def files(bot):  # noqa: F811
    d = quick_photos.folder(bot)
    return sorted(f.name for f in d.glob("*")) if d.is_dir() else []


async def test_a_photo_is_counted_on_the_card_and_opened_privately(bot, send):  # noqa: F811
    await add(bot, "Kitchen\nLaundry\nPlan")
    await tick_goals(bot, 2)
    i = await press(bot, "mf:qg:ph:1")
    modal = i.response.calls[0][1]["modal"]
    assert modal.custom_id == "mf:qg:phup:1" and [x.text for x in modal.children] == ["Kitchen", "Laundry", "Plan"]
    assert not any(x.component.required for x in modal.children) and len(modal.children[0].description) <= 100
    i = await send(2)
    assert i.edited[-1]["content"] == "📷 Photo added. **Laundry** is checked off! ✅" and "✅ ~~Laundry~~ 📷" in i.last()
    (m,) = posts(bot, QUICK)
    assert "**Liz** · 1/3 · 📷 1" in m.embed.description and not m.files         # the picture isn't in the channel
    with Image.open(quick_photos.folder(bot) / "1-2.jpg") as im:
        assert max(im.size) == 1280 and not im.getexif()                         # smaller, no hidden data
    i = await press(bot, "mf:qg:see:1", user=OTHER)
    assert "✅ ~~Laundry~~ 📷" in i.last() and ids(i.view()) == ["mf:qg:phs:1:1"]
    i = await press(bot, "mf:qg:phs:1:1", user=OTHER)
    (sent,) = i.followups
    assert sent["ephemeral"] and len(sent["files"]) == 1 and "view" not in sent   # just for who tapped
    assert sent["embeds"][0].description == "✅ Laundry" and sent["embeds"][0].image.url == "attachment://photo0.jpg"
    assert len(posts(bot, QUICK)) == 1                                            # nothing new, nobody pinged


async def test_several_photos_in_one_go(bot, send):  # noqa: F811
    """Owner 2026-12-30: "select the goal and then put the picture and then go back"."""
    await add(bot, "Kitchen\nGym 📷\nPlan\nRead")
    send.broken[3] = b"nope"
    i = await send([1, 2, 3])
    note = i.edited[-1]["content"]
    assert note.startswith("📷 Photos added. **Kitchen, Gym** are checked off! ✅")
    assert "couldn't use the photo for Plan" in note
    assert files(bot) == ["1-1.jpg", "1-2.jpg"] and "⬜ Plan" in i.last() and "⬜ Read" in i.last()
    assert "**Liz** · 2/4" in posts(bot, QUICK)[0].embed.description
    modal = (await press(bot, "mf:qg:ph:1")).response.calls[0][1]["modal"]
    assert [x.text for x in modal.children] == ["Plan", "Read"]                    # only what's still missing one
    assert "at least one goal" in (await send([])).last()
    await send(4, old_form=True)                                                  # a form opened before the update
    assert (await mine(bot)).goal(4).photo and (await mine(bot)).goal(4).done


async def test_a_long_list_asks_which_goals_first(bot, send):  # noqa: F811
    await add(bot, "\n".join(f"G{n}" for n in range(1, 8)))
    i = await press(bot, "mf:qg:ph:1")
    (name, kw), = [x for x in i.response.calls if "view" in x[1]]
    pick, back = kw["view"].children
    assert name != "modal" and len(pick.options) == 7 and (pick.min_values, pick.max_values) == (1, 5)
    modal = (await press(bot, pick.custom_id, values=["2", "7"])).response.calls[0][1]["modal"]
    assert [x.text for x in modal.children] == ["G2", "G7"]
    assert "belong to someone else" in (await press(bot, pick.custom_id, values=["2"], user=OTHER)).last()
    assert "⬜ G1" in (await press(bot, back.custom_id)).last()


async def test_no_photos_no_button(bot):  # noqa: F811
    await add(bot, "Kitchen")
    i = await press(bot, "mf:qg:see:1", user=OTHER)
    assert i.view() is None and "📷" not in posts(bot, QUICK)[0].embed.description


async def test_works_when_everyone_is_done(bot, send):  # noqa: F811
    await add(bot, "Kitchen")
    await tick_goals(bot, 1)
    await send(1)                                                                 # after the card became one line
    m, start = posts(bot, QUICK)                                                  # one start card, not two
    assert m.embed.description.startswith("🎉 **Liz** finished 1 goal · <t:") and m.embed.description.endswith(" · 📷 1")
    assert ids(m.view) == ["mf:qg:see:1"] and ids(start.view) == ["mf:qg:new", "mf:qg:ping"]
    i = await press(bot, "mf:qg:see:1", user=OTHER)
    assert "✅ ~~Kitchen~~ 📷" in i.last() and ids(i.view()) == ["mf:qg:phs:1:1"]
    i = await press(bot, "mf:qg:phs:1:1")                                         # their own: they can take it back
    assert ids(i.followups[0]["view"]) == ["mf:qg:phrm:1"]
    await press(bot, "mf:qg:phrm:1", values=["1"], user=OTHER)
    assert files(bot) == ["1-1.jpg"]                                              # nobody else can
    await press(bot, "mf:qg:phrm:1", values=["1"])
    assert files(bot) == [] and "📷" not in posts(bot, QUICK)[0].embed.description


async def test_several_people_get_a_button_each(bot, send):  # noqa: F811
    await add(bot, "A")
    await add(bot, "B", user=OTHER)
    await send(1)
    await send(1, user=OTHER, card_of=OTHER)
    i = await press(bot, "mf:qg:see:1", user=77)
    assert [b.label for b in i.view().children] == ["Liz", "Soleil"]


async def test_many_photos_come_in_groups(bot, send):  # noqa: F811
    await add(bot, "\n".join(f"G{n}" for n in range(12)))
    for n in range(1, 13):
        await send(n, data=photo((40, 40)))
    i = await press(bot, "mf:qg:phs:1:1")
    assert [len(f["files"]) for f in i.followups] == [10, 2]
    assert "view" not in i.followups[0] and "view" in i.followups[1]


async def test_bad_photos_and_other_peoples_goals(bot, send):  # noqa: F811
    await add(bot, "A")
    assert "couldn't use that photo" in (await send(1, data=b"nope")).last()
    assert "belong to someone else" in (await send(1, user=OTHER)).last()
    assert files(bot) == [] and not (await mine(bot)).goals[0].photo


async def test_photos_go_with_the_goal_after_7_days_or_with_the_data(bot, send):  # noqa: F811
    await add(bot, "A\nB\nC")
    for n in (1, 2, 3):
        await send(n)
    await press(bot, "mf:qg:rm:1", values=["1"])                                  # the goal is removed
    assert files(bot) == ["1-2.jpg", "1-3.jpg"]
    bot.clock.set(SUN_9AM + timedelta(days=7))
    assert await quick_photos.sweep(bot) == 0
    bot.clock.set(SUN_9AM + timedelta(days=8))
    assert await quick_photos.sweep(bot) == 2 and files(bot) == []
    assert not any(g.photo for g in (await bot.repos.quick_cards.get(1)).goals)
    i = await press(bot, "mf:qg:phs:1:1")
    assert "kept for 7 days" in i.last()

    await add(bot, "D")
    await send(1)
    async with bot.db.transaction():
        await bot.db.execute("DELETE FROM quick_card WHERE guild_id = ? AND user_id = ?", (GUILD, USER))
    assert await quick_photos.sweep(bot) == 1 and files(bot) == []


async def test_the_card_with_names_counts_photos_too(named, send):  # noqa: F811
    await add(named, "A\nB")
    await send(1)
    (m,) = posts(named, QUICK)
    assert "**Liz** · 1/2 · 📷 1" in m.embed.description and m.username == "Liz"
    assert io.BytesIO((quick_photos.folder(named) / "1-1.jpg").read_bytes()).read(2) == b"\xff\xd8"


async def test_photo_proof_no_photo_no_check_mark(bot, send):  # noqa: F811
    """Owner 2026-12-21: if it isn't checked off, the others see it at a glance."""
    label, _by, clears = (await press(bot, "mf:qg:new")).response.calls[0][1]["modal"].children
    assert "Gym 3 pm. Only you get pinged." in label.description and len(label.description) <= 100
    assert "📷" in label.component.placeholder
    assert _by.description.startswith("One deadline for all your goals") and len(_by.description) <= 100
    assert "4 AM your time" in clears.content
    i = await add(bot, "Gym 3 pm (photo)\nRead")
    assert "⬜ Gym · <t:" in i.last() and i.last().count("📷 photo coming") == 1
    assert "**Liz** · 0/2 · 📷 0/1" in posts(bot, QUICK)[0].embed.description
    i = await tick_goals(bot, 1, 2)
    assert "**Gym** needs its photo first" in i.edited[-1]["content"] and "✅ ~~Read~~" in i.last()
    (m,) = posts(bot, QUICK)                                                      # the card stays open
    assert "**Liz** · 1/2 · 📷 0/1" in m.embed.description
    assert i.edited[-1]["view"].children[0].options[0].description == quick_ui.OWED
    modal = (await press(bot, "mf:qg:ph:1")).response.calls[0][1]["modal"]
    assert [x.text for x in modal.children] == ["Gym", "Read"]
    i = await send(1)
    assert i.edited[-1]["content"] == "📷 Photo added. **Gym** is checked off! ✅"
    m = posts(bot, QUICK)[0]
    assert "finished 2 goals" in m.embed.description and m.embed.description.endswith("📷 1/1")
    assert "✅ ~~Gym~~ 📷" in (await press(bot, "mf:qg:see:1", user=OTHER)).last()
    await press(bot, "mf:qg:phrm:1", values=["1"])                                # took the picture back: it shows
    assert "✅ ~~Gym~~ · 📷 no photo" in (await press(bot, "mf:qg:see:1", user=OTHER)).last()
    assert posts(bot, QUICK)[0].embed.description.endswith("📷 0/1")


async def test_a_missing_photo_shows_after_the_day_and_the_goal_comes_back(bot):  # noqa: F811
    await add(bot, "Gym 📷\nRead")
    await tick_goals(bot, 1, 2)
    bot.clock.set(SUN_9AM + timedelta(days=1))
    await tick_board(bot)
    assert "finished 1 goal ·" in (d := posts(bot, QUICK)[0].embed.description) and "📷 0/1" in d
    assert "⬜ Gym · 📷 no photo" in (await press(bot, "mf:qg:see:1", user=OTHER)).last()
    i = await press(bot, "mf:qg:my")
    i = await press(bot, ids(i.followups[-1]["view"])[0])                         # ↪️ Bring back
    assert "⬜ Gym · 📷 photo coming" in i.last()


async def test_cannot_take_the_photo_after_all(bot):  # noqa: F811
    await add(bot, "Gym 📷")
    await press(bot, "mf:qg:rm:1", values=["1"])
    await add(bot, "Gym")
    await tick_goals(bot, (await mine(bot)).goals[-1].id)
    assert "finished 1 goal ·" in (d := posts(bot, QUICK)[0].embed.description) and "📷" not in d


async def test_an_expired_proof_photo_is_not_called_missing(bot, send):  # noqa: F811
    await add(bot, "Gym 📷")
    await send(1)
    bot.clock.set(SUN_9AM + timedelta(days=9))
    assert await quick_photos.sweep(bot) == 1
    assert "no photo" not in (await press(bot, "mf:qg:see:1", user=OTHER)).last()
