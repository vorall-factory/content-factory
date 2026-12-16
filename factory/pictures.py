"""Sticker pictures from Pixabay (free API; content usable without attribution).
Illustrations and vectors first so they match the hand-drawn look; falls back to a
hand-drawn card with the idea written on it."""
from __future__ import annotations

import io
import os
import random
import time

import requests
from PIL import Image

from . import art

API = "https://pixabay.com/api/"


def _search(q: str, kind: str) -> list[dict]:
    key = os.environ.get("PIXABAY_API_KEY")
    if not key:
        return []
    for attempt in range(3):
        r = requests.get(API, params={"key": key, "q": q[:90], "image_type": kind, "safesearch": "true",
                                      "per_page": 20, "order": "popular"}, timeout=30)
        if r.status_code == 429:
            time.sleep(30)
            continue
        if r.ok:
            return r.json().get("hits", [])
        return []
    return []


def fetch(queries: list[str], style: dict, used: set[int], max_side: int = 460) -> dict:
    """{query: sticker image}. `used` = Pixabay ids used recently on this channel."""
    out = {}
    for q in dict.fromkeys(x for x in queries if x):
        pic = None
        for kind in ("vector", "illustration", "photo"):     # real photo if no drawing fits
            hits = [h for h in _search(q, kind) if h["id"] not in used]
            if not hits:
                continue
            h = random.choice(hits[:6])
            try:
                b = requests.get(h["webformatURL"], timeout=30).content
                pic = Image.open(io.BytesIO(b))
                pic.load()
                used.add(h["id"])
                break
            except Exception:
                continue
            finally:
                time.sleep(0.7)        # stay far below 100 requests a minute
        out[q] = art.sticker(pic, max_side, seed=len(out)) if pic is not None else \
            art.sticker(art.doodle_card(q, style), max_side - 60, seed=len(out))
    return out


def raw(q: str, used: set[int]) -> Image.Image | None:
    """An unframed picture (for the thumbnail frame)."""
    for kind in ("illustration", "vector"):
        hits = [h for h in _search(q, kind) if h["id"] not in used]
        if hits:
            try:
                b = requests.get(random.choice(hits[:4])["webformatURL"], timeout=30).content
                im = Image.open(io.BytesIO(b)); im.load()
                return im
            except Exception:
                pass
    return None
