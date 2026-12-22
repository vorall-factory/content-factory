"""Topic + full illustrated script from Gemini (free tier).

The script is a list of short scenes. Each scene has what the narrator says, the 1-6 big
words shown on screen (with the key ones highlighted), the mascot's pose and face, and an
optional picture to stick on the page (searched on Pixabay)."""
from __future__ import annotations

import json
import re

from . import art
from .art import FACES, POSES
from .visuals import SETTINGS
from . import plain
from . import voice
from .gemini import ask

WPM = 150   # Kokoro reads about 150 words a minute

PROMPT = """You are the head writer of the YouTube channel "{name}".
Channel subject: {niche}
Tone: {tone}. Funny, interesting and easy to follow; never too serious, never boring.
{plain_rule}
Viewers love channels like {models}; write with the same kind of hook, pacing and structure
(a strong cold open, then {structure}, a payoff at the end),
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
 "tags": ["35-45 search tags that people who would enjoy THIS video actually type on YouTube: strictly about this video's topic, no random, generic or unrelated words, no other creators' names"],
 "hashtags": ["8 Facebook/Instagram hashtags for THIS video: 3 broad popular ones for the niche, 5 specific to this topic, no spaces"],
 "voice": one of {voices} — the narrator voice that best suits THIS topic and mood (use the main voice unless another clearly fits better),
 "thumb_text": "2 to 4 punchy words for the thumbnail",
 "thumb_face": one of {faces},
 "thumb_pose": one of {poses},
 "thumb_sticker": "1-3 word picture idea for the thumbnail (e.g. 'brain', 'money bag')",
 "scenes": [
   {{
     "chapter": {chapter_rule},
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

# How a video is built. Most channels are lists ("7 signs..."); JOMIMI (structure: story) tells stories through
# time, so its chapters are titles, never steps - numbers only when a video really is a list of items.
STRUCTURE = {
    "list": "a clear numbered or step-by-step structure",
    "story": ("a story told in order through time, chapter by chapter - NOT a numbered list and NOT steps "
              "(only a video that really is a list of separate items, e.g. '5 Companies That Almost Went Bankrupt', "
              "numbers its items)"),
}
CHAPTER_RULE = {
    "list": ("\"only when a new section starts, else empty string. Numbered list items start with their number, "
             "e.g. '1. The Silent Treatment', '2. The Jesting Jab' (count from 1, in order). Intro/outro sections have no number.\""),
    "story": ("\"only when a new part of the story starts, else empty string. Story chapters are short titles with NO number "
              "and no 'Step', e.g. 'The Garage Years', 'The Big Bet', 'Everything Falls Apart' (a year in front only when "
              "you are sure of it, e.g. '1976 · The Garage'). Only a video that really is a list numbers its items "
              "('1. ...', '2. ...'). The opening and the ending get NO chapter (empty string): never 'Intro', 'Outro' or 'Conclusion'.\""),
}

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


# ---------------------------------------------------------------- OWNER RULE: numbers and years
# Story channels (JOMIMI): a year or number the writer is SURE of may be said exactly ("Nike was founded in
# 1964"). Anything it is not sure of is softened - "about $2,500", "around 1987", "roughly 40%". Every
# description carries a one-line disclaimer (config: disclaimer). approx_numbers() below is kept as an
# optional safety pass (config: approx_numbers: true) but is OFF by owner rule.
NUMBER_RULE = (
    "NUMBERS RULE (always): say a year or number exactly ONLY when you are sure of it (e.g. 'Nike was founded "
    "in 1964'). When you are not completely sure, soften it with about, around, roughly, nearly, more than or "
    "reportedly - e.g. 'about $2,500', 'around 1987', 'in the mid-1980s', 'roughly 40 percent'. Round big "
    "numbers you are unsure of ('about $2 billion', not '$2.13 billion'). Never invent a year or number.")
_HEDGE = r"(?:about|around|roughly|nearly|almost|over|more than|less than|under|approximately|some|close to|" \
         r"reportedly|an estimated|estimated|up to|at least|circa|the early|the mid|the late|mid|early|late)"
_UNIT = (r"(?:million|billion|trillion|thousand|hundred|dollars?|bucks|euros?|pounds?|percent|%|people|employees|"
         r"workers|users|customers|fans|followers|subscribers|stores|shops|restaurants|locations|copies|units|cars|"
         r"games|songs|albums|miles|kilometers|km|acres|square feet|years|countries|cities|views|downloads|members)")
_MONEY = re.compile(r"(?<![\w$])((?:US)?\$\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:million|billion|trillion|thousand|k|m|b|bn)\b)?)", re.I)
_AMOUNT = re.compile(r"(?<![\w$.,])(\d[\d,]*(?:\.\d+)?\s?" + _UNIT + r")(?!\w)", re.I)
_YEAR = re.compile(r"(?<![\w$.,])((?:1[5-9]|20)\d\d)(?![\ds%]|[,.]\d|\s?" + _UNIT + r")", re.I)
_HEDGED = re.compile(_HEDGE + r"[\s,]*(?:\w+\s){0,1}$", re.I)


def _soft(text: str, m: re.Match, word: str) -> tuple[str, int] | None:
    before = text[:m.start()]
    if _HEDGED.search(before[-28:]):
        return None
    tail = re.search(r"\b(in|In)\s$", before)
    if word == "around" and tail:                        # "in 1987" -> "around 1987"
        start = tail.start()
        return before[:start] + ("Around " if tail.group(1) == "In" else "around ") + text[m.start():], 0
    return before + f"{word} " + text[m.start():], len(word) + 1


def approx_numbers(text: str) -> str:
    """Puts 'about' / 'around' in front of exact money, amounts, percentages and years."""
    for rx, word in ((_MONEY, "about"), (_AMOUNT, "about"), (_YEAR, "around")):
        pos = 0
        while True:
            m = rx.search(text, pos)
            if not m:
                break
            num = re.sub(r"[^\d.]", "", m.group(1)) or "0"
            small = rx is _AMOUNT and float(num.replace(",", "") or 0) < 10 and not re.search(
                r"million|billion|trillion|thousand|percent|%", m.group(1), re.I)
            done = None if small else _soft(text, m, word)
            if done:
                text = done[0]
                pos = m.end() + done[1]
            else:
                pos = m.end()
    return text


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[*_#\[\]]", "", s or "")).strip()


_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
          "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
          "nineteen", "twenty"]
_CHAP = re.compile(r"^\s*(?:#|no\.?\s*|number\s+|step\s+|part\s+|sign\s+|tip\s+|rule\s+)?(\d{1,2})\s*[\.\):\-–—]?\s+", re.I)
_ESSAY = re.compile(r"^\s*(intro|introduction|outro|conclusion|wrap[- ]?up|the end|final thoughts|summary)\s*[.!:]?\s*$", re.I)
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


def _scene(sc: dict, ch: dict) -> dict | None:
    """One scene as the renderer needs it; None when it has nothing to say."""
    if not isinstance(sc, dict):
        return None
    say = _clean(voice.real_sites(sc.get("say")))
    if not say:
        return None
    w = _clean(voice.real_sites(sc.get("words"))).upper().split()[:6] or say.upper().split()[:3]
    hl = [i for i in (sc.get("hl") if isinstance(sc.get("hl"), list) else []) if isinstance(i, int) and 0 <= i < len(w)][:2]
    return {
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
    }


ADD_SCENES = """You are the head writer of the YouTube channel "{name}". The script below is good but too SHORT: it needs about {need} more
words of narration (about {n} more scenes) so the video reaches its full length.
Title: {title}
{plain_rule}
{extra}
SCRIPT NOW (i = scene number): {scenes}

Write the missing scenes. Each one goes right after an existing scene and must flow naturally from it into the next one.
Add real value, never filler: a clear example, a short true-to-life story, the exact steps, what it costs or saves, the common
mistake and how to fix it, what to say word for word, what happened next. Spread them over the whole video, most where the
script is thinnest. Never repeat or rephrase something the script already says, never add a new numbered item, never add
scenes before scene 0 or after the last scene.
Return JSON: {{"add": [{{"after": scene number, "say": "1 to 3 sentences, 20-45 words", "words": "1 to 6 words to write big on
 screen", "hl": [0-based indexes of the 1-2 most important of those words], "pose": one of {poses}, "face": one of {faces},
 "sticker": "a simple concrete picture (1-3 words) or empty string", "layout": "left" | "right" | "center"}}]}}
{visuals}"""

MIN_WORDS = 1290          # OWNER RULE: never under 8 minutes (about 8.4 minutes at 150 words a minute)


def _spoken(scenes: list[dict]) -> int:
    return sum(len(s["say"].split()) for s in scenes)


def lengthen(scenes: list[dict], ch: dict, model: str, goal: int, title: str, visuals: str) -> None:
    """Adds new scenes to a script that came back short, until it reaches `goal` words. Changes `scenes` in place, never raises."""
    key = lambda t: " ".join(re.findall(r"[a-z0-9]+", t.lower()))
    for _ in range(4):
        have = _spoken(scenes)
        if have >= goal or len(scenes) < 3:
            return
        need = min(goal - have + 60, 650)
        try:
            out = ask(ADD_SCENES.format(
                name=ch["name"], need=need, n=max(2, round(need / 32)), title=title, plain_rule=plain.RULE,
                extra=NUMBER_RULE if ch.get("numbers_rule") else "", poses=POSES, faces=FACES, visuals=visuals,
                scenes=json.dumps([{"i": i, "chapter": s["chapter"], "say": s["say"]} for i, s in enumerate(scenes)],
                                  ensure_ascii=False)), model, 0.9)
            rows = out.get("add") if isinstance(out, dict) else out
            seen, new = {key(s["say"]) for s in scenes}, []
            for r in rows if isinstance(rows, list) else []:
                sc = _scene(r, ch) if isinstance(r, dict) else None
                at = r.get("after") if isinstance(r, dict) else None
                if not sc or not isinstance(at, int) or not 0 <= at <= len(scenes) - 2 or key(sc["say"]) in seen:
                    continue
                if have + _spoken([x for _, x in new]) > goal * 1.12:
                    break
                seen.add(key(sc["say"]))
                new.append((at, dict(sc, chapter="")))
        except Exception as e:
            print(f"[script] could not add scenes: {str(e)[:150]}")
            return
        if not new:
            print("[script] no usable extra scenes came back")
            continue
        for at in sorted({a for a, _ in new}, reverse=True):
            scenes[at + 1:at + 1] = [x for a, x in new if a == at]
        print(f"[script] was short: added {len(new)} scenes, {have} -> {_spoken(scenes)} words (goal {goal})")


def write(ch: dict, recent: list[str], model: str, minutes: int, popular: str = "", min_ratio: float = 0.6) -> dict:
    words = minutes * WPM
    visuals = VISUALS.format(settings=SETTINGS, skins=list(art.SKINS), hairs=list(art.HAIRS),
                             hair_styles=art.HAIR_STYLES, outfits=art.OUTFITS, colors=list(art.COLORS)) if ch.get("visuals") else ""
    out = ask(PROMPT.format(
        plain_rule=plain.RULE,
        name=ch["name"], niche=ch["niche"].strip(), tone=ch["tone"], models=", ".join(ch["models"]),
        promo=(("Promotion rule: " + ch["promo"].strip()) if ch.get("promo") else "")
              + (("\n" + NUMBER_RULE) if ch.get("numbers_rule") else ""),
        recent=recent[-30:] or "none yet", popular=popular or "(not available today; use what you know is popular)", minutes=minutes, words=words, scenes=round(words / 32),
        structure=STRUCTURE.get(ch.get("structure", "list"), STRUCTURE["list"]),
        chapter_rule=CHAPTER_RULE.get(ch.get("structure", "list"), CHAPTER_RULE["list"]),
        faces=FACES, poses=POSES,
        voices="; ".join(f"{k} = {v}" for k, v in (ch.get("voices") or {ch["voice"]: "main"}).items()),
        visuals=visuals), model)
    if isinstance(out, list):                    # Gemini sometimes answers with a bare list: use it, don't crash
        out = out[0] if len(out) == 1 and isinstance(out[0], dict) and "scenes" in out[0] else {"scenes": out}
    if not isinstance(out, dict) or not out.get("scenes"):
        raise RuntimeError("Gemini did not return a script")
    scenes = [x for x in (_scene(sc, ch) for sc in out["scenes"]) if x]
    for k in ("title", "description", "thumb_text", "topic"):
        if isinstance(out.get(k), str):
            out[k] = voice.real_sites(out[k])
    if _spoken(scenes) < words * 0.25:
        raise RuntimeError(f"Script too short ({_spoken(scenes)} words for {minutes} min)")
    lengthen(scenes, ch, model, max(MIN_WORDS, round(words * 0.95)), str(out.get("title") or ""), visuals)
    total = sum(len(s["say"].split()) for s in scenes)
    if total < words * min_ratio:
        raise RuntimeError(f"Script too short ({total} words for {minutes} min)")
    out["scenes"] = scenes
    out["title"] = _clean(out.get("title"))[:100]
    fix_count(out)
    if ch.get("structure") == "story" and not _COUNT.search(out.get("title", "")):
        # A story (no "5 ways"-style promise in the title) never shows numbered/step chapter slides.
        fixed = 0
        for sc in out["scenes"]:
            m = _CHAP.match(sc.get("chapter") or "")
            if m:
                sc["chapter"] = sc["chapter"][m.end():].strip() or sc["chapter"]
                fixed += 1
        if fixed:
            print(f"[script] story video: removed the numbers from {fixed} chapter titles")
    if ch.get("structure") == "story":
        # OWNER RULE (JOMIMI): it's a story, not an essay - no "Intro"/"Outro" slides on screen.
        for sc in out["scenes"]:
            if _ESSAY.match(sc.get("chapter") or ""):
                sc["chapter"] = ""
    if ch.get("approx_numbers"):                     # optional forced softening - OFF by owner rule
        for sc in scenes:
            sc["say"] = approx_numbers(sc["say"])
            v = sc.get("visual")
            if isinstance(v, dict) and v.get("type") == "bars":
                v["note"] = "approx." + (" " + str(v.get("note")) if v.get("note") and "approx" not in str(v.get("note")).lower() else "")
            if isinstance(v, dict) and v.get("type") == "timeline":
                for it in v.get("items") or []:
                    if isinstance(it, dict) and re.fullmatch(r"\d{4}", str(it.get("label", "")).strip()):
                        it["label"] = "~" + str(it["label"]).strip()
    return out
