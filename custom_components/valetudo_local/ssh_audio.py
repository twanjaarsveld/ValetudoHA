"""Optional, pinned-host SSH playback for Roborock S5 only.

No arbitrary command execution surface. Credentials never enter entity state.
"""
from __future__ import annotations

import asyncio
import secrets
import re
import shlex
from urllib.parse import urlsplit

import asyncssh

from .voice import validate_wav

# Old S5 Dropbear exposes RSA/SHA-1 host keys. Only allow them with an explicit pin.
SSH_PORT = 22
HOST_ALGS = "+ssh-rsa"
KEX_ALGS = "+diffie-hellman-group14-sha1,diffie-hellman-group1-sha1"


def _host(coordinator):
    return urlsplit(coordinator.client.url).hostname


async def probe(coordinator):
    await coordinator.client.verify(coordinator.info.system_id)
    async with asyncio.timeout(12):
        key = await asyncssh.get_server_host_key(_host(coordinator), port=SSH_PORT,
                    server_host_key_algs=HOST_ALGS, kex_algs=KEX_ALGS, config=None)
    if key is None:
        raise ValueError("Robot did not provide an SSH host key")
    return {"public_key": key.export_public_key().decode().strip(), "fingerprint": key.get_fingerprint()}


async def _connect(coordinator, settings):
    await coordinator.client.verify(coordinator.info.system_id)
    host_key = asyncssh.import_public_key(settings["host_key"])
    key = asyncssh.import_private_key(settings["private_key"], settings.get("passphrase") or None)
    return await asyncssh.connect(_host(coordinator), port=SSH_PORT, username="root", client_keys=[key],
        known_hosts=([host_key], [], []), agent_path=None, config=None, password=None,
        server_host_key_algs=HOST_ALGS, kex_algs=KEX_ALGS, signature_algs="+ssh-rsa",
        connect_timeout=10, login_timeout=10, encoding=None)


# Fixed executable paths on S5 firmware variants. Alternatives are only used
# when present, and no programs are installed or robot configuration changed.
PLAYERS = (
    ("sox", "/usr/bin/sox", ("{file}", "-d")),
    ("aplay", "/usr/bin/aplay", ("-q", "{file}")),
    ("aplay", "/bin/aplay", ("-q", "{file}")),
    ("uart_test", "/usr/bin/uart_test", ("-e", "{file}")),
    ("uart_test", "/opt/rockrobo/firmware/uart_test", ("-e", "{file}")),
)


class PlaybackError(ValueError):
    """Safe, stage-specific playback error; no remote output or credentials."""


def _player_script(path, size):
    """Build a portable fixed shell command; all input audio travels via stdin."""
    # Use numeric POSIX trap signals (some S5 firmware uses older BusyBox sh).
    # The file is not a voice slot and is always removed, even after errors.
    script = [
        f"umask 077; p={shlex.quote(path)}; trap 'rm -f \"$p\"' 0 1 2 15",
        'cat > "$p" || { printf "VALHA:UPLOAD_FAILED\\n"; exit 41; }',
        f'[ "$(wc -c < "$p")" -eq {size} ] || {{ printf "VALHA:SIZE_MISMATCH\\n"; exit 42; }}',
        'found=0',
    ]
    for name, executable, args in PLAYERS:
        command = " ".join([shlex.quote(executable)] + ['"$p"' if arg == "{file}" else shlex.quote(arg) for arg in args])
        script.append(
            f'if [ -x {shlex.quote(executable)} ]; then found=1; '
            f'{command} >&2; rc=$?; printf "VALHA:PLAYER:{name}:%s\\n" "$rc"; '
            'if [ "$rc" -eq 0 ]; then exit 0; fi; fi'
        )
    script.append('if [ "$found" -eq 0 ]; then exit 43; else exit 44; fi')
    return "; ".join(script)


def _playback_result(result):
    if result.exit_status == 0:
        return
    if result.exit_status == 41:
        raise PlaybackError("The robot could not write the temporary WAV file (check available space in /tmp)")
    if result.exit_status == 42:
        raise PlaybackError("The WAV transfer was incomplete; try a shorter recording")
    if result.exit_status == 43:
        raise PlaybackError("No supported audio player found on the robot (sox, aplay or uart_test). Voice editing via SSH still works.")
    # Only use known player names and numeric exit statuses from our own markers.
    # Never echo arbitrary SSH stdout/stderr or any private audio content.
    calls = re.findall(rb"^VALHA:PLAYER:(sox|aplay|uart_test):(\d{1,3})$", result.stdout or b"", re.M)
    attempts = ", ".join(f"{name.decode()} exit {int(code)}" for name, code in calls)
    stderr = (result.stderr or b"").lower()
    hint = ""
    if b"device or resource busy" in stderr or b"device busy" in stderr:
        hint = " The robot audio device is busy; try when docked and silent."
    elif b"permission denied" in stderr:
        hint = " The firmware denied access to the audio device."
    elif b"not found" in stderr or b"no such file" in stderr:
        hint = " A required firmware audio component is missing."
    elif b"invalid argument" in stderr or b"unsupported" in stderr:
        hint = " The player rejected the audio format or device."
    elif b"do not response signal" in stderr:
        hint = " The firmware audio service did not respond."
    if attempts:
        raise PlaybackError(f"Robot rejected playback ({attempts}).{hint}")
    raise PlaybackError(f"Robot audio command failed (exit {result.exit_status}).{hint}")


async def check(coordinator, settings):
    """Authenticate with the pinned key. Sound editing need not have a player."""
    async with asyncio.timeout(20):
        conn = await _connect(coordinator, settings)
        async with conn:
            result = await conn.run("test -d /mnt/data/rockrobo/sounds", check=False, timeout=5)
            if result.exit_status != 0:
                raise ValueError("SSH authenticated, but the S5 active sounds directory was not found")


async def play(coordinator, settings, wav):
    validate_wav(wav)
    path = "/tmp/valetudoha-" + secrets.token_hex(16) + ".wav"
    command = _player_script(path, len(wav))
    try:
        async with asyncio.timeout(75):
            conn = await _connect(coordinator, settings)
            async with conn:
                result = await conn.run(command, input=wav, check=False, timeout=65)
                _playback_result(result)
    except TimeoutError as exc:
        raise PlaybackError("Robot playback timed out. Its audio service may be busy; try a short clip while docked.") from exc

# S5's active sound directory, as also documented by Johannes Deml.
SOUND_DIR = "/mnt/data/rockrobo/sounds"


def sound_name(name):
    import re
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}\.wav", name):
        raise ValueError("Invalid sound name")
    return name


async def list_sounds(coordinator, settings):
    async with asyncio.timeout(20):
        conn = await _connect(coordinator, settings)
        async with conn:
            result = await conn.run(f'cd {SOUND_DIR} && for f in *.wav; do [ -f "$f" ] && [ ! -L "$f" ] && printf "%s\\n" "$f"; done', timeout=10, check=True)
    files = []
    for row in result.stdout.decode("ascii", errors="ignore").splitlines()[:1000]:
        try:
            files.append(sound_name(row))
        except ValueError:
            pass
    return sorted(set(files))


async def read_sound(coordinator, settings, name):
    from .voice import MAX_WAV
    name = sound_name(name)
    path = f"{SOUND_DIR}/{name}"
    async with asyncio.timeout(20):
        conn = await _connect(coordinator, settings)
        async with conn:
            # Bound data before returning it; skip symlinks and nonexistent files.
            async with conn.create_process(f"test -f '{path}' && test ! -L '{path}' && cat '{path}'", encoding=None) as proc:
                output = bytearray()
                while chunk := await proc.stdout.read(65536):
                    output.extend(chunk)
                    if len(output) > MAX_WAV:
                        proc.close()
                        raise ValueError("Original sound is too large")
                await proc.wait(check=True)
    return bytes(output)


async def replace_sound(coordinator, settings, name, wav):
    """Atomic replacement of one existing regular file, leaving all other sounds alone."""
    name = sound_name(name)
    path = f"{SOUND_DIR}/{name}"
    tmp = f"{SOUND_DIR}/.valetudoha-{secrets.token_hex(16)}.tmp"
    cmd = (f"p='{path}'; t='{tmp}'; trap 'rm -f \"$t\"' EXIT HUP INT TERM; "
           'test -f "$p" && test ! -L "$p" && cp -p "$p" "$t" && cat > "$t" && '
           'mv -f "$t" "$p"')
    async with asyncio.timeout(25):
        conn = await _connect(coordinator, settings)
        async with conn:
            await conn.run(cmd, input=wav, timeout=15, check=True)
