"""Podcast Lounge without AI: an open Thursday call, and half the members invited in their goals channel."""

from test_flows import GUILD, PERSONAL, USER, W1, FakeChannel
from test_phase3_flows import SUN_9AM, chi, make_bot, posts, tick_at

from momentum_fleet.texts import podcast as txt
from momentum_fleet.ui import podcast_ui

PODCAST_CH = 950
OTHERS = {4001: 5001, 4002: 5002, 4003: 5003}      # user -> goals channel


async def bot_with_members(tmp_path):
    b = await make_bot(tmp_path, dry_run=True, extra_channels={"podcast": PODCAST_CH})
    b.channels[PODCAST_CH] = FakeChannel(PODCAST_CH, "podcast-lounge")
    for uid, cid in OTHERS.items():
        await b.repos.members.ensure(GUILD, uid, SUN_9AM)
        await b.repos.members.bind_channel(GUILD, uid, cid, SUN_9AM)
        b.channels[cid] = FakeChannel(cid, f"goals-{uid}")
    return b


async def test_thursday_open_call_and_half_invited(tmp_path):
    b = await bot_with_members(tmp_path)
    try:
        await tick_at(b, chi(2027, 1, 7, 9, 1))
        await tick_at(b, chi(2027, 1, 7, 9, 2))
        call = posts(b, PODCAST_CH)
        assert len(call) == 1 and "Podcast Lounge · W01" in call[0].content and call[0].view is None
        goal_channels = [PERSONAL, *OTHERS.values()]
        invites = [m for cid in goal_channels for m in posts(b, cid) if "invited to the Podcast Lounge" in m.content]
        assert len(invites) == 2                                     # half of 4, rounded up
        assert f"<#{PODCAST_CH}>" in invites[0].content and "1️⃣" in invites[0].content and "2️⃣" in invites[0].content
        await tick_at(b, chi(2027, 1, 7, 10))                         # no second round the same week
        assert len([m for cid in goal_channels for m in posts(b, cid) if "invited" in m.content]) == 2
    finally:
        await b.db.close()


async def test_rotation_gives_everyone_a_turn(tmp_path):
    b = await bot_with_members(tmp_path)
    try:
        first = await podcast_ui.send_invites(b, W1)
        second = await podcast_ui.send_invites(b, W1.next())
        assert len(first) == len(second) == 2 and set(first) | set(second) == {USER, *OTHERS}
        assert await podcast_ui.send_invites(b, W1) == []             # already done for that week
    finally:
        await b.db.close()


def test_invite_has_two_different_questions():
    text = txt.INVITE.format(q1="A?", q2="B?", channel=1)
    assert "1️⃣ A?" in text and "2️⃣ B?" in text
