"""Gemini (free tier) JSON helper with model fallbacks and retries."""
from __future__ import annotations

import json
import os
import time

import requests

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def ask(prompt: str, model: str = "gemini-flash-latest", temperature: float = 1.0) -> dict | None:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return None
    errors = []
    for m in dict.fromkeys([model, "gemini-flash-latest", "gemini-flash-lite-latest", "gemini-pro-latest"]):
        last = None
        for attempt in range(4):
            try:
                r = requests.post(URL.format(model=m), params={"key": key}, timeout=300, json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json", "temperature": temperature,
                                         "maxOutputTokens": 40000},
                })
                if r.status_code == 404:
                    last = f"{m}: 404"
                    break
                if r.status_code in (429, 500, 502, 503, 504) and attempt < 3:
                    last = f"{m}: {r.status_code}"
                    time.sleep(20 * (attempt + 1))
                    continue
                r.raise_for_status()
                return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
            except requests.exceptions.RequestException as e:   # timeout / dropped connection
                last = f"{m}: {e}".replace(key, "***")
                if attempt < 3:
                    time.sleep(30 * (attempt + 1))      # Google busy: wait, then try the same model again
                    continue
                break
            except Exception as e:
                last = f"{m}: {e}".replace(key, "***")
                if attempt < 3 and "JSON" in str(e):
                    continue          # truncated/invalid JSON: ask again
                break
        errors.append(last)
    print("[gemini] failed:", " | ".join(e for e in errors if e))
    return None
