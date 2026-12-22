"""Facebook Page + Instagram Reels for factory channels that have them (Meta Graph API).

Facebook: the same full video as YouTube, scheduled on the Page for the same publish time.
Instagram: a vertical cut of the opening (the hook) is saved to the channel's Drive
(_engine/reels) and posted as a Reel by the first run after the YouTube video is public.

Per channel in config.yaml:  meta: {page_id, instagram_id, token_secret}
plus a GitHub secret with that name holding a never-expiring Page token.
Channels without it are simply skipped.
"""
from __future__ import annotations

import datetime as dt
import os
import subprocess
import time

import requests

API = "https://graph.facebook.com"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))



# OWNER RULE (all channels): every Instagram Reel is 30 seconds - the standard, locked here.
# Instagram (through this app) refuses longer Reels, so every clip is cut to 30 s with a fade-out
# right before it's posted, whatever length the vertical cut was made at.
REEL_MAX = 30.0


def fit_reel(path: str, limit: float = REEL_MAX) -> str:
    """Returns a version of the clip that Instagram accepts: the first 30 seconds, audio faded out."""
    limit = min(float(limit or REEL_MAX), REEL_MAX)          # never longer than the 30 s rule
    try:
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                    "default=nw=1:nk=1", path], capture_output=True, text=True).stdout.strip())
    except ValueError:
        dur = 0.0
    if 0 < dur <= limit:
        return path
    out = path.rsplit(".", 1)[0] + "_ig.mp4"
    t = limit - 0.5
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-t", f"{t:.2f}",
                    "-vf", f"fade=t=out:st={t - 0.8:.2f}:d=0.8", "-af", f"afade=t=out:st={t - 2:.2f}:d=2",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-r", "30",
                    "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", out], check=True)
    try:                                                      # double-check the result really is <= 30 s
        got = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                    "default=nw=1:nk=1", out], capture_output=True, text=True).stdout.strip())
        if got > REEL_MAX + 0.2:
            raise RuntimeError(f"Reel came out {got:.1f}s, over the 30 s rule")
    except ValueError:
        pass
    return out

class Meta:
    def __init__(self, ch: dict):
        m = ch.get("meta") or {}
        self.v = m.get("api_version", "v27.0")
        self.page = str(m.get("page_id") or "")
        self.ig = str(m.get("instagram_id") or "")
        self.token = os.environ.get(m.get("token_secret", "-"), "")

    @property
    def ready(self) -> bool:
        return bool(self.token and (self.page or self.ig))

    def _call(self, method: str, path: str, **params):
        r = requests.request(method, f"{API}/{self.v}/{path}", timeout=120,
                             data=params | {"access_token": self.token})
        if r.status_code >= 400:
            raise RuntimeError(f"Meta {path}: {r.status_code} {r.text[:300]}")
        return r.json()

    def _rupload(self, url: str, path: str):
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            r = requests.post(url, data=f, timeout=900, headers={
                "Authorization": f"OAuth {self.token}", "offset": "0", "file_size": str(size)})
        if r.status_code >= 400:
            raise RuntimeError(f"Meta upload: {r.status_code} {r.text[:300]}")

    def facebook_reel(self, path: str, caption: str) -> str:
        s = self._call("POST", f"{self.page}/video_reels", upload_phase="start")
        self._rupload(s["upload_url"], path)
        self._call("POST", f"{self.page}/video_reels", upload_phase="finish",
                   video_id=s["video_id"], video_state="PUBLISHED", description=caption)
        return s["video_id"]

    def facebook_video(self, path: str, title: str, description: str, publish_at: dt.datetime) -> str:
        """The full video on the Page, scheduled to go public with the YouTube video."""
        url = f"https://graph-video.facebook.com/{self.v}/{self.page}/videos"
        size = os.path.getsize(path)
        def call(**data):
            chunk = data.pop("_chunk", None)
            r = requests.post(url, data=data | {"access_token": self.token}, timeout=600,
                              files={"video_file_chunk": chunk} if chunk else None)
            if r.status_code >= 400:
                raise RuntimeError(f"Facebook video: {r.status_code} {r.text[:300]}")
            return r.json()
        s = call(upload_phase="start", file_size=str(size))
        sess, start, end = s["upload_session_id"], int(s["start_offset"]), int(s["end_offset"])
        with open(path, "rb") as f:
            while start < end:
                f.seek(start)
                chunk = f.read(end - start)
                for attempt in range(5):
                    try:
                        r = call(upload_phase="transfer", upload_session_id=sess, start_offset=str(start),
                                 _chunk=("chunk.mp4", chunk, "video/mp4"))
                        break
                    except Exception:
                        if attempt == 4:
                            raise
                        time.sleep(10 * (attempt + 1))
                start, end = int(r["start_offset"]), int(r["end_offset"])
        call(upload_phase="finish", upload_session_id=sess, title=title[:250], description=description,
             published="false", scheduled_publish_time=str(int(publish_at.timestamp())))
        return s["video_id"]

    def instagram_reel(self, path: str, caption: str) -> str:
        path = fit_reel(path)
        c = self._call("POST", f"{self.ig}/media", media_type="REELS", upload_type="resumable",
                       caption=caption, share_to_feed="true")
        self._rupload(c["uri"], path)
        for _ in range(60):                    # Instagram processes the video first
            st = requests.get(f"{API}/{self.v}/{c['id']}", timeout=60,
                              params={"fields": "status_code,status", "access_token": self.token}).json()
            if st.get("status_code") == "FINISHED":
                break
            if st.get("status_code") == "ERROR":
                raise RuntimeError(f"Instagram could not process the video: {st.get('status')}")
            time.sleep(10)
        return self._call("POST", f"{self.ig}/media_publish", creation_id=c["id"])["id"]



def _esc(t: str) -> str:
    return t.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\u2019")   # "%" needs nothing: expansion=none (else the whole line vanishes)


def vertical(video: str, ch: dict, title: str, out: str, length: float = 75.0, cta: str | None = None) -> str:
    """9:16 Reel from the first ~75 s (the hook): video centred over a blurred copy,
    title on top, call to action at the bottom."""
    font = os.path.join(ROOT, "assets", "fonts", ch["style"]["title_font"])
    top = title.upper()
    words, lines, cur = top.split(), [], ""
    for w in words:                      # wrap the title into up to 4 short lines
        if len(cur) + len(w) + 1 > 18 and cur:
            lines.append(cur); cur = w
        else:
            cur = (cur + " " + w).strip()
    lines.append(cur)
    lines = lines[:4]
    cta = cta or ch.get("reel_cta", "FULL VIDEO ON YOUTUBE")
    draws = [f"drawtext=expansion=none:fontfile='{font}':text='{_esc(l)}':fontsize=86:fontcolor=white:"
             f"x=(w-text_w)/2:y={170 + i * 100}:borderw=6:bordercolor=black" for i, l in enumerate(lines)]
    draws.append(f"drawtext=expansion=none:fontfile='{font}':text='{_esc(cta)}':fontsize=66:fontcolor={ch['style']['marker'][0]}:"
                 "x=(w-text_w)/2:y=h-380:borderw=5:bordercolor=black")
    vf = ("[0:v]split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
          "boxblur=24:2,eq=brightness=-0.12[bg];[b]scale=1080:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,"
          + ",".join(draws) + "[v]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-t", f"{length:.2f}", "-i", video,
                    "-filter_complex", vf, "-map", "[v]", "-map", "0:a?",
                    "-af", f"afade=t=out:st={length - 1.5:.2f}:d=1.5",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-r", "30",
                    "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out], check=True)
    return out


def caption(ch: dict, title: str, hashtags: list[str], video_id: str | None, reel: bool) -> str:
    tags, seen = [], set()
    for t in list(hashtags) + list(ch.get("hashtags", [])):   # video-specific first, then channel tags
        t = "#" + t.lstrip("#").replace(" ", "")
        if t.lower() not in seen and len(t) > 2:
            seen.add(t.lower()); tags.append(t)
    lines = [title]
    if ch.get("link"):
        lines.append(f"Start free with BookingGecko 👉 {ch['link']}" if "bookinggecko" in ch["link"] else ch["link"])
    if video_id:
        lines.append(("Full video on YouTube 👉 " if reel else "Watch on YouTube 👉 ") + f"youtu.be/{video_id}")
    return "\n\n".join(lines + [" ".join(tags[:10])])


def run_queue(ch: dict, state: dict, drive) -> list[str]:
    """Post queued Reels whose YouTube video is public now."""
    q = state.get("reel_queue", [])
    meta = Meta(ch)
    if not q or not meta.ready or not meta.ig:
        return []
    now = dt.datetime.now(dt.timezone.utc)
    problems = []
    for item in q:
        if item.get("done") or dt.datetime.fromisoformat(item["post_after"]) > now:
            continue
        path = drive.download(item["file_id"], f"/tmp/{item['file_id']}.mp4")
        try:
            try:
                item["instagram"] = meta.instagram_reel(path, item["caption"])
            except Exception as first:                   # Meta often fails a processing step once: retry with a fresh upload
                print(f"[social] {ch['name']}: Reel upload hiccup ({str(first)[:120]}) - retrying once in 60 s")
                time.sleep(60)
                item["instagram"] = meta.instagram_reel(path, item["caption"])
            item["done"] = True
            print(f"[social] {ch['name']}: Reel posted: {item['title']}")
        except Exception as e:
            item["tries"] = item.get("tries", 0) + 1
            print(f"[social] {ch['name']}: Reel failed (try {item['tries']} of 4, next run tries again): {item['title']}: {e}")
            if item["tries"] >= 4:
                item["done"] = True
                problems.append(f"{ch['name']} Instagram Reel: {item['title']}: {e}")
        finally:
            if os.path.exists(path):
                os.remove(path)
        if item.get("done"):
            try:
                drive.delete(item["file_id"])
            except Exception:
                pass
    state["reel_queue"] = [i for i in q if not i.get("done")][-20:]
    return problems
