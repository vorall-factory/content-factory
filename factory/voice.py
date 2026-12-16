"""Narration with Kokoro (free, Apache-2.0, runs on CPU).

Reads each scene, keeps the word timings so captions and pop-in words land exactly
on the voice, and joins everything into one WAV with small natural pauses."""
from __future__ import annotations

import re
import wave

import numpy as np

SR = 24000
CARD = 1.5   # seconds the chapter title card shows (render.py uses the same)
_PIPES: dict = {}


def _pipe(voice: str):
    from kokoro import KPipeline
    lang = "b" if voice.startswith("b") else "a"
    if lang not in _PIPES:
        _PIPES[lang] = KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M")
    return _PIPES[lang]


def _say(text: str, voice: str, speed: float):
    """Return (audio float32, [(word, start, end)])."""
    pipe = _pipe(voice)
    chunks, words, off = [], [], 0.0
    for r in pipe(text, voice=voice, speed=speed, split_pattern=r"\n+"):
        if r.audio is None:
            continue
        a = r.audio.numpy() if hasattr(r.audio, "numpy") else np.asarray(r.audio)
        for t in (r.tokens or []):
            if t.start_ts is None or not re.search(r"\w", t.text or ""):
                continue
            words.append((t.text, off + t.start_ts, off + (t.end_ts or t.start_ts + 0.25)))
        chunks.append(a)
        off += len(a) / SR
    audio = np.concatenate(chunks) if chunks else np.zeros(SR // 2, np.float32)
    if not words:                                    # fallback: spread words evenly
        ws = text.split()
        step = (len(audio) / SR) / max(1, len(ws))
        words = [(w, i * step, (i + 1) * step) for i, w in enumerate(ws)]
    return audio.astype(np.float32), words


def narrate(scenes: list[dict], voice: str, speed: float, out_wav: str) -> float:
    """Adds 'start', 'end' and 'wt' (word timings) to every scene; returns total seconds."""
    parts, t = [], 0.6
    parts.append(np.zeros(int(SR * 0.6), np.float32))
    for i, sc in enumerate(scenes):
        a, ws = _say(sc["say"], voice, speed)
        sc["start"] = t
        if sc.get("chapter"):              # silent beat while the chapter title card shows
            parts.append(np.zeros(int(SR * CARD), np.float32))
            t += CARD
        sc["wt"] = [(w, t + s, t + e) for w, s, e in ws]
        t += len(a) / SR
        gap = 0.28
        sc["end"] = t + gap
        parts += [a, np.zeros(int(SR * gap), np.float32)]
        t += gap
        if i % 10 == 0:
            print(f"[voice] {i + 1}/{len(scenes)} scenes, {t / 60:.1f} min")
    parts.append(np.zeros(int(SR * 1.5), np.float32))
    audio = np.concatenate(parts)
    audio = audio / max(1e-4, np.abs(audio).max()) * 0.89
    with wave.open(out_wav, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((audio * 32767).astype(np.int16).tobytes())
    return len(audio) / SR


def silent_timing(scenes: list[dict], wps: float = 2.5) -> float:
    """Preview mode without a voice: estimated timings."""
    t = 0.6
    for sc in scenes:
        ws = sc["say"].split()
        sc["start"] = t
        t += CARD if sc.get("chapter") else 0
        sc["wt"] = [(w, t + i / wps, t + (i + 1) / wps) for i, w in enumerate(ws)]
        t += len(ws) / wps + 0.3
        sc["end"] = t
    return t + 1.5
