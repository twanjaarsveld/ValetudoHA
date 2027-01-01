"""Regression tests for the shared map feed, positions and cached renderer."""
import asyncio
import copy
import io
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

from PIL import Image

if "valetudo_local" not in sys.modules:
    package = types.ModuleType("valetudo_local")
    package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components" / "valetudo_local")]
    sys.modules["valetudo_local"] = package

from valetudo_local.api import ApiError, _map_events
from valetudo_local.map_feed import MapFeed, extract_positions
from valetudo_local.map_image import MapRenderer

MAP = {
    "size": {"x": 1000, "y": 1000}, "pixelSize": 5,
    "layers": [{"type":"floor", "compressedPixels": [40, y, 80] if y == 40 else [40, 40, 80, 40, y, 80]}
               for y in range(40, 120)],
    "entities": [
        {"__class":"PointMapEntity","type":"robot_position","points":[250,250],"metaData":{"angle":0}},
        {"__class":"PointMapEntity","type":"charger_location","points":[220,220]},
        {"type":"path","points":[220,220,250,250]},
    ],
}

def shifted():
    raw = copy.deepcopy(MAP)
    raw["entities"][0]["points"] = [280, 280]
    raw["entities"][0]["metaData"]["angle"] = 90
    raw["entities"][2]["points"].extend([280,280])
    return raw


class FakeHass:
    def async_create_background_task(self, coro, name):
        return asyncio.create_task(coro, name=name)


class FakeClient:
    def __init__(self, fail_stream=False):
        self.rest_count = 0
        self.stream_count = 0
        self.active_streams = 0
        self.fail_stream = fail_stream
        self.raw = MAP
        self.entered = asyncio.Event()
        self.cleaned = asyncio.Event()
        self.frames = asyncio.Queue()

    async def map_data(self, expected):
        assert expected == "mockrobot"
        self.rest_count += 1
        return self.raw

    async def map_updates(self, expected):
        assert expected == "mockrobot"
        self.stream_count += 1
        if self.fail_stream:
            raise ApiError("unsupported")
        self.active_streams += 1
        self.entered.set()
        try:
            while True:
                yield await self.frames.get()
        finally:
            self.active_streams -= 1
            self.cleaned.set()


class FakeCoordinator:
    def __init__(self, client):
        self.client = client
        self.info = types.SimpleNamespace(system_id="mockrobot")
        self.last_update_success = True
        self.updating = False
        self.data = {"status": "cleaning"}
        self.listeners = set()

    def async_add_listener(self, listener):
        self.listeners.add(listener)
        return lambda: self.listeners.discard(listener)

    def notify(self):
        for listener in tuple(self.listeners):
            listener()


class MapFeedTests(unittest.IsolatedAsyncioTestCase):
    async def test_shared_stream_positions_update_without_image_listener(self):
        client = FakeClient()
        coordinator = FakeCoordinator(client)
        feed = MapFeed(FakeHass(), coordinator)
        seen_a, seen_b = [], []
        changed = asyncio.Event()
        def first():
            seen_a.append(dict(feed.positions))
            changed.set()
        def second():
            seen_b.append(dict(feed.positions))
        remove_a = feed.async_add_listener(first)
        remove_b = feed.async_add_listener(second)
        try:
            await asyncio.wait_for(client.entered.wait(), 1)
            self.assertEqual(client.rest_count, 1)
            self.assertEqual(client.stream_count, 1)
            self.assertEqual(feed.positions["robot_position"].state, "250, 250")
            changed.clear()
            await client.frames.put(shifted())
            await asyncio.wait_for(changed.wait(), 1)
            self.assertEqual(feed.positions["robot_position"].attributes, {"x":280,"y":280,"angle":90})
            self.assertEqual(seen_a[-1], seen_b[-1])
            self.assertEqual(feed.positions["charger_location"].attributes, {"x":220,"y":220})
            remove_b()
            self.assertEqual(client.active_streams, 1)
            coordinator.updating = True
            coordinator.notify()
            await asyncio.wait_for(client.cleaned.wait(), 1)
            self.assertFalse(feed.available)
            coordinator.updating = False
            coordinator.notify()
        finally:
            task = feed._task
            remove_a()
            remove_b()
            if task:
                await asyncio.gather(task, return_exceptions=True)
        self.assertEqual(client.active_streams, 0)
        self.assertEqual(len(coordinator.listeners), 0)

    async def test_unsupported_sse_falls_back_to_rest(self):
        client = FakeClient(fail_stream=True)
        coordinator = FakeCoordinator(client)
        feed = MapFeed(FakeHass(), coordinator)
        changed = asyncio.Event()
        calls = []
        def listener():
            calls.append(feed.positions["robot_position"].state)
            if calls[-1] == "280, 280":
                changed.set()
        # Shorten just the polling interval for the test, not the stream retry.
        with patch("valetudo_local.map_feed.map_refresh_interval", return_value=.02):
            remove = feed.async_add_listener(listener)
            try:
                for _ in range(100):
                    if client.stream_count:
                        break
                    await asyncio.sleep(.01)
                client.raw = shifted()
                await asyncio.wait_for(changed.wait(), 1)
                self.assertEqual(client.stream_count, 1)
                self.assertGreaterEqual(client.rest_count, 2)
            finally:
                task = feed._task
                remove()
                await asyncio.gather(task, return_exceptions=True)

    async def test_parser_fragmentation_comments_ignored_and_size_bounded(self):
        async def chunks(raw):
            for i in range(0, len(raw), 7):
                yield raw[i:i+7]
        wire = (b": sse-keep-alive\n"
                b"event: Ignored\ndata: {\"discard\": true}\n\n"
                b"event: MapUpdated\r\ndata: {\"entities\":\r\ndata: []}\r\n\r\n"
                b"event: MapUpdated\ndata: null\n\n")
        self.assertEqual([x async for x in _map_events(chunks(wire))], [{"entities": []}])
        with patch("valetudo_local.api.MAX_MAP_BYTES", 64):
            with self.assertRaises(ApiError):
                _ = [x async for x in _map_events(chunks(b"data: " + b"a"*100))]


class MapRenderTests(unittest.TestCase):
    def test_positions_validate_and_preserve_contract(self):
        positions = extract_positions(MAP)
        self.assertEqual(positions["robot_position"].state, "250, 250")
        self.assertEqual(positions["robot_position"].attributes, {"x":250,"y":250,"angle":0})
        self.assertEqual(positions["charger_location"].state, "220, 220")
        self.assertNotIn("angle", positions["charger_location"].attributes)
        self.assertEqual(extract_positions({"entities":[
            {"type":"robot_position","points":[True,12]},
            {"type":"charger_location","points":[float("nan"),12]},
            {"__class":"PathMapEntity","type":"robot_position","points":[1,2]},
        ]}), {})

    def test_renderer_reuses_base_updates_pose_and_embeds_exact_raw_map(self):
        renderer = MapRenderer()
        raw = copy.deepcopy(MAP)
        first = renderer.render(raw)
        cached = renderer._base
        newer = shifted()
        second = renderer.render(newer)
        self.assertIs(renderer._base, cached)
        a, b = Image.open(io.BytesIO(first)), Image.open(io.BytesIO(second))
        self.assertEqual(a.size, b.size)
        self.assertNotEqual(a.tobytes(), b.tobytes())
        self.assertEqual(json.loads(b.info["ValetudoMap"]), newer)
        self.assertEqual(b.mode, "RGBA")
        self.assertEqual(b.getpixel((0,0))[3], 0)
        newer = copy.deepcopy(newer)
        newer["layers"][0]["compressedPixels"][2] = 81
        renderer.render(newer)
        self.assertIsNot(renderer._base, cached)
