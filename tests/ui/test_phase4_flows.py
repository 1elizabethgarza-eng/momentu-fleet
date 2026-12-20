"""Phase 4: theme posts, reflection prompts, rules/Get Started, Mindset Reset, /mydata and data requests."""

import json
import logging
from datetime import timedelta

import pytest
from test_flows import GUILD, ROOT, SETUP_CH, USER, W1, FakeInteraction, enroll_via_ui, ids, press
from test_phase3_flows import chi, make_bot, report

from momentum_fleet.domain.calendar import WeekId
from momentum_fleet.domain.themes import load_library
from momentum_fleet.render.leaderboard import render_leaderboard
from momentum_fleet.texts import community
from momentum_fleet.texts.approved import PRINCIPLE, REFLECTION_FOOTER
from momentum_fleet.ui.community_ui import mindset_view, post_rules_panel
from momentum_fleet.ui.router import dispatch

MAIN, RULES, MINDSET = 900, 901, 902
NEWBIE, ADMIN_OWNER = 77, 1


@pytest.fixture
async def bot(tmp_path):
    b = await make_bot(tmp_path, dry_run=True,
                       extra_channels={"main_board": MAIN, "read_rules": RULES})
    yield b
    await b.db.close()


def texts(bot, cid):
    return [m.content for m in bot.channels[cid].messages.values()]


async def tick_at(bot, when):
    bot.clock.set(when)
    await bot.worker.tick()


async def counts(bot):
    return {t: (await bot.db.fetchone(f"SELECT COUNT(*) AS n FROM {t}"))["n"]
            for t in ("audit_log", "drafts", "outbox", "members", "member_prefs_history")}


# ------------------------------------------------------------------ theme and reflection prompts


async def test_theme_is_in_the_new_week_goals_post_only_even_in_dry_run(bot):
    """Owner 2026-12-20: main-board had the same text again every Sunday."""
    await tick_at(bot, chi(2027, 1, 3, 8))       # Sunday 08:00 Chicago = shared announcement time
    await tick_at(bot, chi(2027, 1, 3, 8, 5))
    assert not texts(bot, MAIN)
    theme = load_library(ROOT / "themes.toml").for_week(WeekId(2027, 1))
    (panel,) = [m.embed for m in bot.channels[SETUP_CH].messages.values()]
    assert all(x in panel.description for x in (theme.line, theme.quote, PRINCIPLE)) and "W01" in panel.title
    assert (await bot.repos.themes.get(GUILD, WeekId(2027, 1))).name == theme.name  # frozen for the week


async def test_reflection_prompts_off_by_default_then_on(bot):
    for when in (chi(2027, 1, 4, 9), chi(2027, 1, 6, 9), chi(2027, 1, 10, 9)):
        await tick_at(bot, when)
    assert not [t for t in texts(bot, MAIN) if "reflection" in t.lower() or "New week" in t]
    with pytest.raises(ValueError, match="on/off"):
        await bot.admin_svc.set_setting(GUILD, ADMIN_OWNER, "reflection_prompts", "maybe", bot.clock.now())
    await bot.admin_svc.set_setting(GUILD, ADMIN_OWNER, "reflection_prompts", "on", bot.clock.now())
    theme = load_library(ROOT / "themes.toml").for_week(WeekId(2027, 2))
    for when in (chi(2027, 1, 11, 9), chi(2027, 1, 11, 10), chi(2027, 1, 13, 9), chi(2027, 1, 15, 9),
                 chi(2027, 1, 17, 9)):
        await tick_at(bot, when)
    prompts = [t for t in texts(bot, MAIN) if "reflection" in t.lower() or "New week" in t]
    assert len(prompts) == 3
    assert theme.name in prompts[0] and theme.question in prompts[1] and "Sunday reflection" in prompts[2]


# ------------------------------------------------------------------ rules and Get Started


async def test_rules_panel_is_pinned_and_replaced(bot):
    await post_rules_panel(bot)
    first = list(bot.channels[RULES].messages.values())[0]
    assert first.pinned and ids(first.view) == ["mf:gs:open"] and PRINCIPLE in first.content
    await post_rules_panel(bot)
    msgs = list(bot.channels[RULES].messages.values())
    assert not msgs[0].pinned and msgs[1].pinned


async def test_get_started_sets_timezone_and_mode(bot):
    i = await press(bot, "mf:gs:open", user=NEWBIE, ephemeral=False)          # no channel yet: intro first
    assert i.response.calls[0][1]["modal"].custom_id.startswith("mf:in:")
    await bot.repos.members.bind_channel(GUILD, NEWBIE, 9077, bot.clock.now())
    i = await press(bot, "mf:gs:open", user=NEWBIE, ephemeral=False)
    assert ids(i.view()) == ["mf:gs:tzs", "mf:gs:other"]
    zones = {o.value: o for o in i.view().children[0].options}
    assert "America/Los_Angeles" in zones and "Pacific" in zones["America/Los_Angeles"].label
    assert zones["America/Chicago"].description == "Now: 9:00 AM"          # FakeClock: Sunday 9 AM Chicago
    i = await press(bot, "mf:gs:tzs", user=NEWBIE, values=["America/Chicago"])
    assert "America/Chicago" in i.last()
    assert ids(i.view()) == ["mf:gs:mode:proof:America/Chicago", "mf:gs:mode:honor:America/Chicago"]
    i = await press(bot, "mf:gs:other", user=NEWBIE)                       # not listed: type a city
    assert i.response.calls[0][1]["modal"].custom_id == "mf:gs:tz"
    i = await press(bot, "mf:gs:tz", user=NEWBIE, modal=True, fields={"tz": "Europe/Londres"})
    assert "couldn't find" in i.last()
    i = await press(bot, "mf:gs:tz", user=NEWBIE, modal=True, fields={"tz": "Europe/London"})
    assert ids(i.view()) == ["mf:gs:mode:proof:Europe/London", "mf:gs:mode:honor:Europe/London"]
    i = await press(bot, "mf:gs:mode:honor:Europe/London", user=NEWBIE)
    assert "Europe/London" in i.last() and "Honor" in i.last()
    prefs = await bot.members_svc.current(GUILD, NEWBIE, bot.clock.now())
    assert prefs.timezone == "Europe/London" and str(prefs.mode) == "honor"
    i = await press(bot, "mf:gs:open", user=NEWBIE, ephemeral=False)
    assert "You're set up" in i.last() and ids(i.view()) == ["mf:su:open"]


# ------------------------------------------------------------------ mindset reset


async def test_mindset_exercises_store_and_log_nothing(bot, caplog):
    """The channel and its panel are gone (owner 2026-12-12); old 💭 buttons still open the exercises privately."""
    assert ids(mindset_view()) == ["mf:mr:ex:overwhelmed", "mf:mr:ex:stuck", "mf:mr:ex:discouraged", "mf:mr:ex:fresh",
                                "mf:mr:ex:slipping"]
    before = await counts(bot)
    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger="momentum_fleet"):
        for key in community.MINDSET:
            i = await press(bot, f"mf:mr:ex:{key}", ephemeral=False)
            kind, kw = i.response.calls[0]
            assert kind == "send" and kw["ephemeral"] and community.SUPPORT_NOTE in kw["content"]
            assert ids(i.view()) == ["mf:mr:act"]
        i = await press(bot, "mf:mr:act")
        assert len(ids(i.view())) == len(community.SMALL_ACTIONS)
        i = await press(bot, "mf:mr:pick:2")
        assert community.SMALL_ACTIONS[2] in i.last() and ids(i.view()) == ["mf:mr:done", "mf:mr:later"]
        assert "You took a step" in (await press(bot, "mf:mr:done")).last()
        assert "That's okay" in (await press(bot, "mf:mr:later")).last()
    assert await counts(bot) == before
    assert [r for r in caplog.records if r.name.startswith("momentum_fleet")] == []


def test_mindset_copy_is_safe_and_complete():
    banned = ("cure", "vibration", "diagnos", "therapy", "medication", "pray", "god")
    for label, body in community.MINDSET.values():
        low = body.lower()
        assert not any(w in low for w in banned), label
        assert all(f"**{n}." in body for n in range(1, 7)), label
        assert "minute" in low and "small step" in low
        assert "breath" in low or label == "My goal keeps slipping", label
    assert "stop" in community.SUPPORT_NOTE and "professional" in community.SUPPORT_NOTE


# ------------------------------------------------------------------ /mydata


async def test_mydata_export_is_private_json(bot):
    eid = await enroll_via_ui(bot)
    await report(bot, eid, W1.monday, chi(2027, 1, 4, 20))
    i = await press(bot, "mf:md:exp")
    kind, kw = i.response.calls[0]
    assert kind == "send" and kw["ephemeral"]
    data = json.loads(kw["file"].fp.read().decode("utf-8"))
    assert data["user_id"] == USER and data["preferences"][0]["timezone"] == "America/Chicago"
    week = data["weeks"][0]
    assert week["week"] == "2027-W01" and [g["title"] for g in week["goals"]] == ["Gym", "Book pages"]
    assert week["check_ins"][0]["local_date"] == "2027-01-04"
    assert "Mindset" in data["not_stored"]


async def request_deletion(bot):
    i = await press(bot, "mf:md:del")
    assert ids(i.view()) == ["mf:md:delok", "mf:md:x"]
    i = await press(bot, "mf:md:delok")
    assert "sent to the admins" in i.last()
    assert "already" in (await press(bot, "mf:md:delok")).last()
    return (await bot.privacy_svc.pending())[0].id


async def test_anonymize_keeps_scores_without_identity(bot):
    eid = await enroll_via_ui(bot)
    await report(bot, eid, W1.monday, chi(2027, 1, 4, 20))
    await bot.repos.drafts.save(GUILD, USER, "checkin", "x", {"a": 1}, bot.clock.now())
    rid = await request_deletion(bot)
    assert "Only Momentum Crew admins" in (await press(bot, f"mf:dr:dec:{rid}:anonymize")).last()
    i = await press(bot, f"mf:dr:dec:{rid}:anonymize", user=ADMIN_OWNER)
    assert "cannot be undone" in i.last() and ids(i.view())[0] == f"mf:dr:ok:{rid}:anonymize"
    i = await press(bot, f"mf:dr:ok:{rid}:anonymize", user=ADMIN_OWNER)
    assert "anonymize** done" in i.last()
    e = await bot.repos.enrollments.get(eid)
    assert e.user_id < 0
    assert [g.title for g in await bot.repos.enrollments.goals(eid)] == ["Goal 1", "Goal 2"]
    assert await bot.repos.members.get(GUILD, USER) is None
    assert await bot.repos.members.prefs_for(GUILD, USER, WeekId(9999, 1)) is None
    assert await bot.repos.drafts.load(GUILD, USER, "checkin", "x") is None
    assert len(await bot.repos.checkins.reports(eid)) == 1  # history kept
    eligible, *_ = await bot.accountability.leaderboard_data(W1, preview=True)
    theme = load_library(ROOT / "themes.toml").themes[0]
    text = "\n".join(render_leaderboard(week=W1, theme=theme, eligible=eligible, lost_ids=[], withdrawn=0,
                                        updated_at=None, tz=bot.clock.now().tzinfo))
    assert "former member" in text and f"<@{USER}>" not in text and f"<@{e.user_id}>" not in text
    assert any("anonymized" in m.content for m in bot.fake_users[USER].dms)
    assert "already handled" in (await press(bot, f"mf:dr:ok:{rid}:delete", user=ADMIN_OWNER)).last()
    # pending reminders for the member are cancelled
    assert not [x for x in await bot.repos.outbox.by_status(GUILD, "pending") if f":{USER}:" in x.dedupe_key]


async def test_delete_removes_everything(bot):
    eid = await enroll_via_ui(bot)
    await report(bot, eid, W1.monday, chi(2027, 1, 4, 20))
    rid = await request_deletion(bot)
    await press(bot, f"mf:dr:ok:{rid}:delete", user=ADMIN_OWNER)
    assert await bot.repos.enrollments.get(eid) is None
    assert (await bot.db.fetchone("SELECT COUNT(*) AS n FROM goal_snapshot"))["n"] == 0
    assert (await bot.db.fetchone("SELECT COUNT(*) AS n FROM daily_report"))["n"] == 0
    assert await bot.repos.members.get(GUILD, USER) is None
    audit = await bot.db.fetchall("SELECT actor_id, target FROM audit_log")
    assert all(r["actor_id"] != USER and str(USER) not in r["target"].split(":")[0] for r in audit)


async def test_deny_keeps_data(bot):
    eid = await enroll_via_ui(bot)
    rid = await request_deletion(bot)
    await press(bot, f"mf:dr:ok:{rid}:deny", user=ADMIN_OWNER)
    assert (await bot.repos.enrollments.get(eid)).user_id == USER


# ------------------------------------------------------------------ retention and admin theme


async def test_abandoned_drafts_purged_after_30_days(bot):
    await bot.repos.drafts.save(GUILD, USER, "weekly_setup", "old", {"a": 1}, bot.clock.now())
    await tick_at(bot, bot.clock.now() + timedelta(days=29))
    assert await bot.repos.drafts.load(GUILD, USER, "weekly_setup", "old") is not None
    await tick_at(bot, bot.clock.now() + timedelta(days=2))
    assert await bot.repos.drafts.load(GUILD, USER, "weekly_setup", "old") is None


async def test_admin_theme_override_only_for_future_weeks(bot):
    admin = bot.tree.get_command("admin", guild=bot.guild_obj)
    cmd = admin.get_command("theme")
    i = FakeInteraction(user=ADMIN_OWNER)
    await cmd.callback(i, "2027-W03", "Purpose")
    assert "Purpose" in i.last()
    assert (await bot.repos.themes.get(GUILD, WeekId(2027, 3))).name == "Purpose"
    i = FakeInteraction(user=ADMIN_OWNER)
    await cmd.callback(i, "2026-W53", "Purpose")
    assert "already started" in i.last()
    i = FakeInteraction(user=ADMIN_OWNER)
    await cmd.callback(i, "2027-W04", "Nope")
    assert "No theme named" in i.last()


async def test_receipt_footer_unchanged_and_dm_buttons_route(bot):
    i = FakeInteraction("mf:mr:ex:stuck", ephemeral=False)
    i.guild_id = None
    assert await dispatch(bot, i)
    assert REFLECTION_FOOTER.startswith("💬 Daily Reflection (Optional)")
