from pathlib import Path

import pytest

from momentum_fleet import config as cfg

EXAMPLE = Path(__file__).resolve().parents[2] / "config.example.toml"

GOOD_TOML = """
[guild]
id = 111
admin_role_ids = [222]
[channels]
main_board = 333
daily_status = 444
[schedule]
announcement_time = "8:05"
board_timezone = "Europe/London"
"""


def make(tmp_path, toml=GOOD_TOML, env_text="DISCORD_TOKEN=abc.def\n"):
    (tmp_path / "config.toml").write_text(toml, encoding="utf-8")
    (tmp_path / ".env").write_text(env_text, encoding="utf-8")
    return tmp_path


def test_loads_test_config_with_defaults(tmp_path):
    c = cfg.load(make(tmp_path), environ={})
    assert c.env == "test" and c.dry_run is True
    assert c.db_path == cfg.DEFAULT_TEST_DB
    assert c.guild.guild_id == 111 and c.guild.channels == {"main_board": 333, "daily_status": 444}
    assert c.guild.announcement_time == "08:05" and c.guild.board_timezone == "Europe/London"
    assert any("read_rules" in w for w in c.warnings)
    assert "abc.def" not in repr(c)


def test_real_environment_overrides_env_file(tmp_path):
    c = cfg.load(make(tmp_path), environ={"DRY_RUN": "false"})
    assert c.dry_run is False and c.guild.dry_run is False


@pytest.mark.parametrize("env_text", ["", "DISCORD_TOKEN=paste-your-test-bot-token-here\n"])
def test_missing_token_refused(tmp_path, env_text):
    with pytest.raises(cfg.ConfigError, match="DISCORD_TOKEN"):
        cfg.load(make(tmp_path, env_text=env_text), environ={})


def test_production_requires_safe_db_path(tmp_path):
    base = make(tmp_path)
    with pytest.raises(cfg.ConfigError, match="explicit DB_PATH"):
        cfg.load(base, environ={"ENV": "production"})
    with pytest.raises(cfg.ConfigError, match="absolute"):
        cfg.load(base, environ={"ENV": "production", "DB_PATH": "data/x.sqlite3"})
    with pytest.raises(cfg.ConfigError, match="OneDrive"):
        cfg.load(base, environ={"ENV": "production", "DB_PATH": str(tmp_path / "OneDrive" / "x.sqlite3")})
    ok = cfg.load(base, environ={"ENV": "production", "DB_PATH": str(tmp_path / "data" / "x.sqlite3")})
    assert ok.is_production


@pytest.mark.parametrize("toml, msg", [
    ("[guild]\nid = 0\n", "guild.id"),
    ("[guild]\nid = 1\n[channels]\ngeneral = 5\n", "Unknown"),
    ("[guild]\nid = 1\n[schedule]\nboard_timezone = 'CST'\n", "time zone"),
    ("[guild]\nid = 1\n[schedule]\nannouncement_time = '25:00'\n", "HH:MM"),
    ("[guild]\nid = 1\n[limits]\nmax_goals = 80\n", "max_goals"),
    ("[guild]\nid = 'abc'\n", "numeric"),
])
def test_invalid_toml_values(tmp_path, toml, msg):
    with pytest.raises(cfg.ConfigError, match=msg):
        cfg.load(make(tmp_path, toml=toml), environ={})


def test_env_file_parser(tmp_path):
    p = tmp_path / ".env"
    p.write_text('# comment\n\nA="quoted value"\nB = plain \n', encoding="utf-8")
    assert cfg.read_env_file(p) == {"A": "quoted value", "B": "plain"}


def test_example_config_parses_once_ids_filled():
    text = EXAMPLE.read_text(encoding="utf-8").replace("id = 0 ", "id = 123 ", 1)
    import tomllib
    s = cfg.parse_guild_toml(tomllib.loads(text), dry_run=True)
    assert s.guild_id == 123 and s.channels == {}


def test_retired_mindset_channel_in_an_old_config_is_ignored():
    """Owner 2026-12-12: mindset-reset was removed; the server's config.toml still lists it."""
    import tomllib
    text = EXAMPLE.read_text(encoding="utf-8").replace("id = 0 ", "id = 123 ", 1)
    text = text.replace("mindset_reset = 0 ", "mindset_reset = 555 ", 1)
    assert "mindset_reset = 555" in text
    s = cfg.parse_guild_toml(tomllib.loads(text), dry_run=True)
    assert "mindset_reset" not in s.channels
