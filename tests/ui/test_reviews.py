"""Weekly review (owner request 2026-12-08): silent "Week N done" offer, review posted silently in weekly-leaderboard."""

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


async def test_offer_then_review_posted_silently_and_edited_on_rewrite(live):
    eid = await enroll_via_ui(live)
    e = await live.repos.enrollments.get(eid)
    last = max(enr.required_days(e.week, e.active_days, e.first_allowed_date))
    assert review_ui.is_last_day(e, last) and not review_ui.is_last_day(e, W1.monday)

    assert await review_ui.offer(live, e) and not await review_ui.offer(live, e)     # once a week
    (msg,) = [m for m in posts(live, PERSONAL) if m.content and "Week 1 done" in m.content]
    assert msg.silent and "goals ·" in msg.content and "%" in msg.content
    (btn,) = ids(msg.view)
    assert btn == f"mf:rv:open:{eid}"

    i = await press(live, btn, user=OTHER, ephemeral=False)
    assert "another member" in i.last()
    i = await press(live, btn, ephemeral=False)
    assert i.response.calls[0][0] == "modal"

    await press(live, f"mf:rv:save:{eid}", modal=True, fields={"review": "Good week.\nMore sleep next week."})
    (post,) = [m for m in posts(live, BOARD_CH) if m.content and m.content.startswith("🏁")]
    assert post.silent and post.content.startswith(f"🏁 <@{USER}> · **Week 1** ·")
    assert "> Good week.\n> More sleep next week." in post.content
    await press(live, f"mf:rv:save:{eid}", modal=True, fields={"review": "Changed my mind."})
    assert len([m for m in posts(live, BOARD_CH) if (m.content or "").startswith("🏁")]) == 1
    assert "Changed my mind." in post.content       # edited in place


async def test_sunday_6pm_backup(live):
    eid = await enroll_via_ui(live)
    live.clock.set(chi(2027, 1, 10, 17, 50))
    assert await review_ui.sweep(live) == 0                                            # before 6 PM
    live.clock.set(chi(2027, 1, 10, 18, 5))
    assert await review_ui.sweep(live) == 1
    assert await review_ui.sweep(live) == 0
    assert await live.repos.messages.get(1000, review_ui.OFFER, str(eid))
