"""Weekly review (owner 2026-12-08, reworked 12-12): silent offer, review card in weekly-totals-and-review."""

import pytest
from test_flows import PERSONAL, USER, W1, enroll_via_ui, ids, press
from test_phase3_flows import BOARD_CH, chi, make_bot, posts

from momentum_fleet.domain import enrollment as enr
from momentum_fleet.ui import review_ui

OTHER = 43


@pytest.fixture
async def live(tmp_path):
    b = await make_bot(tmp_path, dry_run=False)
    yield b
    await b.db.close()


async def test_offer_then_review_card_posted_silently_and_edited_on_rewrite(live):
    """Owner 2026-12-12: Write my review / Skip; the card has the goals with totals, the %, and the three answers;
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
    assert i.response.calls[0][0] == "modal"

    i = await press(live, f"mf:rv:save:{eid}", modal=True, fields={})
    assert "at least one" in i.last()
    await press(live, f"mf:rv:save:{eid}", modal=True, fields={"went_well": "Good week.", "change": "More sleep."})
    (post,) = [m for m in posts(live, BOARD_CH) if m.content and m.content.startswith("🏁")]
    assert post.silent and post.content == f"🏁 <@{USER}>"
    assert "Week 1" in post.embed.title and "goals ·" in post.embed.description and "/" in post.embed.description
    assert [(f.name, f.value) for f in post.embed.fields] == [("What went well?", "Good week."),
                                                             ("What's your focus for next week?", "More sleep.")]
    assert not [m for m in posts(live, PERSONAL) if m.content and "Week 1 done" in m.content]   # offer gone
    await press(live, f"mf:rv:save:{eid}", modal=True, fields={"didnt": "Changed my mind."})
    assert len([m for m in posts(live, BOARD_CH) if (m.content or "").startswith("🏁")]) == 1
    assert [f.value for f in post.embed.fields] == ["Changed my mind."]       # edited in place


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
