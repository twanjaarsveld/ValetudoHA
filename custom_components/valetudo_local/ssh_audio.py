"""Optional, pinned-host SSH playback for Roborock S5 only.

No arbitrary command execution surface. Credentials never enter entity state.
"""
from __future__ import annotations

import asyncio
import secrets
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


async def check(coordinator, settings):
    """Authenticate with the pinned key and detect the firmware's sound player."""
    async with asyncio.timeout(20):
        conn = await _connect(coordinator, settings)
        async with conn:
            result = await conn.run("if [ -x /usr/bin/uart_test ] || [ -x /usr/bin/sox ]; then exit 0; else exit 1; fi", check=False, timeout=5)
            if result.exit_status != 0:
                raise ValueError("No supported sound player found on this robot")


async def play(coordinator, settings, wav):
    validate_wav(wav)
    # Fixed command, unique temporary file, no user-controlled shell arguments.
    path = "/tmp/valetudoha-" + secrets.token_hex(16) + ".wav"
    command = (f"umask 077; p='{path}'; trap 'rm -f \"$p\"' EXIT HUP INT TERM; "
               'cat > "$p" || exit 1; '
               'if [ -x /usr/bin/uart_test ]; then /usr/bin/uart_test -e "$p"; '
               'elif [ -x /usr/bin/sox ]; then /usr/bin/sox "$p" -d; else exit 1; fi')
    async with asyncio.timeout(60):
        conn = await _connect(coordinator, settings)
        async with conn:
            await conn.run(command, input=wav, check=True, timeout=45)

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
