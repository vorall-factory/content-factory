"""Topic + full illustrated script from Gemini (free tier).

The script is a list of short scenes. Each scene has what the narrator says, the 1-6 big
words shown on screen (with the key ones highlighted), the mascot's pose and face, and an
optional picture to stick on the page (searched on Pixabay)."""
from __future__ import annotations

import re

from .art import FACES, POSES
from .gemini import ask

WPM = 150   # Kokoro reads about 150 words a minute

PROMPT = """You are the head writer of the YouTube channel "{name}".
Channel subject: {niche}
Tone: {tone}. Funny, interesting and easy to follow; never too serious, never boring.
Viewers love channels like {models}; write with the same kind of hook, pacing and structure
(a strong cold open, then a clear numbered or step-by-step structure, a payoff at the end),
but every idea and sentence must be your own original work.
{promo}
Recent videos on this channel (do NOT repeat these topics or titles): {recent}

The most-viewed videos in this niche right now (proof of what people want to watch):
{popular}

Step 1. Pick ONE topic with proven demand: the same subject or question as one of the popular
videos above (or a close twist on it) that this channel hasn't covered yet. Never boring or generic:
it must make people curious enough to click. Give it a fresh angle and your own title; never copy
a title, and write every line of the script yourself.
Step 2. Write the full narration for a {minutes}-minute video: about {words} words in total.

Visual style: minimal hand-drawn stick-figure explainer. One recurring stick-figure host
("our guy") acts things out; big hand-lettered words pop up; sometimes a simple picture
(an object, animal, place) is stuck on the page like a sticker for a visual joke or metaphor.

Return JSON:
{{
 "topic": "...",
 "title": "YouTube title, max 70 characters, curiosity-driven, no clickbait lies, no ALL CAPS sentences",
 "alt_titles": ["2 other title options"],
 "description": "3 short paragraphs for the YouTube description (no links, no hashtags)",
 "tags": ["12-18 search tags"],
 "hashtags": ["8 Facebook/Instagram hashtags for THIS video: 3 broad popular ones for the niche, 5 specific to this topic, no spaces"],
 "voice": one of {voices} — the narrator voice that best suits THIS topic and mood (use the main voice unless another clearly fits better),
 "thumb_text": "2 to 4 punchy words for the thumbnail",
 "thumb_face": one of {faces},
 "thumb_pose": one of {poses},
 "thumb_sticker": "1-3 word picture idea for the thumbnail (e.g. 'brain', 'money bag')",
 "scenes": [
   {{
     "chapter": "only when a new section starts, else empty string. Numbered list items start with their number, e.g. '1. The Silent Treatment', '2. The Jesting Jab' (count from 1, in order). Intro/outro sections have no number.",
     "say": "1 to 3 sentences of narration (15-45 words). Conversational, vivid, a joke now and then.",
     "words": "1 to 6 words to write big on screen, taken from or summing up the narration",
     "hl": [indexes (0-based) of the 1-2 most important words in "words"],
     "pose": one of {poses},
     "face": one of {faces},
     "sticker": "a simple concrete picture to search for (1-3 words, e.g. 'treasure chest', 'cat', 'alarm clock') or empty string",
     "layout": "left" | "right" | "center"
   }}
 ]
}}
Rules: about {scenes} scenes; use a sticker in roughly half the scenes; vary poses, faces and layouts;
the very first scene is a hook that makes people stay; the last scene asks viewers to comment
something specific. No hashtags, no emojis, no stage directions inside "say".
"""


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[*_#\[\]]", "", s or "")).strip()


def write(ch: dict, recent: list[str], model: str, minutes: int, popular: str = "") -> dict:
    words = minutes * WPM
    out = ask(PROMPT.format(
        name=ch["name"], niche=ch["niche"].strip(), tone=ch["tone"], models=", ".join(ch["models"]),
        promo=("Promotion rule: " + ch["promo"].strip()) if ch.get("promo") else "",
        recent=recent[-30:] or "none yet", popular=popular or "(not available today; use what you know is popular)", minutes=minutes, words=words, scenes=round(words / 32),
        faces=FACES, poses=POSES,
        voices="; ".join(f"{k} = {v}" for k, v in (ch.get("voices") or {ch["voice"]: "main"}).items())), model)
    if not out or not out.get("scenes"):
        raise RuntimeError("Gemini did not return a script")
    scenes = []
    for sc in out["scenes"]:
        say = _clean(sc.get("say"))
        if not say:
            continue
        w = _clean(sc.get("words")).upper().split()[:6] or say.upper().split()[:3]
        hl = [i for i in sc.get("hl", []) if isinstance(i, int) and 0 <= i < len(w)][:2]
        scenes.append({
            "chapter": _clean(sc.get("chapter")),
            "say": say, "words": w, "hl": hl or [len(w) - 1],
            "pose": sc.get("pose") if sc.get("pose") in POSES else "stand",
            "face": sc.get("face") if sc.get("face") in FACES else "happy",
            "sticker": _clean(sc.get("sticker"))[:40],
            "layout": sc.get("layout") if sc.get("layout") in ("left", "right", "center") else "left",
        })
    total = sum(len(s["say"].split()) for s in scenes)
    if total < words * 0.6:
        raise RuntimeError(f"Script too short ({total} words for {minutes} min)")
    out["scenes"] = scenes
    out["title"] = _clean(out.get("title"))[:100]
    return out
