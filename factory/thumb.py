"""Catchy framed thumbnails (1280x720): bold color background, a tilted picture frame
holding the topic picture, the big mascot reacting, and 2-4 huge words."""
from __future__ import annotations

import io
import math

from PIL import Image, ImageDraw, ImageFilter

from . import art

TW, TH = 1280, 720


def _frame(pic: Image.Image, color: tuple, size=(560, 430)) -> Image.Image:
    fw, fh = size
    border = 34
    inner = pic.convert("RGBA").copy()
    inner.thumbnail((fw - 2 * border - 20, fh - 2 * border - 20), Image.LANCZOS)
    im = Image.new("RGBA", (fw + 40, fh + 40), (0, 0, 0, 0))
    sh = Image.new("L", im.size, 0)
    ImageDraw.Draw(sh).rounded_rectangle((26, 30, fw + 26, fh + 30), 10, fill=150)
    im.paste((0, 0, 0, 255), (0, 0), sh.filter(ImageFilter.GaussianBlur(12)))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((10, 10, fw + 10, fh + 10), 10, fill=color + (255,))          # outer frame
    d.rectangle((10 + border - 8, 10 + border - 8, fw + 10 - border + 8, fh + 10 - border + 8), fill=(255, 255, 255, 255))
    d.rectangle((10 + border, 10 + border, fw + 10 - border, fh + 10 - border), fill=(248, 244, 236, 255))
    # corner studs: reads as a picture frame at small sizes
    for x, y in ((24, 24), (fw - 4, 24), (24, fh - 4), (fw - 4, fh - 4)):
        d.ellipse((x - 7, y - 7, x + 7, y + 7), fill=(255, 215, 90, 255))
    im.alpha_composite(inner, (10 + (fw - inner.width) // 2, 10 + (fh - inner.height) // 2))
    return im.rotate(-5, resample=Image.BICUBIC, expand=True)


def make(ch: dict, text: str, pic: Image.Image | None, face: str, pose: str, out_jpg: str) -> str:
    style = ch["style"]
    bg = Image.new("RGB", (TW, TH), art.hexrgb(style["thumb_bg"]))
    # sunburst behind the frame for energy
    d = ImageDraw.Draw(bg, "RGBA")
    cx, cy = 900, 380
    for k in range(18):
        a0, a1 = k * 2 * math.pi / 18, (k + 0.5) * 2 * math.pi / 18
        d.polygon([(cx, cy), (cx + 1600 * math.cos(a0), cy + 1600 * math.sin(a0)),
                   (cx + 1600 * math.cos(a1), cy + 1600 * math.sin(a1))], fill=(255, 255, 255, 22))
    if pic is None:
        pic = art.doodle_card("?!", style, 420, 300)
    fr = _frame(pic, art.hexrgb(style["thumb_frame"]), (600, 420))
    bg.paste(fr, (TW - fr.width - 5, TH - fr.height + 5), fr)
    accent = tuple(c / 255 for c in art.hexrgb(style["accent"]))
    m = art.mascot(ch["mascot"], pose, face, scale=1.0, seed=3, accent=accent)
    # white sticker edge around the mascot so it pops on any color
    a = m.split()[3]
    edge = a.filter(ImageFilter.MaxFilter(17))
    halo = Image.new("RGBA", m.size, (255, 255, 255, 0)); halo.putalpha(edge)
    mx, my = 40, 250
    bg.paste(halo, (mx, my), halo)
    bg.paste(m, (mx, my), m)
    # big words with marker boxes, white outline
    words = text.upper().split()[:4]
    for size in (150, 130, 112, 96):
        timg, _ = art.text_block(words, {len(words) - 1}, dict(style, ink="#111111"), max_w=1200, size=size, align="center")
        if timg.height <= 2 * int(size * 1.28) + 45:
            break
    a = timg.split()[3].filter(ImageFilter.MaxFilter(13))
    outline = Image.new("RGBA", timg.size, (255, 255, 255, 0)); outline.putalpha(a)
    tx, ty = (TW - timg.width) // 2, 0
    bg.paste(outline, (tx, ty), outline)
    bg.paste(timg, (tx, ty), timg)
    q = 92
    while True:
        buf = io.BytesIO()
        bg.save(buf, "JPEG", quality=q)
        if buf.tell() < 1_900_000 or q < 50:
            break
        q -= 8
    open(out_jpg, "wb").write(buf.getvalue())
    return out_jpg
