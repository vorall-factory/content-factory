"""Hand-drawn style art, all made by code (free, consistent, fast).

- Mascots: wobbly-ink stick characters with a signature item per channel
  (hood for Inner Shadow Files, tie + glasses for Smart Biz TV, cap + gecko buddy
  for BookingGecko), in poses and expressions picked by the script.
- Paper backgrounds, marker highlight boxes, handwritten text, sticker cut-outs.
"""
from __future__ import annotations

import io
import math
import os
import random

import cairocffi as cairo
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1920, 1080
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(ROOT, "assets", "fonts")

POSES = ["stand", "point", "think", "shrug", "cheer", "walk", "facepalm", "present"]
FACES = ["happy", "neutral", "shocked", "angry", "smug", "sad", "thinking", "wink"]


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(os.path.join(FONTS, name), size)


def hexrgb(h: str) -> tuple:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


# ---------------------------------------------------------------- backgrounds
def paper(style: dict, seed: int = 0) -> Image.Image:
    rng = np.random.default_rng(seed)
    base = np.array(hexrgb(style["paper"]), dtype=np.float32)
    img = np.ones((H, W, 3), np.float32) * base
    # soft paper grain + faint vignette
    grain = rng.normal(0, 4.0, (H // 4, W // 4, 1)).astype(np.float32)
    grain = np.array(Image.fromarray(np.clip(grain + 128, 0, 255).astype(np.uint8)[:, :, 0]).resize((W, H), Image.BILINEAR), np.float32)[..., None] - 128
    img += grain * 0.6
    y, x = np.mgrid[0:H, 0:W]
    v = 1 - 0.10 * (((x - W / 2) / (W / 2)) ** 2 + ((y - H / 2) / (H / 2)) ** 2)
    img *= v[..., None]
    out = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    if style.get("rays"):                    # soft pop-art sunburst + halftone dots (JOMIMI look)
        ray = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ray)
        c2 = hexrgb(style["rays"]) + (70,)
        ox, oy, n = W / 2, H * 0.42, 28
        for i in range(0, n, 2):
            a0, a1 = 2 * math.pi * i / n, 2 * math.pi * (i + 1) / n
            d.polygon([(ox, oy), (ox + 3000 * math.cos(a0), oy + 3000 * math.sin(a0)),
                       (ox + 3000 * math.cos(a1), oy + 3000 * math.sin(a1))], fill=c2)
        dot = hexrgb(style.get("dots", style["rays"])) + (90,)
        for yy in range(0, H, 26):
            for xx in range(0, W, 26):
                r = (math.hypot(xx - ox, (yy - oy) * 1.5) / 1300) ** 2 * 6
                if r > 1:
                    d.ellipse((xx - r, yy - r, xx + r, yy + r), fill=dot)
        out = Image.alpha_composite(out.convert("RGBA"), ray).convert("RGB")
    if style.get("floor"):
        d = ImageDraw.Draw(out)
        fy = int(H * 0.80)
        d.rectangle((0, fy, W, H), fill=hexrgb(style["floor"]))
        _wobbly_line(d, 0, fy, W, fy, hexrgb(style["ink"]), 5, rng)
    return out


def _wobbly_line(d, x1, y1, x2, y2, color, width, rng, steps=24):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        pts.append((x1 + (x2 - x1) * t + rng.normal(0, 1.2), y1 + (y2 - y1) * t + rng.normal(0, 1.2)))
    d.line(pts, fill=color, width=width, joint="curve")


# ---------------------------------------------------------------- mascot (cairo)
def _ink(ctx, pts, rng, width=9):
    """A slightly wobbly ink stroke through points."""
    ctx.set_line_width(width)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    j = [(x + rng.normal(0, 1.1), y + rng.normal(0, 1.1)) for x, y in pts]
    ctx.move_to(*j[0])
    if len(j) == 2:
        mx, my = (j[0][0] + j[1][0]) / 2 + rng.normal(0, 2.5), (j[0][1] + j[1][1]) / 2 + rng.normal(0, 2.5)
        ctx.curve_to(mx, my, mx, my, *j[1])
    else:
        for i in range(1, len(j) - 1):
            cx, cy = j[i]
            nx, ny = (j[i][0] + j[i + 1][0]) / 2, (j[i][1] + j[i + 1][1]) / 2
            ctx.curve_to(cx, cy, cx, cy, nx, ny)
        ctx.line_to(*j[-1])
    ctx.stroke()


SKIN, SHIRT, JEANS, SHOE, HAIR = (0.96, 0.78, 0.62), (0.86, 0.20, 0.22), (0.22, 0.36, 0.62), (0.12, 0.12, 0.12), (0.42, 0.27, 0.15)


def _limb(ctx, pts, rng, color, width):
    """Cartoon limb: dark outline with a colored fill stroke on top."""
    ctx.set_source_rgb(0.08, 0.08, 0.08)
    _ink(ctx, pts, rng, width + 9)
    ctx.set_source_rgb(*color)
    _ink(ctx, pts, rng, width)
    ctx.set_source_rgb(0.08, 0.08, 0.08)


def _circle(ctx, x, y, r, fill=None, width=9, rng=None):
    ctx.new_path()
    n = 36
    for i in range(n + 1):
        a = 2 * math.pi * i / n
        rr = r + (rng.normal(0, 1.0) if rng is not None else 0)
        (ctx.move_to if i == 0 else ctx.line_to)(x + rr * math.cos(a), y + rr * math.sin(a))
    ctx.close_path()
    if fill:
        ctx.set_source_rgb(*fill)
        ctx.fill_preserve()
    ctx.set_source_rgb(0.08, 0.08, 0.08)
    ctx.set_line_width(width)
    ctx.stroke()


# Generic cartoon people for story channels (kind="person"): picked by traits, never made to look like
# a real person. The name on screen says who it is.
SKINS = {"light": (0.98, 0.84, 0.72), "medium": (0.90, 0.70, 0.52), "tan": (0.78, 0.56, 0.38),
         "brown": (0.58, 0.38, 0.24), "dark": (0.40, 0.26, 0.17)}
HAIRS = {"black": (0.10, 0.09, 0.09), "brown": (0.42, 0.27, 0.15), "blond": (0.92, 0.78, 0.40),
         "red": (0.72, 0.30, 0.14), "gray": (0.68, 0.68, 0.68), "white": (0.94, 0.94, 0.92)}
COLORS = {"red": (0.86, 0.20, 0.22), "blue": (0.20, 0.42, 0.80), "green": (0.20, 0.62, 0.36),
          "purple": (0.52, 0.30, 0.70), "orange": (0.95, 0.55, 0.15), "teal": (0.10, 0.60, 0.62),
          "yellow": (0.98, 0.80, 0.20), "black": (0.15, 0.15, 0.17), "gray": (0.55, 0.57, 0.60),
          "navy": (0.14, 0.20, 0.38), "white": (0.95, 0.95, 0.95)}
HAIR_STYLES = ["short", "long", "curly", "bald", "bun", "spiky"]
OUTFITS = ["tshirt", "suit", "hoodie", "dress", "coat"]


def person_look(look: dict | None) -> dict:
    """Clean a look picked by the script: unknown values fall back to safe defaults."""
    lk = look or {}
    return {"skin": lk.get("skin") if lk.get("skin") in SKINS else "medium",
            "hair": lk.get("hair") if lk.get("hair") in HAIRS else "brown",
            "hair_style": lk.get("hair_style") if lk.get("hair_style") in HAIR_STYLES else "short",
            "outfit": lk.get("outfit") if lk.get("outfit") in OUTFITS else "tshirt",
            "color": lk.get("color") if lk.get("color") in COLORS else "blue",
            "glasses": bool(lk.get("glasses")), "beard": bool(lk.get("beard"))}


def mascot(kind: str, pose: str = "stand", face: str = "happy", blink: bool = False,
           scale: float = 1.0, seed: int = 1, accent=(0.75, 0.15, 0.18), look: dict | None = None) -> Image.Image:
    """Draw a mascot (or, with kind="person", a generic cartoon person in the given look)
    on a transparent 620x900 canvas (feet at the bottom center)."""
    cw, ch = 620, 900
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, cw, ch)
    ctx = cairo.Context(surf)
    rng = np.random.default_rng(seed)
    ink = (0.08, 0.08, 0.08)
    cx = cw / 2
    head_y, head_r = 230, 105
    neck_y = head_y + head_r
    hip_y = neck_y + 260
    foot_y = ch - 30
    ctx.set_source_rgb(*ink)
    full = kind in ("jomimi", "person")             # full-color cartoon body
    lk = person_look(look) if kind == "person" else None
    skin = SKINS[lk["skin"]] if lk else SKIN
    hair = HAIRS[lk["hair"]] if lk else HAIR
    shirt = COLORS[lk["color"]] if lk else SHIRT
    suit = lk and lk["outfit"] in ("suit", "coat")
    jeans = (0.16, 0.17, 0.20) if suit else (skin if lk and lk["outfit"] == "dress" else JEANS)

    # legs
    if full:                             # full-color cartoon: jeans + shoes
        if pose == "walk":
            legs = [[(cx - 20, hip_y), (cx - 45, hip_y + 130), (cx - 95, foot_y - 8)],
                    [(cx + 20, hip_y), (cx + 45, hip_y + 140), (cx + 70, foot_y - 8)]]
        else:
            legs = [[(cx - 24, hip_y), (cx - 30, hip_y + 150), (cx - 45, foot_y - 8)],
                    [(cx + 24, hip_y), (cx + 30, hip_y + 150), (cx + 45, foot_y - 8)]]
        for lg in legs:
            _limb(ctx, lg, rng, jeans, 30)
            fx, fy = lg[-1]
            d = -1 if fx < cx else 1
            ctx.save(); ctx.translate(fx + d * 18, fy + 6); ctx.scale(1.7, 1.0)
            ctx.arc(0, 0, 20, 0, 2 * math.pi); ctx.restore()
            ctx.set_source_rgb(*SHOE); ctx.fill()
    elif pose == "walk":
        _ink(ctx, [(cx, hip_y), (cx - 40, hip_y + 130), (cx - 95, foot_y)], rng)
        _ink(ctx, [(cx, hip_y), (cx + 45, hip_y + 140), (cx + 70, foot_y)], rng)
    else:
        _ink(ctx, [(cx, hip_y), (cx - 22, hip_y + 150), (cx - 55, foot_y)], rng)
        _ink(ctx, [(cx, hip_y), (cx + 22, hip_y + 150), (cx + 55, foot_y)], rng)
    for fx in ((cx - 55, cx - 95) if pose != "walk" else (cx - 95, cx - 135)), ((cx + 55, cx + 95) if pose != "walk" else (cx + 70, cx + 110)):
        if not full:
            _ink(ctx, [(fx[0], foot_y), (fx[1], foot_y + 2)], rng, 11)

    # body (+ outfit)
    if kind == "inner_shadow":           # dark hoodie body
        ctx.set_source_rgb(0.12, 0.12, 0.14)
        ctx.move_to(cx - 60, neck_y - 5)
        ctx.curve_to(cx - 95, neck_y + 5, cx - 100, neck_y + 40, cx - 92, neck_y + 70)
        ctx.line_to(cx - 78, hip_y + 12); ctx.line_to(cx + 78, hip_y + 12); ctx.line_to(cx + 92, neck_y + 70)
        ctx.curve_to(cx + 100, neck_y + 40, cx + 95, neck_y + 5, cx + 60, neck_y - 5)
        ctx.close_path(); ctx.fill()
        ctx.set_source_rgb(0.2, 0.2, 0.23)                            # pocket
        ctx.rectangle(cx - 55, hip_y - 80, 110, 55); ctx.fill()
        ctx.set_source_rgb(*accent)                                   # red drawstrings
        _ink(ctx, [(cx - 18, neck_y + 20), (cx - 22, neck_y + 90)], rng, 5)
        _ink(ctx, [(cx + 18, neck_y + 20), (cx + 22, neck_y + 90)], rng, 5)
        ctx.set_source_rgb(*ink)
    elif full:                           # t-shirt torso (or jacket, hoodie, dress)
        ctx.new_path()
        ctx.move_to(cx - 52, neck_y - 2)
        ctx.curve_to(cx - 82, neck_y + 8, cx - 84, neck_y + 50, cx - 70, hip_y + 8)
        ctx.line_to(cx + 70, hip_y + 8)
        ctx.curve_to(cx + 84, neck_y + 50, cx + 82, neck_y + 8, cx + 52, neck_y - 2)
        ctx.close_path()
        ctx.set_source_rgb(*(jeans if suit else shirt)); ctx.fill_preserve()
        ctx.set_source_rgb(*ink); ctx.set_line_width(8); ctx.stroke()
        if suit:                                                      # white shirt + tie in the chosen color
            ctx.set_source_rgb(1, 1, 1)
            ctx.move_to(cx - 30, neck_y); ctx.line_to(cx, neck_y + 120); ctx.line_to(cx + 30, neck_y); ctx.close_path(); ctx.fill()
            ctx.set_source_rgb(*shirt)
            ctx.move_to(cx, neck_y + 8); ctx.line_to(cx - 12, neck_y + 40); ctx.line_to(cx, neck_y + 110)
            ctx.line_to(cx + 12, neck_y + 40); ctx.close_path(); ctx.fill()
        elif lk and lk["outfit"] == "hoodie":                         # hoodie strings
            ctx.set_source_rgb(1, 1, 1)
            _ink(ctx, [(cx - 16, neck_y + 10), (cx - 18, neck_y + 70)], rng, 5)
            _ink(ctx, [(cx + 16, neck_y + 10), (cx + 18, neck_y + 70)], rng, 5)
        elif not lk:
            ctx.set_source_rgb(1, 1, 1)                               # JOMIMI's little logo star
            ctx.arc(cx + 30, neck_y + 70, 12, 0, 2 * math.pi); ctx.fill()
        ctx.set_source_rgb(*ink)
    else:
        _ink(ctx, [(cx, neck_y), (cx + rng.normal(0, 3), hip_y)], rng, 10)
    if kind == "smart_biz":              # tie
        ctx.set_source_rgb(*accent)
        ctx.move_to(cx, neck_y + 8); ctx.line_to(cx - 16, neck_y + 40); ctx.line_to(cx, neck_y + 130)
        ctx.line_to(cx + 16, neck_y + 40); ctx.close_path(); ctx.fill()
        ctx.set_source_rgb(*ink)

    # arms
    sh = (cx, neck_y + 45)
    L, R = cx - 1, cx + 1
    arms = {
        "stand":    ([(L, sh[1]), (cx - 70, sh[1] + 110), (cx - 85, sh[1] + 200)], [(R, sh[1]), (cx + 70, sh[1] + 110), (cx + 85, sh[1] + 200)]),
        "point":    ([(L, sh[1]), (cx - 70, sh[1] + 110), (cx - 85, sh[1] + 200)], [(R, sh[1]), (cx + 130, sh[1] - 10), (cx + 240, sh[1] - 40)]),
        "think":    ([(L, sh[1]), (cx - 70, sh[1] + 110), (cx - 85, sh[1] + 200)], [(R, sh[1]), (cx + 90, sh[1] + 70), (cx + 40, head_y + 95)]),
        "shrug":    ([(L, sh[1]), (cx - 110, sh[1] + 50), (cx - 170, sh[1] - 40)], [(R, sh[1]), (cx + 110, sh[1] + 50), (cx + 170, sh[1] - 40)]),
        "cheer":    ([(L, sh[1]), (cx - 90, sh[1] - 90), (cx - 120, sh[1] - 210)], [(R, sh[1]), (cx + 90, sh[1] - 90), (cx + 120, sh[1] - 210)]),
        "walk":     ([(L, sh[1]), (cx - 60, sh[1] + 100), (cx - 30, sh[1] + 190)], [(R, sh[1]), (cx + 70, sh[1] + 90), (cx + 130, sh[1] + 150)]),
        "facepalm": ([(L, sh[1]), (cx - 70, sh[1] + 110), (cx - 85, sh[1] + 200)], [(R, sh[1]), (cx + 80, sh[1] + 40), (cx + 25, head_y + 20)]),
        "present":  ([(L, sh[1]), (cx - 70, sh[1] + 110), (cx - 85, sh[1] + 200)], [(R, sh[1]), (cx + 150, sh[1] + 40), (cx + 250, sh[1] + 10)]),
    }[pose if pose in POSES else "stand"]
    def draw_arms():
        for arm in arms:
            if kind == "inner_shadow":
                arm = [(arm[0][0] + (-70 if arm[1][0] < cx else 70), arm[0][1] + 15)] + arm[1:]
                ctx.set_source_rgb(0.12, 0.12, 0.14)
                _ink(ctx, arm, rng, 30)
                ctx.set_source_rgb(*ink)
            elif full:                       # short sleeve + skin forearm (long sleeve for jackets)
                arm = [(arm[0][0] + (-55 if arm[1][0] < cx else 55), arm[0][1] + 8)] + arm[1:]
                sleeve = jeans if suit else shirt
                if suit or (lk and lk["outfit"] == "hoodie"):
                    _limb(ctx, arm, rng, sleeve, 26)
                else:
                    _limb(ctx, arm[1:], rng, skin, 18)
                    _limb(ctx, arm[:2], rng, sleeve, 30)
            else:
                _ink(ctx, arm, rng)
            hx, hy = arm[-1]
            _circle(ctx, hx, hy, 16 if full else 14,
                    fill=skin if full else (1, 1, 1), width=6, rng=rng)

    arms_last = pose in ("cheer", "facepalm", "think")
    if not arms_last:
        draw_arms()

    # head
    if kind == "inner_shadow":           # hood around the head
        ctx.set_source_rgb(0.12, 0.12, 0.14)
        ctx.arc(cx, head_y + 4, head_r + 38, 0, 2 * math.pi); ctx.fill()
        ctx.move_to(cx - 30, head_y - head_r - 30); ctx.line_to(cx + 10, head_y - head_r - 62)
        ctx.line_to(cx + 45, head_y - head_r - 26); ctx.close_path(); ctx.fill()
    if lk and lk["hair_style"] == "long":   # long hair falls behind the head
        ctx.set_source_rgb(*hair)
        ctx.rectangle(cx - head_r - 8, head_y - 20, 2 * head_r + 16, head_r + 70); ctx.fill_preserve()
        ctx.set_source_rgb(*ink); ctx.set_line_width(7); ctx.stroke()
    if lk and lk["hair_style"] == "bun":
        _circle(ctx, cx, head_y - head_r - 28, 42, fill=hair, width=7, rng=rng)
    if full:                             # ears
        for side in (-1, 1):
            _circle(ctx, cx + side * (head_r - 2), head_y + 8, 20, fill=skin, width=7, rng=rng)
    _circle(ctx, cx, head_y, head_r, fill=skin if full else (1, 1, 1), width=10, rng=rng)
    if lk:                               # generic hairstyles
        st = lk["hair_style"]
        if lk["beard"]:
            ctx.new_path(); ctx.arc(cx, head_y + 10, head_r - 2, 0.12 * math.pi, 0.88 * math.pi)
            ctx.arc_negative(cx, head_y + 40, head_r - 45, 0.85 * math.pi, 0.15 * math.pi); ctx.close_path()
            ctx.set_source_rgb(*hair); ctx.fill()
        if st in ("short", "long", "bun", "curly"):   # cap that stops above the eyes
            band = 44
            a0 = math.pi + math.asin(band / (head_r + 6))
            ctx.new_path(); ctx.arc(cx, head_y, head_r + 6, a0, 3 * math.pi - a0)
            ctx.close_path(); ctx.set_source_rgb(*hair); ctx.fill_preserve()
            ctx.set_source_rgb(*ink); ctx.set_line_width(7); ctx.stroke()
        if st == "curly":
            for k in range(8):
                a = math.pi * (1.12 + 0.76 * k / 7)
                _circle(ctx, cx + (head_r + 6) * math.cos(a), head_y + (head_r + 6) * math.sin(a), 24, fill=hair, width=6, rng=rng)
        if st == "bald":                 # a little hair at the sides
            for side in (-1, 1):
                ctx.new_path(); ctx.arc(cx + side * (head_r - 18), head_y - 8, 26, 0, 2 * math.pi)
                ctx.set_source_rgb(*hair); ctx.fill()
        ctx.set_source_rgb(*ink)
    if kind == "jomimi" or (lk and lk["hair_style"] == "spiky"):   # spiky hair: solid cap above the eyes + spikes
        band = 42                                                     # hair bottom edge above the eyes
        a0 = math.pi + math.asin(band / (head_r + 6))
        a1 = 3 * math.pi - a0
        ctx.new_path()
        ctx.move_to(cx + (head_r + 6) * math.cos(a0), head_y - band)
        spikes = 9
        for k in range(spikes):
            mid = a0 + (k + 0.5) * (a1 - a0) / spikes
            end = a0 + (k + 1) * (a1 - a0) / spikes
            r_out = head_r + 50 + (20 if k % 2 else 0) + rng.normal(0, 4)
            ctx.line_to(cx + r_out * math.cos(mid), head_y + r_out * math.sin(mid))
            ctx.line_to(cx + (head_r + 12) * math.cos(end), head_y + (head_r + 12) * math.sin(end))
        ctx.line_to(cx + (head_r + 6) * math.cos(a1), head_y - band)
        ctx.close_path()
        ctx.set_source_rgb(*hair); ctx.fill_preserve()
        ctx.set_source_rgb(*ink); ctx.set_line_width(7); ctx.stroke()
    if kind == "bookinggecko":           # cap
        ctx.set_source_rgb(*accent)
        ctx.arc(cx, head_y - 42, head_r - 12, math.pi, 2 * math.pi); ctx.fill()
        ctx.rectangle(cx - 10, head_y - 58, head_r + 70, 20); ctx.fill()
        ctx.set_source_rgb(*ink)

    # face
    ex = 38
    ey = head_y - 10
    look = {"thinking": (-6, -12), "smug": (4, 0)}.get(face, (0, 0))
    for side in (-1, 1):
        x = cx + side * ex
        if blink or (face == "wink" and side == 1):
            _ink(ctx, [(x - 16, ey), (x + 16, ey)], rng, 7)
        elif face == "shocked":
            _circle(ctx, x, ey, 22, fill=(1, 1, 1), width=6, rng=rng)
            ctx.arc(x, ey, 8, 0, 2 * math.pi); ctx.set_source_rgb(*ink); ctx.fill()
        else:
            ctx.set_source_rgb(*ink)
            ctx.arc(x + look[0], ey + look[1], 13 if face != "smug" else 10, 0, 2 * math.pi); ctx.fill()
            ctx.set_source_rgb(1, 1, 1)
            ctx.arc(x + look[0] + 4, ey + look[1] - 4, 4, 0, 2 * math.pi); ctx.fill()
        ctx.set_source_rgb(*ink)
        if face == "angry":
            _ink(ctx, [(x - 24 * side, ey - 40), (x + 18 * side, ey - 22)], rng, 8)
        elif face == "sad":
            _ink(ctx, [(x - 20 * side, ey - 26), (x + 18 * side, ey - 38)], rng, 7)
        elif face in ("thinking", "smug"):
            _ink(ctx, [(x - 18, ey - 36 - 6 * side), (x + 18, ey - 36)], rng, 6)
    if kind == "smart_biz" or (lk and lk["glasses"]):   # glasses
        for side in (-1, 1):
            ctx.new_path(); ctx.arc(cx + side * ex, ey, 30, 0, 2 * math.pi)
            ctx.set_line_width(6); ctx.stroke()
        _ink(ctx, [(cx - 8, ey - 2), (cx + 8, ey - 2)], rng, 6)
    my = head_y + 50
    if face in ("happy", "wink"):
        ctx.new_path(); ctx.arc(cx, my - 20, 38, 0.15 * math.pi, 0.85 * math.pi); ctx.set_line_width(8); ctx.stroke()
    elif face == "shocked":
        _circle(ctx, cx, my, 20, fill=(0.25, 0.05, 0.05), width=7, rng=rng)
    elif face == "sad":
        ctx.new_path(); ctx.arc(cx, my + 25, 30, 1.2 * math.pi, 1.8 * math.pi); ctx.set_line_width(8); ctx.stroke()
    elif face == "angry":
        _ink(ctx, [(cx - 26, my + 4), (cx, my - 4), (cx + 26, my + 4)], rng, 8)
    elif face == "smug":
        _ink(ctx, [(cx - 20, my), (cx + 10, my + 4), (cx + 32, my - 12)], rng, 8)
    else:
        _ink(ctx, [(cx - 22, my), (cx + 22, my)], rng, 8)

    if full:                             # rosy cheeks
        ctx.set_source_rgba(0.95, 0.45, 0.45, 0.55)
        for side in (-1, 1):
            ctx.arc(cx + side * 62, head_y + 28, 16, 0, 2 * math.pi); ctx.fill()
        ctx.set_source_rgb(*ink)

    if arms_last:
        draw_arms()

    if kind == "bookinggecko":           # little gecko buddy at the feet
        gx, gy = cx + 175, foot_y - 40
        ctx.set_source_rgb(0.18, 0.70, 0.44)
        ctx.save(); ctx.translate(gx, gy); ctx.scale(1.6, 1.0); ctx.arc(0, 0, 32, 0, 2 * math.pi); ctx.restore(); ctx.fill()
        ctx.arc(gx + 58, gy - 22, 24, 0, 2 * math.pi); ctx.fill()
        ctx.set_line_width(14); ctx.move_to(gx - 48, gy + 5); ctx.curve_to(gx - 110, gy + 20, gx - 120, gy - 40, gx - 85, gy - 40); ctx.stroke()
        ctx.set_source_rgb(1, 1, 1); ctx.arc(gx + 66, gy - 30, 9, 0, 2 * math.pi); ctx.fill()
        ctx.set_source_rgb(*ink); ctx.arc(gx + 68, gy - 30, 4.5, 0, 2 * math.pi); ctx.fill()
        ctx.set_line_width(4); ctx.new_path(); ctx.arc(gx + 62, gy - 16, 10, 0.1 * math.pi, 0.7 * math.pi); ctx.stroke()

    buf = io.BytesIO(); surf.write_to_png(buf); buf.seek(0)
    im = Image.open(buf).convert("RGBA")
    if scale != 1.0:
        im = im.resize((int(cw * scale), int(ch * scale)), Image.LANCZOS)
    return im


# ---------------------------------------------------------------- text + stickers
def text_block(words: list[str], highlight: set[int], style: dict, max_w: int = 1000,
               size: int = 120, align: str = "left") -> tuple[Image.Image, list[tuple]]:
    """Big handwritten words with marker boxes behind highlighted ones.
    Returns the full image and each word's box (for word-by-word pop-in)."""
    f = font(style["title_font"], size)
    gap, lh = int(size * 0.32), int(size * 1.28)
    lines, cur, cw = [], [], 0
    d0 = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    for i, w in enumerate(words):
        ww = d0.textlength(w, font=f) + 40
        if cur and cw + ww > max_w:
            lines.append(cur); cur, cw = [], 0
        cur.append((i, w, ww)); cw += ww + gap
    if cur:
        lines.append(cur)
    tw = max(sum(x[2] for x in l) + gap * (len(l) - 1) for l in lines)
    img = Image.new("RGBA", (int(tw) + 40, lh * len(lines) + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    rng = random.Random(len(words))
    boxes = []
    ink = hexrgb(style["ink"])
    for li, line in enumerate(lines):
        lw = sum(x[2] for x in line) + gap * (len(line) - 1)
        x = 20 + ((tw - lw) // 2 if align == "center" else 0)
        y = 20 + li * lh
        for i, w, ww in line:
            if i in highlight:
                col = hexrgb(style["marker"][rng.randrange(len(style["marker"]))])
                pad = 10
                d.rounded_rectangle((x - pad + rng.uniform(-4, 4), y + size * 0.10 + rng.uniform(-4, 4),
                                     x + ww - 40 + pad + rng.uniform(-4, 4), y + size * 1.12 + rng.uniform(-3, 3)),
                                    radius=14, fill=col + (255,))
            d.text((x, y), w, font=f, fill=ink + (255,))
            boxes.append((i, int(x - 14), int(y), int(x + ww - 24), int(y + lh)))
            x += ww + gap
    return img, boxes


def sticker(src: Image.Image, max_side: int = 520, outline: int = 12, seed: int = 0) -> Image.Image:
    """Turn an illustration into a die-cut sticker: drop the plain background,
    add a thick white edge and a soft shadow."""
    im = src.convert("RGBA")
    im.thumbnail((max_side, max_side), Image.LANCZOS)
    a = np.array(im)
    if a[..., 3].min() == 255:            # no transparency: knock out near-white background
        rgb = a[..., :3].astype(int)
        corner = np.median(np.concatenate([rgb[:8, :8].reshape(-1, 3), rgb[-8:, -8:].reshape(-1, 3)]), 0)
        dist = np.abs(rgb - corner).sum(-1)
        if corner.min() > 200:
            a[..., 3] = np.where(dist < 40, 0, 255).astype(np.uint8)
    im = Image.fromarray(a)
    alpha = im.split()[3]
    pad = outline * 3
    canvas = Image.new("RGBA", (im.width + 2 * pad, im.height + 2 * pad), (0, 0, 0, 0))
    big = Image.new("L", canvas.size, 0); big.paste(alpha, (pad, pad))
    edge = big.filter(ImageFilter.MaxFilter(outline * 2 + 1))
    shadow = edge.filter(ImageFilter.GaussianBlur(10)).point(lambda v: int(v * 0.35))
    canvas.paste((0, 0, 0, 255), (6, 10), shadow)
    canvas.paste((255, 255, 255, 255), (0, 0), edge)
    canvas.alpha_composite(im, (pad, pad))
    return canvas.rotate(random.Random(seed).uniform(-6, 6), resample=Image.BICUBIC, expand=True)


def doodle_card(label: str, style: dict, w: int = 460, h: int = 340) -> Image.Image:
    """Fallback illustration when no picture is found: a hand-drawn card with the idea."""
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((10, 10, w - 10, h - 10), radius=28, fill=(255, 255, 255, 255),
                        outline=hexrgb(style["ink"]) + (255,), width=8)
    f = font(style["title_font"], 64)
    words, lines, cur = label.split(), [], ""
    for wd in words:
        t = (cur + " " + wd).strip()
        if d.textlength(t, font=f) > w - 70 and cur:
            lines.append(cur); cur = wd
        else:
            cur = t
    lines.append(cur)
    y = h / 2 - len(lines) * 38
    for ln in lines:
        d.text((w / 2 - d.textlength(ln, font=f) / 2, y), ln, font=f, fill=hexrgb(style["ink"]) + (255,))
        y += 76
    return im
