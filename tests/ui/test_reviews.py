"""Weekly review (owner 2026-12-08, reworked 12-12 and 12-20): silent offer, review card in weekly-totals-and-review,
required before the next week's goals."""

import dataclasses
import io
from fractions import Fraction
from types import SimpleNamespace

import discord
import pytest
from PIL import Image
from test_flows import GUILD, PERSONAL, USER, W1, FakeInteraction, enroll_via_ui, ids, press
from test_phase3_flows import BOARD_CH, chi, make_bot, posts

from momentum_fleet.db.repos.evidence import Evidence
from momentum_fleet.domain import enrollment as enr
from momentum_fleet.domain.enrollment import EnrollmentStatus
from momentum_fleet.ui import podcast_ui, review_ui
from momentum_fleet.ui.router import dispatch

OTHER = 43


@pytest.fixture
async def live(tmp_path):
    b = await make_bot(tmp_path, dry_run=False)
    yield b
    await b.db.close()


async def test_offer_then_review_card_posted_silently_and_edited_on_rewrite(live):
    """Owner 2026-12-12: Write my review; the card has the goals with totals and the %, then the answers below;
    it goes to weekly-totals-and-review (podcast key) when set up, else weekly-leaderboard; the offer goes away."""
    eid = await enroll_via_ui(live)
    e = await live.repos.enrollments.get(eid)
    last = max(enr.required_days(e.week, e.active_days, e.first_allowed_date))
    assert review_ui.is_last_day(e, last) and not review_ui.is_last_day(e, W1.monday)

    assert await review_ui.offer(live, e) and not await review_ui.offer(live, e)     # once a week
    (msg,) = [m for m in posts(live, PERSONAL) if m.content and "Week 1 done" in m.content]
    assert msg.silent and "goals ·" in msg.content and "%" in msg.content
    assert ids(msg.view) == [f"mf:rv:open:{eid}"]                  # no Skip (owner 2026-12-13)

    i = await press(live, f"mf:rv:open:{eid}", user=OTHER, ephemeral=False)
    assert "another member" in i.last()
    i = await press(live, f"mf:rv:open:{eid}", ephemeral=False)
    modal = i.response.calls[0][1]["modal"]
    assert modal.custom_id == f"mf:rv:save:{eid}" and len(modal.children) == 5          # four questions and the photo
    photo = modal.children[-1]
    assert "optional" in photo.text and photo.component.required is False

    i = await press(live, f"mf:rv:save:{eid}", modal=True, fields={})
    assert "at least one" in i.last()
    await press(live, f"mf:rv:save:{eid}", modal=True, fields={"went_well": "Good week.", "change": "More sleep."})
    (post,) = [m for m in posts(live, BOARD_CH) if m.content and m.content.startswith("🏁")]
    assert post.silent and post.content == f"🏁 <@{USER}>"
    top, answers = post.embeds
    assert "Week 1" in top.title and not top.fields
    last = top.description.splitlines()[-1]                            # the total comes last, in one line
    assert last.startswith("### ") and last.endswith("/2") and "📷" not in top.description
    assert answers.description == "### 🌟 What went well?\n> Good week.\n### 🎯 Focus for next week\n> More sleep."
    assert not answers.thumbnail.url and not post.files                # no photo: nothing about it on the card
    assert not [m for m in posts(live, PERSONAL) if m.content and "Week 1 done" in m.content]   # offer gone
    await press(live, f"mf:rv:save:{eid}", modal=True, fields={"didnt": "Changed my mind."})
    assert len([m for m in posts(live, BOARD_CH) if (m.content or "").startswith("🏁")]) == 1
    assert post.embeds[1].description == "### 🧗 What was hardest?\n> Changed my mind."       # edited in place
    assert not await review_ui.offer(live, e)


async def test_skip_on_an_old_offer_still_removes_it(live):
    eid = await enroll_via_ui(live)
    e = await live.repos.enrollments.get(eid)
    assert await review_ui.offer(live, e)
    i = await press(live, f"mf:rv:skip:{eid}", user=OTHER, ephemeral=False)
    assert "another member" in i.last()
    await press(live, f"mf:rv:skip:{eid}", ephemeral=False)
    assert not [m for m in posts(live, PERSONAL) if m.content and "Week 1 done" in m.content]
    assert not await review_ui.offer(live, e)      # not offered again by the Sunday sweep


async def test_review_goes_to_the_review_channel_when_set_up(tmp_path):
    b = await make_bot(tmp_path, dry_run=False, extra_channels={"podcast": 777})
    try:
        eid = await enroll_via_ui(b)
        await press(b, f"mf:rv:save:{eid}", modal=True, fields={"went_well": "Yes"})
        assert [m for m in posts(b, 777) if (m.content or "").startswith("🏁")]
        assert not [m for m in posts(b, BOARD_CH) if (m.content or "").startswith("🏁")]
    finally:
        await b.db.close()


async def test_sunday_6pm_backup(live):
    eid = await enroll_via_ui(live)
    live.clock.set(chi(2027, 1, 10, 17, 50))
    assert await review_ui.sweep(live) == 0                                            # before 6 PM
    live.clock.set(chi(2027, 1, 10, 18, 5))
    assert await review_ui.sweep(live) == 1
    assert await review_ui.sweep(live) == 0
    assert await live.repos.messages.get(1000, review_ui.OFFER, str(eid))


def picture(fmt="PNG", size=(3000, 2000)) -> bytes:
    out = io.BytesIO()
    im = Image.new("RGB", size, "orange")
    exif = Image.Exif()
    exif[0x0110] = "Secret phone"
    im.save(out, fmt, exif=exif)
    return out.getvalue()


async def save_with_photo(bot, eid, data, monkeypatch, **fields):
    async def fetch(interaction, att):
        return data
    monkeypatch.setattr(podcast_ui, "fetch_attachment", fetch)
    i = FakeInteraction(f"mf:rv:save:{eid}", modal=True, fields=fields)
    i.data["components"].append({"type": 18, "component": {"type": 19, "custom_id": "photo", "values": ["7"]}})
    i.data["resolved"] = {"attachments": {"7": {"id": "7", "filename": "a.png", "content_type": "image/png",
                                                "size": len(data)}}}
    assert await dispatch(bot, i)
    return i


async def test_optional_photo_is_small_in_the_corner_without_hidden_data(live, monkeypatch):
    eid = await enroll_via_ui(live)
    await save_with_photo(live, eid, picture("JPEG"), monkeypatch, best="Sunset")
    (post,) = [m for m in posts(live, BOARD_CH) if (m.content or "").startswith("🏁")]
    assert post.embeds[1].description == "### ✨ Best moment of my week\n> Sunset"
    assert post.embeds[1].thumbnail.url == "attachment://moment.jpg" and not post.embeds[1].image.url
    (f,) = post.files
    raw = f.fp.read()
    with Image.open(io.BytesIO(raw)) as im:
        assert im.format == "JPEG" and max(im.size) == 1600 and not im.getexif()
    # writing again without a photo keeps the one already there, inside the card
    post.attachments = [SimpleNamespace(filename="moment.jpg")]
    await press(live, f"mf:rv:save:{eid}", modal=True, fields={"best": "The beach"})
    assert "The beach" in post.embeds[1].description and post.embeds[1].thumbnail.url == "attachment://moment.jpg"
    # a check-in later the same week updates the totals only
    old = post.embeds[0]
    await review_ui.refresh_totals(live, await live.repos.enrollments.get(eid))
    assert post.embeds[0] is not old and "The beach" in post.embeds[1].description
    assert post.embeds[1].thumbnail.url == "attachment://moment.jpg"


async def test_a_bad_photo_never_loses_the_review(live, monkeypatch):
    eid = await enroll_via_ui(live)
    i = await save_with_photo(live, eid, b"not a picture", monkeypatch, best="Sunset")
    assert "is posted" in i.last() and "couldn't add that photo" in i.last()
    (post,) = [m for m in posts(live, BOARD_CH) if (m.content or "").startswith("🏁")]
    assert "Sunset" in post.embeds[1].description and not post.files and not post.embeds[1].thumbnail.url


async def test_last_weeks_review_comes_before_the_new_goals(live):
    """Owner 2026-12-20: people ignored the review; it's required, and first, so it helps them choose their goals."""
    eid = await enroll_via_ui(live)                                    # first week ever: not asked
    live.clock.set(chi(2027, 1, 10, 9))
    i = await press(live, "mf:su:open", ephemeral=False)
    kind, kw = i.response.calls[0]
    assert kind == "send" and kw["ephemeral"] and "how did Week 1 go?" in i.last() and "already started" not in i.last()
    assert ids(i.view()) == [f"mf:rv:open:{eid}:su"]
    assert await live.repos.enrollments.for_member_week(GUILD, USER, W1.next()) is None
    i = await press(live, f"mf:rv:open:{eid}:su")
    assert i.response.calls[0][1]["modal"].custom_id == f"mf:rv:save:{eid}:su"
    i = await press(live, f"mf:rv:save:{eid}:su", modal=True, fields={"went_well": " "})
    assert "at least one" in i.last()
    i = await press(live, f"mf:rv:save:{eid}:su", modal=True, fields={"went_well": "Good week."})
    assert "review is posted" in i.last() and "Now choose your goals" in i.last()
    assert ids(i.edited[-1]["view"]) == ["mf:su:open"]
    i = await press(live, "mf:su:open")
    assert "SET YOUR WEEKLY GOALS" in i.last()
    await press(live, "mf:su:repeat")
    await press(live, "mf:su:review")
    i = await press(live, "mf:su:confirm")
    assert "You're in for 2027-W02" in i.last()
    # editing the new week afterwards never asks again
    await press(live, "mf:su:editex")
    await press(live, "mf:su:review")
    assert "Saved your changes" in (await press(live, "mf:su:confirm")).last()
    live.clock.set(chi(2027, 1, 10, 18, 5))
    assert await review_ui.sweep(live) == 0                            # already written: no reminder to write it


async def test_review_from_my_reminders_leads_to_the_new_goals(live):
    eid = await enroll_via_ui(live)

    async def write():
        i = await press(live, f"mf:rv:save:{eid}", modal=True, fields={"went_well": "Good week."}, ephemeral=False)
        assert "is posted" in i.last()
        return i.followups[-1]
    live.clock.set(chi(2027, 1, 8, 21))
    assert "view" not in await write()                                 # Friday: sign-up isn't open yet
    live.clock.set(chi(2027, 1, 10, 19))
    assert ids((await write())["view"]) == ["mf:su:open"]
    i = await press(live, "mf:su:open")
    assert i.response.calls[0][0] == "edit" and "SET YOUR WEEKLY GOALS" in i.last()      # straight to the goals
    await press(live, "mf:su:repeat")
    assert "You're in" in (await press(live, "mf:su:confirm")).last()
    assert "view" not in await write()                                 # already joined
    live.clock.set(chi(2027, 1, 11, 12, 30))
    assert "view" not in await write()


async def test_goals_prepared_early_stay_saved_and_confirm_still_asks(live):
    eid = await enroll_via_ui(live)
    live.clock.set(chi(2027, 1, 8, 9))                                 # Friday: plan ahead, the week isn't over yet
    await press(live, "mf:su:open", ephemeral=False)
    await press(live, "mf:su:repeat")
    live.clock.set(chi(2027, 1, 10, 9))
    i = await press(live, "mf:su:confirm")
    assert "how did Week 1 go?" in i.last() and "already started are saved" in i.last()
    i = await press(live, "mf:su:open", ephemeral=False)
    assert "already started are saved" in i.last()
    i = await press(live, f"mf:rv:save:{eid}:su", modal=True, fields={"went_well": "Good week."})
    assert "Now finish your goals" in i.last() and ids(i.edited[-1]["view"]) == ["mf:su:review", "mf:su:back"]
    i = await press(live, "mf:su:review")
    assert "mf:su:confirm" in ids(i.view())
    assert "You're in for 2027-W02" in (await press(live, "mf:su:confirm")).last()


async def test_review_not_asked_when_off_or_after_a_skipped_or_withdrawn_week(live):
    eid = await enroll_via_ui(live)
    async def owes(week):
        e = await review_ui.missing(live, GUILD, USER, week)
        return e.id if e else None
    assert await owes(W1.next()) == eid
    assert await owes(W1.next().next()) is None                        # sat out last week
    on = live.cfg
    live.cfg = dataclasses.replace(on, review_required=False)
    assert await owes(W1.next()) is None
    live.cfg = on
    await live.db.execute("UPDATE enrollment SET status = ? WHERE id = ?", (EnrollmentStatus.WITHDRAWN.value, eid))
    assert await owes(W1.next()) is None


def test_the_form_fits_discords_limits():
    assert len(review_ui.QUESTIONS) + 1 <= 5 and all(len(q[1]) <= 45 for q in review_ui.QUESTIONS)
    long = {q[0]: "x\n" * (review_ui.ANSWER_MAX // 2) for q in review_ui.QUESTIONS}
    assert len(review_ui.answers_card(long, discord.Color.red()).description) < 4096


def test_the_percent_bar_and_count_share_one_line():
    """Owner 2026-12-29: many people post, so the card is as short as it can be."""
    theme = SimpleNamespace(square="🟧")
    assert review_ui.percent_line(Fraction(77), 3, 6, theme) == ["### 77% 🟩🟩🟩🟩⬛ 3/6"]
    assert review_ui.percent_line(Fraction(44), 2, 12, theme) == ["### 44% 🟩🟩⬛⬛⬛ 2/12"]
    assert review_ui.percent_line(Fraction(100), 9, 9, theme) == ["### 100% 🟩🟩🟩🟩🟩 9/9"]
    assert review_ui.percent_line(None, 0, 0, theme) == []


async def test_a_camera_by_each_goal_that_had_a_photo(live):
    eid = await enroll_via_ui(live)
    e = await live.repos.enrollments.get(eid)
    first, second = await live.repos.enrollments.goals(eid)
    now = live.clock.now()
    await live.repos.evidence.replace_for_date(
        guild_id=e.guild_id, user_id=e.user_id, goal_ids=[first.goal_id], local_date=W1.monday, now=now,
        items=[Evidence(n, 902, PERSONAL, first.goal_id, W1.monday) for n in (901, 903)])
    lines = (await review_ui.totals_card(live, e)).description.splitlines()
    assert lines[0].endswith(" 📷") and lines[0].count("📷") == 1        # once, however many photos
    assert "📷" not in lines[1] and lines[-1].startswith("### ")
