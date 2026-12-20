"""Bot shell tests with a mocked Discord transport (no network, no token)."""

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from momentum_fleet.bot import MomentumBot, make_intents
from momentum_fleet.clock import FakeClock
from momentum_fleet.config import AppConfig
from momentum_fleet.db.connection import Database
from momentum_fleet.db.repos import Repos
from momentum_fleet.db.repos.guilds import CHANNEL_KEYS, GuildSettings
from momentum_fleet.domain.permissions import BASE, REQUIRED
from momentum_fleet.services.admin_svc import AdminService
from momentum_fleet.services.member_svc import MemberService
from momentum_fleet.startup import permission_report
from momentum_fleet.ui import member_cmds

GUILD = 1000
NOW = datetime(2027, 1, 3, 15, 0, tzinfo=UTC)


ROOT = Path(__file__).resolve().parents[2]


def make_cfg(tmp_path: Path) -> AppConfig:
    return AppConfig("token-not-used", "test", tmp_path / "bot.sqlite3", True, GuildSettings(GUILD, admin_role_ids={77}),
                     themes_path=ROOT / "themes.toml")


@pytest.fixture
async def bot(tmp_path):
    b = MomentumBot(make_cfg(tmp_path), FakeClock(NOW))
    b.db = await Database.open(b.cfg.db_path)
    b.repos = Repos.of(b.db)
    b.members_svc = MemberService(b.repos)
    b.admin_svc = AdminService(b.repos)
    await b.repos.guilds.ensure_seeded(b.cfg.guild, NOW)
    b.wire_services()
    b.register_ui()
    yield b
    await b.db.close()


def interaction(user_id=42, role_ids=(), owner_id=1):
    i = MagicMock(spec=discord.Interaction)
    i.guild_id = GUILD
    i.user = SimpleNamespace(id=user_id, roles=[SimpleNamespace(id=r) for r in role_ids], bot=False)
    i.guild = SimpleNamespace(owner_id=owner_id, me=SimpleNamespace())
    i.response = MagicMock()
    i.response.send_message = AsyncMock()
    i.response.is_done = MagicMock(return_value=False)
    return i


def sent_text(i) -> str:
    args, kwargs = i.response.send_message.call_args
    assert kwargs.get("ephemeral") is True
    return args[0]


def test_no_privileged_intents():
    intents = make_intents()
    assert intents.guilds and not intents.message_content and not intents.members and not intents.presences


async def test_commands_registered_to_guild_only(bot):
    names = {c.name for c in bot.tree.get_commands(guild=bot.guild_obj)}
    assert names == {"setup", "timezone", "help", "admin", "weekly-setup", "checkin", "tracker", "history",
                     "pause", "resume", "mydata", "buddy", "intro", "Use as Proof"}   # back 2026-12-13
    assert bot.tree.get_commands() == []  # nothing global
    admin = bot.tree.get_command("admin", guild=bot.guild_obj)
    assert {c.name for c in admin.commands} == {"configure", "setting", "intro-forum", "bind-member", "status",
                                                "post-setup-panel",
                                                "rebuild-tracker", "post-pause-panel", "pause-review", "reconcile",
                                                "preview-board", "preview-weekly", "dry-run", "emoji-block",
                                                "backup-status",
                                                "post-rules", "theme", "data-requests",
                                                "correct-report", "pairs", "pairs-swap", "pairs-move", "pairs-run",
                                                "post-voice-call", "voice-notes"}


async def test_setup_command_saves_prefs(bot):
    cmd = bot.tree.get_command("setup", guild=bot.guild_obj)
    i = interaction()
    await cmd.callback(i, "America/Chicago", SimpleNamespace(value="honor"))
    assert "America/Chicago" in sent_text(i) and "this week" in sent_text(i)
    prefs = await bot.members_svc.current(GUILD, 42, NOW)
    assert prefs.timezone == "America/Chicago" and prefs.mode == "honor"


async def test_setup_rejects_ambiguous_zone(bot):
    cmd = bot.tree.get_command("setup", guild=bot.guild_obj)
    i = interaction()
    await cmd.callback(i, "CST", SimpleNamespace(value="proof"))
    assert "ambiguous" in sent_text(i)
    assert await bot.members_svc.current(GUILD, 42, NOW) is None


async def test_timezone_autocomplete_limits_to_25():
    choices = await member_cmds.timezone_autocomplete(None, "a")
    assert 0 < len(choices) <= 25


async def test_admin_check_denies_members_allows_admin_role(bot):
    admin = bot.tree.get_command("admin", guild=bot.guild_obj)
    status = admin.get_command("status")
    check = status.checks[0]
    assert not await check(interaction(role_ids=(5,)))
    assert await check(interaction(role_ids=(77,)))
    assert await check(interaction(user_id=1))  # guild owner
    other_guild = interaction(role_ids=(77,))
    other_guild.guild_id = 999
    assert not await check(other_guild)  # guild isolation


def fake_channel(name, granted):
    perms = SimpleNamespace(**{n: True for n in granted})
    return SimpleNamespace(name=name, permissions_for=lambda _me: perms)


def test_permission_report():
    s = GuildSettings(GUILD, channels={k: i + 1 for i, k in enumerate(CHANNEL_KEYS)})
    channels = {i + 1: fake_channel(k, REQUIRED[k])
                for i, k in enumerate(CHANNEL_KEYS)}
    channels[500] = fake_channel("ana-goals", BASE)  # missing pin + attach
    guild = SimpleNamespace(me=object(), get_channel=channels.get)
    problems = permission_report(guild, s, [500, 501])
    assert any("ana-goals" in p and "pin_messages" in p for p in problems)
    assert any("501" in p for p in problems)
    assert len(problems) == 2
    assert permission_report(None, s) and "not in the configured server" in permission_report(None, s)[0]


def test_permission_report_lists_unconfigured():
    guild = SimpleNamespace(me=object(), get_channel=lambda _id: None)
    problems = permission_report(guild, GuildSettings(GUILD))
    assert len(problems) == len(CHANNEL_KEYS) and all("not configured" in p for p in problems)
