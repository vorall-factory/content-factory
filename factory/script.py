"""Topic + full illustrated script from Gemini (free tier).

The script is a list of short scenes. Each scene has what the narrator says, the 1-6 big
words shown on screen (with the key ones highlighted), the mascot's pose and face, and an
optional picture to stick on the page (searched on Pixabay)."""
from __future__ import annotations

import re

from . import art
from .art import FACES, POSES
from .visuals import SETTINGS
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
 "tags": ["30-40 search tags that people who would enjoy THIS video actually type on YouTube: strictly about this video's topic, no random, generic or unrelated words, no other creators' names"],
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
the very first scene is a hook that makes people stay;
if the title or intro promises a number of items ("5 ways", "7 signs"), the script must have EXACTLY
that many numbered chapters, and every mention of the count must use that same number; the last scene asks viewers to comment
something specific. No hashtags, no emojis, no stage directions inside "say".
{visuals}"""

VISUALS = """
STORY VISUALS (this channel): scenes may also carry these optional keys.
 "visual": null, or ONE of these, drawn full screen instead of the big words (use in about 1 scene in 6,
   only when the narration says those exact dates / numbers / places):
   {{"type": "timeline", "title": "short title", "items": [{{"label": "1987", "text": "Red Bull launches in Austria"}}, ...]}}  (2-5 items, text max 6 words)
   {{"type": "bars", "title": "short title", "unit": "B" or "M" or "%" or "", "money": true|false,
     "note": "approx. / what the unit means", "items": [{{"label": "2019", "value": 7.5}}, ...]}}  (2-6 items, plain numbers)
   {{"type": "map", "title": "short title", "stops": [{{"label": "1987 AUSTRIA", "lat": 47.5, "lon": 14.0}}, ...]}}  (1-4 stops, in story order)
 "setting": "" or one of {settings}: a simple place drawn behind the host when the story is somewhere
   (e.g. "garage" for a company started in a garage). Keep the same setting for a few scenes in a row.
 "person": null, or {{"name": "ELON MUSK", "look": {{"skin": one of {skins}, "hair": one of {hairs},
   "hair_style": one of {hair_styles}, "outfit": one of {outfits}, "color": one of {colors},
   "glasses": true|false, "beard": true|false}}}} when a real person is the one acting in that scene: a generic
   cartoon character with their NAME on a tag is drawn instead of the host. The look is plain traits only
   (never try to copy a real face); give each person ONE look and reuse it every time they appear; use the
   host (person null) for explaining and jokes.
"""


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[*_#\[\]]", "", s or "")).strip()


_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
          "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
          "nineteen", "twenty"]
_CHAP = re.compile(r"^\s*(?:#|no\.?\s*|number\s+|step\s+|part\s+|sign\s+|tip\s+|rule\s+)?(\d{1,2})\s*[\.\):\-–—]?\s+", re.I)
_COUNT = re.compile(r"(?<![\$\d.,])\b(\d{1,2}|" + "|".join(_WORDS[3:]) + r")\b(?![\d%x])", re.I)


def _num(tok: str) -> int:
    return int(tok) if tok.isdigit() else _WORDS.index(tok.lower())


def _swap(text: str, old: int, new: int) -> str:
    """Replace every mention of the count `old` (as digits or a word) with `new`, same style."""
    def rep(m):
        tok = m.group(1)
        if _num(tok) != old:
            return tok
        if tok.isdigit():
            return str(new)
        w = _WORDS[new] if new < len(_WORDS) else str(new)
        return w.capitalize() if tok[0].isupper() else w
    return _COUNT.sub(rep, text or "")


def fix_count(out: dict) -> int | None:
    """Make the number promised in the title match the numbered chapters actually in the video
    (e.g. title says 5 but there are 6 items -> title, thumbnail, description and the intro/outro
    narration all say 6). Returns the old number when something was corrected."""
    nums = [int(m.group(1)) for sc in out["scenes"] if (m := _CHAP.match(sc.get("chapter") or ""))]
    n = len(set(nums))
    m = _COUNT.search(out.get("title", ""))
    if n < 2 or not m:
        return None
    old = _num(m.group(1))
    if old == n or not 2 <= old <= 30:
        return None
    for k in ("title", "thumb_text", "description", "topic"):
        if isinstance(out.get(k), str):
            out[k] = _swap(out[k], old, n)
    out["alt_titles"] = [_swap(a, old, n) for a in out.get("alt_titles") or [] if isinstance(a, str)]
    inside = False                                  # narration outside the numbered items
    for sc in out["scenes"]:
        if sc.get("chapter"):
            inside = bool(_CHAP.match(sc["chapter"]))
        if not inside:
            sc["say"] = _swap(sc["say"], old, n)
            sc["words"] = [_swap(w, old, n) for w in sc["words"]]
    print(f"[script] title promised {old} items but the video has {n}: fixed to {n}")
    return old


def write(ch: dict, recent: list[str], model: str, minutes: int, popular: str = "", min_ratio: float = 0.6) -> dict:
    words = minutes * WPM
    out = ask(PROMPT.format(
        name=ch["name"], niche=ch["niche"].strip(), tone=ch["tone"], models=", ".join(ch["models"]),
        promo=("Promotion rule: " + ch["promo"].strip()) if ch.get("promo") else "",
        recent=recent[-30:] or "none yet", popular=popular or "(not available today; use what you know is popular)", minutes=minutes, words=words, scenes=round(words / 32),
        faces=FACES, poses=POSES,
        voices="; ".join(f"{k} = {v}" for k, v in (ch.get("voices") or {ch["voice"]: "main"}).items()),
        visuals=VISUALS.format(settings=SETTINGS, skins=list(art.SKINS), hairs=list(art.HAIRS),
                               hair_styles=art.HAIR_STYLES, outfits=art.OUTFITS, colors=list(art.COLORS))
        if ch.get("visuals") else ""), model)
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
            **({"visual": sc["visual"] if isinstance(sc.get("visual"), dict) else None,
                "setting": sc.get("setting") if sc.get("setting") in SETTINGS else "",
                "person": ({"name": _clean(sc["person"].get("name"))[:30], "look": art.person_look(sc["person"].get("look"))}
                           if isinstance(sc.get("person"), dict) and _clean(sc["person"].get("name")) else None)}
               if ch.get("visuals") else {}),
        })
    total = sum(len(s["say"].split()) for s in scenes)
    if total < words * min_ratio:
        raise RuntimeError(f"Script too short ({total} words for {minutes} min)")
    out["scenes"] = scenes
    out["title"] = _clean(out.get("title"))[:100]
    fix_count(out)
    return out
