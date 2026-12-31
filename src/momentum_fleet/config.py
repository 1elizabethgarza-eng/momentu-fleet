"""Runtime configuration: secrets and paths from the environment / .env, server IDs from config.toml.

config.toml only *seeds* the database on first start; afterwards /admin configure edits the stored values.
Production refuses to start unless persistence is explicitly and safely configured.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .db.repos.guilds import ALL_CHANNEL_KEYS, RETIRED_CHANNEL_KEYS, GuildSettings
from .domain.calendar import is_valid_timezone

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
DEFAULT_TEST_DB = Path.home() / "MomentumFleetRuntime" / "data" / "momentum_fleet_test.sqlite3"


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class AppConfig:
    token: str
    env: str               # "test" | "production"
    db_path: Path
    dry_run: bool
    guild: GuildSettings
    warnings: tuple[str, ...] = ()
    proof_latest_post: bool = False   # proof option A; needs the privileged Message Content intent (owner approval)
    themes_path: Path = Path("themes.toml")
    voice_thread: bool = False        # podcast answers in a thread; needs the Message Content intent too
    server_members: bool = False      # 👀 Watching from the Dock; needs the Server Members intent (owner 2026-12-12)
    reminder_threads: frozenset[int] = frozenset()   # 💌 My reminders: members in the pilot (owner 2026-12-19)
    reminder_threads_all: bool = False               # ... or everyone
    checkins_as_member: bool = False  # check-ins show the member's name and picture; needs Manage Webhooks (12-20)
    online_dots: bool = False         # 🟢 on the quick-goals card; needs the Presence + Server Members intents (12-20)
    crew_news: bool = False           # 📻 the spoken show under Monday's results; needs GOOGLE_TTS_KEY (owner 2026-12-30)
    voice_key: str = ""               # secret: never print or log it
    review_required: bool = True      # last week's review before confirming a new week's goals (owner 2026-12-20)

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    def __repr__(self) -> str:  # never print the token
        return (f"AppConfig(env={self.env!r}, db_path={str(self.db_path)!r}, dry_run={self.dry_run}, "
                f"guild={self.guild.guild_id})")


def read_env_file(path: Path) -> dict[str, str]:
    """Minimal KEY=VALUE parser (comments, blank lines, optional quotes). No variable expansion."""
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for lineno, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ConfigError(f"{path.name} line {lineno}: expected KEY=VALUE")
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def _bool(text: str, name: str) -> bool:
    t = text.strip().lower()
    if t in ("1", "true", "yes", "on"):
        return True
    if t in ("0", "false", "no", "off"):
        return False
    raise ConfigError(f"{name} must be true or false, not {text!r}")


def _id(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigError(f"{name} must be a numeric Discord ID (got {value!r})")
    return value


def _hhmm(text: str, name: str) -> str:
    parts = text.split(":")
    if len(parts) != 2 or not all(p.isdigit() for p in parts) or not (0 <= int(parts[0]) < 24 and 0 <= int(parts[1]) < 60):
        raise ConfigError(f"{name} must be HH:MM in 24-hour time (got {text!r})")
    return f"{int(parts[0]):02d}:{int(parts[1]):02d}"


def parse_guild_toml(data: dict, dry_run: bool) -> GuildSettings:
    g = data.get("guild", {})
    ch = data.get("channels", {})
    sc = data.get("schedule", {})
    lim = data.get("limits", {})
    feat = data.get("features", {})

    guild_id = _id(g.get("id", 0), "guild.id")
    if guild_id == 0:
        raise ConfigError("guild.id is not set in config.toml")
    ch = {k: v for k, v in ch.items() if k not in RETIRED_CHANNEL_KEYS}   # old config files keep working
    unknown = set(ch) - set(ALL_CHANNEL_KEYS)
    if unknown:
        raise ConfigError(f"Unknown [channels] keys: {', '.join(sorted(unknown))}")

    s = GuildSettings(guild_id)
    s.channels = {k: _id(v, f"channels.{k}") for k, v in ch.items() if v}
    s.admin_role_ids = {_id(v, "guild.admin_role_ids") for v in g.get("admin_role_ids", []) if v}
    s.admin_user_ids = {_id(v, "guild.admin_user_ids") for v in g.get("admin_user_ids", []) if v}
    s.alert_channel_id = _id(g.get("alert_channel_id", 0), "guild.alert_channel_id")

    weekday = str(sc.get("announcement_weekday", s.announcement_weekday)).lower()
    if weekday not in WEEKDAYS:
        raise ConfigError(f"schedule.announcement_weekday must be a weekday name (got {weekday!r})")
    s.announcement_weekday = weekday
    s.announcement_time = _hhmm(str(sc.get("announcement_time", s.announcement_time)), "schedule.announcement_time")
    for key in ("announcement_timezone", "board_timezone"):
        tz = str(sc.get(key, getattr(s, key)))
        if not is_valid_timezone(tz):
            raise ConfigError(f"schedule.{key}: {tz!r} is not a valid IANA time zone such as America/Chicago")
        setattr(s, key, tz)
    s.leaderboard_delay_min = int(sc.get("leaderboard_delay_minutes", s.leaderboard_delay_min))
    s.max_goals = int(lim.get("max_goals", s.max_goals))
    if not 25 <= s.max_goals <= 50:
        raise ConfigError("limits.max_goals must be between 25 and 50")
    s.late_correction_weeks = int(lim.get("late_correction_weeks", s.late_correction_weeks))
    s.reflection_prompts = bool(feat.get("reflection_prompts", False))
    s.dry_run = dry_run
    return s


def _inside_onedrive(path: Path) -> bool:
    return any(part.lower().startswith("onedrive") for part in path.resolve().parts)


def load(base_dir: Path | None = None, environ: dict[str, str] | None = None) -> AppConfig:
    base = base_dir or Path.cwd()
    env_file = read_env_file(base / ".env")
    real_env = dict(os.environ if environ is None else environ)
    merged = {**env_file, **real_env}  # real environment variables win over .env

    def get(name: str, default: str = "") -> str:
        return merged.get(name, default).strip()

    warnings: list[str] = []
    env = get("ENV", "test").lower()
    if env not in ("test", "production"):
        raise ConfigError("ENV must be 'test' or 'production'")

    token = get("DISCORD_TOKEN")
    if not token or token.startswith("paste-"):
        raise ConfigError("DISCORD_TOKEN is not set. Put your bot token in .env (never in chat or in git).")

    db_text = get("DB_PATH")
    if env == "production":
        if not db_text:
            raise ConfigError("Production requires an explicit DB_PATH on persistent storage.")
        db_path = Path(db_text)
        if not db_path.is_absolute():
            raise ConfigError("Production DB_PATH must be an absolute path.")
        if _inside_onedrive(db_path):
            raise ConfigError("DB_PATH must not be inside OneDrive (sync can corrupt a live SQLite database).")
    else:
        db_path = Path(db_text) if db_text else DEFAULT_TEST_DB
        if not db_path.is_absolute():
            db_path = (base / db_path).resolve()
        if _inside_onedrive(db_path):
            warnings.append("DB_PATH is inside OneDrive; move it outside OneDrive to avoid sync corruption.")

    dry_run = _bool(get("DRY_RUN", "true"), "DRY_RUN")

    cfg_path = Path(get("CONFIG_PATH", "config.toml"))
    if not cfg_path.is_absolute():
        cfg_path = base / cfg_path
    if not cfg_path.exists():
        raise ConfigError(f"{cfg_path.name} not found. Copy config.example.toml to config.toml and fill in the IDs.")
    try:
        data = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{cfg_path.name} is not valid TOML: {exc}") from exc
    guild = parse_guild_toml(data, dry_run)
    missing = guild.missing_channels()
    if missing:
        warnings.append(f"Channels not configured yet: {', '.join(missing)}")
    if not guild.admin_role_ids and not guild.admin_user_ids:
        warnings.append("No admin roles or users configured; /admin commands will only work for the server owner.")

    features = data.get("features", {})
    proof_latest_post = bool(features.get("proof_latest_post", False))
    if proof_latest_post:
        warnings.append("proof_latest_post is ON: enable the Message Content intent for this bot in the Developer Portal.")
    voice_thread = bool(features.get("voice_thread", False))
    if voice_thread:
        warnings.append("voice_thread is ON: enable the Message Content intent for this bot in the Developer Portal.")
    server_members = bool(features.get("server_members", False))
    if server_members:
        warnings.append("server_members is ON: enable the Server Members intent for this bot in the Developer Portal.")
    online_dots = bool(features.get("online_dots", False))
    if online_dots:
        warnings.append("online_dots is ON: enable the Presence and Server Members intents in the Developer Portal.")
    threads = features.get("reminder_threads", [])   # true = everyone, or a list of member IDs
    if not isinstance(threads, bool | list) or (isinstance(threads, list)
                                                and not all(type(u) is int for u in threads)):
        raise ConfigError("features.reminder_threads must be true, false or a list of member IDs")
    crew_news, voice_key = features.get("crew_news", False) is True, get("GOOGLE_TTS_KEY", "") or ""
    if crew_news and not voice_key:
        warnings.append("crew_news is ON but GOOGLE_TTS_KEY is not set: there will be no Crew News.")
    themes_path = Path(get("THEMES_PATH", "themes.toml"))
    if not themes_path.is_absolute():
        themes_path = base / themes_path
    return AppConfig(token, env, db_path, dry_run, guild, tuple(warnings), proof_latest_post, themes_path,
                     voice_thread, server_members, frozenset() if isinstance(threads, bool) else frozenset(threads),
                     threads is True, features.get("checkins_as_member", False) is True, online_dots,
                     crew_news, voice_key, features.get("review_required", True) is not False)
