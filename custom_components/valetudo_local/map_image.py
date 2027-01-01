"""Render a Valetudo v2 JSON map and embed its original data in the PNG."""
from __future__ import annotations

import io
import json
import math
from PIL import Image, ImageDraw, ImageFont, PngImagePlugin

MAX_DIMENSION = 2048
MAX_RUNS = 600_000
MAX_JSON_BYTES = 12 * 1024 * 1024
PALETTE = ("#6b9eb6", "#7dacc8", "#82bba8", "#b1a6cf", "#caab80", "#82a4c6")



def map_refresh_interval(status, online=True, installing=False, has_image=True):
    """Refresh moving/manual robots quickly, with backoff while unavailable."""
    if not online or installing or not has_image:
        return 15
    return 10 if status == "docked" else 3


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


def render_map(data: dict) -> bytes:
    """Return a map image including raw JSON for map-data consumers.

    Coordinates start at the top-left. Layer positions are in pixels, entity
    positions in cm, and pixelSize is cm per map pixel.
    """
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
    layers = [layer for layer in layers if isinstance(layer, dict)]
    im = Image.new("RGB", (w, h), "#152939")
    d = ImageDraw.Draw(im)
    bounds = [w, h, -1, -1]
    total = 0
    labels = []
    for kind in ("floor", "segment", "wall"):
        for i, layer in enumerate(layers):
            if layer.get("type") != kind:
                continue
            color = {"floor": "#627e8e", "wall": "#e0f6f7", "segment": PALETTE[i % len(PALETTE)]}[kind]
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
                if kind == "segment" and isinstance(meta, dict):
                    label = meta.get("name") or meta.get("segmentId")
                    if label is not None:
                        labels.append(((extent[0] + extent[2]) / 2, (extent[1] + extent[3]) / 2, str(label)[:40]))
    if bounds[2] < bounds[0]:
        raise ValueError("No mapped floor yet")
    left, top = max(0, bounds[0] - 12), max(0, bounds[1] - 12)
    right, bottom = min(w, bounds[2] + 13), min(h, bounds[3] + 13)
    # Render trails and positions after scaling; keep full data in metadata.
    im = im.crop((left, top, right, bottom))
    scale = min(3, 1200 / max(im.size))
    im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.Resampling.NEAREST)
    d = ImageDraw.Draw(im)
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
    for e in entities:
        if not isinstance(e, dict):
            continue
        coords = points(e)
        if e.get("type") in ("path", "predicted_path") and len(coords) >= 2:
            d.line(coords, fill="#ffffff", width=2)
        elif e.get("type") in ("virtual_wall", "no_go_area", "no_mop_area") and len(coords) >= 2:
            if len(coords) >= 3 and e.get("type") != "virtual_wall":
                coords.append(coords[0])
            d.line(coords, fill="#ee7e7e", width=3)
    font = ImageFont.load_default()
    for x, y, label in labels:
        d.text(((x-left)*scale, (y-top)*scale), label, font=font, anchor="mm", fill="#102b3c",
               stroke_width=1, stroke_fill="#d8e9ee")
    for e in entities:
        if not isinstance(e, dict) or e.get("type") not in ("robot_position", "charger_location"):
            continue
        coords = points(e)
        if not coords:
            continue
        x, y = coords[0]
        if e["type"] == "charger_location":
            d.rounded_rectangle((x-8, y-6, x+8, y+6), radius=3, fill="#82e2a2", outline="#102b3c", width=2)
        else:
            d.ellipse((x-9, y-9, x+9, y+9), fill="#ffffff", outline="#183d4e", width=2)
            d.ellipse((x-3, y-3, x+3, y+3), fill="#0b8682")
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("ValetudoMap", raw, zip=True)
    stream = io.BytesIO()
    im.save(stream, format="PNG", pnginfo=metadata)
    return stream.getvalue()
