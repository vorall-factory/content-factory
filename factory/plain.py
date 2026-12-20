"""OWNER RULE (every channel): easy to understand - same quality, simpler words.

Jimmy's rule: anyone must be able to follow the video by LISTENING once, even a person who never went to school.
This is NOT about lowering quality: the story, depth, emotion and lessons stay as strong as before. Only the
words and sentences get simpler.

Two layers:
1. RULE is added to every writing prompt, so Gemini writes plainly in the first place.
2. simplify() checks the finished script before the voice is recorded. Lines that read too hard (long sentences,
   long uncommon words, old-fashioned words) are rewritten in plain words by Gemini - same meaning, about the same
   length, so the video keeps its length. It NEVER raises and never makes a script worse: a rewrite that comes back
   empty, much shorter/longer, or not easier is thrown away and the original line is kept.
"""
from __future__ import annotations

import json
import re

RULE = """EASY TO UNDERSTAND (owner rule for every video - keep the full quality, depth and emotion; only the words get simpler):
- Write so that anyone can follow just by LISTENING once - even a person who never went to school.
- Use everyday spoken words. Pick the short common word: "help" not "assistance", "hard times" not "adversity",
  "show" not "demonstrate", "so" not "therefore", "start" not "commence", "use" not "utilize".
- Short, clear sentences: one idea per sentence, most under 15 words. No long chains of commas or "which ... that ...".
- The first time a name, place or idea comes up that a listener may not know, explain it in a few plain words
  (for example: "Pharaoh - the king of Egypt - ...").
- No old-fashioned words (thee, thou, unto, behold, shall, hath), no jargon, no fancy phrases. If a special word is
  truly needed, explain it right away in simple words.
- Keep it rich: vivid pictures, real feelings, strong lessons. Simple words - not simple ideas."""

TARGET_GRADE = 5.0          # whole script should read at about a 5th-grade level or below
LINE_GRADE = 7.0            # a single line above this is rewritten
LONG_SENTENCE = 20          # words; a sentence longer than this is rewritten
OLD_WORDS = {"thee", "thou", "thy", "thine", "unto", "behold", "hath", "doth", "shalt", "ye", "lo", "verily",
             "wherefore", "whence", "thereof", "henceforth", "nevertheless", "notwithstanding"}

_WORD = re.compile(r"[A-Za-z][A-Za-z']*")
_SENT = re.compile(r"[^.!?]+[.!?]*")


def syllables(word: str) -> int:
    w = word.lower().strip("'")
    if len(w) <= 3:
        return 1
    w = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", w)
    w = re.sub(r"^y", "", w)
    return max(1, len(re.findall(r"[aeiouy]{1,2}", w)))


def _common_words(text: str) -> list[str]:
    """Words a listener has to understand - names (capitalised words not starting a sentence) are left out."""
    out = []
    for sent in _SENT.findall(text):
        for i, w in enumerate(_WORD.findall(sent)):
            if i > 0 and w[0].isupper():
                continue
            out.append(w)
    return out


def grade(text: str) -> float:
    """Flesch-Kincaid grade level (names ignored). ~5 = easy for nearly everyone."""
    sents = [s for s in _SENT.findall(text or "") if _WORD.search(s)]
    words = _common_words(text or "")
    if not sents or not words:
        return 0.0
    syl = sum(syllables(w) for w in words)
    return round(0.39 * len(words) / len(sents) + 11.8 * syl / len(words) - 15.59, 1)


def is_hard(text: str) -> bool:
    text = text or ""
    if any(w.lower() in OLD_WORDS for w in _WORD.findall(text)):
        return True
    if any(len(_WORD.findall(s)) > LONG_SENTENCE for s in _SENT.findall(text)):
        return True
    return len(_WORD.findall(text)) >= 6 and grade(text) > LINE_GRADE


_FIX = """These lines are from a YouTube video narration for the channel "{channel}". Some are too hard to follow by ear.
Rewrite EACH line so that anyone understands it on first listen - even a person who never went to school.

{rule}

For each line:
- keep exactly the same meaning, feeling, facts, numbers, dates, names and Bible references - do not add or remove ideas
- keep about the same number of words (between {lo}% and {hi}% of the original) so the video keeps its length
- if a line quotes the Bible word for word, keep the quote but make sure it is in modern English, then it is fine
- "caption" (if given) is the short on-screen text for that line: 3-12 simple words taken from your new line

Lines (JSON): {items}

Return JSON: {{"lines": [{{"i": 0, "text": "...", "caption": "..."}}]}}"""


def simplify(items: list[dict], ask, model: str, channel: str = "", text_key: str = "narration",
             caption_key: str | None = "caption", label: str = "script") -> dict:
    """Rewrite the hard lines of a script in place. items = the scene dicts (each has text_key, maybe caption_key).
    Returns a small report; never raises."""
    report = {"before": 0.0, "after": 0.0, "hard": 0, "fixed": 0}
    try:
        texts = [str(it.get(text_key) or "") for it in items]
        report["before"] = grade(" ".join(texts))
        hard = [i for i, t in enumerate(texts) if t.strip() and is_hard(t)]
        report["hard"] = len(hard)
        if report["before"] <= TARGET_GRADE and not hard:
            report["after"] = report["before"]
            print(f"[plain] {label}: reading level {report['before']} - easy already, nothing to change")
            return report
        for start in range(0, len(hard), 40):                      # batches keep each request small and reliable
            batch = hard[start:start + 40]
            payload = [{"i": i, "text": texts[i], **({"caption": items[i].get(caption_key, "")} if caption_key else {})}
                       for i in batch]
            out = ask(_FIX.format(channel=channel, rule=RULE, lo=90, hi=140, items=json.dumps(payload, ensure_ascii=False)),
                      model, temperature=0.4)
            for row in (out or {}).get("lines", []) if isinstance(out, dict) else []:
                try:
                    i = int(row.get("i"))
                    new = " ".join(str(row.get("text") or "").split())
                except (TypeError, ValueError):
                    continue
                if i not in batch or not new:
                    continue
                old_n, new_n = len(texts[i].split()), len(new.split())
                if not (0.7 * old_n <= new_n <= 1.6 * old_n + 3):             # would change the video length too much
                    continue
                if grade(new) > grade(texts[i]) + 0.5:                          # not easier - keep the original
                    continue
                items[i][text_key] = new
                texts[i] = new
                cap = " ".join(str(row.get("caption") or "").split())
                if caption_key and cap and 2 <= len(cap.split()) <= 12 and caption_key in items[i]:
                    items[i][caption_key] = cap
                    ul = str(items[i].get("underline") or "")
                    if ul and ul.lower() not in cap.lower():          # underlined words must be in the caption
                        items[i]["underline"] = ""
                report["fixed"] += 1
        report["after"] = grade(" ".join(texts))
        print(f"[plain] {label}: reading level {report['before']} -> {report['after']} "
              f"({report['fixed']} of {report['hard']} hard lines rewritten)")
    except Exception as e:                                                       # never lose a video over this
        print(f"[plain] {label}: check skipped ({str(e)[:160]})")
    return report


def simplify_text(text: str, ask, model: str, channel: str = "", label: str = "text") -> str:
    """Same check for one block of text (a description, a comment reply). Returns the easier text or the original."""
    box = [{"text": text}]
    simplify(box, ask, model, channel, text_key="text", caption_key=None, label=label)
    return box[0]["text"]
