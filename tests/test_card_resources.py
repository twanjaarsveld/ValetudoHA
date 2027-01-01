"""Exercise the same resource storage API used by Home Assistant."""
import sys
import types
import unittest
from pathlib import Path

if "valetudo_local" not in sys.modules:
    package = types.ModuleType("valetudo_local")
    package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components" / "valetudo_local")]
    sys.modules["valetudo_local"] = package

from valetudo_local.card_resources import CARD_URL, async_ensure_card_resource


class FakeStorage:
    def __init__(self, items=()):
        self.items = [dict(x) for x in items]
        self.loaded = False
        self.created = []
        self.updated = []

    async def async_get_info(self):
        self.loaded = True
        return {"resources": len(self.items)}

    def async_items(self):
        if not self.loaded:
            raise RuntimeError("Storage is not yet loaded")
        return self.items

    async def async_create_item(self, item):
        self.created.append(item)
        self.items.append({"id": "test", "url": item["url"], "type": item["res_type"]})

    async def async_update_item(self, item_id, updates):
        self.updated.append((item_id, updates))
        item = next(x for x in self.items if x["id"] == item_id)
        item.update(url=updates["url"], type=updates["res_type"])


class CardResourceTests(unittest.IsolatedAsyncioTestCase):
    async def test_registers_once_with_storage_loaded(self):
        storage = FakeStorage()
        await async_ensure_card_resource(storage)
        await async_ensure_card_resource(storage)
        self.assertEqual(storage.created, [{"url": CARD_URL, "res_type": "module"}])
        self.assertEqual(storage.updated, [])

    async def test_upgrades_old_or_manual_resource_in_place(self):
        unrelated = {"id": "b", "url": "/hacsfiles/button-card/button-card.js", "type": "module"}
        storage = FakeStorage([
            {"id": "a", "url": "/valetudoha/valetudoha-card.js?v=0.1.4", "type": "module"},
            unrelated,
        ])
        await async_ensure_card_resource(storage)
        self.assertEqual(storage.created, [])
        self.assertEqual(storage.updated, [("a", {"url": CARD_URL, "res_type": "module"})])
        self.assertEqual(storage.items[1], unrelated)

    async def test_does_not_match_an_external_resource(self):
        other = {"id": "a", "url": "https://example.com/valetudoha/valetudoha-card.js", "type": "module"}
        storage = FakeStorage([other])
        await async_ensure_card_resource(storage)
        self.assertEqual(storage.items[0], other)
        self.assertEqual(len(storage.created), 1)
