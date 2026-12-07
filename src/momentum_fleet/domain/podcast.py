"""Weekly podcast rules (pure): which episode a voice note belongs to, and what counts as a usable note."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import PurePath

from .calendar import WeekId, get_zone

PODCAST_TZ = "America/Chicago"
MAX_SECONDS = 60                  # per voice note
MAX_BYTES = 8 * 1024 * 1024       # plenty for 60 seconds of phone audio
MAX_NOTES_PER_EPISODE = 6
AUDIO_EXTENSIONS = {".mp3", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".wav", ".webm", ".mp4", ".amr", ".3gp", ".caf"}


def episode_week(now: datetime, tz_name: str = PODCAST_TZ) -> WeekId:
    """The challenge week a note recorded now talks about. Monday still belongs to last week's episode
    (it's built Monday and posted Tuesday); from Tuesday on, notes are for the current week."""
    local = now.astimezone(get_zone(tz_name)).date()
    return WeekId.of(local - timedelta(days=1))


def is_audio(filename: str, content_type: str) -> bool:
    return (content_type or "").lower().startswith("audio/") or PurePath(filename or "").suffix.lower() in AUDIO_EXTENSIONS


def problem(filename: str, content_type: str, size: int, duration: float | None) -> str | None:
    """Why a file can't be used, or None. Texts are member-facing."""
    if not is_audio(filename, content_type):
        return "That file isn't audio. Record a voice memo on your phone and attach it (MP3, M4A, OGG or WAV)."
    if size > MAX_BYTES:
        return "That file is too big. Keep your voice note under 60 seconds."
    if duration is not None and duration > MAX_SECONDS + 1:
        return f"That note is {round(duration)} seconds. Please keep it to {MAX_SECONDS} seconds or less."
    return None


def safe_suffix(filename: str) -> str:
    suffix = PurePath(filename or "").suffix.lower()
    return suffix if suffix in AUDIO_EXTENSIONS else ".audio"


def prompt_index(week: WeekId, count: int) -> int:
    """Rotating weekly question: consecutive weeks get the next one, across year ends too."""
    return (week.monday.toordinal() // 7) % count


TEXT_MAX_WORDS = 150              # about a minute read aloud, like a voice note
THREAD_ARCHIVE_MINUTES = 10080    # the thread stays open a week (Discord's longest auto-archive)


def word_count(text: str) -> int:
    return len((text or "").split())

INVITE_SHARE = 0.5                # half the members are personally invited each Thursday (fair rotation)
