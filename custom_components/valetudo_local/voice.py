"""Roborock voice pack status, official catalog and temporary local delivery.

Catalog protocol inspired by Johannes Deml's MIT Voice Pack Manager.
Voice content is never bundled or fetched automatically.
"""
from __future__ import annotations

import hashlib
import io
import re
import secrets
import wave
from time import monotonic
from urllib.parse import urlsplit

VOICE = "VoicePackManagementCapability"
CATALOG = "https://cnbj2.fds.api.xiaomi.com/rubys/app/voice-pkg/info"
MAX_PACK = 40 * 1024 * 1024
MAX_WAV = 4 * 1024 * 1024
PACK_TTL = 300


def voice_supported(info):
    return VOICE in info.capabilities and info.manufacturer.lower() == "roborock"


def ssh_supported(info):
    # The audio player is known on S5 firmware. Do not try commands on other models.
    return info.manufacturer.lower() == "roborock" and info.model.lower() == "s5"


def voice_snapshot(raw):
    if not isinstance(raw, dict):
        return None
    op = raw.get("operationStatus")
    if not isinstance(op, dict):
        return None
    progress = op.get("progress")
    return {"language": str(raw.get("currentLanguage") or "unknown"),
            "status": str(op.get("type") or "unknown"),
            "progress": progress if type(progress) in (int, float) and 0 <= progress <= 100 else None}


def catalog_entries(raw):
    """Only permit catalog-supplied, HTTPS, same-host URLs; never arbitrary fetches."""
    result = {}
    rows = raw.get("voice_list", []) if isinstance(raw, dict) else []
    if not isinstance(rows, list):
        return result
    for item in rows[:500]:
        if not isinstance(item, dict):
            continue
        ident, url, md5 = item.get("voice_id"), item.get("voice_pkg_url"), item.get("voice_pkg_md5")
        if type(ident) is not int or not isinstance(url, str) or not isinstance(md5, str):
            continue
        try:
            u = urlsplit(url)
            if (u.scheme != "https" or u.hostname != urlsplit(CATALOG).hostname or u.port not in (None, 443)
                    or u.username or u.password or u.fragment or not u.path.endswith(".pkg")):
                continue
        except ValueError:
            continue
        if not re.fullmatch(r"[a-fA-F0-9]{32}", md5):
            continue
        title = str(item.get("voice_title") or item.get("lang") or ident)[:120]
        result[str(ident)] = {"id": str(ident), "title": title, "language": str(item.get("lang") or "")[:12],
                              "url": url, "md5": md5.lower()}
    return result


def md5_hex(data):
    # MD5 is the checksum required by the robot protocol; not a security primitive.
    return hashlib.md5(data, usedforsecurity=False).hexdigest()


def wav_format(data):
    if not 44 <= len(data) <= MAX_WAV:
        raise ValueError("Invalid WAV size")
    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            if (wav.getnchannels() != 1 or wav.getsampwidth() != 2 or not 8000 <= wav.getframerate() <= 48000
                    or not 1 <= wav.getnframes() <= wav.getframerate() * 45
                    or len(wav.readframes(wav.getnframes())) != wav.getnframes() * 2):
                raise ValueError("Use mono 16-bit PCM WAV, at most 45 seconds")
            return wav.getframerate()
    except (wave.Error, EOFError) as exc:
        raise ValueError("Invalid PCM WAV") from exc


def validate_wav(data):
    if wav_format(data) != 16000:
        raise ValueError("Live playback requires 16 kHz mono PCM WAV")


class PackDelivery:
    """Short-lived random URL storage, bounded to one pack per robot and four total."""
    def __init__(self):
        self._packs = {}

    def _expire(self):
        now = monotonic()
        for token, (expiry, _, _) in list(self._packs.items()):
            if expiry <= now:
                self._packs.pop(token, None)

    def add(self, robot_id, pack):
        self._expire()
        if not 32 < len(pack) <= MAX_PACK:
            raise ValueError("Voice pack is empty or too large")
        if any(owner == robot_id for _, owner, _ in self._packs.values()):
            raise ValueError("A voice pack is already being delivered to this robot; wait a few minutes")
        if len(self._packs) >= 4:
            raise ValueError("Too many voice pack transfers in progress")
        token = secrets.token_urlsafe(32)
        self._packs[token] = (monotonic() + PACK_TTL, robot_id, pack)
        return token

    def get(self, token):
        self._expire()
        item = self._packs.get(token)
        return item[2] if item else None

    def remove(self, token):
        self._packs.pop(token, None)
