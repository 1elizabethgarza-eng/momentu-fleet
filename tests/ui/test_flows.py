"""End-to-end member flows through the router with a fake Discord transport (no network)."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import discord
import pytest

from momentum_fleet.bot import MomentumBot
from momentum_fleet.clock import FakeClock
from momentum_fleet.config import AppConfig
from momentum_fleet.db.connection import Database
from momentum_fleet.db.repos import Repos
from momentum_fleet.db.repos.guilds import GuildSettings
from momentum_fleet.domain.calendar import WeekId, get_zone
from momentum_fleet.domain.checkin import Entry, EntryStatus
from momentum_fleet.domain.enrollment import Mode
from momentum_fleet.services.admin_svc import AdminService
from momentum_fleet.services.member_svc import MemberService
from momentum_fleet.ui.checkin_ui import offer
from momentum_fleet.ui.router import UserFacingError, dispatch

ROOT = Path(__file__).resolve().parents[2]
GUILD, USER, OTHER, PERSONAL, SETUP_CH = 1000, 42, 43, 500, 600
SUN_9AM = datetime(2027, 1, 3, 15, 0, tzinfo=UTC)     # Sunday 09:00 Chicago
MON_0001 = datetime(2027, 1, 4, 6, 1, tzinfo=UTC)     # Monday 00:01 Chicago
MON_9PM = datetime(2027, 1, 5, 3, 0, tzinfo=UTC)      # Monday 21:00 Chicago
W1 = WeekId(2027, 1)


# ------------------------------------------------------------------ fake transport


class FakeMessage:
    _next = 10_000

    def __init__(self, channel, content=None, embed=None, view=None, attachments=(), author_id=0):
        FakeMessage._next += 1
        self.id = FakeMessage._next
        self.channel, self.content, self.embed, self.view = channel, content, embed, view
        self.attachments, self.author = list(attachments), SimpleNamespace(id=author_id)
        self.guild = SimpleNamespace(id=GUILD)
        self.pinned = False
        self.edits: list[dict] = []
        self.jump_url = f"https://discord.com/channels/{GUILD}/{channel.id}/{self.id}"

    async def pin(self, reason=None):
        self.pinned = True

    async def unpin(self, reason=None):
        self.pinned = False

    async def add_reaction(self, emoji):
        self.reactions = [*getattr(self, "reactions", []), emoji]

    async def delete(self):
        self.channel.messages.pop(self.id, None)
        self.pinned = False

    async def edit(self, **kw):
        self.edits.append(kw)
        for k in ("content", "embed", "view"):
            if k in kw:
                setattr(self, k, kw[k])
        if "embeds" in kw:                       # the goals card: badge + goals; .embed is the goals part
            self.embeds, self.embed = list(kw["embeds"]), (kw["embeds"] or [None])[-1]
        if "attachments" in kw:
            self.files = list(kw["attachments"])


class FakeChannel:
    def __init__(self, cid, name):
        self.id, self.name, self.messages = cid, name, {}

    async def send(self, content=None, *, embed=None, embeds=None, view=None, allowed_mentions=None, silent=False,
                   files=None):
        m = FakeMessage(self, content, embeds[-1] if embeds else embed, view)
        m.embeds = list(embeds) if embeds else [embed] if embed else []
        m.silent, m.files = silent, list(files or [])
        self.messages[m.id] = m
        return m

    def get_partial_message(self, mid):
        return self.messages[mid]

    async def fetch_message(self, mid):
        return self.messages[mid]


class FakeResponse:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    def is_done(self):
        return bool(self.calls)

    async def send_message(self, content=None, **kw):
        self.calls.append(("send", {"content": content, **kw}))

    async def edit_message(self, **kw):
        self.calls.append(("edit", kw))

    async def send_modal(self, modal):
        self.calls.append(("modal", {"modal": modal}))

    async def defer(self, **kw):
        self.calls.append(("defer", kw))


class FakeInteraction:
    def __init__(self, custom_id="", *, user=USER, values=None, fields=None, ephemeral=True, modal=False):
        self.type = discord.InteractionType.modal_submit if modal else discord.InteractionType.component
        self.data = {"custom_id": custom_id}
        if values is not None:
            self.data["values"] = values
        if fields is not None:
            self.data["components"] = [{"type": 1, "components": [{"type": 4, "custom_id": k, "value": v}]}
                                       for k, v in fields.items()]
        self.guild_id = GUILD
        self.user = SimpleNamespace(id=user, roles=[])
        self.guild = SimpleNamespace(owner_id=1)
        self.message = SimpleNamespace(flags=SimpleNamespace(ephemeral=ephemeral))
        self.channel = None
        self.response = FakeResponse()
        self.edited: list[dict] = []
        self.followups: list[dict] = []
        self.followup = SimpleNamespace(send=self._followup)

    async def _followup(self, content=None, **kw):
        self.followups.append({"content": content, **kw})

    async def edit_original_response(self, **kw):
        self.edited.append(kw)

    def last(self):
        """Text of the newest visible response (embed description or content)."""
        payloads = [kw for _, kw in self.response.calls] + self.edited + self.followups
        for kw in reversed(payloads):
            if kw.get("embed") is not None:
                return kw["embed"].description
            if kw.get("content"):
                return kw["content"]
        return ""

    def view(self):
        for _, kw in reversed(self.response.calls):
            if kw.get("view") is not None:
                return kw["view"]
        return None


def ids(view) -> list[str]:
    return [getattr(i, "custom_id", None) for i in view.children]


@pytest.fixture
async def bot(tmp_path):
    clock = FakeClock(SUN_9AM)
    cfg = AppConfig("unused", "test", tmp_path / "flow.sqlite3", True,
                    GuildSettings(GUILD, channels={"new_week_goals": SETUP_CH}), themes_path=ROOT / "themes.toml")
    b = MomentumBot(cfg, clock)
    b.db = await Database.open(cfg.db_path)
    b.repos = Repos.of(b.db)
    b.members_svc = MemberService(b.repos)
    b.admin_svc = AdminService(b.repos)
    await b.repos.guilds.ensure_seeded(cfg.guild, SUN_9AM)
    b.wire_services()
    b.register_ui()
    b.channels = {PERSONAL: FakeChannel(PERSONAL, "ana-goals"), SETUP_CH: FakeChannel(SETUP_CH, "new-week-goals")}
    b.get_channel = b.channels.get
    b.wait_until_ready = lambda: None
    await b.repos.members.set_prefs(GUILD, USER, "America/Chicago", Mode.PROOF, WeekId(2026, 53), SUN_9AM)
    await b.repos.members.bind_channel(GUILD, USER, PERSONAL, SUN_9AM)
    yield b
    await b.db.close()


async def press(bot, custom_id, **kw) -> FakeInteraction:
    i = FakeInteraction(custom_id, **kw)
    assert await dispatch(bot, i)
    return i


async def enroll_via_ui(bot) -> int:
    i = await press(bot, "mf:su:open", ephemeral=False)
    kind, kw = i.response.calls[0]
    assert kind == "send" and kw["ephemeral"] and "SET YOUR WEEKLY GOALS" in kw["embed"].description
    i = await press(bot, "mf:su:fresh")
    assert "No goals yet" in i.last()
    i = await press(bot, "mf:su:type", values=["habit"])
    assert i.response.calls[0][0] == "modal"
    assert i.response.calls[0][1]["modal"].custom_id == "mf:su:addm:habit"
    i = await press(bot, "mf:su:addm:habit", modal=True,
                    fields={"title": "Gym", "emoji": "🏋", "group": "Morning", "spec": "Mon-Fri", "description": ""})
    assert "Added **Gym**" in i.last()
    i = await press(bot, "mf:su:addm:numeric", modal=True,
                    fields={"title": "Book pages", "emoji": "📖", "group": "", "spec": "300 pages", "description": ""})
    assert "Book pages — 300 pages" in i.last()
    i = await press(bot, "mf:su:review")
    assert "mf:su:confirm" in ids(i.view())
    i = await press(bot, "mf:su:confirm")
    assert "You're in for 2027-W01" in i.last() and "tracker is ready" in i.last()     # right away, even on Sunday
    e = await bot.repos.enrollments.for_member_week(GUILD, USER, W1)
    return e.id


async def test_setup_wizard_rejects_bad_goal_and_keeps_draft(bot):
    await press(bot, "mf:su:open", ephemeral=False)
    await press(bot, "mf:su:fresh")
    i = await press(bot, "mf:su:addm:flexible", modal=True,
                    fields={"title": "Run", "emoji": "", "group": "", "spec": "lots", "description": ""})
    assert "whole number" in i.last()
    i = await press(bot, "mf:su:addm:numeric", modal=True,             # a number alone: say what to add
                    fields={"title": "Read", "emoji": "", "group": "", "spec": "300", "description": ""})
    assert "what you're counting" in i.last() and "100 push-ups" in i.last()
    i = await press(bot, "mf:su:type", values=["numeric"])
    spec = i.response.calls[0][1]["modal"].children[3]
    assert "100 push-ups" in spec.placeholder and "3 hours" in spec.placeholder
    i = await press(bot, "mf:su:open", ephemeral=False)  # reopening resumes the draft
    assert "No goals yet" in i.last() and "mf:su:add" in ids(i.view())


async def test_goal_form_offers_existing_groups_as_a_list(bot):
    await press(bot, "mf:su:open", ephemeral=False)
    await press(bot, "mf:su:fresh")
    i = await press(bot, "mf:su:type", values=["habit"])              # no groups yet: a text box
    group = i.response.calls[0][1]["modal"].children[2]
    assert isinstance(group, discord.ui.TextInput) and group.custom_id == "group"
    await press(bot, "mf:su:addm:habit", modal=True,
                fields={"title": "Water", "emoji": "", "group": "Health", "spec": "Mon-Fri", "description": ""})
    i = await press(bot, "mf:su:type", values=["habit"])              # second goal: pick from a list
    label = i.response.calls[0][1]["modal"].children[2]
    assert isinstance(label, discord.ui.Label)
    assert [o.value for o in label.component.options] == ["Health", "__none__"]
    assert [o.value for o in label.component.options if o.default] == ["__none__"]
    i = await press(bot, "mf:su:addm:habit", modal=True,
                    fields={"title": "Walk", "emoji": "", "group": "Health", "spec": "Mon-Fri", "description": ""})
    i = await press(bot, "mf:su:addm:habit", modal=True,
                    fields={"title": "Read", "emoji": "", "group": "__none__", "spec": "Mon-Fri", "description": ""})
    i = await press(bot, "mf:su:addm:habit", modal=True,                # typed lowercase joins "Health"
                    fields={"title": "Stretch", "emoji": "", "group": "health", "spec": "Mon-Fri", "description": ""})
    text = i.last()
    assert "__Health__" in text and "__Other__" in text and "__health__" not in text
    await press(bot, "mf:su:grpm", modal=True, fields={"name": "Mind"})
    i = await press(bot, "mf:su:type", values=["habit"])              # a new empty group comes pre-picked
    label = i.response.calls[0][1]["modal"].children[2]
    assert [o.value for o in label.component.options if o.default] == ["Mind"]


async def test_clean_up_removes_many_goals_or_groups_at_once(bot):
    """Owner 2026-12-14: after Repeat Last Week, clear copied goals (some or all) and delete groups in one go."""
    await press(bot, "mf:su:open", ephemeral=False)
    await press(bot, "mf:su:fresh")
    for title, group in (("Walk", "Health"), ("Gym", "Health"), ("Read", "__none__"), ("Call mom", "__none__")):
        await press(bot, "mf:su:addm:habit", modal=True,
                    fields={"title": title, "emoji": "", "group": group, "spec": "Mon-Fri", "description": ""})
    await press(bot, "mf:su:grpm", modal=True, fields={"name": "Mind"})

    async def draft():
        return await bot.setup_svc.load(await bot.setup_svc.context(GUILD, USER, bot.clock.now()))

    i = await press(bot, "mf:su:clean")
    assert "Clean up" in i.last()
    assert {"mf:su:clask:g:4:all", "mf:su:clask:r:2:all", "mf:su:back"} <= set(ids(i.view()))
    # pick some groups: asks first, their goals stay without a group
    i = await press(bot, "mf:su:clsel:r:2", values=["0"])
    assert "Remove **1 category**?" in i.last() and "**Health**" in i.last()
    assert (await draft()).groups == ["Health", "Mind"]                 # nothing removed before Yes
    i = await press(bot, "mf:su:clyes:r:2:0")
    assert "Removed 1 category" in i.last()
    d = await draft()
    assert d.groups == ["Mind"] and len(d.goals) == 4 and all(g.group == "" for g in d.goals)
    # pick some goals
    order = [g.title for g in d.goals]
    i = await press(bot, "mf:su:clsel:g:4", values=[str(order.index("Gym")), str(order.index("Read"))])
    assert "Remove **2 goals**?" in i.last()
    picks = next(x for x in ids(i.view()) if x.startswith("mf:su:clyes"))
    await press(bot, picks)
    assert sorted(g.title for g in (await draft()).goals) == ["Call mom", "Walk"]
    # a stale button (the list changed since) removes nothing
    i = await press(bot, "mf:su:clyes:g:4:all")
    assert "Nothing was removed" in i.last() and len((await draft()).goals) == 2
    # clear all goals: Review is off until a new goal is added
    i = await press(bot, "mf:su:clask:g:2:all")
    assert "Remove all **2 goals**?" in i.last()
    i = await press(bot, "mf:su:clyes:g:2:all")
    assert (await draft()).goals == [] and "Add Goal" in i.last()
    (review,) = [x for x in i.view().children if getattr(x, "custom_id", "") == "mf:su:review"]
    assert review.disabled


async def test_clean_up_after_confirming_replaces_the_week_goals(bot):
    """Already confirmed (e.g. Repeat Last Week): Edit Goals → 🧹 Clear all goals → add new ones → confirm."""
    eid = await enroll_via_ui(bot)
    await press(bot, "mf:su:open", ephemeral=False)
    await press(bot, "mf:su:editex")
    n = len(await bot.repos.enrollments.goals(eid))
    i = await press(bot, f"mf:su:clask:g:{n}:all")
    assert f"Remove all **{n} goals**?" in i.last()
    await press(bot, f"mf:su:clyes:g:{n}:all")
    assert len(await bot.repos.enrollments.goals(eid)) == n        # confirmed goals untouched until Confirm
    await press(bot, "mf:su:addm:habit", modal=True,
                fields={"title": "Swim", "emoji": "", "group": "", "spec": "Mon-Fri", "description": ""})
    await press(bot, "mf:su:review")
    await press(bot, "mf:su:confirm")
    e = await bot.repos.enrollments.for_member_week(GUILD, USER, W1)
    assert [g.title for g in await bot.repos.enrollments.goals(e.id)] == ["Swim"]


async def test_full_week_flow(bot):
    eid = await enroll_via_ui(bot)
    personal = bot.channels[PERSONAL]
    tracker = next(iter(personal.messages.values()))  # posted right away, on Sunday, so others see the goals
    assert tracker.embed.title == "⚓ ana-goals · Week 1 📷" and tracker.pinned   # name; Sunday: no day; 📷 Proof
    assert tracker.embed.footer.text == "⚓ Momentum Crew"
    assert f"mf:trk:upd:{eid}" in ids(tracker.view)
    i = await press(bot, f"mf:trk:upd:{eid}", ephemeral=False)
    assert "hasn't started" in i.last()                # check-ins still open Monday

    bot.clock.set(MON_0001)
    await bot.worker.tick()
    assert len(personal.messages) == 1  # exactly one tracker per member/week

    bot.clock.set(MON_9PM)
    i = await press(bot, f"mf:trk:upd:{eid}", user=OTHER, ephemeral=False)
    assert "belongs to another member" in i.last()

    i = await press(bot, f"mf:trk:upd:{eid}", ephemeral=False)
    assert "Check-in · Mon, Jan 4" in i.response.calls[0][1]["embed"].title
    ed = await bot.checkin_svc.open(eid, USER, MON_9PM)
    keys = {g.title: g.lineage_key for g in ed.goals}

    d = "2027-01-04"
    await press(bot, f"mf:ci:sel:{eid}:{d}:0", values=[keys["Gym"], keys["Book pages"]])
    i = await press(bot, f"mf:ci:st:{eid}:{d}:done")
    assert i.response.calls[0][0] == "modal"  # numeric goal asks for its amount; Gym already marked
    i = await press(bot, f"mf:ci:amtm:{eid}:{d}", modal=True, fields={keys["Book pages"]: "45"})
    assert "✅ 45 pages" in i.last() and "📷 needed" in i.last()       # photo linking back on (owner 2026-12-13)

    i = await press(bot, f"mf:ci:pub:{eid}:{d}")
    assert "Photo needed for: Gym, Book pages" in i.last()

    photo_post = FakeMessage(personal, attachments=[
        SimpleNamespace(id=7001, filename="gym.jpg", content_type="image/jpeg"),
        SimpleNamespace(id=7002, filename="book.png", content_type="image/png"),
    ], author_id=USER)
    ctx_menu = FakeInteraction()
    await offer(bot, ctx_menu, photo_post)                            # one post, all the day's photos
    assert "Photos saved for Mon, Jan 4!**\n✅ Gym\n✅ Book pages\n" in ctx_menu.last() and ".jpg" not in ctx_menu.last()

    stranger_post = FakeMessage(personal, attachments=photo_post.attachments, author_id=OTHER)
    with pytest.raises(Exception, match="your own photo posts"):
        await offer(bot, FakeInteraction(), stranger_post)

    i = await press(bot, f"mf:ci:pub:{eid}:{d}")
    assert "Check-in published" in i.last() and "on time" in i.last()
    receipt = [m for m in personal.messages.values() if m.content and m.content.startswith(f"✅ <@{USER}> · ")][0]
    assert receipt.content.startswith(f"✅ <@{USER}> · On time · ") and "\n" not in receipt.content    # one line
    # one post: the summary line with the goals card under it, pinned at the bottom; the old card is deleted
    assert tracker.id not in personal.messages
    bottom = list(personal.messages.values())[-1]
    assert bottom.embed is not None and bottom.pinned and "🟧" in bottom.embed.description
    assert bottom is receipt and not bottom.silent and len(personal.messages) == 1
    assert (await bot.repos.messages.get(GUILD, "tracker", str(eid)))[1] == bottom.id

    # correction edits the same receipt instead of posting a new one
    i = await press(bot, f"mf:ci:open:{eid}:{d}", ephemeral=False)
    await press(bot, f"mf:ci:amtm:{eid}:{d}", modal=True, fields={keys["Book pages"]: "60"})
    i = await press(bot, f"mf:ci:pub:{eid}:{d}")
    assert "Correction saved" in i.last()
    receipts = [m for m in personal.messages.values() if m.content and m.content.startswith(f"✅ <@{USER}> · ")]
    assert len(receipts) == 1 and "✏️ corrected" in receipts[0].content
    assert list(personal.messages.values())[-1] is bottom and bottom.edits    # corrections edit it in place

    i = await press(bot, f"mf:trk:det:{eid}:0", user=OTHER, ephemeral=False)
    assert "Daily: Mon 60" in i.last()
    i = await press(bot, f"mf:trk:his:{eid}", ephemeral=False)
    assert "2027-W01" in i.last()


async def test_zero_progress_and_mark_remaining(bot):
    eid = await enroll_via_ui(bot)
    bot.clock.set(MON_9PM)
    d = "2027-01-04"
    await press(bot, f"mf:ci:open:{eid}:{d}", ephemeral=False)
    await press(bot, f"mf:ci:zeroc:{eid}:{d}")
    i = await press(bot, f"mf:ci:pub:{eid}:{d}")
    assert "Check-in published" in i.last()  # no photo needed for zero progress


async def test_keep_your_crew_afloat_button(bot):
    """Owner 2026-12-28: the zero-progress check-in is "Keep your crew afloat", and says so if it clears done goals."""
    eid = await enroll_via_ui(bot)
    bot.clock.set(MON_9PM)
    d = "2027-01-04"
    i = await press(bot, f"mf:ci:open:{eid}:{d}", ephemeral=False)
    zero = next(b for b in i.view().children if getattr(b, "custom_id", "") == f"mf:ci:zero:{eid}:{d}")
    assert (str(zero.emoji), zero.label) == ("⚓", "Keep your crew afloat")
    i = await press(bot, f"mf:ci:pub:{eid}:{d}")
    assert "Keep your crew afloat" in i.last()                 # nothing marked yet: it points to the button
    i = await press(bot, f"mf:ci:zero:{eid}:{d}")
    assert "Check in anyway" in i.last() and "clears them" not in i.last()
    ed = await bot.checkin_svc.open(eid, USER, bot.clock.now(), date(2027, 1, 4))
    ed.draft.entries = {ed.eligible[0].lineage_key: Entry(ed.eligible[0].lineage_key, ed.day, EntryStatus.DONE, Decimal(1))}
    await bot.checkin_svc.save(ed)
    i = await press(bot, f"mf:ci:zero:{eid}:{d}")
    assert "clears them" in i.last()
    i = await press(bot, f"mf:ci:zeroc:{eid}:{d}")
    assert "Publish Check-in" in i.last()


async def test_scheduled_announcement_posts_once(bot):
    bot.clock.set(datetime(2027, 1, 3, 14, 0, tzinfo=UTC))  # Sunday 08:00 Chicago
    await bot.worker.tick()
    await bot.worker.tick()
    posts = list(bot.channels[SETUP_CH].messages.values())
    assert len(posts) == 1 and posts[0].embed.title == "⚓ MOMENTUM CREW · W01"
    assert ids(posts[0].view) == ["mf:su:open"]


async def test_tracker_without_channel_fails_visibly(bot):
    await bot.db.execute_rowcount("UPDATE members SET personal_channel_id = NULL")
    await enroll_via_ui(bot)
    bot.clock.set(MON_0001)
    await bot.worker.tick()
    failed = await bot.repos.outbox.by_status(GUILD, "failed")
    assert failed and "bind-member" in failed[0].last_error


async def test_unknown_button_is_handled(bot):
    i = await press(bot, "mf:zz:nothing")
    assert "no longer available" in i.last()


async def test_review_toggle_then_confirm_enrolls_in_strict_mode(bot):
    await press(bot, "mf:su:open", ephemeral=False)
    await press(bot, "mf:su:fresh")
    await press(bot, "mf:su:addm:habit", modal=True,
                fields={"title": "Gym", "emoji": "", "group": "", "spec": "Mon-Fri", "description": ""})
    i = await press(bot, "mf:su:review")
    assert "Strict mode: off" in i.last() and "mf:su:strict:1" in ids(i.view())
    i = await press(bot, "mf:su:strict:1")
    assert "Strict mode: ON" in i.last() and "mf:su:strict:0" in ids(i.view())
    i = await press(bot, "mf:su:strict:0")
    assert "Strict mode: off" in i.last()
    await press(bot, "mf:su:strict:1")
    await press(bot, "mf:su:confirm")
    e = await bot.repos.enrollments.for_member_week(GUILD, USER, W1)
    assert e.strict
    i = await press(bot, "mf:su:open", ephemeral=False)
    assert "Strict mode: ON" in i.last()


async def test_proof_members_pick_which_goals_need_a_photo(bot):
    """Owner 2026-12-13: every goal needs a photo unless the Proof member unticks it in "📷 Photo goals"."""
    await press(bot, "mf:su:open", ephemeral=False)
    await press(bot, "mf:su:fresh")
    for title in ("Gym", "Read"):
        await press(bot, "mf:su:addm:habit", modal=True,
                    fields={"title": title, "emoji": "", "group": "", "spec": "Mon-Fri", "description": ""})
    i = await press(bot, "mf:su:review")
    assert "📷 **Every goal needs a photo.**\n" in i.last()
    (sel,) = [x for x in i.view().children if getattr(x, "custom_id", "") == "mf:su:photo"]
    keys = {o.label: o.value for o in sel.options}
    assert set(keys) == {"📷 Gym", "📷 Read"}                       # owner 2026-12-14: marked as the photo list
    assert "Untick some in the 📷 list below" in i.last()
    assert all(o.default for o in sel.options)                      # all ticked to start
    i = await press(bot, "mf:su:photo", values=[keys["📷 Gym"]])
    assert "📷 **1 of 2 goals need a photo:** Gym\n" in i.last()
    await press(bot, "mf:su:confirm")
    e = await bot.repos.enrollments.for_member_week(GUILD, USER, W1)
    assert {g.title: g.photo for g in await bot.repos.enrollments.goals(e.id)} == {"Gym": True, "Read": False}
    ed = await bot.checkin_svc.open(e.id, USER, MON_9PM)
    keys = {g.title: g.lineage_key for g in ed.goals}
    await bot.checkin_svc.mark(ed, [keys["Gym"], keys["Read"]], EntryStatus.DONE)
    assert [g.title for g in ed.missing_proof()] == ["Gym"]        # Read was unticked: no photo asked


async def two_goals(bot):
    await press(bot, "mf:su:open", ephemeral=False)
    await press(bot, "mf:su:fresh")
    for title in ("Gym", "Read"):
        await press(bot, "mf:su:addm:habit", modal=True,
                    fields={"title": title, "emoji": "", "group": "", "spec": "Mon-Fri", "description": ""})
    return await press(bot, "mf:su:review")


async def test_no_photos_this_week_button(bot):
    """Owner 2026-12-29: 📷 is on for every goal and easy to miss, so one tap on the Review step turns photos off."""
    i = await two_goals(bot)
    (b,) = [x for x in i.view().children if getattr(x, "custom_id", "") == "mf:su:mode:honor"]
    assert (b.label, str(b.emoji)) == ("No photos this week", "🤝") and "Mode: 📷 Proof" in i.last()
    i = await press(bot, "mf:su:mode:honor")
    assert "Mode: 🤝 Honor (no photos)" in i.last() and "need" not in i.last()
    assert "mf:su:photo" not in ids(i.view()) and "mf:su:confirm" in ids(i.view())
    i = await press(bot, "mf:su:mode:proof")                        # changed their mind: the 📷 list is back
    assert "Every goal needs a photo" in i.last() and "mf:su:mode:honor" in ids(i.view())
    await press(bot, "mf:su:mode:honor")
    await press(bot, "mf:su:confirm")
    e = await bot.repos.enrollments.for_member_week(GUILD, USER, W1)
    assert str(e.mode) == "honor"
    ed = await bot.checkin_svc.open(e.id, USER, MON_9PM)
    await bot.checkin_svc.mark(ed, [g.lineage_key for g in ed.goals], EntryStatus.DONE)
    assert not ed.missing_proof() and not bot.checkin_svc.blockers(ed)
    assert str((await bot.repos.members.prefs_for(GUILD, USER, W1.next())).mode) == "honor"      # it's remembered
    assert str((await bot.repos.members.prefs_for(GUILD, USER, W1.prev())).mode) == "proof"      # not backwards


async def test_photos_can_change_until_the_goals_lock(bot):
    await two_goals(bot)
    await press(bot, "mf:su:confirm")
    e = await bot.repos.enrollments.for_member_week(GUILD, USER, W1)
    assert str(e.mode) == "proof"
    await press(bot, "mf:su:open", ephemeral=False)
    await press(bot, "mf:su:editex")
    await press(bot, "mf:su:mode:honor")
    assert str((await bot.repos.enrollments.get(e.id)).mode) == "proof"      # like the goals: only on Confirm
    await press(bot, "mf:su:confirm")
    assert str((await bot.repos.enrollments.get(e.id)).mode) == "honor"
    await press(bot, "mf:su:open", ephemeral=False)
    await press(bot, "mf:su:editex")
    ed = await bot.checkin_svc.open(e.id, USER, MON_9PM)
    await bot.checkin_svc.mark(ed, [g.lineage_key for g in ed.goals], EntryStatus.DONE)
    bot.clock.set(MON_9PM)
    await bot.checkin_svc.publish(ed)
    await press(bot, "mf:su:mode:proof")                                     # an old screen, mid-week: no change
    assert str((await bot.repos.enrollments.get(e.id)).mode) == "honor"
    assert str((await bot.repos.members.prefs_for(GUILD, USER, W1)).mode) == "honor"


async def test_no_photos_in_a_just_for_me_week(bot):
    """A late joiner's solo week: the button counts for that week, even with a change waiting for the next one."""
    wed = datetime(2027, 1, 6, 15, 0, tzinfo=UTC)
    bot.clock.set(wed)
    await bot.repos.members.set_prefs(GUILD, USER, "America/Chicago", Mode.PROOF, W1.next(), wed)
    await press(bot, "mf:su:open", ephemeral=False)
    await press(bot, "mf:su:solo")
    await press(bot, "mf:su:fresh")
    await press(bot, "mf:su:addm:habit", modal=True,
                fields={"title": "Gym", "emoji": "", "group": "", "spec": "Mon-Fri", "description": ""})
    i = await press(bot, "mf:su:review")
    assert "Mode: 📷 Proof" in i.last()
    i = await press(bot, "mf:su:mode:honor")
    assert "Mode: 🤝 Honor (no photos)" in i.last()
    await press(bot, "mf:su:confirm")
    e = await bot.repos.enrollments.for_member_week(GUILD, USER, W1)
    assert e.personal and str(e.mode) == "honor"


async def test_rest_day_habits_keep_button_has_its_own_row(bot):
    """Owner 2026-12-20: on a phone the full first row cut "Keep & report later" to "Keep ...". Now the main button
    is alone on top, every row has at most 2 buttons, and Back is at the bottom."""
    await press(bot, "mf:su:open", ephemeral=False)
    await press(bot, "mf:su:fresh")
    await press(bot, "mf:su:days:weekdays")
    for title in ("Gym", "Read"):
        await press(bot, "mf:su:addm:habit", modal=True,
                    fields={"title": title, "emoji": "", "group": "", "spec": "every day", "description": ""})
    i = await press(bot, "mf:su:review")
    assert "Scheduled habits on your check-in rest days" in i.last() and "✅ Keep them" in i.last()
    rows: dict[int, list] = {}
    for x in i.view().children:
        rows.setdefault(x.row, []).append(x)
    assert [getattr(x, "custom_id", "") for x in rows[0]] == ["mf:su:keep"] and rows[0][0].label == "Keep them"
    assert all(len(r) <= 2 for r in rows.values())
    assert rows[max(rows)][-1].custom_id == "mf:su:back"
    i = await press(bot, "mf:su:keep")                                 # then the green confirm, alone on top
    rows = {}
    for x in i.view().children:
        rows.setdefault(x.row, []).append(x)
    assert [x.custom_id for x in rows[0]] == ["mf:su:confirm"]


def photo_post(bot, *ids_):
    return FakeMessage(bot.channels[PERSONAL], attachments=[
        SimpleNamespace(id=n, filename=f"{n}.jpg", content_type="image/jpeg") for n in ids_], author_id=USER)


async def joined_week(bot):
    await two_goals(bot)
    await press(bot, "mf:su:confirm")
    e = await bot.repos.enrollments.for_member_week(GUILD, USER, W1)
    return e, {g.title: g.lineage_key for g in await bot.repos.enrollments.goals(e.id)}


async def test_photos_never_go_to_a_forgotten_check_in(bot):
    """Owner 2026-12-29: today's photos landed on a draft from three weeks before that was never published."""
    e, keys = await joined_week(bot)
    svc, tz = bot.checkin_svc, get_zone("America/Chicago")
    ed = await svc.open(e.id, USER, MON_9PM)
    await svc.mark(ed, list(keys.values()), EntryStatus.DONE)
    monday = ed.day

    async def day_at(now):
        got = await svc.photo_editor(GUILD, USER, now, tz)
        return got and got.day
    assert await day_at(MON_9PM + timedelta(hours=4)) == monday                 # 1 AM, still working on it
    assert await day_at(MON_9PM + timedelta(days=2)) == date(2027, 1, 6)        # Wednesday's photos: Wednesday
    assert await day_at(MON_9PM + timedelta(days=14)) is None                   # another week, not signed up
    bot.clock.set(MON_9PM + timedelta(days=14))
    with pytest.raises(UserFacingError, match="Set your goals first"):
        await offer(bot, FakeInteraction(), photo_post(bot, 900))
    assert not (await svc.open(e.id, USER, MON_9PM, monday)).draft.pool         # the old check-in stays as it was


async def test_catching_up_on_an_older_day_keeps_its_photos(bot):
    e, keys = await joined_week(bot)
    wednesday = MON_9PM + timedelta(days=2)
    ed = await bot.checkin_svc.open(e.id, USER, wednesday, date(2027, 1, 4))
    await bot.checkin_svc.mark(ed, [keys["Gym"]], EntryStatus.DONE)
    got = await bot.checkin_svc.photo_editor(GUILD, USER, wednesday, get_zone("America/Chicago"))
    assert got.day == date(2027, 1, 4)


async def test_sundays_photos_still_work_on_monday(bot):
    await joined_week(bot)
    tz, monday = get_zone("America/Chicago"), datetime(2027, 1, 11, 15, 0, tzinfo=UTC)      # 9 AM Chicago
    assert (await bot.checkin_svc.photo_editor(GUILD, USER, monday, tz)).day == date(2027, 1, 10)


async def test_photos_first_then_the_goals(bot):
    """Owner 2026-12-29: it works in any order; nobody has to remember what goes first."""
    e, keys = await joined_week(bot)
    bot.clock.set(MON_9PM)
    i = FakeInteraction()
    await offer(bot, i, photo_post(bot, 901, 902))
    assert "2 photos saved!** Now pick the goals you did" in i.last() and f"mf:ci:pub:{e.id}:2027-01-04" in ids(i.view())
    d = f"{e.id}:2027-01-04"
    await press(bot, f"mf:ci:sel:{d}:0", values=[keys["Gym"], keys["Read"]])
    i = await press(bot, f"mf:ci:st:{d}:done")
    assert "needed" not in i.last() and i.last().count("📷 ✅") == 2 and "Photos:" not in i.last()
    ed = await bot.checkin_svc.open(e.id, USER, MON_9PM)
    assert {p.goal_key: p.attachment_id for p in ed.draft.proof} == {keys["Gym"]: 901, keys["Read"]: 902}
    i = await press(bot, f"mf:ci:proof:{d}")
    assert i.last() == ("**📷 Photos saved for Mon, Jan 4!**\n✅ Gym\n✅ Read\n\n"
                        "Last step: tap **✅ Finish my check-in** and publish it.")
    assert ids(i.view()) == [f"mf:ci:open:{d}", f"mf:ci:swap:{d}"]
    i = await press(bot, f"mf:ci:swap:{d}")
    assert "Gym: **photo 1**\nRead: **photo 2**" in i.last()
    await press(bot, f"mf:ci:adjg:{d}", values=[keys["Gym"]])
    i = await press(bot, f"mf:ci:adja:{d}:{keys['Gym']}", values=["902"])
    assert "Gym: **photo 2**\nRead: **photo 1**" in i.last()                      # one pick swaps both
    await press(bot, f"mf:ci:sel:{d}:0", values=[keys["Read"]])
    await press(bot, f"mf:ci:st:{d}:missed")
    ed = await bot.checkin_svc.open(e.id, USER, MON_9PM)
    assert [a.attachment_id for a in ed.draft.pool] == [901]                      # its photo waits, not lost
    i = await press(bot, f"mf:ci:pub:{d}")
    assert "Check-in published" in i.last()


async def test_one_goal_done_and_more_to_do_later(bot):
    e, keys = await joined_week(bot)
    bot.clock.set(MON_9PM)
    ed = await bot.checkin_svc.open(e.id, USER, MON_9PM)
    await bot.checkin_svc.mark(ed, [keys["Gym"]], EntryStatus.DONE)
    i = FakeInteraction()
    await offer(bot, i, photo_post(bot, 903))
    assert "✅ Gym\n\nStill doing more today? You can stop here" in i.last()
    assert ids(i.view()) == [f"mf:ci:open:{e.id}:2027-01-04"]                     # one photo: nothing to swap
    i = FakeInteraction()
    await offer(bot, i, photo_post(bot, 903))                                     # tapped twice: same answer
    assert "✅ Gym" in i.last() and "⚠️" not in i.last()


async def test_honor_members_are_told_no_photos_are_needed(bot):
    await two_goals(bot)
    await press(bot, "mf:su:mode:honor")
    await press(bot, "mf:su:confirm")
    bot.clock.set(MON_9PM)
    with pytest.raises(UserFacingError, match="not using photos this week"):
        await offer(bot, FakeInteraction(), photo_post(bot, 904))


async def test_some_goals_now_and_the_rest_later(bot):
    """Owner 2026-12-29: people should know they can mark 1 of 2 now; the check-in keeps it until they publish."""
    e, keys = await joined_week(bot)
    bot.clock.set(MON_9PM)
    d = f"{e.id}:2027-01-04"
    i = await press(bot, f"mf:trk:upd:{e.id}", ephemeral=False)
    assert "Pick the goals you did, then tap **✅ Done**.\n-# 💾 Only did some?" in i.last()
    await press(bot, f"mf:ci:sel:{d}:0", values=[keys["Read"]])
    i = await press(bot, f"mf:ci:st:{d}:done")
    assert "💾 **1 of 2 saved.** Come back later for the rest, then publish." in i.last()
    bot.clock.set(MON_9PM + timedelta(hours=11))                      # Tuesday 8 AM: still Monday's check-in
    i = await press(bot, f"mf:trk:upd:{e.id}", ephemeral=False)
    assert "Mon, Jan 4" in i.response.calls[0][1]["embed"].title and "1 of 2 saved" in i.last()
    await press(bot, f"mf:ci:sel:{d}:0", values=[keys["Gym"]])
    i = await press(bot, f"mf:ci:st:{d}:missed")
    assert "💾" not in i.last()                                       # all marked: nothing left to come back for
