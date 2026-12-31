"""Text to speech with Google Cloud (owner 2026-12-30: "how I can make sure it doesn't cost anything").

Google's natural voices have a monthly free amount (1 million characters when this was written). The bot counts what
it sends and stops itself at MONTHLY_LIMIT, far below it. The key goes in a header and is never logged.
"""

from __future__ import annotations

import base64
import binascii
import logging
from datetime import datetime

import aiohttp

from ..db.repos import Repos

log = logging.getLogger(__name__)
URL = "https://texttospeech.googleapis.com/v1/text:synthesize"
VOICE = "en-US-Chirp3-HD-Aoede"
SPEED = 1.1                      # "a tiny bit faster"
MONTHLY_LIMIT = 50_000
TIMEOUT = aiohttp.ClientTimeout(total=180)      # the longest show takes Google about 50 seconds (measured 2026-12-30)


class VoiceError(RuntimeError):
    """No audio this time; the text says why (safe to log and to show an admin)."""


async def _ask_google(key: str, text: str) -> tuple[int, dict]:
    body = {"input": {"text": text}, "voice": {"languageCode": VOICE[:5], "name": VOICE},
            "audioConfig": {"audioEncoding": "MP3", "speakingRate": SPEED}}
    async with aiohttp.ClientSession(timeout=TIMEOUT) as http, \
            http.post(URL, json=body, headers={"X-Goog-Api-Key": key}) as resp:
        return resp.status, await resp.json(content_type=None)


async def speak(repos: Repos, key: str, text: str, now: datetime) -> bytes:
    """The text as an MP3. Letters are counted before they're sent, so a failed try counts too."""
    if not key:
        raise VoiceError("the Google voice key isn't set up yet")
    if not await repos.voice_usage.reserve(f"{now:%Y-%m}", len(text.encode()), MONTHLY_LIMIT):
        raise VoiceError(f"this month's own limit of {MONTHLY_LIMIT:,} letters is used up")
    try:
        status, data = await _ask_google(key, text)
    except (TimeoutError, aiohttp.ClientError, ValueError) as exc:
        raise VoiceError(f"Google's voice service didn't answer ({type(exc).__name__})") from None
    data = data if isinstance(data, dict) else {}
    if status != 200:
        error = data.get("error")
        why = error.get("status", "") if isinstance(error, dict) else ""
        raise VoiceError(f"Google's voice service said no ({status} {why})".replace(" )", ")"))
    try:
        audio = base64.b64decode(data.get("audioContent") or "", validate=True)
    except (binascii.Error, TypeError, ValueError):
        audio = b""
    if not audio:
        raise VoiceError("Google's voice service sent no audio")
    return audio
