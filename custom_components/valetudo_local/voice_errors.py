"""Safe user-facing diagnostics for the voice API."""
from __future__ import annotations

import asyncssh
from aiohttp import ClientError
from .api import ApiError
from .ssh_audio import PlaybackError

SSH_ACTIONS = {"ssh_status", "ssh_probe", "ssh_save", "ssh_remove", "sounds", "sound", "play", "replace", "restore"}


def voice_error_message(action, exc):
    # Known validation and playback errors contain only our own fixed messages.
    if isinstance(exc, PlaybackError) or type(exc) is ValueError:
        return str(exc)
    if isinstance(exc, asyncssh.HostKeyNotVerifiable):
        return "SSH host fingerprint no longer matches. Verify the robot address and host key."
    if isinstance(exc, asyncssh.PermissionDenied):
        return "SSH authentication rejected. Verify that this private key is authorized on the selected robot."
    if isinstance(exc, (asyncssh.KeyImportError, asyncssh.KeyEncryptionError)):
        return "Could not read the SSH private key. Use the .id_rsa file and its passphrase, not .pub or .ppk."
    if isinstance(exc, asyncssh.KeyExchangeFailed):
        return "SSH key exchange failed. The robot firmware and SSH library could not agree on an algorithm."
    if isinstance(exc, TimeoutError):
        return "The robot or network timed out. Try again with a shorter audio file."
    if isinstance(exc, asyncssh.ProcessError):
        return f"The robot rejected the SSH {action} command (exit {exc.exit_status}). Check firmware, permissions and free space."
    if isinstance(exc, (asyncssh.ConnectionLost, asyncssh.ChannelOpenError, OSError)):
        return "SSH connection failed or was closed by the robot. Check its network and port 22." if action in SSH_ACTIONS else "Unable to read or write the voice pack."
    if isinstance(exc, ApiError):
        return "The Valetudo API could not verify the selected robot. Check the robot connection."
    if isinstance(exc, ClientError):
        return "The voice service could not reach its destination. Check the network connection."
    if isinstance(exc, asyncssh.Error):
        return f"SSH {action} failed ({type(exc).__name__}). Check the robot SSH service."
    return f"Voice {action} failed ({type(exc).__name__}). See Home Assistant Settings → System → Logs."
