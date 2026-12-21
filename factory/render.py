"""Turns a timed script into the finished video.

Per scene: paper background, the mascot (pops in, bobs while talking, blinks), big
hand-lettered words that pop in as they are spoken, a sticker picture that drops in,
and word-by-word captions at the bottom. Chapter starts get a big title card.
Frames are piped straight into ffmpeg (no temp images)."""
from __future__ import annotations

import math
import re
import subprocess

import cv2
import numpy as np
from PIL import Image, ImageDraw

from . import art, decor, visuals, voice

W, H = art.W, art.H


def _rgba(im: Image.Image) -> np.ndarray:
    return np.asarray(im.convert("RGBA"))


def paste(frame: np.ndarray, rgba: np.ndarray, x: int, y: int):
    """Alpha-blend an RGBA array onto an RGB frame in place (clipped to the frame)."""
    h, w = rgba.shape[:2]
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, W), min(y + h, H)
    if x0 >= x1 or y0 >= y1:
        return
    src = rgba[y0 - y:y1 - y, x0 - x:x1 - x]
    a = src[..., 3:4].astype(np.uint16)
    dst = frame[y0:y1, x0:x1]
    dst[:] = ((src[..., :3].astype(np.uint16) * a + dst.astype(np.uint16) * (255 - a) + 127) // 255).astype(np.uint8)


def _scaled(rgba: np.ndarray, s: float) -> np.ndarray:
    if abs(s - 1) < 0.01:
        return rgba
    h, w = rgba.shape[:2]
    return cv2.resize(rgba, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_LINEAR)


def _rot(rgba: np.ndarray, deg: float) -> np.ndarray:
    if abs(deg) < 0.3:
        return rgba
    h, w = rgba.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), deg, 1.0)
    return cv2.warpAffine(rgba, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))


def pop(t: float, dur: float = 0.22) -> float:
    """0 before, overshoot to ~1.12, settle at 1."""
    if t <= 0:
        return 0.0
    if t >= dur:
        return 1.0
    p = t / dur
    return 1 + 0.12 * math.sin(p * math.pi) - (1 - p) ** 3


def _norm(w: str) -> str:
    return re.sub(r"[^a-z0-9]", "", w.lower())


# ---------------------------------------------------------------- captions
class Captions:
    def __init__(self, style: dict):
        self.f = art.font(style["caption_font"], 64)
        self.hi = art.hexrgb(style["marker"][0])
        self.cache: dict = {}

    def draw(self, words: list[tuple], t: float) -> np.ndarray | None:
        cur = next((i for i, (_, s, e) in enumerate(words) if s <= t < e + 0.15), None)
        if cur is None:
            cur = max((i for i, (_, s, _) in enumerate(words) if s <= t), default=None)
            if cur is None or t - words[cur][2] > 0.6:
                return None
        g0 = (cur // 5) * 5
        group = words[g0:g0 + 5]
        key = (id(words), g0, cur)
        if key in self.cache:
            return self.cache[key]
        txt = [w.upper() for w, _, _ in group]
        d = ImageDraw.Draw(Image.new("RGB", (4, 4)))
        widths = [d.textlength(w, font=self.f) for w in txt]
        gap = 22
        tw = int(sum(widths) + gap * (len(txt) - 1)) + 40
        im = Image.new("RGBA", (tw, 100), (0, 0, 0, 0))
        dd = ImageDraw.Draw(im)
        x = 20
        for i, w in enumerate(txt):
            col = self.hi if g0 + i == cur else (255, 255, 255)
            dd.text((x, 12), w, font=self.f, fill=col + (255,), stroke_width=7, stroke_fill=(15, 15, 15, 255))
            x += widths[i] + gap
        arr = _rgba(im)
        if len(self.cache) > 300:
            self.cache.clear()
        self.cache[key] = arr
        return arr


# ---------------------------------------------------------------- scene prep
_NUM = re.compile(r"^\s*(?:#|no\.?\s*|number\s+|step\s+|part\s+|sign\s+|tip\s+|rule\s+)?(\d{1,2})\s*[\.\):\-–—]?\s+", re.I)


def chapter_parts(text: str) -> tuple[int | None, str]:
    """'2. The Jesting Jab' -> (2, 'The Jesting Jab'); 'Intro' -> (None, 'Intro').
    The number shown is always the script's own number, so the sequence never drifts."""
    m = _NUM.match(text or "")
    if m:
        return int(m.group(1)), text[m.end():].strip() or text
    return None, (text or "").strip()


_BG_LOGO = []


def bookinggecko_logo() -> Image.Image | None:
    """OWNER RULE (every channel that promotes BookingGecko): when the narrator mentions BookingGecko, the real
    BookingGecko logo (assets/brand/bookinggecko_logo.png) drops into the scene on a clean white card."""
    if _BG_LOGO:
        return _BG_LOGO[0]
    import os
    from PIL import ImageDraw, ImageFilter
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "brand", "bookinggecko_logo.png")
    if not os.path.exists(path):
        return None
    logo = Image.open(path).convert("RGBA")
    a = np.asarray(logo).copy()
    white = (a[..., 0] > 245) & (a[..., 1] > 245) & (a[..., 2] > 245)
    a[white, 3] = 0
    logo = Image.fromarray(a)
    logo = logo.crop(logo.getbbox() or (0, 0, logo.width, logo.height))
    lw = 560
    logo = logo.resize((lw, int(logo.height * lw / logo.width)), Image.LANCZOS)
    pad = 34
    card = Image.new("RGBA", (lw + pad * 2 + 24, logo.height + pad * 2 + 24), (0, 0, 0, 0))
    sh = Image.new("RGBA", card.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([12, 18, card.width - 12, card.height - 6], 28, fill=(0, 0, 0, 90))
    card = Image.alpha_composite(card, sh.filter(ImageFilter.GaussianBlur(8)))
    ImageDraw.Draw(card).rounded_rectangle([12, 12, card.width - 12, card.height - 12], 28, fill=(255, 255, 255, 255))
    card.alpha_composite(logo, (12 + pad, 12 + pad))
    _BG_LOGO.append(card)
    return card


def _mentions_bookinggecko(sc: dict) -> bool:
    t = " ".join(str(sc.get(k) or "") for k in ("say", "text", "caption")).lower()
    return "bookinggecko" in t or "booking gecko" in t


def prepare(scenes: list[dict], ch: dict, stickers: dict, vseed: int = 0) -> list[dict]:
    """vseed: one number per video (from its title) - OWNER RULE: the same pose/scene never looks the same twice."""
    import random as _random
    style = ch["style"]
    accent = tuple(c / 255 for c in art.hexrgb(style["accent"]))
    for i, sc in enumerate(scenes):
        vr = _random.Random(vseed * 1000 + i)
        right = sc["layout"] == "right"
        ms = (0.88 if sc["layout"] != "center" else 0.70) * vr.uniform(0.9, 1.04)
        person = sc.get("person")                      # story channels: a named generic character instead of the host
        kind, look = ("person", person["look"]) if person else (ch["mascot"], None)
        m = art.mascot(kind, sc["pose"], sc["face"], scale=ms, seed=i, accent=accent, look=look)
        b = art.mascot(kind, sc["pose"], sc["face"], blink=True, scale=ms, seed=i, accent=accent, look=look)
        if right:
            m, b = m.transpose(Image.FLIP_LEFT_RIGHT), b.transpose(Image.FLIP_LEFT_RIGHT)
        sc["_m"], sc["_mb"] = _rgba(m), _rgba(b)
        floor_y = int(H * 0.80) if style.get("floor") else H - 70
        foot = floor_y + 25
        nudge = vr.randint(-30, 50)                    # the host stands a little differently each time
        if sc["layout"] == "left":
            sc["_mx"] = 60 + max(0, nudge)
        elif right:
            sc["_mx"] = W - m.width - 60 - max(0, nudge)
        else:
            sc["_mx"] = W // 2 - m.width // 2 + nudge
        sc["_my"] = foot - m.height
        if person:
            sc["_name"] = visuals.name_tag(person["name"], style)
        if sc.get("setting"):
            bgx = visuals.setting(sc["setting"], floor_y, "left" if right else "right")
            if bgx is not None:
                sc["_bgx"] = bgx
                if sc["layout"] == "center":           # keep the host clear of the drawing
                    sc["_mx"] = 120
        stg = visuals.stages(sc.get("visual"), style)
        if stg:
            sc["_v"] = stg
        # big words
        maxw = 1050 if sc["layout"] != "center" else 1500
        timg, boxes = art.text_block(sc["words"], set(sc["hl"]), style, max_w=maxw,
                                     size=118 if len(sc["words"]) > 3 else 140, align="center")
        sc["_t"], sc["_boxes"] = _rgba(timg), boxes
        if sc["layout"] == "left":
            tx = 640 + (W - 640 - timg.width) // 2
        elif right:
            tx = max(30, (W - 640 - timg.width) // 2)
        else:
            tx = (W - timg.width) // 2
        sc["_tx"], sc["_ty"] = tx, 60
        # when each big word appears: when it is spoken, else a quick cascade
        spoken = [(_norm(w), s) for w, s, _ in sc["wt"]]
        times, used = [], set()
        for k, w in enumerate(sc["words"]):
            hit = next((s for j, (n, s) in enumerate(spoken) if n and n == _norm(w) and j not in used), None)
            if hit is not None:
                used.add(next(j for j, (n, s) in enumerate(spoken) if s == hit))
            times.append(hit if hit is not None else sc["start"] + 0.15 + 0.22 * k)
        for k in range(1, len(times)):                     # keep reading order
            times[k] = max(times[k], times[k - 1] + 0.08)
        sc["_wtimes"] = times
        # sticker
        st = stickers.get(sc["sticker"]) if sc["sticker"] else None
        if _mentions_bookinggecko(sc):                 # OWNER RULE: BookingGecko mentioned -> its real logo on screen
            st = bookinggecko_logo() or st
        if st is not None:
            sc["_s"] = _rgba(st)
            sh, sw = sc["_s"].shape[:2]
            area_x0 = 640 if sc["layout"] == "left" else (0 if right else W // 2 + 260)
            area_x1 = W if sc["layout"] == "left" else (W - 640 if right else W - 40)
            sc["_sx"] = area_x0 + (area_x1 - area_x0 - sw) // 2
            sc["_sy"] = min(floor_y - sh + 30, sc["_ty"] + timg.height + 20)
            if sc["layout"] == "center":
                sc["_sx"], sc["_sy"] = W - sw - 80, floor_y - sh + 20
        # chapters
        if sc["chapter"]:
            num, name = chapter_parts(sc["chapter"])
            words = ([f"#{num}"] if num else []) + name.upper().split()[:5]
            cimg, _ = art.text_block(words, {0} if num else set(), style, max_w=1500, size=150, align="center")
            sc["_c"] = _rgba(cimg)
            tag = Image.new("RGBA", (10, 10))
            f = art.font(style["title_font"], 46)
            label = (f"#{num}  " if num else "") + name.upper()
            tw = int(ImageDraw.Draw(tag).textlength(label, font=f)) + 50
            tag = Image.new("RGBA", (tw, 74), (0, 0, 0, 0))
            d = ImageDraw.Draw(tag)
            d.rounded_rectangle((0, 0, tw - 1, 73), 18, fill=art.hexrgb(style["ink"]) + (235,))
            d.text((25, 10), label, font=f, fill=art.hexrgb(style["marker"][0]) + (255,))
            sc["_tag"] = _rgba(tag)
        elif i > 0 and "_tag" in scenes[i - 1]:
            sc["_tag"] = scenes[i - 1]["_tag"]
    for sc in scenes:                      # keep the big words clear of the chapter tag
        if "_tag" in sc:
            sc["_ty"] += 70
            if "_sy" in sc and sc["layout"] != "center":
                sc["_sy"] += 70
    # faint background drawing per scene (window, shelf, plant, city...) where nothing else is - never on
    # scenes that already have their own setting or a chart/map
    floor_y = int(H * 0.80) if style.get("floor") else H - 70
    for i, sc in enumerate(scenes):
        if "_bgx" in sc or "_v" in sc:
            continue
        avoid = [(0, H - 160, W, H), (0, 0, 700, 130)]
        mh, mw = sc["_m"].shape[:2]
        avoid.append((sc["_mx"], sc["_my"] - 20, sc["_mx"] + mw, sc["_my"] + mh))
        th, tw = sc["_t"].shape[:2]
        avoid.append((sc["_tx"], sc["_ty"], sc["_tx"] + tw, sc["_ty"] + th))
        if "_s" in sc:
            sh, sw = sc["_s"].shape[:2]
            avoid.append((sc["_sx"], sc["_sy"] - 260, sc["_sx"] + sw, sc["_sy"] + sh))
        try:
            dec = decor.decor(style, vseed * 1000 + i * 37 + 5, avoid, floor_y)
        except Exception as e:                         # a background is never worth losing a video over
            print(f"[decor] scene {i}: skipped ({e})")
            dec = None
        if dec is not None:
            sc["_deco"] = dec
    return scenes


# ---------------------------------------------------------------- frames
def frame_at(t: float, sc: dict, bg: np.ndarray, caps: Captions, idx: int) -> np.ndarray:
    if "_deco" in sc and "_bg" not in sc:              # this scene's own background, blended once
        sc["_bg"] = bg.copy()
        paste(sc["_bg"], sc["_deco"], 0, 0)
    f = sc.get("_bg", bg).copy()
    lt = t - sc["start"]
    title_card = "_c" in sc and lt < voice.CARD
    if title_card:
        c = sc["_c"]
        s = pop(lt, 0.3)
        if s > 0:
            ci = _scaled(c, s)
            paste(f, ci, (W - ci.shape[1]) // 2, (H - ci.shape[0]) // 2 - 60)
        return f
    if "_bgx" in sc:
        paste(f, sc["_bgx"], 0, 0)
    if "_tag" in sc:
        paste(f, sc["_tag"], 30, 24)
    off = voice.CARD if "_c" in sc else 0.0
    lt2 = lt - off
    if "_v" in sc:                                     # timeline / bars / map, revealed step by step
        stg = sc["_v"]
        span = max(0.6, (sc.get("end", sc["start"] + 4) - sc["start"] - off) * 0.8 / len(stg))
        k = min(len(stg) - 1, max(0, int(lt2 / span)))
        img = stg[k]
        if k == 0 and lt2 < 0.3:
            img2 = _scaled(img, pop(lt2 + 0.02, 0.3))
            paste(f, img2, (W - img2.shape[1]) // 2, (H - img2.shape[0]) // 2)
        else:
            paste(f, img, 0, 0)
        cap = caps.draw(sc["wt"], t)
        if cap is not None:
            paste(f, cap, (W - cap.shape[1]) // 2, H - 128)
        return f
    # mascot: pop in, gentle bob while speaking, blink now and then
    speaking = any(s <= t <= e for _, s, e in sc["wt"])
    s = pop(lt2 + 0.05, 0.25) if lt2 < 0.3 else 1.0
    bob = math.sin(t * 7.0) * (6 if speaking else 2)
    blink = ((t + idx * 0.7) % 3.4) < 0.12
    m = sc["_mb"] if blink else sc["_m"]
    if s < 0.999:
        mm = _scaled(m, s)
        paste(f, mm, sc["_mx"] + (m.shape[1] - mm.shape[1]) // 2, sc["_my"] + (m.shape[0] - mm.shape[0]) + int(bob))
    else:
        paste(f, m, sc["_mx"], sc["_my"] + int(bob))
    if "_name" in sc and s > 0.5:                      # who this character is
        nt = sc["_name"]
        paste(f, nt, sc["_mx"] + (m.shape[1] - nt.shape[1]) // 2, max(10, sc["_my"] + int(bob) + int(95 * m.shape[0] / 900) - nt.shape[0]))
    # sticker drops in with a bounce and a little wobble
    if "_s" in sc:
        st0 = sc["start"] + off + 0.45
        d = t - st0
        if d > 0:
            fall = max(0.0, 1 - d / 0.35)
            y = sc["_sy"] - int(260 * fall ** 2) + (int(-18 * math.sin((d - 0.35) * 14) * math.exp(-(d - 0.35) * 6)) if d > 0.35 else 0)
            img = _rot(sc["_s"], 3 * math.sin(t * 2.2))
            paste(f, img, sc["_sx"], y)
    # big words pop in as they are spoken
    T = sc["_t"]
    for (k, x0, y0, x1, y1), wt in zip(sc["_boxes"], sc["_wtimes"]):
        d = t - max(wt, sc["start"] + off)
        if d < 0:
            continue
        crop = T[max(0, y0):y1, max(0, x0):x1]
        s = pop(d, 0.2)
        if s < 0.999:
            cc = _scaled(crop, s)
            paste(f, cc, sc["_tx"] + x0 + (crop.shape[1] - cc.shape[1]) // 2, sc["_ty"] + y0 + (crop.shape[0] - cc.shape[0]) // 2)
        else:
            paste(f, crop, sc["_tx"] + x0, sc["_ty"] + y0)
    # captions
    cap = caps.draw(sc["wt"], t)
    if cap is not None:
        paste(f, cap, (W - cap.shape[1]) // 2, H - 128)
    return f


def render(scenes: list[dict], ch: dict, total: float, wav: str | None, out_mp4: str, fps: int = 24,
           seconds: float | None = None, bg_music: str | None = None):
    style = ch["style"]
    bg = np.asarray(art.paper(style, seed=7).convert("RGB")).copy()
    caps = Captions(style)
    dur = min(total, seconds) if seconds else total
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(fps), "-i", "-"]
    if wav:
        cmd += ["-i", wav]
    if wav and bg_music:
        cmd += ["-stream_loop", "-1", "-i", bg_music,
                "-filter_complex", "[2:a]volume=0.07[m];[1:a][m]amix=inputs=2:duration=first:normalize=0[a]",
                "-map", "0:v", "-map", "[a]"]
    cmd += ["-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p"]
    if wav:
        cmd += ["-c:a", "aac", "-b:a", "160k", "-ar", "48000"]
    cmd += ["-movflags", "+faststart", out_mp4]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    n = int(dur * fps)
    si = 0
    for i in range(n):
        t = i / fps
        while si + 1 < len(scenes) and t >= scenes[si + 1]["start"]:
            scenes[si].pop("_bg", None)                # free the finished scene's background
            si += 1
        p.stdin.write(frame_at(t, scenes[si], bg, caps, si).tobytes())
        if i % (fps * 60) == 0:
            print(f"[render] {t / 60:.1f}/{dur / 60:.1f} min")
    p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError("ffmpeg failed")
