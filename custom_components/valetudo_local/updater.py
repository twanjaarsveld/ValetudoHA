"""Drive the robot's built-in updater, never flash vendor firmware."""
from __future__ import annotations

import asyncio
from time import monotonic

from .api import ApiError, AuthenticationError, Client, state_values

PREFIX = "ValetudoUpdater"
IDLE = PREFIX + "IdleState"
ERROR = PREFIX + "ErrorState"
READY = PREFIX + "ApprovalPendingState"
DOWNLOADING = PREFIX + "DownloadingState"
APPLY = PREFIX + "ApplyPendingState"
DISABLED = PREFIX + "DisabledState"
CURRENT = PREFIX + "NoUpdateRequiredState"
KNOWN_STATES = {IDLE, ERROR, READY, DOWNLOADING, APPLY, DISABLED, CURRENT}


def updater_snapshot(raw) -> dict | None:
    """Only keep safe, UI-useful values (not internal paths or download URLs)."""
    if not isinstance(raw, dict) or raw.get("__class") not in KNOWN_STATES:
        return None
    meta = raw.get("metaData")
    progress = meta.get("progress") if isinstance(meta, dict) else None
    if not isinstance(progress, (int, float)) or not 0 <= progress <= 100:
        progress = None
    return {
        "state": raw["__class"], "busy": raw.get("busy") is True,
        "version": raw.get("version"), "current": raw.get("currentVersion"),
        "changelog": raw.get("changelog"), "message": raw.get("message"),
        "error": raw.get("type"), "progress": progress,
    }


class Updater:
    def __init__(self, client: Client, system_id: str):
        self.client = client
        self.system_id = system_id

    async def state(self):
        await self.client.verify(self.system_id)
        state = updater_snapshot(await self.client.request("/updater/state"))
        if state is None:
            raise ApiError("Valetudo returned an unknown updater state")
        return state

    async def action(self, action):
        await self.client.verify(self.system_id)
        await self.client.request("/updater", payload={"action": action}, write=True)

    async def docked(self):
        await self.client.verify(self.system_id)
        state = state_values(await self.client.attributes())
        if state.get("status") != "docked":
            raise ApiError("Return the robot to its charging dock before updating")

    async def check(self):
        state = await self.state()
        if state["state"] in (READY, APPLY):
            return state
        if state["state"] not in (IDLE, ERROR, CURRENT) or state["busy"]:
            raise ApiError("The updater is disabled or busy")
        await self.docked()
        await self.action("check")
        deadline = monotonic() + 90
        while monotonic() < deadline:
            state = await self.state()
            if state["state"] == ERROR:
                raise ApiError(f"Update check failed: {state['message'] or state['error'] or 'unknown error'}")
            if state["state"] in (READY, CURRENT) and not state["busy"]:
                return state
            await asyncio.sleep(2)
        raise ApiError("Update check timed out; consult the robot's updater")

    async def install(self, target: str, report=lambda state: None):
        state = await self.state()
        if state["version"] != target or state["state"] not in (READY, APPLY) or state["busy"]:
            raise ApiError("The selected release is no longer ready; check for updates again")
        await self.docked()
        if state["state"] == READY:
            await self.action("download")
        deadline = monotonic() + 600
        while monotonic() < deadline:
            state = await self.state()
            report(state)
            if state["state"] == ERROR:
                raise ApiError(f"Download failed: {state['message'] or state['error'] or 'unknown error'}")
            if state["state"] == APPLY and state["version"] == target and not state["busy"]:
                break
            if state["state"] not in (READY, DOWNLOADING, APPLY):
                raise ApiError("Download did not complete; check the robot's updater")
            if state["version"] != target:
                raise ApiError("The robot's pending update version changed")
            await asyncio.sleep(2)
        else:
            raise ApiError("Download timed out; no apply command was sent")
        await self.docked()
        # Re-read pending state immediately before the final apply.
        state = await self.state()
        if state["state"] != APPLY or state["version"] != target or state["busy"]:
            raise ApiError("Update is not ready to apply")
        try:
            await self.action("apply")
        except AuthenticationError:
            raise
        except ApiError:
            # The robot may have restarted before returning HTTP 200.
            # Never repeat apply automatically; confirm the running version.
            pass
        deadline = monotonic() + 240
        while monotonic() < deadline:
            await asyncio.sleep(3)
            try:
                state = await self.state()
                answer = await self.client.request("/valetudo/version")
            except AuthenticationError:
                raise
            except ApiError:
                continue
            if state["state"] == ERROR:
                raise ApiError(f"Install failed: {state['message'] or state['error'] or 'unknown error'}")
            report(state)
            if isinstance(answer, dict) and target in (answer.get("release"), answer.get("commit")):
                return
            if state["current"] == target:
                return
        raise ApiError("Could not verify the installed version after restart; check the robot before retrying")
