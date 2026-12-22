"""Content factory: one run a day.

1. Answers comments on every connected channel.
2. If one of the channels has a video slot today, writes, voices, illustrates, renders and
   uploads it as a scheduled (private -> public at the slot time) video with a framed thumbnail.
3. Emails Jimmy when something fails or a comment needs him.

python -m factory.main                    # normal daily run
python -m factory.main --channel smart_biz --force --dry-run   # make a video now, don't upload
python -m factory.main --check            # verify every login and channel
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import random
import re
import shutil
import tempfile
import time
import traceback
import zlib
from zoneinfo import ZoneInfo

import yaml

from . import gemini, plain, research, comments, google_io, pictures, render, script, social, thumb, trends, voice

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
PER_RUN = 2   # videos per normal run (each takes about 25-35 min to make)


SHARED_KEY = os.environ.get("GEMINI_API_KEY", "")


def use_key(ch: dict):
    """Each channel can have its own Gemini key (secret GEMINI_API_KEY_<CHANNEL>, e.g. GEMINI_API_KEY_JOMIMI),
    from its own Google project, so channels don't share one free daily limit. Else the shared key."""
    os.environ["GEMINI_API_KEY"] = os.environ.get(f"GEMINI_API_KEY_{ch['key'].upper()}") or SHARED_KEY


# OWNER RULE (all channels): a new video EVERY DAY, 7 days a week, at 5:00 AM New York time.
# Enforced here every time the settings are loaded, so an edited, missing or blank setting
# can never change the posting days or time.
OWNER_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
OWNER_TIME = "05:00"
OWNER_TZ = "America/New_York"


RESEARCH_ENABLED = False   # OWNER RULE: never research online before writing (see make_video)


def load_cfg() -> dict:
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config.yaml")))
    cfg["timezone"] = OWNER_TZ
    for k, ch in cfg["channels"].items():
        ch["key"] = k
        ch["timezone"] = OWNER_TZ
        want = {d: OWNER_TIME for d in OWNER_DAYS}
        if ch.get("publish") != want:
            print(f"[schedule] {ch.get('name', k)}: config.yaml differs from the owner rule - using every day at 5:00 AM New York")
        ch["publish"] = want
        ch.setdefault("gemini_model", cfg["gemini_model"])
        ch.setdefault("comments", cfg.get("comments", {}))
        # OWNER RULE: every channel replies on the same days (Mon, Wed, Fri) - a channel can't override them
        ch["comments"] = dict(ch["comments"], days=(cfg.get("comments") or {}).get("days") or ["Mon", "Wed", "Fri"])
    return cfg


def connected(ch: dict) -> bool:
    return bool(os.environ.get(ch["secret"]))


def yt_for(ch: dict) -> google_io.YouTube:
    """YouTube login for this channel, refusing to work on any other channel."""
    yt = google_io.YouTube(ch["secret"])
    name = yt.channel()["snippet"]["title"]
    if _n(ch["name"]) not in _n(name) and _n(name) not in _n(ch["name"]):
        raise RuntimeError(f'{ch["secret"]} is signed in to "{name}", not "{ch["name"]}". '
                           "Redo the sign-in and pick the right channel.")
    return yt


def _n(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower().replace("the", ""))


def engine_folder(drive, ch) -> str:
    return drive.ensure_folder("_engine", ch["drive_folder"])


def slot_today(ch: dict, now: dt.datetime, taken: set[str] = frozenset()) -> dt.datetime | None:
    """The next publish slot without a video that is still at least 60 minutes away.
    WORK 2 DAYS AHEAD: it looks up to 2 days out, so the next video is already scheduled on YouTube and one bad
    day (a key, an AI hiccup) never means a missed post."""
    tz = ZoneInfo(ch["timezone"])
    local = now.astimezone(tz)
    for add in (0, 1, 2):
        day = local.date() + dt.timedelta(days=add)
        hhmm = ch["publish"].get(DAYS[day.weekday()])
        if not hhmm or day.isoformat() in taken:
            continue
        h, m = map(int, hhmm.split(":"))
        t = dt.datetime(day.year, day.month, day.day, h, m, tzinfo=tz)
        if t >= local + dt.timedelta(minutes=60):
            return t
    return None


def recommends(s: dict) -> bool:
    """Did the script recommend BookingGecko? (Smart Biz TV only links it when it does.)"""
    return str(s.get("recommends", "")).strip().lower() in ("true", "1", "yes")


def description(ch: dict, s: dict, scenes: list[dict]) -> str:
    parts = [s.get("description", "").strip()]
    if ch.get("link") and (not ch.get("link_when_recommended") or recommends(s)):
        parts.append(ch.get("link_line", "👉 Run your service business with BookingGecko (start free): {link}")
                     .format(link=ch["link"]).strip())
    chaps = [(sc["start"], sc["chapter"]) for sc in scenes if sc.get("chapter")]
    if len(chaps) >= 3:
        lines = ["0:00 Intro"] + [f"{int(t // 60)}:{int(t % 60):02d} {c}" for t, c in chaps if t >= 10]
        parts.append("Chapters\n" + "\n".join(lines))
    if s.get("sources"):                     # facts-only channels list the pages they used
        parts.append(s["sources"])
    if ch.get("disclaimer"):                 # OWNER RULE (JOMIMI): one-line disclaimer on years and numbers
        parts.append(str(ch["disclaimer"]).strip())
    vid_tags = ["#" + t.lstrip("#").replace(" ", "") for t in s.get("hashtags", [])][:3]
    parts.append(" ".join(dict.fromkeys(vid_tags + ch.get("hashtags", []))))
    return "\n\n".join(p for p in parts if p)[:4900]


def short_meta(ch: dict, s: dict, vid: str) -> dict:
    """Title/description for the YouTube Short cut from today's video."""
    title = s["title"]
    if len(title) > 90:
        title = title[:89].rsplit(" ", 1)[0]
    lines = [f"▶️ Watch the FULL video here 👉 https://youtu.be/{vid}",
             s.get("description", "").strip().split("\n")[0][:300]]
    if ch.get("link") and (not ch.get("link_when_recommended") or recommends(s)):
        lines.append(ch.get("short_link_line", "📲 Get BookingGecko (start free): https://www.bookinggecko.com/app")
                     .format(link=ch["link"]))
    vid_tags = ["#" + t.lstrip("#").replace(" ", "") for t in s.get("hashtags", [])][:3]
    lines.append(" ".join(dict.fromkeys(["#shorts"] + vid_tags + ch.get("hashtags", [])[:3])))
    # Short titles always end with #shorts
    return {"title": title + " #shorts", "description": "\n\n".join(l for l in lines if l)[:4900],
            "tags": yt_tags(s.get("tags", []), ch)}


def short_cta(ch: dict) -> str:
    return "WATCH THE FULL VIDEO"          # every Short pushes viewers to the long video


def pick_voice(ch: dict, wanted: str | None, hist: list) -> str:
    """OWNER RULE (all channels except Nurse Marie Pierre): am_echo is the main narrator; Gemini may choose am_liam
    or af_heart when that voice clearly suits the video better. Never 3 videos in a row without the main voice."""
    pool = ch.get("voices") or {}
    main_v = ch["voice"]
    if not wanted or wanted not in pool or wanted == main_v:
        return main_v
    last = [h.get("voice", main_v) for h in hist[-2:]]
    if len(last) == 2 and all(v != main_v for v in last):
        return main_v
    return wanted


def yt_tags(raw: list, ch: dict) -> list[str]:
    """The video's own tags, the channel name, then the channel's tag_fill list (same category).
    google_io.fit_tags keeps 400-450 characters of them (owner rule, every channel)."""
    out, seen = [], set()
    for t in list(raw) + [ch["name"]] + list(ch.get("tag_fill") or []):
        t = str(t).replace("<", "").replace(">", "").replace("#", "").strip()
        if not t or t.lower() in seen or len(t) > 60:
            continue
        out.append(t); seen.add(t.lower())
    return out


def pick_music(drive, ch: dict, work: str) -> str | None:
    """Optional quiet background music from the channel library's 'music' folder."""
    try:
        files = [f for f in drive.list_tree(ch["drive_folder"])
                 if f["folder"].lower() == "music" and f["name"].lower().endswith((".mp3", ".wav", ".m4a"))]
    except Exception:
        return None
    if not files:
        return None
    f = random.choice(files)
    return drive.download(f["id"], os.path.join(work, "music" + os.path.splitext(f["name"])[1]))


def make_video(ch: dict, cfg: dict, drive, state: dict, work: str, minutes: int | None = None,
               seconds: float | None = None) -> dict:
    hist = state.setdefault("history", [])
    used = set(state.setdefault("pixabay_used", []))
    minutes = minutes or random.randint(*ch["minutes"])
    pop = ""
    if connected(ch):
        try:
            pop = trends.as_text(trends.popular(yt_for(ch), ch, views_range=cfg.get("views_range")))
        except Exception as e:
            print(f"[trends] skipped: {e}")
    # OWNER RULE: NO online research. It stopped videos (the Google search API didn't support it), so it's
    # switched off for every channel here, whatever config.yaml says. Topics come from popular 200k+ view
    # videos (trends.popular above) and numbers are always approximate (script.approx_numbers).
    if RESEARCH_ENABLED and ch.get("facts_only"):
        data = research.gather(ch, [h["title"] for h in hist], pop, ch["gemini_model"])
        ch_w = dict(ch, promo=research.facts_rule(data) + "\n" + (ch.get("promo") or ""))
        # Facts-only scripts run shorter (they can't pad with made-up details): accept half the
        # target length, and ask once more before giving up.
        try:
            s = script.write(ch_w, [h["title"] for h in hist], ch["gemini_model"], minutes, pop, min_ratio=0.5)
        except RuntimeError as e:
            if "too short" not in str(e):
                raise
            print(f"[factory] {e}: asking again")
            s = script.write(ch_w, [h["title"] for h in hist], ch["gemini_model"], minutes, pop, min_ratio=0.5)
        research.fact_check(s, data, ch["gemini_model"])
        s["sources"] = research.sources_text(data)
    else:
        try:
            s = script.write(ch, [h["title"] for h in hist], ch["gemini_model"], minutes, pop)
        except RuntimeError as e:            # a script that comes back too short gets one more try in the same run
            if "too short" not in str(e) and "did not return" not in str(e):
                raise
            print(f"[factory] {e}: asking again")
            s = script.write(ch, [h["title"] for h in hist], ch["gemini_model"], minutes, pop, min_ratio=0.45)
    # OWNER RULE (all channels): easy to understand for everyone - same quality, simpler words (factory/plain.py)
    plain.simplify(s["scenes"], gemini.ask, ch["gemini_model"], ch["name"], text_key="say", caption_key=None, label="script")
    if s.get("description"):
        s["description"] = plain.simplify_text(s["description"], gemini.ask, ch["gemini_model"], ch["name"], label="description")
    scenes = s["scenes"]
    print(f'[factory] {ch["name"]}: "{s["title"]}" — {len(scenes)} scenes')
    print(f'[factory] {ch["name"]} chapters: ' + " | ".join(sc["chapter"] for sc in scenes if sc.get("chapter")))
    vname = pick_voice(ch, s.get("voice"), hist)
    s["voice_used"] = vname
    print(f"[voice] {vname}")
    wav = os.path.join(work, "voice.wav")
    total = voice.narrate(scenes, vname, ch.get("voice_speed", 1.0) if vname == ch["voice"] else 1.0, wav)
    stickers = pictures.fetch([sc["sticker"] for sc in scenes], ch["style"], used)
    render.prepare(scenes, ch, stickers, vseed=zlib.crc32(s["title"].encode()) % 100000)
    mp4 = os.path.join(work, "video.mp4")
    music = pick_music(drive, ch, work) if drive else None
    render.render(scenes, ch, total, wav, mp4, fps=cfg["fps"], seconds=seconds, bg_music=music)
    pic = pictures.raw(s.get("thumb_sticker") or s["topic"], used)
    jpg = thumb.make(ch, s.get("thumb_text") or s["title"], pic, s.get("thumb_face", "shocked"),
                     s.get("thumb_pose", "point"), os.path.join(work, "thumb.jpg"))
    state["pixabay_used"] = sorted(used)[-3000:]
    return {"script": s, "scenes": scenes, "mp4": mp4, "jpg": jpg, "seconds": total}


def run(args) -> int:
    cfg = load_cfg()
    now = dt.datetime.now(dt.timezone.utc)
    report, errors = [], []
    drive = google_io.Drive() if os.environ.get("DRIVE_REFRESH_TOKEN") else None
    if drive:                                # new channels: library folder made automatically
        for c in (cfg["channels"].values() if isinstance(cfg["channels"], dict) else cfg["channels"]):
            if not c.get("drive_folder"):
                try:
                    c["drive_folder"] = drive.ensure_folder(c.get("drive_name", c["name"]), "root")
                except Exception as e:
                    print(f"[drive] could not make a folder for {c['name']}: {e}")
    if drive is None and not (args.dry_run and args.force):
        print("[factory] not set up yet (DRIVE_REFRESH_TOKEN missing) - nothing to do")
        return 0

    if args.check:
        for ch in cfg["channels"].values():
            if not connected(ch):
                print(f'[check] {ch["name"]}: not connected yet ({ch["secret"]} missing)')
                continue
            try:
                yt_for(ch)
                engine_folder(drive, ch)
                print(f'[check] {ch["name"]}: OK')
            except Exception as e:
                print(f'[check] {ch["name"]}: FAILED — {e}')
                errors.append(f'{ch["name"]}: {e}')
        return 1 if errors else 0

    chans = ([cfg["channels"][c.strip()] for c in args.channel.split(",") if c.strip()] if args.channel
             else list(cfg["channels"].values()))           # one channel, or several: "smart_biz,jomimi"

    # ---- comments on every connected channel
    if not args.channel or args.comments_preview:
        for ch in chans:
            use_key(ch)
            if not connected(ch):
                continue
            try:
                ef = engine_folder(drive, ch)
                st = drive.read_json(ef, "state.json", {})
                res = comments.run(yt_for(ch), ch, st, dry_run=args.comments_preview)
                if not args.comments_preview:
                    drive.write_json(ef, "state.json", st)
                html = comments.email_html(res)
                if html:
                    report.append(f"<h3>{ch['name']}</h3>{html}")
            except Exception as e:
                errors.append(f'{ch["name"]} comments: {e}')
                traceback.print_exc()
        if args.comments_preview:
            return 0

    # ---- Instagram Reels waiting for their YouTube video to go public
    if drive and not args.dry_run:
        for ch in chans:
            if not (ch.get("meta") and connected(ch) and social.Meta(ch).ready):
                continue
            try:
                ef = engine_folder(drive, ch)
                st = drive.read_json(ef, "state.json", {})
                if st.get("reel_queue"):
                    errors += social.run_queue(ch, st, drive)
                    drive.write_json(ef, "state.json", st)
            except Exception as e:
                errors.append(f'{ch["name"]} reels: {e}')

    # ---- the next video per channel (5 AM slots are made the evening before); up to 2 per run, 4 runs = room for retries
    made = 0
    for ch in chans:
        use_key(ch)
        if not connected(ch) and not args.dry_run:
            continue
        work = tempfile.mkdtemp(prefix=ch["key"] + "_")
        try:
            ef = engine_folder(drive, ch) if drive else None
            state = drive.read_json(ef, "state.json", {}) if drive else {}
            taken = {h.get("slot_day") for h in state.get("history", []) if h.get("slot_day")}
            slot = None if args.force else slot_today(ch, now, taken)   # force = an extra video for TODAY, ~45 min after it's made
            if not args.force and slot is None:
                shutil.rmtree(work, ignore_errors=True)
                continue
            day = (slot or now).date().isoformat()
            if not args.force and any(h.get("slot_day") == day for h in state.get("history", [])):
                print(f'[factory] {ch["name"]}: the video for {day} is already scheduled')
                continue
            if slot and not args.dry_run:           # a dead login shows up now, not after an hour of drawing
                there = google_io.patiently(lambda: yt_for(ch).video_at(slot))
                if there:                           # uploaded, but an earlier run died before writing it down
                    print(f'[safety] {ch["name"]}: "{there["title"]}" is already on YouTube for {slot:%a %b %d %I:%M %p} - added to the records')
                    state.setdefault("history", []).append({"slot_day": day, "made": now.strftime("%Y%m%d_%H%M%S"),
                        "video_id": there["id"], "title": there["title"], "topic": there["title"], "publish_at": slot.isoformat()})
                    drive.write_json(ef, "state.json", state)
                    continue
            v = None
            for attempt in range(1, 4):             # a bad AI answer or render hiccup never stops the channel
                try:
                    v = make_video(ch, cfg, drive, state, work, seconds=args.seconds)
                    break
                except Exception as e:
                    print(f'[factory] {ch["name"]}: attempt {attempt} failed ({str(e)[:200]})')
                    traceback.print_exc()
                    if attempt == 3 or google_io.is_fatal(e):
                        raise
                    shutil.rmtree(work, ignore_errors=True)
                    os.makedirs(work, exist_ok=True)
                    time.sleep(60 * attempt)
            s = v["script"]
            if args.dry_run:
                out = os.path.join(ROOT, "out")
                os.makedirs(out, exist_ok=True)
                shutil.copy(v["mp4"], os.path.join(out, f'{ch["key"]}.mp4'))
                shutil.copy(v["jpg"], os.path.join(out, f'{ch["key"]}.jpg'))
                print(f"[factory] dry run: saved to out/ — title: {s['title']}")
                continue
            yt = yt_for(ch)
            earliest = now + dt.timedelta(minutes=45)
            pub = slot if slot and slot > earliest else earliest
            meta = {"title": s["title"], "description": description(ch, s, v["scenes"]),
                    "tags": yt_tags(s.get("tags", []), ch)}
            vid = yt.upload(v["mp4"], meta, pub.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                            category_id="27")
            state.setdefault("history", []).append({
                "slot_day": day, "made": now.strftime("%Y%m%d_%H%M%S"), "video_id": vid,
                "title": s["title"], "topic": s.get("topic", ""), "publish_at": pub.isoformat(),
                "voice": s.get("voice_used", ch["voice"])})
            drive.write_json(ef, "state.json", state)       # recorded before anything else can fail
            try:                                            # vertical YouTube Short, 2 h after the full video
                short = social.vertical(v["mp4"], ch, s["title"], os.path.join(work, "short.mp4"), cta=short_cta(ch))
                spub = pub + dt.timedelta(hours=2)
                sid = yt.upload(short, short_meta(ch, s, vid),
                                spub.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                category_id="27", notify=False)
                state["history"][-1]["short_id"] = sid
                drive.write_json(ef, "state.json", state)
                report.append(f"<p>📱 {ch['name']}: Short scheduled for {spub.strftime('%a %I:%M %p')}.</p>")
            except Exception as e:
                report.append(f"<p>⚠️ {ch['name']}: Short not posted ({e}).</p>")
            meta = social.Meta(ch)
            if meta.ready:                                  # same video on Facebook + vertical Reel on Instagram
                tags = s.get("hashtags", [])
                if meta.page:
                    try:
                        meta.facebook_video(v["mp4"], s["title"], social.caption(ch, s["title"], tags, vid, False), pub)
                        report.append(f"<p>📘 {ch['name']}: also scheduled on Facebook.</p>")
                    except Exception as e:
                        report.append(f"<p>⚠️ {ch['name']}: Facebook upload failed ({e}).</p>")
                if meta.ig:
                    try:
                        reel = social.vertical(v["mp4"], ch, s["title"], os.path.join(work, "reel.mp4"))
                        fid = drive.upload_file(reel, drive.ensure_folder("reels", ef))
                        state.setdefault("reel_queue", []).append({
                            "file_id": fid, "title": s["title"], "caption": social.caption(ch, s["title"], tags, vid, True),
                            "post_after": (pub + dt.timedelta(minutes=10)).astimezone(dt.timezone.utc).isoformat()})
                        drive.write_json(ef, "state.json", state)
                    except Exception as e:
                        report.append(f"<p>⚠️ {ch['name']}: Instagram Reel not prepared ({e}).</p>")
            try:
                yt.set_thumbnail(vid, v["jpg"])
            except Exception as e:
                report.append(f"<p>⚠️ {ch['name']}: thumbnail not set ({e}). New channels must be "
                              "phone-verified in YouTube Studio to use custom thumbnails.</p>")
            report.append(f"<p>✅ <b>{ch['name']}</b>: “{s['title']}” scheduled for "
                          f"{pub.strftime('%a %b %d, %I:%M %p')} — "
                          f"<a href='https://studio.youtube.com/video/{vid}/edit'>review in Studio</a></p>")
            made += 1
            if not args.force and made >= PER_RUN:
                break                                       # the next run makes the rest
        except Exception as e:
            errors.append(f'{ch["name"]} video: {e}')
            traceback.print_exc()
        finally:
            shutil.rmtree(work, ignore_errors=True)

    if (errors or report) and not args.dry_run:
        html = "".join(report) + "".join(f"<p>❌ {e}</p>" for e in errors)
        subj = "Content factory: " + ("needs attention" if errors else "update")
        try:
            google_io.send_email(cfg["alert_email"], subj, html)
        except Exception as e:
            print("[factory] email failed:", e)
    return 1 if errors else 0


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--channel")
    p.add_argument("--force", action="store_true", help="make a video now even if no slot today")
    p.add_argument("--dry-run", action="store_true", help="don't upload; save the video in out/")
    p.add_argument("--seconds", type=float, help="only render the first N seconds (tests)")
    p.add_argument("--check", action="store_true")
    p.add_argument("--comments-preview", action="store_true")
    raise SystemExit(run(p.parse_args()))


if __name__ == "__main__":
    main()
