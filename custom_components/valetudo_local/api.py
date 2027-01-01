"""Small asynchronous client for Valetudo's documented HTTP v2 API."""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import aiohttp

from .const import BASIC, CAP_BASE

MAX_MAP_BYTES = 12 * 1024 * 1024


class ApiError(Exception):
    """Connection or protocol error."""


class AuthenticationError(ApiError):
    """HTTP authentication needed or rejected."""


def normalize_url(value: str) -> str:
    """Accept an address or origin, but never a path or embedded credentials."""
    value = value.strip()
    if "://" not in value:
        # Bare IPv6 addresses need brackets.
        if value.count(":") > 1 and not value.startswith("["):
            value = "[" + value + "]"
        value = "http://" + value
    try:
        parts = urlsplit(value)
        if (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
            or parts.path not in ("", "/")
            or parts.query or parts.fragment
            or any(c.isspace() for c in value)
            or parts.port == 0
        ):
            raise ValueError
        host = parts.hostname
        if ":" in host:
            host = f"[{host}]"
        port = parts.port
        if port == (80 if parts.scheme == "http" else 443):
            port = None
        return f"{parts.scheme}://{host}" + (f":{port}" if port is not None else "")
    except ValueError as exc:
        raise ApiError("Enter an IP address, hostname or HTTP(S) origin") from exc


@dataclass(frozen=True)
class RobotInfo:
    system_id: str
    name: str
    manufacturer: str
    model: str
    version: str | None
    capabilities: frozenset[str]


class Client:
    def __init__(self, session: aiohttp.ClientSession, url: str,
                 username: str = "", password: str = "", timeout: float = 6):
        self.session = session
        self.url = normalize_url(url)
        try:
            self.auth = aiohttp.BasicAuth(username, password) if username else None
        except ValueError as exc:
            raise AuthenticationError("Invalid HTTP username") from exc
        self.timeout = aiohttp.ClientTimeout(total=timeout)

    async def request(self, path: str, *, payload: dict | None = None,
                      write: bool = False, max_bytes: int | None = None) -> Any:
        try:
            async with self.session.request(
                "PUT" if write else "GET",
                self.url + "/api/v2" + path,
                json=payload if write else None,
                auth=self.auth,
                timeout=self.timeout,
                allow_redirects=False,
            ) as response:
                if response.status in (401, 403):
                    raise AuthenticationError("Valetudo authentication required")
                if not 200 <= response.status < 300:
                    raise ApiError(f"{path}: HTTP {response.status}")
                if write:
                    return None
                if max_bytes is not None:
                    raw = bytearray()
                    async for chunk in response.content.iter_chunked(64 * 1024):
                        raw.extend(chunk)
                        if len(raw) > max_bytes:
                            raise ApiError(f"{path}: response too large")
                    return json.loads(raw)
                return await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError, UnicodeError) as exc:
            raise ApiError(f"Unable to read {path}") from exc

    async def optional(self, path: str, default=None):
        try:
            return await self.request(path)
        except ApiError:
            return default

    async def system_id(self) -> str:
        data = await self.request("/valetudo")
        if not isinstance(data, dict) or not isinstance(data.get("systemId"), str) or not data["systemId"].strip():
            raise ApiError("Not a compatible Valetudo v2 instance")
        return data["systemId"].strip().lower()

    async def verify(self, expected: str) -> None:
        if await self.system_id() != expected:
            raise ApiError("The IP address belongs to a different Valetudo robot")

    async def identify(self) -> RobotInfo:
        system_id = await self.system_id()
        robot, caps, custom, version = await asyncio.gather(
            self.request("/robot"),
            self.request("/robot/capabilities"),
            self.optional("/valetudo/config/customizations", {}),
            self.optional("/valetudo/version", {}),
        )
        if (not isinstance(robot, dict) or not isinstance(caps, list)
                or BASIC not in caps or not all(isinstance(cap, str) for cap in caps)):
            raise ApiError("The device does not advertise Valetudo robot capabilities")
        manufacturer = str(robot.get("manufacturer") or "Valetudo")
        model = str(robot.get("modelName") or "Robot vacuum")
        custom_name = custom.get("friendlyName") if isinstance(custom, dict) else None
        name = custom_name.strip() if isinstance(custom_name, str) and custom_name.strip() else (
            f"{manufacturer} {model} ({system_id})"
        )
        release = version.get("release") if isinstance(version, dict) else None
        return RobotInfo(system_id, name, manufacturer, model, release, frozenset(caps))

    async def attributes(self) -> list[dict]:
        result = await self.request("/robot/state/attributes")
        if not isinstance(result, list) or not all(isinstance(x, dict) for x in result):
            raise ApiError("Invalid robot state")
        return result

    async def map_data(self, expected: str) -> dict:
        await self.verify(expected)
        data = await self.request("/robot/state/map", max_bytes=MAX_MAP_BYTES)
        if not isinstance(data, dict):
            raise ApiError("Valetudo did not return a map")
        # Prevent a reassigned address from leaking another robot's map.
        await self.verify(expected)
        return data

    async def map_updates(self, expected: str):
        """Read the robot's live MapUpdated SSE events over one connection.

        Verify identity on both sides of connection establishment just as for
        REST map requests. Close the response when the consumer is cancelled.
        """
        await self.verify(expected)
        timeout = aiohttp.ClientTimeout(total=None, connect=self.timeout.total,
                                        sock_connect=self.timeout.total, sock_read=20)
        try:
            async with self.session.get(
                self.url + "/api/v2/robot/state/map/sse",
                auth=self.auth, headers={"Accept": "text/event-stream"},
                timeout=timeout, allow_redirects=False,
            ) as response:
                if response.status in (401, 403):
                    raise AuthenticationError("Valetudo authentication required")
                if response.status != 200 or response.content_type != "text/event-stream":
                    raise ApiError("Valetudo map stream is unavailable")
                await self.verify(expected)
                async for data in _map_events(response.content.iter_chunked(64 * 1024)):
                    yield data
        except (aiohttp.ClientError, TimeoutError, ValueError, UnicodeError) as exc:
            raise ApiError("Unable to read the Valetudo map stream") from exc

    async def command(self, expected: str, capability: str,
                      data: dict, suffix: str = "") -> None:
        # A stale DHCP lease must never cause a command on the wrong robot.
        await self.verify(expected)
        await self.request(CAP_BASE + capability + suffix, payload=data, write=True)


async def _map_events(chunks):
    """Parse Valetudo SSE without aiohttp's 128 KiB line-buffer limit.

    Large compressed-map JSON arrives on a single data line. Bound both
    partial lines and complete events, support CRLF and multi-line data,
    and ignore keepalive comments and events unrelated to map updates.
    """
    pending = bytearray()
    event = b""
    parts = []
    size = 0
    scan_from = 0
    async for chunk in chunks:
        pending.extend(chunk)
        consumed = 0
        while (end := pending.find(b"\n", scan_from)) != -1:
            line = bytes(pending[consumed:end]).rstrip(b"\r")
            consumed = end + 1
            scan_from = consumed
            if len(line) > MAX_MAP_BYTES + 16:
                raise ApiError("Map stream line too large")
            if not line:
                if event == b"MapUpdated" and parts:
                    try:
                        data = json.loads(b"\n".join(parts))
                    except (ValueError, UnicodeError) as exc:
                        raise ApiError("Invalid map stream data") from exc
                    if isinstance(data, dict):
                        yield data
                event, parts, size = b"", [], 0
            elif line.startswith(b"event:"):
                event = line[6:].lstrip(b" ")
            elif line.startswith(b"data:"):
                part = line[5:].lstrip(b" ")
                size += len(part) + 1
                if size > MAX_MAP_BYTES or len(parts) >= 4096:
                    raise ApiError("Map stream event too large")
                parts.append(part)
        # Keep the partial line and remember how far we already searched.
        if consumed:
            del pending[:consumed]
        scan_from = len(pending)
        if len(pending) > MAX_MAP_BYTES + 16:
            raise ApiError("Map stream line too large")


def state_values(attributes: list[dict]) -> dict:
    """Normalize state attributes without downloading or recording the map."""
    out: dict[str, Any] = {}
    for item in attributes:
        kind = item.get("__class")
        if kind == "StatusStateAttribute":
            out.update(status=item.get("value"), status_flag=item.get("flag"))
        elif kind == "BatteryStateAttribute":
            level = item.get("level")
            out["battery"] = level if isinstance(level, (int, float)) and 0 <= level <= 100 else None
            out["battery_flag"] = item.get("flag")
        elif kind == "PresetSelectionStateAttribute":
            if item.get("type") in ("fan_speed", "water_grade", "operation_mode"):
                out[item["type"]] = item.get("value")
        elif kind == "DockStatusStateAttribute":
            out["dock_status"] = item.get("value")
        elif kind == "AttachmentStateAttribute":
            if item.get("type") in ("dustbin", "watertank", "mop"):
                out["attached_" + item["type"]] = item.get("attached")
    return out


def consumable_values(items: Any) -> dict:
    result = {}
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict):
                continue
            remaining = item.get("remaining")
            if not isinstance(remaining, dict) or not isinstance(remaining.get("value"), (int, float)):
                continue
            key = f"{item.get('type', 'unknown')}_{item.get('subType') or 'all'}"
            result[key] = {"value": remaining["value"], "unit": remaining.get("unit")}
    return result
