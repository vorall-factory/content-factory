"""Story visuals for channels with `visuals: true` (JOMIMI), all drawn by code in the channel style:

- timeline: 2-5 dates with a short line each, revealed one by one
- bars:     2-6 numbers as growing bars, revealed one by one
- map:      1-4 places on a world map, joined by a dotted path, revealed one by one
- settings: a simple place behind the mascot (office, garage, factory, store, stage, home, lab, street)
- name tags for the generic cartoon people who stand in for real people

Every function returns full-frame (1920x1080) transparent RGBA images, ready to paste on the page.
"""
from __future__ import annotations

import functools
import json
import math
import os

import numpy as np
from PIL import Image, ImageDraw

from . import art

W, H = 1920, 1080
MAP_FILE = os.path.join(art.ROOT, "assets", "maps", "countries.json")
SETTINGS = ["office", "garage", "factory", "store", "stage", "home", "lab", "street"]


def _pal(style: dict):
    ink = art.hexrgb(style["ink"])
    acc = art.hexrgb(style["accent"])
    marks = [art.hexrgb(c) for c in style["marker"]]
    return ink, acc, marks


def _wob(d: ImageDraw.ImageDraw, pts, rng, width=9, color=(20, 20, 20)):
    out = []
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        n = max(2, int(math.hypot(x2 - x1, y2 - y1) / 30))
        for i in range(n):
            t = i / n
            out.append((x1 + (x2 - x1) * t + rng.normal(0, 1.5), y1 + (y2 - y1) * t + rng.normal(0, 1.5)))
    out.append(pts[-1])
    d.line(out, fill=color, width=width, joint="curve")


def _label(d, xy, s, size, style, fill=None, bg=None, anchor="ma", font_key="title_font"):
    f = art.font(style[font_key], size)
    if bg is not None:
        x0, y0, x1, y1 = d.textbbox(xy, s, font=f, anchor=anchor)
        d.rounded_rectangle((x0 - 14, y0 - 6, x1 + 14, y1 + 10), radius=18, fill=bg)
    d.text(xy, s, font=f, fill=fill or art.hexrgb(style["ink"]), anchor=anchor)


def _fit(s: str, n: int) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def _title(d, s, style, y=70, size=88):
    _, _, marks = _pal(style)
    _label(d, (W // 2, y), _fit(s, 42).upper(), size, style, bg=marks[0])


def _wrap(s: str, n: int = 18) -> list[str]:
    words, lines, cur = s.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > n and cur:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return lines[:2]


# ---------------------------------------------------------------- timeline
def timeline(v: dict, style: dict) -> list[Image.Image]:
    items = [i for i in (v.get("items") or []) if i.get("label")][:5]
    if len(items) < 2:
        return []
    ink, acc, marks = _pal(style)
    stages = []
    for k in range(1, len(items) + 1):
        rng = np.random.default_rng(5)
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        if v.get("title"):
            _title(d, v["title"], style)
        y = 560
        _wob(d, [(150, y), (1770, y)], rng, width=12, color=ink)
        step = 1620 / len(items)
        for i, it in enumerate(items[:k]):
            x = int(150 + step * (i + 0.5))
            d.ellipse((x - 32, y - 32, x + 32, y + 32), fill=marks[i % len(marks)], outline=ink, width=9)
            up = i % 2 == 0
            ty = y - 250 if up else y + 70
            if not up:
                _wob(d, [(x, y + 36), (x, ty)], rng, width=6, color=ink)
            _label(d, (x, ty), _fit(it["label"], 10).upper(), 88, style, fill=acc, bg=(255, 255, 255))
            for j, line in enumerate(_wrap(_fit(it.get("text", ""), 40))):
                _label(d, (x, ty + 110 + 48 * j), line.upper(), 42, style, font_key="caption_font")
        stages.append(im)
    return stages


# ---------------------------------------------------------------- bars
def _num(x) -> float | None:
    try:
        return float(str(x).replace(",", "").replace("$", "").strip())
    except Exception:
        return None


def bars(v: dict, style: dict) -> list[Image.Image]:
    items = [i for i in (v.get("items") or []) if i.get("label") and _num(i.get("value")) is not None][:6]
    vals = [_num(i["value"]) for i in items]
    if len(items) < 2 or max(vals) <= 0:
        return []
    ink, acc, marks = _pal(style)
    unit = _fit(v.get("unit", ""), 6)
    pre = "$" if v.get("money") else ""
    n, top_v = len(items), max(vals)
    area_x0, area_x1, base_y = 300, 1700, 930
    bw = min(260, int((area_x1 - area_x0) / n * 0.62))
    gap = ((area_x1 - area_x0) - bw * n) / max(1, n - 1) if n > 1 else 0
    stages = []
    for k in range(1, n + 1):
        rng = np.random.default_rng(6)
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        if v.get("title"):
            _title(d, v["title"], style)
        _wob(d, [(area_x0 - 40, base_y), (area_x1 + 40, base_y)], rng, width=10, color=ink)
        for i, (it, val) in enumerate(zip(items[:k], vals[:k])):
            x = int(area_x0 + i * (bw + gap))
            top = base_y - max(12, int(val / top_v * 600))
            d.rounded_rectangle((x, top, x + bw, base_y), radius=22, fill=marks[i % len(marks)], outline=ink, width=9)
            txt = f"{pre}{val:,.10g}{unit}"
            _label(d, (x + bw / 2, top - 92), txt, 80, style, fill=acc if val == top_v else ink)
            _label(d, (x + bw / 2, base_y + 18), _fit(it["label"], 12).upper(), 52, style)
        if v.get("note"):
            _label(d, (W - 60, H - 40), _fit(v["note"], 40), 32, style, anchor="rd", font_key="caption_font")
        stages.append(im)
    return stages


# ---------------------------------------------------------------- map
@functools.lru_cache(maxsize=1)
def _countries():
    try:
        return json.load(open(MAP_FILE))["features"]
    except Exception:
        return []


def world_map(v: dict, style: dict) -> list[Image.Image]:
    stops = []
    for s in (v.get("stops") or [])[:4]:
        lat, lon = _num(s.get("lat")), _num(s.get("lon"))
        if lat is not None and lon is not None and -60 <= lat <= 80 and -180 <= lon <= 180 and s.get("label"):
            stops.append((lon, lat, _fit(s["label"], 22).upper()))
    feats = _countries()
    if not stops or not feats:
        return []
    ink, acc, marks = _pal(style)
    L, R, T, B = -130, 150, 70, -45

    def proj(lon, lat):
        return 90 + (lon - L) / (R - L) * (W - 180), 230 + (T - lat) / (T - B) * (H - 280)

    base = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(base)
    for f in feats:
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        for poly in polys:
            ring = [proj(lo, la) for lo, la in poly[0] if L - 20 < lo < R + 20]
            if len(ring) > 2:
                d.polygon(ring, fill=(250, 236, 200, 255), outline=ink, width=3)
    stages = []
    for k in range(1, len(stops) + 1):
        im = base.copy()
        d = ImageDraw.Draw(im)
        pts = [proj(lo, la) for lo, la, _ in stops[:k]]
        for a, b in zip(pts, pts[1:]):
            mx, my = (a[0] + b[0]) / 2, min(a[1], b[1]) - 160
            curve = [((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * mx + t * t * b[0],
                      (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * my + t * t * b[1]) for t in np.linspace(0, 1, 40)]
            for i in range(0, 39, 2):
                d.line(curve[i:i + 2], fill=ink, width=8)
        for (x, y), (_, _, label) in zip(pts, stops[:k]):
            d.ellipse((x - 20, y - 20, x + 20, y + 20), fill=acc, outline=ink, width=7)
            _label(d, (x, y - 110), label, 56, style, bg=(255, 255, 255))
        if v.get("title"):
            _title(d, v["title"], style, y=60, size=80)
        stages.append(im)
    return stages


def stages(v: dict | None, style: dict) -> list[np.ndarray]:
    """The reveal steps of a scene's visual, as RGBA arrays (empty list if it can't be drawn)."""
    if not isinstance(v, dict):
        return []
    fn = {"timeline": timeline, "bars": bars, "map": world_map}.get(v.get("type"))
    try:
        ims = fn(v, style) if fn else []
    except Exception as e:                       # a bad visual never stops the video: fall back to words
        print(f"[visuals] skipped {v.get('type')}: {e}")
        ims = []
    return [np.asarray(i) for i in ims]


# ---------------------------------------------------------------- settings (behind the mascot)
@functools.lru_cache(maxsize=32)
def setting(place: str, floor_y: int, side: str = "right") -> np.ndarray | None:
    """The place, drawn smaller in the lower corner opposite the host, so the big words stay clear."""
    full = _setting(place, floor_y)
    if full is None:
        return None
    k = 0.62
    small = Image.fromarray(full).resize((int(W * k), int(H * k)), Image.LANCZOS)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    x = W - small.width if side == "right" else 0
    out.alpha_composite(small, (x, int(floor_y - floor_y * k)))
    return np.asarray(out)


def _setting(place: str, floor_y: int) -> np.ndarray | None:
    if place not in SETTINGS:
        return None
    rng = np.random.default_rng(11)
    ink = (20, 20, 20)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    def window(x0, y0, x1, y1, sky=(180, 225, 250)):
        d.rectangle((x0, y0, x1, y1), fill=sky)
        _wob(d, [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], rng, 10, ink)
        _wob(d, [((x0 + x1) // 2, y0), ((x0 + x1) // 2, y1)], rng, 7, ink)
        _wob(d, [(x0, (y0 + y1) // 2), (x1, (y0 + y1) // 2)], rng, 7, ink)

    def box(x0, y0, x1, y1, fill, r=10, w=8):
        d.rounded_rectangle((x0, y0, x1, y1), radius=r, fill=fill, outline=ink, width=w)

    fy = floor_y
    if place == "office":
        window(1180, 170, 1680, 480)
        box(1000, fy - 250, 1780, fy - 190, (170, 110, 60))
        for x in (1030, 1740):
            _wob(d, [(x, fy - 190), (x, fy)], rng, 12, ink)
        box(1080, fy - 370, 1330, fy - 250, (60, 70, 80))                 # computer
        box(1100, fy - 355, 1310, fy - 270, (150, 210, 240), r=6, w=5)
        box(1420, fy - 330, 1600, fy - 250, (235, 230, 215))               # papers
        d.rectangle((150, 170, 560, 420), fill=(255, 255, 255), outline=ink, width=9)
        _wob(d, [(190, 380), (290, 330), (390, 350), (520, 220)], rng, 10, (229, 57, 53))
    elif place == "garage":
        d.rectangle((1050, 150, 1820, fy), fill=(205, 205, 200), outline=ink, width=9)  # garage door
        for y in range(200, fy, 70):
            _wob(d, [(1060, y), (1810, y)], rng, 5, (120, 120, 120))
        box(150, fy - 160, 640, fy - 120, (150, 100, 55))                  # workbench
        for x in (170, 610):
            _wob(d, [(x, fy - 120), (x, fy)], rng, 10, ink)
        for i in range(4):                                                  # boxes
            box(200 + i * 100, fy - 250, 280 + i * 100, fy - 160, (200, 160, 100))
    elif place == "factory":
        for i in range(3):
            x = 1050 + i * 260
            d.polygon([(x, fy - 260), (x + 130, fy - 360), (x + 260, fy - 260)], fill=(150, 150, 160), outline=ink)
            box(x, fy - 260, x + 260, fy, (180, 180, 190), r=0)
        box(1120, 90, 1180, fy - 360, (120, 120, 130), r=0)                # chimney
        for i, r in enumerate((40, 55, 70)):
            d.ellipse((1150 - r + i * 40, 60 - i * 50 - r // 2, 1150 + r + i * 40, 60 - i * 50 + r // 2), fill=(235, 235, 235))
        box(100, fy - 70, 900, fy - 20, (90, 90, 95))                      # conveyor
        for i in range(6):
            box(140 + i * 125, fy - 150, 210 + i * 125, fy - 70, (40, 70, 160))
    elif place == "store":
        d.rectangle((1000, 140, 1820, 220), fill=(229, 57, 53), outline=ink, width=9)   # awning
        for i in range(8):
            d.rectangle((1000 + i * 102, 140, 1050 + i * 102, 220), fill=(255, 255, 255))
        for row in range(3):                                                # shelves
            y = 300 + row * 170
            _wob(d, [(1020, y + 100), (1800, y + 100)], rng, 9, ink)
            for i in range(9):
                box(1040 + i * 84, y, 1100 + i * 84, y + 96, [(255, 210, 63), (123, 223, 242), (255, 143, 171)][(i + row) % 3], r=6, w=5)
    elif place == "stage":
        d.rectangle((0, 0, W, 120), fill=(180, 30, 40))
        for x in range(0, W, 120):
            d.pieslice((x - 10, 60, x + 130, 180), 0, 180, fill=(180, 30, 40))
        d.polygon([(0, 0), (260, 0), (160, fy), (0, fy)], fill=(160, 25, 35))
        d.polygon([(W, 0), (W - 260, 0), (W - 160, fy), (W, fy)], fill=(160, 25, 35))
        d.ellipse((W // 2 - 420, fy - 60, W // 2 + 420, fy + 60), fill=(255, 240, 170, 200))
    elif place == "home":
        window(1150, 180, 1600, 480, sky=(200, 230, 250))
        box(1050, fy - 220, 1780, fy - 90, (120, 160, 200), r=40)          # sofa
        box(1050, fy - 300, 1150, fy - 60, (100, 140, 180), r=30)
        box(1680, fy - 300, 1780, fy - 60, (100, 140, 180), r=30)
        d.rectangle((150, 160, 460, 400), fill=(255, 255, 255), outline=ink, width=9)  # picture
        d.polygon([(180, 370), (300, 230), (420, 370)], fill=(140, 170, 120))
    elif place == "lab":
        box(1000, fy - 240, 1800, fy - 190, (230, 230, 235))
        for i, c in enumerate([(123, 223, 242), (185, 241, 140), (255, 143, 171), (255, 210, 63)]):
            x = 1060 + i * 180
            d.polygon([(x, fy - 400), (x + 60, fy - 400), (x + 100, fy - 240), (x - 40, fy - 240)], fill=c, outline=ink)
        d.rectangle((150, 170, 560, 420), fill=(255, 255, 255), outline=ink, width=9)
        _label_free = art.font("Bangers-Regular.ttf", 64) if os.path.exists(os.path.join(art.FONTS, "Bangers-Regular.ttf")) else None
        if _label_free:
            d.text((355, 295), "E = MC²", font=_label_free, fill=ink, anchor="mm")
    elif place == "street":
        for i, (h, c) in enumerate([(420, (200, 120, 90)), (560, (120, 140, 170)), (360, (170, 180, 120)), (500, (210, 170, 110))]):
            x = 980 + i * 220
            box(x, fy - h, x + 200, fy, c, r=0)
            for wy in range(fy - h + 40, fy - 60, 90):
                for wx in (x + 30, x + 120):
                    d.rectangle((wx, wy, wx + 50, wy + 50), fill=(255, 240, 170), outline=ink, width=4)
    return np.asarray(im)


# ---------------------------------------------------------------- name tag
def name_tag(name: str, style: dict) -> np.ndarray:
    ink, _, marks = _pal(style)
    f = art.font(style["title_font"], 54)
    label = _fit(name, 24).upper()
    tw = int(ImageDraw.Draw(Image.new("RGBA", (10, 10))).textlength(label, font=f)) + 48
    im = Image.new("RGBA", (tw, 84), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, tw - 1, 72), 18, fill=(255, 255, 255, 255), outline=ink, width=6)
    d.polygon([(tw // 2 - 14, 70), (tw // 2 + 14, 70), (tw // 2, 84)], fill=ink)
    d.text((tw // 2, 36), label, font=f, fill=ink, anchor="mm")
    return np.asarray(im)
