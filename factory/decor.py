"""OWNER RULE (all drawing channels): scenes must not look the same video after video.

decor(style, seed, avoid, floor_y) draws a faint hand-drawn background for ONE scene of ONE video - a window,
a picture frame, a shelf with books, a plant, a lamp, clouds and a sun, a city skyline, sparkles... - placed only
where the mascot, the big words and the sticker are not, in the channel's own ink colour, so the host and the
words stay the focus. Every scene of every video gets its own mix, so the same pose never sits on the same blank
page twice.
"""
from __future__ import annotations

import math
import random

import numpy as np
from PIL import Image, ImageDraw

from . import art

W, H = art.W, art.H


def _free(box, avoid, pad=24) -> bool:
    x0, y0, x1, y1 = box
    if x0 < 10 or y0 < 10 or x1 > W - 10 or y1 > H - 10:
        return False
    for a0, b0, a1, b1 in avoid:
        if not (x1 < a0 - pad or x0 > a1 + pad or y1 < b0 - pad or y0 > b1 + pad):
            return False
    return True


def _wob(d, pts, col, w, rng):
    out = []
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        n = max(2, int(math.hypot(x2 - x1, y2 - y1) / 18))
        for i in range(n):
            t = i / n
            out.append((x1 + (x2 - x1) * t + rng.gauss(0, 1.1), y1 + (y2 - y1) * t + rng.gauss(0, 1.1)))
    out.append(pts[-1])
    d.line(out, fill=col, width=w, joint="curve")


def _rect(d, x, y, w, h, col, lw, rng):
    _wob(d, [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)], col, lw, rng)


def _window(d, rng, col, x, y):
    w, h = rng.randint(150, 210), rng.randint(150, 200)
    _rect(d, x, y, w, h, col, 5, rng)
    _wob(d, [(x + w / 2, y), (x + w / 2, y + h)], col, 4, rng)
    _wob(d, [(x, y + h / 2), (x + w, y + h / 2)], col, 4, rng)
    if rng.random() < 0.5:                                    # a little cloud seen through it
        d.arc((x + 18, y + 22, x + 70, y + 60), 180, 360, fill=col, width=3)
        d.arc((x + 50, y + 14, x + 110, y + 60), 180, 360, fill=col, width=3)
    return (x, y, x + w, y + h)


def _frame(d, rng, col, x, y):
    w, h = rng.randint(110, 160), rng.randint(90, 130)
    _rect(d, x, y, w, h, col, 5, rng)
    if rng.random() < 0.5:                                    # mountains picture
        _wob(d, [(x + 10, y + h - 12), (x + w * 0.4, y + 25), (x + w * 0.6, y + h * 0.6), (x + w * 0.75, y + 35),
                 (x + w - 10, y + h - 12)], col, 3, rng)
    else:                                                     # sun picture
        d.ellipse((x + w / 2 - 18, y + h / 2 - 18, x + w / 2 + 18, y + h / 2 + 18), outline=col, width=3)
    return (x, y, x + w, y + h)


def _shelf(d, rng, col, x, y):
    w = rng.randint(200, 280)
    _wob(d, [(x, y), (x + w, y)], col, 5, rng)
    bx = x + 10
    while bx < x + w - 30:
        bw, bh = rng.randint(16, 30), rng.randint(45, 80)
        if rng.random() < 0.15:
            _wob(d, [(bx, y), (bx + bh * 0.7, y - bh * 0.7)], col, 4, rng)       # a leaning book
        else:
            _rect(d, bx, y - bh, bw, bh, col, 3, rng)
        bx += bw + rng.randint(2, 8)
    return (x, y - 90, x + w, y + 5)


def _plant(d, rng, col, x, floor):
    pw, ph = rng.randint(60, 80), rng.randint(60, 80)
    _wob(d, [(x, floor - ph), (x + pw, floor - ph), (x + pw - 10, floor), (x + 10, floor), (x, floor - ph)], col, 5, rng)
    for k in range(rng.randint(4, 6)):
        a = math.radians(rng.uniform(-150, -30))
        L = rng.randint(70, 130)
        sx = x + pw / 2
        _wob(d, [(sx, floor - ph), (sx + L * math.cos(a) * 0.6, floor - ph + L * math.sin(a))], col, 4, rng)
    return (x - 60, floor - ph - 130, x + pw + 60, floor)


def _lamp(d, rng, col, x, floor):
    h = rng.randint(260, 340)
    _wob(d, [(x, floor), (x, floor - h)], col, 5, rng)
    _wob(d, [(x - 40, floor), (x + 40, floor)], col, 5, rng)
    _wob(d, [(x - 55, floor - h + 10), (x - 30, floor - h - 60), (x + 30, floor - h - 60), (x + 55, floor - h + 10),
             (x - 55, floor - h + 10)], col, 5, rng)
    return (x - 60, floor - h - 70, x + 60, floor)


def _sky(d, rng, col, x, y):
    d.ellipse((x, y, x + 70, y + 70), outline=col, width=4)
    for k in range(8):
        a = k * math.pi / 4
        cx, cy = x + 35, y + 35
        _wob(d, [(cx + 48 * math.cos(a), cy + 48 * math.sin(a)), (cx + 70 * math.cos(a), cy + 70 * math.sin(a))], col, 4, rng)
    for k in range(rng.randint(1, 2)):
        cx = x + rng.randint(140, 320)
        cy = y + rng.randint(-10, 60)
        for dx, r in ((-38, 26), (0, 36), (40, 24)):
            d.arc((cx + dx - r, cy - r, cx + dx + r, cy + r), 180, 360, fill=col, width=4)
        _wob(d, [(cx - 64, cy), (cx + 64, cy)], col, 4, rng)
    return (x - 30, y - 50, x + 400, y + 110)


def _city(d, rng, col, x, floor):
    bx = x
    end = x + rng.randint(320, 460)
    while bx < end:
        bw, bh = rng.randint(50, 90), rng.randint(110, 280)
        _rect(d, bx, floor - bh, bw, bh, col, 4, rng)
        for wy in range(int(floor - bh + 20), int(floor - 30), 40):
            if rng.random() < 0.6:
                d.rectangle((bx + 12, wy, bx + 24, wy + 14), outline=col, width=2)
        bx += bw + rng.randint(6, 20)
    return (x, floor - 300, end + 90, floor)


def _sparkles(d, rng, col, x, y):
    for _ in range(rng.randint(3, 6)):
        cx, cy, r = x + rng.randint(0, 260), y + rng.randint(0, 160), rng.randint(10, 18)
        _wob(d, [(cx - r, cy), (cx + r, cy)], col, 3, rng)
        _wob(d, [(cx, cy - r), (cx, cy + r)], col, 3, rng)
    return (x - 20, y - 20, x + 280, y + 180)


WALL = [_window, _frame, _shelf, _sky, _sparkles]
FLOOR = [_plant, _lamp, _city]


def decor(style: dict, seed: int, avoid: list[tuple], floor_y: int) -> np.ndarray | None:
    """Faint background drawing for one scene, as an RGBA array (None if there is no free space)."""
    rng = random.Random(seed)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    ink = art.hexrgb(style["ink"])
    col = ink + (rng.randint(55, 80),)                       # faint: background only
    placed = 0
    taken = list(avoid)
    wall_items = rng.sample(WALL, k=len(WALL))
    floor_items = rng.sample(FLOOR, k=len(FLOOR))
    for fn in wall_items[:4]:
        for _ in range(6):
            x, y = rng.randint(40, W - 420), rng.randint(60, int(floor_y * 0.45))
            probe = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            box = fn(ImageDraw.Draw(probe), random.Random(seed + placed * 7 + x), col, x, y)
            if _free(box, taken):
                fn(d, random.Random(seed + placed * 7 + x), col, x, y)
                taken.append(box)
                placed += 1
                break
        if placed >= 2:
            break
    for fn in floor_items[:2]:
        for _ in range(6):
            x = rng.choice([rng.randint(40, 380), rng.randint(W - 520, W - 120)])
            probe = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            box = fn(ImageDraw.Draw(probe), random.Random(seed + 99 + x), col, x, floor_y)
            if _free(box, taken):
                fn(d, random.Random(seed + 99 + x), col, x, floor_y)
                taken.append(box)
                placed += 1
                break
        if placed >= 3:
            break
    if not placed:
        return None
    return np.asarray(img)
