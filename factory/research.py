"""Online-facts research for story channels (JOMIMI).

RULE: the channel only says what can be found online. Before any script is written:
  1. Gemini, with live Google Search turned on, picks a topic people are searching for and
     collects facts from real web pages (company sites, news, interviews, official records).
  2. The script may only use those facts (names, numbers, dates, quotes). Disputed points
     must be said as "reportedly" / "some reports say".
  3. After writing, a second check removes any claim that isn't in the researched facts.
  4. The pages used are listed as sources in the video description.
If Google Search grounding is refused (the free Gemini key has no search allowance on the
newest models, so it answers 429), the research comes from Wikipedia instead: Gemini picks the
topic and the articles, the articles' text is downloaded, and the facts are taken ONLY from that
text, with the Wikipedia pages listed as sources.
If neither works (no sources found), NO video is made that run - it never writes from memory.
"""
from __future__ import annotations

import json
import os
import re
import time

import requests

from .gemini import URL, ask

PICK = """You are the researcher for "{name}", a YouTube channel that explains {niche}

Step 1 - pick ONE topic for today's video. Prefer a topic with proven demand: something people are
searching for right now, or close to these popular videos in the niche (use the idea, never copy):
{popular}
Do NOT repeat or closely copy these recent videos: {recent}
Avoid: graphic violence, crime how-tos, medical advice, sexual content, and stories about
private (non-public) people. Business, tech and money stories are the main lane; history is welcome.

Step 2 - use Google Search to research it. Collect 15 to 25 specific, checkable facts (names,
dates, amounts, what happened, who said what) from reliable pages: company sites, official
records, major news, interviews, encyclopedias. Mark anything where sources disagree as disputed.

Reply with ONLY this JSON (no other text):
{{"topic": "...", "angle": "the surprising hook in one sentence",
  "facts": ["fact 1", "fact 2", ...],
  "disputed": ["point where sources disagree", ...]}}"""

CHECK = """You are a strict fact-checker. Below are RESEARCHED FACTS (from web sources) and a video
SCRIPT split into numbered scenes. Find every scene that states a specific fact (a name, number,
date, amount, quote or event) that is NOT supported by the researched facts. Jokes, opinions,
transitions and general explanations are fine and must be left alone.
For each problem scene, rewrite its line so the unsupported claim is removed or softened
("reportedly"), keeping the same tone and roughly the same length.

RESEARCHED FACTS:
{facts}

SCRIPT:
{script}

Reply JSON: {{"fixes": [{{"i": scene_number, "say": "rewritten line"}}]}}  (empty list if all good)"""


def _grounded(prompt: str, model: str) -> tuple[str, list[dict]]:
    """One Gemini call with Google Search turned on. Returns (text, [{title, url}])."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return "", []
    for m in dict.fromkeys([model, "gemini-flash-latest", "gemini-flash-lite-latest", "gemini-pro-latest"]):
        for attempt in range(3):
            try:
                r = requests.post(URL.format(model=m), params={"key": key}, timeout=300, json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "tools": [{"google_search": {}}],
                    "generationConfig": {"temperature": 0.7, "maxOutputTokens": 8192},
                })
                if r.status_code == 404:
                    break
                if r.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                    time.sleep(30 * (attempt + 1))
                    continue
                r.raise_for_status()
                cand = r.json()["candidates"][0]
                text = "".join(p.get("text", "") for p in cand["content"]["parts"])
                chunks = (cand.get("groundingMetadata") or {}).get("groundingChunks") or []
                srcs = [{"title": c["web"].get("title", ""), "url": c["web"].get("uri", "")}
                        for c in chunks if c.get("web", {}).get("uri")]
                return text, srcs
            except requests.exceptions.RequestException as e:   # timeout: wait and retry same model
                print(f"[research] {m}: {str(e).replace(key, '***')[:200]}")
                if attempt < 2:
                    time.sleep(30 * (attempt + 1))
                    continue
                break
            except Exception as e:
                print(f"[research] {m}: {str(e).replace(key, '***')[:200]}")
                break
    return "", []


def _real_url(u: str) -> str:
    """Google's grounding links are short-lived redirects: store the page they point to."""
    try:
        r = requests.get(u, allow_redirects=False, timeout=20)
        loc = r.headers.get("Location")
        return loc if loc and loc.startswith("http") else u
    except Exception:
        return u


def _json(text: str) -> dict | None:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


WIKI_PICK = """You are the researcher for "{name}", a YouTube channel that explains {niche}

Pick ONE topic for today's video. Prefer a topic with proven demand, close to these popular videos in
the niche (use the idea, never copy):
{popular}
Do NOT repeat or closely copy these recent videos: {recent}
Avoid: graphic violence, crime how-tos, medical advice, sexual content, and stories about private
(non-public) people. Business, tech and money stories are the main lane; history is welcome.
The topic MUST be well covered on English Wikipedia.

Reply JSON: {{"topic": "...", "angle": "the surprising hook in one sentence",
  "articles": ["exact English Wikipedia article title", "...2 to 4 titles, the main one first"]}}"""

WIKI_FACTS = """Below is the text of Wikipedia articles about: {topic}
Using ONLY this text (nothing from memory), collect 25 to 40 specific, checkable facts for a long video
with this hook: {angle}
Facts are names, dates, amounts, what happened, who said what. Mark points the text says are
unclear or disputed as disputed.

{text}

Reply JSON: {{"facts": ["fact 1", "fact 2", ...], "disputed": ["...", ...]}}"""

WIKI_API = "https://en.wikipedia.org/w/api.php"
WIKI_UA = {"User-Agent": "VorallContentFactory/1.0 (https://voralltech.com; contact@voralltech.com)"}


def _wiki_page(title: str) -> tuple[str, str, str] | None:
    """(title, url, plain text) of the best-matching English Wikipedia article, or None."""
    try:
        r = requests.get(WIKI_API, headers=WIKI_UA, timeout=30, params={
            "action": "query", "list": "search", "srsearch": title, "srlimit": 1, "format": "json"})
        hits = r.json().get("query", {}).get("search", [])
        if not hits:
            return None
        t = hits[0]["title"]
        r = requests.get(WIKI_API, headers=WIKI_UA, timeout=30, params={
            "action": "query", "prop": "extracts|info", "explaintext": 1, "inprop": "url",
            "redirects": 1, "titles": t, "format": "json"})
        page = next(iter(r.json().get("query", {}).get("pages", {}).values()), {})
        text = (page.get("extract") or "").strip()
        if len(text) < 800:
            return None
        return page.get("title", t), page.get("fullurl") or f"https://en.wikipedia.org/wiki/{t.replace(' ', '_')}", text
    except Exception as e:
        print(f"[research] wikipedia {title!r}: {str(e)[:150]}")
        return None


def _from_wikipedia(ch: dict, recent: list[str], popular: str, model: str) -> dict | None:
    pick = ask(WIKI_PICK.format(name=ch["name"], niche=ch["niche"].strip(), popular=popular or "(none)",
                                recent=recent[-30:] or "none yet"), model, temperature=0.8) or {}
    titles = [str(x) for x in (pick.get("articles") or []) if str(x).strip()][:4]
    if not pick.get("topic") or not titles:
        return None
    pages, seen = [], set()
    for t in titles:
        p = _wiki_page(t)
        if p and p[1] not in seen:
            seen.add(p[1])
            pages.append(p)
    if not pages:
        return None
    text = "\n\n".join(f"=== {t} ===\n{body[:14000]}" for t, _, body in pages)
    got = ask(WIKI_FACTS.format(topic=pick["topic"], angle=pick.get("angle", ""), text=text), model,
              temperature=0.2) or {}
    facts = [str(f) for f in (got.get("facts") or []) if str(f).strip()]
    if len(facts) < 8:
        return None
    return {"topic": pick["topic"], "angle": pick.get("angle", ""), "facts": facts,
            "disputed": [str(d) for d in (got.get("disputed") or [])],
            "sources": [{"title": f"{t} - Wikipedia", "url": u} for t, u, _ in pages]}


def gather(ch: dict, recent: list[str], popular: str, model: str) -> dict:
    """Pick a topic and research it online. Raises if it can't be grounded in real sources."""
    text, srcs = _grounded(PICK.format(name=ch["name"], niche=ch["niche"].strip(), popular=popular or "(none)",
                                       recent=recent[-30:] or "none yet"), model)
    data = _json(text)
    if not data or len(data.get("facts") or []) < 8 or not srcs:
        print("[research] Google Search research unavailable: using Wikipedia")
        wiki = _from_wikipedia(ch, recent, popular, model)
        if wiki:
            print(f"[research] {wiki['topic']}: {len(wiki['facts'])} facts from {len(wiki['sources'])} Wikipedia page(s)")
            return wiki
        raise RuntimeError("online research failed (no sources found) - no video this run, "
                           "it will try again at the next run")
    seen, sources = set(), []
    for s in srcs:
        url = _real_url(s["url"])
        if url in seen:
            continue
        seen.add(url)
        sources.append({"title": s["title"], "url": url})
    data["sources"] = sources[:10]
    print(f"[research] {data.get('topic')}: {len(data['facts'])} facts from {len(sources)} sources")
    return data


def facts_rule(data: dict) -> str:
    """Text added to the script prompt so Gemini writes only from the researched facts."""
    facts = "\n".join(f"- {f}" for f in data.get("facts", []))
    disputed = "\n".join(f"- {d}" for d in data.get("disputed", []))
    return (f"TOPIC (already chosen and researched): {data.get('topic')} - hook: {data.get('angle', '')}\n"
            "FACTS RULE (most important): every name, number, date, amount, quote and event in the script "
            "must come from the RESEARCHED FACTS below. If a detail is not there, leave it out - never "
            "guess or add from memory. Say disputed points as 'reportedly' or 'some reports say'. "
            "Jokes and explanations are fine, made-up facts are not. Real people are drawn as stick figures, "
            "so sticker ideas must be objects or symbols (rocket, coins, factory), never a real person's photo.\n"
            f"RESEARCHED FACTS:\n{facts}\n" + (f"DISPUTED (say carefully):\n{disputed}\n" if disputed else ""))


def fact_check(s: dict, data: dict, model: str) -> int:
    """Second pass: rewrite any line that states a fact not in the research. Returns fixes made."""
    script = "\n".join(f"{i}. {sc['say']}" for i, sc in enumerate(s["scenes"]))
    out = ask(CHECK.format(facts="\n".join(f"- {f}" for f in data.get("facts", [])), script=script), model,
              temperature=0.2) or {}
    n = 0
    for fx in out.get("fixes") or []:
        i, say = fx.get("i"), (fx.get("say") or "").strip()
        if isinstance(i, int) and 0 <= i < len(s["scenes"]) and say:
            s["scenes"][i]["say"] = say
            n += 1
    if out is not None:
        print(f"[research] fact-check: {n} line(s) corrected")
    return n


def sources_text(data: dict) -> str:
    return "Sources:\n" + "\n".join(f"• {x['title'] or 'source'}: {x['url']}" for x in data.get("sources", []))
