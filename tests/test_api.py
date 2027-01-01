"""Regression tests against four isolated in-process HTTP robots (no HA required)."""
import asyncio
from contextlib import aclosing
import importlib
import io
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

from aiohttp import web, ClientSession, BasicAuth
from PIL import Image

# Load the API-only modules without importing Home Assistant's entrypoint.
package = types.ModuleType("valetudo_local")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components" / "valetudo_local")]
sys.modules["valetudo_local"] = package

from valetudo_local.api import ApiError, AuthenticationError, Client, normalize_url, state_values, consumable_values
from valetudo_local.discovery import adapter_networks, validated_network, scan
from valetudo_local.updater import Updater, READY, CURRENT, APPLY, DOWNLOADING, IDLE, ERROR, updater_snapshot


from valetudo_local.map_image import MAX_OUTPUT, MapRenderer, map_refresh_interval, render_map
from valetudo_local.map_feed import MapFeed, extract_positions
from valetudo_local.update_schedule import UpdateCheckSchedule, interval_choice, eligible_for_check


MAP = {
    "__class": "ValetudoMap", "size": {"x": 500, "y": 400}, "pixelSize": 5,
    "metaData": {"version": 2, "nonce": "sample"},
    "layers": [
        {"type": "floor", "compressedPixels": [20, 20, 20, 20, 21, 20]},
        {"type": "segment", "compressedPixels": [25, 22, 16, 25, 23, 16],
         "metaData": {"segmentId": "1", "name": "Living room"}},
        {"type": "wall", "compressedPixels": [20, 19, 20]},
    ],
    "entities": [
        {"type": "robot_position", "points": [150, 110]},
        {"type": "charger_location", "points": [105, 105]},
        {"type": "path", "points": [100, 100, 150, 110]},
    ],
}


class MockRobot:
    def __init__(self, number, auth=False):
        self.uid = f"TestRobot{number}"
        self.name = f"Roborock S5 {number}"
        self.release = "2026.10.0"
        self.target = "2026.12.0"
        self.status = "docked"
        self.battery = 85 + number
        self.auth = auth
        self.state = IDLE
        self.actions = []
        self.runner = None
        self.map_entities = MAP["entities"]
        self.sse_requests = 0

    async def serve(self):
        app = web.Application()
        app.router.add_route("*", "/api/v2/{path:.*}", self.respond)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        site = web.TCPSite(self.runner, "127.0.0.1", 0)
        await site.start()
        self.url = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
        return self

    async def respond(self, request):
        if self.auth and request.headers.get("Authorization") != BasicAuth("test", "secret").encode():
            return web.Response(status=401)
        p = request.match_info["path"]
        if request.method == "GET":
            if p == "valetudo":
                return web.json_response({"systemId": self.uid, "embedded": True})
            if p == "valetudo/config/customizations":
                return web.json_response({"friendlyName": self.name})
            if p == "valetudo/version":
                return web.json_response({"release": self.release, "commit": "abc"})
            if p == "robot":
                return web.json_response({"manufacturer": "Roborock", "modelName": "S5"})
            if p == "robot/capabilities":
                return web.json_response(["BasicControlCapability", "FanSpeedControlCapability"])
            if p == "robot/state/attributes":
                return web.json_response([
                    {"__class": "BatteryStateAttribute", "level": self.battery, "flag": "charging"},
                    {"__class": "StatusStateAttribute", "value": self.status, "flag": "none"},
                    {"__class": "PresetSelectionStateAttribute", "type": "fan_speed", "value": "medium"},
                ])
            if p == "robot/state/map":
                return web.json_response({**MAP, "entities": self.map_entities, "metaData": {**MAP["metaData"], "robot": self.uid}})
            if p == "robot/state/map/sse":
                self.sse_requests += 1
                response = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
                await response.prepare(request)
                await response.write(b": sse-keep-alive\n")
                # A line larger than aiohttp's normal line-read buffer, fragmented.
                first = {**MAP, "metaData": {"robot": self.uid, "large": "a" * 150_000}}
                second = {**MAP, "entities": self.map_entities, "metaData": {"robot": self.uid}}
                for frame in (first, second):
                    data = ("event: MapUpdated\r\ndata: " + json.dumps(frame) + "\r\n\r\n").encode()
                    for i in range(0, len(data), 4000):
                        await response.write(data[i:i+4000])
                return response
            if p == "updater/state":
                state = {"__class": self.state, "busy": False, "metaData": {}}
                if self.state in (READY, APPLY, DOWNLOADING):
                    state["version"] = self.target
                else:
                    state["currentVersion"] = self.release
                if self.state == ERROR:
                    state["message"] = "mock error"
                return web.json_response(state)
        if request.method == "PUT":
            payload = await request.json()
            self.actions.append((p, payload))
            if p == "updater":
                action = payload["action"]
                if action == "check":
                    self.state = READY
                if action == "download":
                    self.state = APPLY
                if action == "apply":
                    self.release = self.target
                    self.state = CURRENT
            return web.Response(status=200, text="OK")
        return web.Response(status=404)


class ApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.robots = [await MockRobot(i).serve() for i in range(1, 5)]
        self.session = ClientSession()

    async def asyncTearDown(self):
        await self.session.close()
        for robot in self.robots:
            await robot.runner.cleanup()

    async def test_four_robots_keep_distinct_names_and_ids(self):
        infos = await asyncio.gather(*(Client(self.session, robot.url).identify() for robot in self.robots))
        self.assertEqual(len({info.system_id for info in infos}), 4)
        self.assertEqual([x.name for x in infos], [f"Roborock S5 {x}" for x in range(1, 5)])

    async def test_scan_detects_four_robots_and_ignores_non_valetudo(self):
        from ipaddress import IPv4Network
        endpoints = {f"http://192.168.10.{i}": r.url for i, r in enumerate(self.robots, 1)}

        def fake_lan(session, url, timeout):
            if url not in endpoints:
                class OtherDevice:
                    async def identify(self):
                        raise ApiError("Not a robot")
                return OtherDevice()
            return Client(session, endpoints[url], timeout=timeout)

        with patch("valetudo_local.discovery.Client", side_effect=fake_lan):
            found = await scan(self.session, [IPv4Network("192.168.10.0/29")])
        self.assertEqual(len(found), 4)
        self.assertEqual([info.name for url, info in found], [r.name for r in self.robots])

    async def test_control_only_target_robot(self):
        client = Client(self.session, self.robots[2].url)
        info = await client.identify()
        await client.command(info.system_id, "BasicControlCapability", {"action": "home"})
        self.assertEqual(self.robots[2].actions, [("robot/capabilities/BasicControlCapability", {"action": "home"})])
        self.assertTrue(all(not r.actions for i, r in enumerate(self.robots) if i != 2))

    async def test_stale_ip_never_sends_command(self):
        client = Client(self.session, self.robots[1].url)
        with self.assertRaises(ApiError):
            await client.command("testrobot1", "BasicControlCapability", {"action": "start"})
        self.assertEqual(self.robots[1].actions, [])

    async def test_state_parsing(self):
        data = state_values(await Client(self.session, self.robots[0].url).attributes())
        self.assertEqual(data["battery"], 86)
        self.assertEqual(data["status"], "docked")
        self.assertEqual(data["fan_speed"], "medium")
        self.assertEqual(consumable_values([{"type":"brush","subType":"main","remaining":{"value":900,"unit":"minutes"}}]),
                         {"brush_main": {"value":900,"unit":"minutes"}})

    async def test_map_data_is_targeted_and_embedded(self):
        r = self.robots[2]
        client = Client(self.session, r.url)
        data = await client.map_data(r.uid.lower())
        im = Image.open(io.BytesIO(render_map(data)))
        self.assertEqual(im.format, "PNG")
        self.assertEqual(json.loads(im.info["ValetudoMap"]), data)
        self.assertEqual(data["metaData"]["robot"], r.uid)
        self.assertGreater(im.width, 0)
        self.assertTrue(all(not robot.actions for robot in self.robots))
        with self.assertRaises(ApiError):
            await client.map_data(self.robots[0].uid.lower())

    async def test_live_map_robot_position_and_path_change(self):
        r = self.robots[2]
        client = Client(self.session, r.url)
        first = await client.map_data(r.uid.lower())
        frame1 = render_map(first)
        self.assertEqual(frame1, render_map(first))
        r.map_entities = [
            {"type": "robot_position", "points": [185, 115]},
            {"type": "charger_location", "points": [105, 105]},
            {"type": "path", "points": [100, 100, 150, 110, 185, 115]},
        ]
        second = await client.map_data(r.uid.lower())
        frame2 = render_map(second)
        self.assertNotEqual(frame1, frame2)
        im1 = Image.open(io.BytesIO(frame1))
        im2 = Image.open(io.BytesIO(frame2))
        self.assertNotEqual(im1.tobytes(), im2.tobytes())
        self.assertEqual(json.loads(im2.info["ValetudoMap"])["entities"], r.map_entities)
        self.assertEqual((await Client(self.session, self.robots[0].url).map_data(
            self.robots[0].uid.lower()))["entities"], MAP["entities"])

    async def test_sse_stream_large_frames_and_robot_isolation(self):
        r = self.robots[2]
        r.auth = True
        r.map_entities = [{"__class": "PointMapEntity", "type": "robot_position",
                           "points": [185, 115], "metaData": {"angle": 45}}]
        client = Client(self.session, r.url, "test", "secret")
        async with aclosing(client.map_updates(r.uid.lower())) as stream:
            first = await asyncio.wait_for(anext(stream), 3)
            second = await asyncio.wait_for(anext(stream), 3)
            self.assertEqual(len(first["metaData"]["large"]), 150_000)
            self.assertEqual(first["metaData"]["robot"], r.uid)
            self.assertEqual(extract_positions(second)["robot_position"].attributes,
                             {"x": 185, "y": 115, "angle": 45})
        self.assertEqual(r.sse_requests, 1)
        self.assertEqual(sum(other.sse_requests for other in self.robots if other is not r), 0)
        async with aclosing(client.map_updates("wrong_robot")) as stream:
            with self.assertRaises(ApiError):
                await anext(stream)
        self.assertEqual(r.sse_requests, 1)
        async with aclosing(Client(self.session, r.url).map_updates(r.uid.lower())) as stream:
            with self.assertRaises(AuthenticationError):
                await anext(stream)

    async def test_basic_auth(self):
        r = self.robots[0]
        r.auth = True
        with self.assertRaises(AuthenticationError):
            await Client(self.session, r.url).identify()
        self.assertEqual((await Client(self.session, r.url, "test", "secret").identify()).name, r.name)

    async def test_check_and_install_only_selected_robot(self):
        r = self.robots[1]
        up = Updater(Client(self.session, r.url), r.uid.lower())
        state = await up.check()
        self.assertEqual(state["state"], READY)
        await up.install(r.target)
        self.assertEqual(r.release, r.target)
        self.assertEqual([body["action"] for p,body in r.actions], ["check", "download", "apply"])
        self.assertTrue(all(not robot.actions for robot in self.robots if robot != r))

    async def test_automatic_check_only_never_downloads_or_applies(self):
        r = self.robots[0]
        client = Client(self.session, r.url)
        up = Updater(client, r.uid.lower())
        schedule = UpdateCheckSchedule()
        data = state_values(await client.attributes())
        data["updater"] = await up.state()
        self.assertTrue(schedule.due("weekly", 1000))
        self.assertTrue(eligible_for_check(data))
        result = await up.check()
        schedule.succeeded(1000)
        self.assertEqual(result["state"], READY)
        self.assertEqual(r.actions, [("updater", {"action": "check"})])
        self.assertNotEqual(r.release, r.target)
        self.assertFalse(schedule.due("weekly", 1001))
        data["updater"] = result
        self.assertFalse(eligible_for_check(data))
        self.assertTrue(all(not robot.actions for robot in self.robots[1:]))

    async def test_update_blocked_away_from_dock(self):
        r = self.robots[3]
        r.state = READY
        r.status = "cleaning"
        up = Updater(Client(self.session, r.url), r.uid.lower())
        with self.assertRaisesRegex(ApiError, "charging dock"):
            await up.install(r.target)
        self.assertEqual(r.actions, [])

    async def test_wrong_version_blocked(self):
        r = self.robots[0]
        r.state = READY
        up = Updater(Client(self.session, r.url), r.uid.lower())
        with self.assertRaises(ApiError):
            await up.install("2028.01.0")
        self.assertEqual(r.actions, [])

    async def test_updater_refuses_replaced_ip(self):
        r = self.robots[1]
        up = Updater(Client(self.session, r.url), "testrobot1")
        with self.assertRaises(ApiError):
            await up.check()
        self.assertEqual(r.actions, [])


class ScheduleTests(unittest.TestCase):
    def test_intervals_and_default(self):
        for choice, seconds in (("hourly", 3600), ("daily", 86400), ("weekly", 604800)):
            s = UpdateCheckSchedule()
            self.assertTrue(s.due(choice, 1000))
            s.succeeded(1000)
            self.assertFalse(s.due(choice, 1000 + seconds - 1))
            self.assertTrue(s.due(choice, 1000 + seconds))
        self.assertEqual(interval_choice(None), "weekly")
        self.assertEqual(interval_choice("invalid"), "weekly")
        self.assertFalse(UpdateCheckSchedule().due("off", 1000))

    def test_persistent_last_check(self):
        s = UpdateCheckSchedule()
        s.restore({"last_checked": 1000})
        self.assertFalse(s.due("weekly", 1001))
        self.assertTrue(s.due("weekly", 605800))
        self.assertTrue(s.due("weekly", 900))
        for value in (None, float("nan"), -1, "bad", True):
            invalid = UpdateCheckSchedule()
            invalid.restore({"last_checked": value})
            self.assertIsNone(invalid.last_checked)

    def test_idle_after_robot_restart_rechecks_without_waiting_a_week(self):
        s = UpdateCheckSchedule()
        s.restore({"last_checked": 1000})
        self.assertFalse(s.due("weekly", 2799, IDLE))
        self.assertTrue(s.due("weekly", 2800, IDLE))
        self.assertFalse(s.due("weekly", 2800, CURRENT))
        self.assertFalse(s.due("weekly", 2800, READY))
        self.assertFalse(s.due("off", 2800, IDLE))
        s.failed(2800)
        self.assertFalse(s.due("weekly", 4599, IDLE))
        self.assertTrue(s.due("weekly", 4600, IDLE))

    def test_retry_after_failure(self):
        s = UpdateCheckSchedule()
        s.failed(1000)
        self.assertFalse(s.due("hourly", 2799))
        self.assertTrue(s.due("hourly", 2800))
        s.succeeded(2800)
        self.assertFalse(s.due("hourly", 2801))
        self.assertTrue(s.due("hourly", 6400))

    def test_eligible_only_when_docked_and_idle(self):
        for state in (IDLE, ERROR, CURRENT):
            self.assertTrue(eligible_for_check({"status": "docked", "updater": {"state": state, "busy": False}}))
            self.assertFalse(eligible_for_check({"status": "docked", "updater": {"state": state, "busy": True}}))
            self.assertFalse(eligible_for_check({"status": "cleaning", "updater": {"state": state, "busy": False}}))
        for state in (READY, APPLY, DOWNLOADING, "disabled", "unknown"):
            self.assertFalse(eligible_for_check({"status": "docked", "updater": {"state": state, "busy": False}}))
        self.assertFalse(eligible_for_check(None))
        self.assertFalse(eligible_for_check({"status": "docked"}))


class UtilityTests(unittest.TestCase):
    def test_live_map_refresh_intervals(self):
        for status in ("cleaning", "returning", "manual_control", "idle", "paused"):
            self.assertEqual(map_refresh_interval(status), 2)
        self.assertEqual(map_refresh_interval("docked"), 10)
        self.assertEqual(map_refresh_interval("cleaning", online=False), 15)
        self.assertEqual(map_refresh_interval("cleaning", installing=True), 15)
        self.assertEqual(map_refresh_interval("cleaning", has_image=False), 5)

    def test_map_bounds_and_metadata(self):
        with self.assertRaises(ValueError):
            render_map({**MAP, "size": {"x": 999999, "y": 999999}})
        with self.assertRaises(ValueError):
            render_map({**MAP, "layers": []})
        im = Image.open(io.BytesIO(render_map(MAP)))
        self.assertEqual(json.loads(im.info["ValetudoMap"]), MAP)
        self.assertLessEqual(max(im.size), MAX_OUTPUT)
        self.assertEqual(im.mode, "RGBA")
        self.assertEqual(im.getpixel((0, 0))[3], 0)

    def test_normalize(self):
        self.assertEqual(normalize_url("192.168.1.2:80"), "http://192.168.1.2")
        self.assertEqual(normalize_url("https://vacuum.local:443/"), "https://vacuum.local")
        self.assertEqual(normalize_url("fd12::a"), "http://[fd12::a]")
        for invalid in ("", "ftp://robot.local", "http://a/b", "http://u:p@a", "http://a:0"):
            with self.assertRaises(ApiError):
                normalize_url(invalid)

    def test_network_scope(self):
        adapters = [{"enabled": True, "ipv4": [{"address":"192.168.20.76","network_prefix":16}]},
                    {"enabled": False, "ipv4": [{"address":"10.0.0.1","network_prefix":24}]}]
        self.assertEqual([str(x) for x in adapter_networks(adapters)], ["192.168.20.0/24"])
        for bad in ["8.8.8.0/24", "192.168.0.0/16", "127.0.0.1/32"]:
            with self.assertRaises(ValueError):
                validated_network(bad)

    def test_snapshot_no_private_internal_fields(self):
        result = updater_snapshot({"__class": READY, "version": "2026.12.0",
                                   "downloadPath": "/tmp/update", "downloadUrl": "secret"})
        self.assertNotIn("downloadPath", result)
        self.assertNotIn("downloadUrl", result)


if __name__ == "__main__":
    unittest.main()
