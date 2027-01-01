"""Render live Valetudo JSON maps with a cached base and transparent background."""
from __future__ import annotations

import io
import json
import math
from threading import Lock
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, PngImagePlugin

MAX_DIMENSION = 2048
MAX_RUNS = 600_000
MAX_JSON_BYTES = 12 * 1024 * 1024
MAX_OUTPUT = 1600
# Muted room colors remain readable on both dark and light HA dashboards.
PALETTE = ("#528f91", "#748dba", "#809a66", "#b18d68", "#997ca5", "#548eab")


def map_refresh_interval(status, online=True, installing=False, has_image=True):
    """REST fallback; live map events otherwise drive updates as they arrive."""
    if not online or installing:
        return 15
    if not has_image:
        return 5
    return 10 if status in ("docked", "charging") else 2


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _runs(layer):
    pixels = layer.get("compressedPixels")
    if isinstance(pixels, list) and len(pixels) % 3 == 0:
        if len(pixels) // 3 > MAX_RUNS:
            raise ValueError("Map layer has too many runs")
        for i in range(0, len(pixels), 3):
            x, y, count = pixels[i:i + 3]
            if type(x) is int and type(y) is int and type(count) is int and count > 0:
                yield x, y, count
    elif isinstance(layer.get("pixels"), list):
        pixels = layer["pixels"]
        if len(pixels) // 2 > MAX_RUNS:
            raise ValueError("Map layer has too many pixels")
        for i in range(0, len(pixels) - 1, 2):
            x, y = pixels[i:i + 2]
            if type(x) is int and type(y) is int:
                yield x, y, 1


def _segment_color(layer, index):
    meta = layer.get("metaData")
    segment_id = str(meta.get("segmentId", index)) if isinstance(meta, dict) else str(index)
    try:
        index = int(segment_id)
    except ValueError:
        index = sum(ord(c) for c in segment_id)
    return PALETTE[index % len(PALETTE)]


class MapRenderer:
    """One renderer per image entity. Calls must be serialized in the executor.

    Reuse the cropped/scaled, static floor plan when just the path or robot
    position changes. Dynamic overlays are redrawn on a copy, never on the cache.
    """
    def __init__(self):
        self._lock = Lock()
        self._geometry = None
        self._base = None
        self._transform = None
        self._robot_icon = None

    def _build_base(self, w, h, pixel, layers):
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        bounds = [w, h, -1, -1]
        total = 0
        labels = []
        for kind in ("floor", "segment", "wall"):
            for i, layer in enumerate(layers):
                if not isinstance(layer, dict) or layer.get("type") != kind:
                    continue
                color = _segment_color(layer, i) if kind == "segment" else {
                    "floor": "#667b89", "wall": "#c5e0e5",
                }[kind]
                extent = [w, h, -1, -1]
                for x, y, count in _runs(layer):
                    total += 1
                    if total > MAX_RUNS:
                        raise ValueError("Map contains too many runs")
                    end = min(w - 1, x + count - 1)
                    x = max(0, x)
                    if not 0 <= y < h or x > end:
                        continue
                    d.line((x, y, end, y), fill=color)
                    extent = [min(extent[0], x), min(extent[1], y), max(extent[2], end), max(extent[3], y)]
                if extent[2] >= extent[0]:
                    bounds = [min(bounds[0], extent[0]), min(bounds[1], extent[1]),
                              max(bounds[2], extent[2]), max(bounds[3], extent[3])]
                    meta = layer.get("metaData")
                    if kind == "segment" and isinstance(meta, dict) and meta.get("name"):
                        labels.append(((extent[0] + extent[2]) / 2, (extent[1] + extent[3]) / 2,
                                       str(meta["name"])[:40]))
        if bounds[2] < bounds[0]:
            raise ValueError("No mapped floor yet")
        # Use a smaller transparent margin so rooms occupy more of the card.
        left, top = max(0, bounds[0] - 8), max(0, bounds[1] - 8)
        right, bottom = min(w, bounds[2] + 9), min(h, bounds[3] + 9)
        im = im.crop((left, top, right, bottom))
        scale = min(4, MAX_OUTPUT / max(im.size))
        im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))),
                       Image.Resampling.NEAREST)
        # Named rooms only; omit numeric IDs that would clutter small maps.
        d = ImageDraw.Draw(im)
        font_size = max(11, min(22, round(scale * 4)))
        try:
            font = ImageFont.load_default(size=font_size)
        except TypeError:
            font = ImageFont.load_default()
        for x, y, name in labels:
            d.text(((x-left)*scale, (y-top)*scale), name, font=font, anchor="mm",
                   fill="#f3f7f8", stroke_width=1, stroke_fill="#344a55")
        self._base = im
        self._transform = (left, top, scale)

    def _draw_robot(self, image, x, y, diameter):
        if self._robot_icon is None:
            try:
                with Image.open(Path(__file__).parent / "brand" / "dark_icon.png") as original:
                    self._robot_icon = original.convert("RGBA")
            except (OSError, ValueError):
                self._robot_icon = False
        if self._robot_icon:
            sprite = self._robot_icon.resize((diameter, diameter), Image.Resampling.LANCZOS)
            image.alpha_composite(sprite, (round(x-diameter/2), round(y-diameter/2)))
        else:
            d = ImageDraw.Draw(image)
            r = diameter / 2
            d.ellipse((x-r, y-r, x+r, y+r), fill="#ffffff", outline="#344a55", width=2)
            d.ellipse((x-r/4, y-r/4, x+r/4, y+r/4), fill="#75878c")

    def render(self, data: dict) -> bytes:
        """Return transparent PNG, including the original map JSON for consumers."""
        # Cancelling an asyncio executor future does not stop its worker.
        # Serialize cache use even during an unload or stream reconnect.
        with self._lock:
            return self._render(data)

    def _render(self, data: dict) -> bytes:
        if not isinstance(data, dict):
            raise ValueError("No map returned")
        size, pixel = data.get("size"), data.get("pixelSize")
        if not isinstance(size, dict) or not _number(pixel) or pixel <= 0:
            raise ValueError("Invalid map dimensions")
        sx, sy = size.get("x"), size.get("y")
        if not _number(sx) or not _number(sy):
            raise ValueError("Invalid map size")
        w, h = math.ceil(sx / pixel), math.ceil(sy / pixel)
        if not 0 < w <= MAX_DIMENSION or not 0 < h <= MAX_DIMENSION:
            raise ValueError("Map dimensions are too large")
        raw = json.dumps(data, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
        if len(raw.encode("ascii")) > MAX_JSON_BYTES:
            raise ValueError("Map data too large")
        layers = data.get("layers")
        if not isinstance(layers, list) or len(layers) > 256:
            raise ValueError("Invalid map layers")
        geometry = (w, h, pixel, layers)
        if self._base is None or geometry != self._geometry:
            self._build_base(w, h, pixel, layers)
            self._geometry = geometry

        im = self._base.copy()
        left, top, scale = self._transform
        entities = data.get("entities") or []
        if not isinstance(entities, list) or len(entities) > 2000:
            raise ValueError("Invalid map entities")

        def points(entity):
            p = entity.get("points")
            if not isinstance(p, list) or len(p) > 200_000 or len(p) % 2:
                return []
            return [((p[i] / pixel - left) * scale, (p[i + 1] / pixel - top) * scale)
                    for i in range(0, len(p), 2) if _number(p[i]) and _number(p[i + 1])
                    and abs(p[i]) <= sx * 4 and abs(p[i + 1]) <= sy * 4]

        tracks = [(e.get("type"), points(e)) for e in entities if isinstance(e, dict)]
        # Composite translucent zones first, with clean border outlines.
        zones = Image.new("RGBA", im.size, (0, 0, 0, 0))
        zd = ImageDraw.Draw(zones)
        for kind, coords in tracks:
            if kind in ("no_go_area", "no_mop_area", "active_zone") and len(coords) >= 3:
                fill, border = {
                    "no_go_area": ((227, 88, 85, 62), (246, 145, 137, 255)),
                    "no_mop_area": ((234, 178, 76, 62), (247, 200, 109, 255)),
                    "active_zone": ((60, 170, 144, 56), (124, 224, 181, 255)),
                }[kind]
                zd.polygon(coords, fill=fill)
                zd.line(coords + [coords[0]], fill=border, width=max(2, round(scale*.7)), joint="curve")
            elif kind == "virtual_wall" and len(coords) >= 2:
                zd.line(coords, fill="#f18f8b", width=max(2, round(scale*.85)), joint="curve")
        im.alpha_composite(zones)
        d = ImageDraw.Draw(im)
        # The observed trail is solid white, with a subdued predicted route.
        for kind, coords in tracks:
            if kind == "predicted_path" and len(coords) >= 2:
                d.line(coords, fill="#a8c9c8", width=max(1, round(scale*.55)), joint="curve")
        for kind, coords in tracks:
            if kind == "path" and len(coords) >= 2:
                width = max(2, round(scale*.85))
                d.line(coords, fill="#f8ffff", width=width, joint="curve")
                r = width / 2
                for x, y in (coords[0], coords[-1]):
                    d.ellipse((x-r, y-r, x+r, y+r), fill="#f8ffff")

        diameter = max(18, min(54, round(35 / pixel * scale)))
        for kind, coords in tracks:
            if kind != "charger_location" or not coords:
                continue
            x, y = coords[0]
            r = diameter * .39
            d.rounded_rectangle((x-r, y-r*.55, x+r, y+r*.55), radius=max(2, round(r*.28)),
                                fill="#66d7a4", outline="#284b4b", width=2)
            d.line((x-r*.55, y, x+r*.55, y), fill="#ebfff4", width=2)
        for kind, coords in tracks:
            if kind == "robot_position" and coords:
                self._draw_robot(im, *coords[0], diameter)

        metadata = PngImagePlugin.PngInfo()
        metadata.add_text("ValetudoMap", raw, zip=True)
        stream = io.BytesIO()
        # Prioritize quick updates over a few extra bytes of PNG compression.
        im.save(stream, format="PNG", pnginfo=metadata, compress_level=2)
        return stream.getvalue()


def render_map(data: dict) -> bytes:
    """Stateless convenience entry point for callers and tests."""
    return MapRenderer().render(data)
