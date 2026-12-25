"""Quick checks without any login: website captions, "%" in Shorts, short scripts, broken uploads, one video per slot."""
import datetime as dt
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import cv2  # noqa: E402
import yaml  # noqa: E402
from factory import google_io, script, social, voice  # noqa: E402

# 1. websites: captions show the real address, the voice says "dot com"
R = voice.real_sites
for said, shown in {
    "Start free at booking gecko dot com today": "Start free at bookinggecko.com today",
    "Go to BookingGecko dot com.": "Go to bookinggecko.com.",
    "VISIT VORALL TECH DOT COM": "VISIT VORALLTECH.COM",
    "www dot bookinggecko dot com": "www.bookinggecko.com",
    "app dot booking gecko dot com is it": "app.bookinggecko.com is it",
    "Visit www.bookinggecko.com now": "Visit www.bookinggecko.com now",
    "Look at amazon dot com and etsy dot com": "Look at amazon.com and etsy.com",
    "Then the dot com bubble burst": "Then the dot com bubble burst",
    "He got rich in the late nineties dot com boom": "He got rich in the late nineties dot com boom",
    "Connect the dots, come on": "Connect the dots, come on",
}.items():
    assert R(said) == shown, (said, R(said))
assert voice.speakable("Go to bookinggecko.com") == "Go to booking gecko dot com"
ws = [(w, i, i + 1) for i, w in enumerate(voice.speakable("Go to bookinggecko.com now").split())]
assert [w for w, _, _ in voice.caption_words(ws, "Go to bookinggecko.com now")] == ["Go", "to", "bookinggecko.com", "now"]

# 2. a title line with % is on the Short
ch = dict(next(iter(yaml.safe_load(open(os.path.join(ROOT, "config.yaml")))["channels"].values())))
with tempfile.TemporaryDirectory() as d:
    src = os.path.join(d, "a.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=black:s=640x360:d=3", "-f", "lavfi", "-i",
                    "anullsrc=r=44100:cl=mono", "-t", "3", "-pix_fmt", "yuv420p", src], check=True)
    out = social.vertical(src, ch, "He Secretly Owned 90% of America's Oil: 5 Facts", os.path.join(d, "b.mp4"), length=3)
    cap = cv2.VideoCapture(out)
    ok, f = cap.read()
    for i in range(3):
        assert ok and (f[170 + i * 100:260 + i * 100] > 200).sum() > 3000, f"title line {i + 1} is missing on the Short"

# 3. a script that comes back short grows to full length; numbered items and the first/last scene stay
line = "This is a plain sentence number {} with twenty words in it so the total adds up the way it should here."
asked = []


def fake_ask(prompt, model, temperature=1.0):
    asked.append(prompt)
    if "too SHORT" not in prompt:
        return {"title": "5 Ways to Win", "scenes": [{"say": line.format(i), "words": "GO", "chapter": f"{i}. Step" if 0 < i < 6 else ""}
                                                      for i in range(30)]}
    k = len(asked) * 1000
    return {"add": [{"after": i % 29, "say": line.format(k + i), "words": "MORE", "chapter": "9. Extra"} for i in range(20)]
            + [{"after": 29, "say": line.format(k + 99)}, {"after": 1, "say": line.format(3)}, "junk", {"after": "x", "say": "a"}]}


script.ask = fake_ask
out = script.write(ch, [], "m", 10)
n = sum(len(s["say"].split()) for s in out["scenes"])
assert n >= 1290, n
assert out["scenes"][0]["say"] == line.format(0) and out["scenes"][-1]["say"] == line.format(29)
assert sum(1 for s in out["scenes"] if s["chapter"]) == 5 and len({s["say"] for s in out["scenes"]}) == len(out["scenes"])
script.ask = lambda p, m, t=1.0: fake_ask(p, m) if "too SHORT" not in p else None      # Gemini gives nothing more: no crash
try:
    script.write(ch, [], "m", 10)
    raise AssertionError("a far too short script was accepted")
except RuntimeError as e:
    assert "too short" in str(e)

# 4. a broken upload: only the upload is tried again, never two copies; an expired login stops at once
google_io.time.sleep = lambda s: None
slot = "2026-12-24T10:00:00Z"
for already, fatal in ((False, False), (True, False), (False, True)):
    yt, tries = object.__new__(google_io.YouTube), []

    def once(path, meta, at, **k):
        tries.append(1)
        if fatal:
            raise RuntimeError("invalid_grant: Token has been expired or revoked.")
        if len(tries) == 1:
            raise RuntimeError("Broken pipe")
        return "second"
    yt._upload_once = once
    yt.video_at = lambda when, minutes=5: {"id": "first", "title": "T"} if already else None
    try:
        got = yt.upload("x.mp4", {"title": "T", "description": "", "tags": []}, slot, category_id="27")
    except RuntimeError:
        got = "stopped"
    assert (got, len(tries)) == {(False, False): ("second", 2), (True, False): ("first", 1), (False, True): ("stopped", 1)}[(already, fatal)]


# OWNER RULE (Dec 25, 2026): no tags, no hashtags, whatever the AI writes
m = google_io.safe_meta({"title": "Rule #1 of Money #shorts", "description": "Short text.\n\n#business #side_hustle https://x.co/#a", "tags": ["a", "b"]})
assert m == {"title": "Rule #1 of Money", "description": "Short text.\n\nhttps://x.co/#a", "tags": []}, m


# 5. a video our notes don't know about is found; a Short at the same time is not mistaken for it
class Req:
    def __init__(self, r): self.r = r
    def execute(self, **k): return self.r


class Svc:
    def playlistItems(self): return self
    def videos(self): return self
    def list(self, part="", **k):
        return Req({"items": [{"contentDetails": {"videoId": "a"}}, {"contentDetails": {"videoId": "b"}}]} if part == "contentDetails" else
                   {"items": [{"id": "a", "status": {"publishAt": slot}, "snippet": {"title": "Clip", "description": "Full video: https://youtu.be/b"}},
                              {"id": "b", "status": {"publishAt": slot}, "snippet": {"title": "Full"}}]})


class YT(google_io.YouTube):
    svc = Svc()
    def __init__(self): pass
    def channel(self): return {"contentDetails": {"relatedPlaylists": {"uploads": "U"}}}


when = dt.datetime(2026, 12, 24, 5, tzinfo=dt.timezone(dt.timedelta(hours=-5)))
assert YT().video_at(when) == {"id": "b", "title": "Full"} and YT().video_at(when + dt.timedelta(hours=1)) is None
print("[check] websites, % in Shorts, video length, uploads: all good")
