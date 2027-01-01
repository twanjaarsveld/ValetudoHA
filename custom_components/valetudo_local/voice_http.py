"""Admin-only voice editor API and expiring robot-download endpoint."""
from __future__ import annotations

import asyncio
import base64
import json
from time import monotonic

from aiohttp import web, ClientTimeout, ClientError
from homeassistant.components.http import HomeAssistantView
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.network import get_url
from homeassistant.helpers.storage import Store
from homeassistant.exceptions import HomeAssistantError

from .api import ApiError, state_values
from .const import DOMAIN, CAP_BASE
from .voice import (VOICE, CATALOG, MAX_PACK, MAX_WAV, PACK_TTL, PackDelivery, catalog_entries,
                    md5_hex, ssh_supported, voice_supported, voice_snapshot, validate_wav, wav_format)

VOICE_PATH = "/api/valetudoha/voice"


async def read_bounded(request, limit):
    body = bytearray()
    async for chunk in request.content.iter_chunked(65536):
        body.extend(chunk)
        if len(body) > limit:
            raise ValueError("File is too large")
    return bytes(body)


class VoiceDownloadView(HomeAssistantView):
    url = VOICE_PATH + "/download/{token}.pkg"
    name = "api:valetudoha:voice:download"
    requires_auth = False

    def __init__(self, delivery):
        self.delivery = delivery

    async def head(self, request, token):
        pack = self.delivery.get(token)
        if pack is None:
            raise web.HTTPNotFound()
        return web.Response(headers={"Content-Length": str(len(pack)), "Cache-Control": "no-store"},
                            content_type="application/octet-stream")

    async def get(self, request, token):
        pack = self.delivery.get(token)
        if pack is None:
            raise web.HTTPNotFound()
        return web.Response(body=pack, content_type="application/octet-stream",
                            headers={"Cache-Control": "no-store"})


class VoiceView(HomeAssistantView):
    url = VOICE_PATH + "/{action}"
    name = "api:valetudoha:voice"
    requires_auth = True

    def __init__(self, hass):
        self.hass = hass
        self.delivery = PackDelivery()
        self.catalog = {}
        self.catalog_time = 0
        self.lock = asyncio.Lock()

    def _robot(self, entity_id):
        entry = er.async_get(self.hass).async_get(entity_id)
        if not entry or entry.platform != DOMAIN or entry.domain != "vacuum":
            raise ValueError("Select a ValetudoHA vacuum")
        config = self.hass.config_entries.async_get_entry(entry.config_entry_id)
        coordinator = getattr(config, "runtime_data", None)
        if coordinator is None or not coordinator.last_update_success:
            raise ValueError("Robot is unavailable")
        return coordinator

    def _store(self, coordinator):
        return Store(self.hass, 1, f"{DOMAIN}.{coordinator._entry.entry_id}.ssh_audio", private=True, atomic_writes=True)

    def _backup(self, coordinator, name):
        # Per-slot backup of the very first original, private to HA. No write to shared paths.
        from .ssh_audio import sound_name
        return Store(self.hass, 1, f"{DOMAIN}.{coordinator._entry.entry_id}.voice_original.{sound_name(name)}", private=True, atomic_writes=True)

    async def _fetch(self, url, limit):
        session = async_get_clientsession(self.hass)
        async with session.get(url, allow_redirects=False, timeout=ClientTimeout(total=90)) as response:
            if response.status != 200:
                raise ValueError("Voice catalog server did not return a file")
            return await read_bounded(response, limit)

    async def _catalog(self):
        if not self.catalog or monotonic() - self.catalog_time > 600:
            self.catalog = catalog_entries(json.loads(await self._fetch(CATALOG, 2 * 1024 * 1024)))
            self.catalog_time = monotonic()
        return self.catalog

    async def post(self, request, action):
        if not request["hass_user"].is_admin:
            raise web.HTTPForbidden()
        try:
            if action == "catalog":
                async with self.lock:
                    entries = await self._catalog()
                return self.json({"packs": [{k: e[k] for k in ("id", "title", "language")} for e in entries.values()]})
            if action == "base":
                data = json.loads(await read_bounded(request, 4096))
                async with self.lock:
                    entry = (await self._catalog()).get(str(data.get("id")))
                    if not entry:
                        raise ValueError("Voice pack not found in the official catalog")
                    pack = await self._fetch(entry["url"], MAX_PACK)
                    if await self.hass.async_add_executor_job(md5_hex, pack) != entry["md5"]:
                        raise ValueError("Voice pack checksum did not match")
                return web.Response(body=pack, content_type="application/octet-stream", headers={"Cache-Control": "no-store"})
            coordinator = self._robot(request.query.get("entity_id", ""))
            if action == "install":
                if not voice_supported(coordinator.info):
                    raise ValueError("This robot does not support Roborock voice packs")
                pack = await read_bounded(request, MAX_PACK)
                await self._install(coordinator, pack)
                return self.json({"message": "Voice pack sent. Check the robot's installation status."})
            if action not in ("ssh_status", "ssh_probe", "ssh_save", "ssh_remove", "play", "sounds", "sound", "replace", "restore") or not ssh_supported(coordinator.info):
                raise ValueError("This action is unavailable on this robot")
            store = self._store(coordinator)
            if action == "ssh_status":
                settings = await store.async_load()
                return self.json({"configured": bool(settings), "fingerprint": settings.get("fingerprint") if settings else None})
            if action == "ssh_remove":
                await store.async_remove()
                return self.json({"configured": False})
            from . import ssh_audio
            if action == "ssh_probe":
                return self.json(await ssh_audio.probe(coordinator))
            if action == "ssh_save":
                data = json.loads(await read_bounded(request, 65536))
                private, host_key = data.get("private_key"), data.get("host_key")
                if not isinstance(private, str) or not private or not isinstance(host_key, str) or not host_key:
                    raise ValueError("Upload the private key and confirm the SSH host key")
                if not isinstance(data.get("passphrase", ""), str):
                    raise ValueError("Invalid key passphrase")
                # Re-probe so we never save an unconfirmed key after an address change.
                observed = await ssh_audio.probe(coordinator)
                if observed["public_key"] != host_key:
                    raise ValueError("The SSH host key changed; verify it and try again")
                settings = {"private_key": private, "host_key": host_key,
                            "passphrase": data.get("passphrase", ""), "fingerprint": observed["fingerprint"]}
                await ssh_audio.check(coordinator, settings)
                await store.async_save(settings)
                return self.json({"configured": True, "fingerprint": observed["fingerprint"]})
            settings = await store.async_load()
            if not settings:
                raise ValueError("Configure the SSH key first")
            if action == "sounds":
                sounds = await ssh_audio.list_sounds(coordinator, settings)
                return self.json({"sounds": sounds})
            if action in ("sound", "replace", "restore"):
                name = ssh_audio.sound_name(request.query.get("sound"))
                backup = self._backup(coordinator, name)
                if action == "sound":
                    wav = await ssh_audio.read_sound(coordinator, settings, name)
                    return web.Response(body=wav, content_type="audio/wav", headers={"Cache-Control": "no-store"})
                if coordinator.updating or coordinator.voice_busy or coordinator._command_lock.locked():
                    raise ValueError("Robot is busy")
                async with coordinator._command_lock:
                    if coordinator.updating or coordinator.voice_busy:
                        raise ValueError("Robot is updating")
                    await coordinator.client.verify(coordinator.info.system_id)
                    status = state_values(await coordinator.client.attributes()).get("status")
                    if status not in ("idle", "docked", "charging"):
                        raise ValueError("Dock the robot before changing sounds")
                    original = await ssh_audio.read_sound(coordinator, settings, name)
                    saved = await backup.async_load()
                    if action == "restore":
                        if not saved:
                            raise ValueError("No original backup for this sound yet")
                        wav = base64.b64decode(saved["wav"], validate=True)
                    else:
                        wav = await read_bounded(request, MAX_WAV)
                        if wav_format(wav) != wav_format(original):
                            raise ValueError("Replacement must match the sample rate of the existing WAV")
                        if not saved:
                            # Back up before replacing; any backup failure aborts the write.
                            original_record = {"wav": base64.b64encode(original).decode("ascii")}
                            await backup.async_save(original_record)
                            if await backup.async_load() != original_record:
                                raise ValueError("Could not verify the original backup; no sound was changed")
                    await ssh_audio.replace_sound(coordinator, settings, name, wav)
                    if await ssh_audio.read_sound(coordinator, settings, name) != wav:
                        raise ValueError("Robot did not verify the replacement; restore the backup")
                return self.json({"message": "Original restored" if action == "restore" else "Sound replaced. Original saved in Home Assistant."})
            wav = await read_bounded(request, MAX_WAV)
            validate_wav(wav)
            if coordinator.updating or coordinator._command_lock.locked():
                raise ValueError("Robot is busy")
            async with coordinator._command_lock:
                if coordinator.updating or getattr(coordinator, "voice_busy", False):
                    raise ValueError("Robot is updating")
                await ssh_audio.play(coordinator, settings, wav)
            return self.json({"message": "Audio playback finished"})
        except (ValueError, ApiError, ClientError, TimeoutError, HomeAssistantError) as exc:
            # Never include credentials, URL tokens or underlying SSH exception text.
            if action.startswith("ssh_") or action in ("play", "sounds", "sound", "replace", "restore"):
                message = str(exc) if type(exc) is ValueError else "SSH operation failed. Check the key, host fingerprint, robot network and sound player."
            else:
                message = str(exc) if type(exc) is ValueError else "Voice operation failed. Check the robot and network."
            return self.json_message(message, 400)
        except Exception:
            # AsyncSSH errors can include internal key/command details; do not disclose them.
            return self.json_message("Voice operation failed. Check the selected file, robot and network.", 400)

    async def _install(self, coordinator, pack):
        if coordinator.updating or coordinator._command_lock.locked():
            raise ValueError("Robot is busy")
        async with coordinator._command_lock:
            if coordinator.updating or coordinator.voice_busy:
                raise ValueError("Robot is already updating")
            await coordinator.client.verify(coordinator.info.system_id)
            status = state_values(await coordinator.client.attributes()).get("status")
            voice = voice_snapshot(await coordinator.client.request(CAP_BASE + VOICE))
            if status not in ("docked", "charging", "idle") or not voice or voice["status"] not in ("idle", "error"):
                raise ValueError("Dock the robot or wait until it is idle before installing a voice pack")
            try:
                origin = get_url(self.hass, allow_external=False, allow_cloud=False, prefer_external=False).rstrip("/")
            except HomeAssistantError as exc:
                raise ValueError("Set Home Assistant's local URL so the robot can download the pack") from exc
            token = self.delivery.add(coordinator.info.system_id, pack)
            self.hass.loop.call_later(PACK_TTL, self.delivery.remove, token)
            try:
                checksum = await self.hass.async_add_executor_job(md5_hex, pack)
                await coordinator.client.command(coordinator.info.system_id, VOICE,
                    {"action": "download", "url": origin + VOICE_PATH + "/download/" + token + ".pkg",
                     "language": "va", "hash": checksum})
                coordinator._voice_pending_until = monotonic() + 30
            except Exception:
                self.delivery.remove(token)
                raise
        await coordinator.async_request_refresh()


def register_voice_views(hass):
    view = VoiceView(hass)
    hass.http.register_view(view)
    hass.http.register_view(VoiceDownloadView(view.delivery))
