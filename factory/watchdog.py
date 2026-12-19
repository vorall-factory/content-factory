"""SAFETY WATCHDOG - runs every evening and again after midnight (its own GitHub schedule).

1. Asks YouTube directly whether every channel has its next 5 AM video scheduled.
2. If one is missing and the bot is not already working on it, it starts the bot again by itself.
3. Lists any run of this bot that failed in the last 24 hours.
4. Emails a report whenever something was wrong (and what it did about it). Silent when all is well.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import urllib.request
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
GH = "https://api.github.com"


def next_slot(now: dt.datetime, hour: int = 5) -> dt.datetime:
    local = now.astimezone(NY)
    slot = local.replace(hour=hour, minute=0, second=0, microsecond=0)
    if local >= slot - dt.timedelta(minutes=20):
        slot += dt.timedelta(days=1)
    return slot


def scheduled_near(yt, slot: dt.datetime, window_min: int = 45) -> list[str]:
    """Titles of this channel's videos set to go public within `window_min` of the slot
    (or already public within that window)."""
    uploads = yt.channel()["contentDetails"]["relatedPlaylists"]["uploads"]
    ids = [i["contentDetails"]["videoId"] for i in yt.svc.playlistItems().list(
        part="contentDetails", playlistId=uploads, maxResults=25).execute(num_retries=3).get("items", [])]
    if not ids:
        return []
    found = []
    for v in yt.svc.videos().list(part="status,snippet", id=",".join(ids)).execute(num_retries=3).get("items", []):
        when = v["status"].get("publishAt") or (v["snippet"].get("publishedAt")
                                                 if v["status"].get("privacyStatus") == "public" else None)
        if not when:
            continue
        t = dt.datetime.fromisoformat(when.replace("Z", "+00:00"))
        if abs((t - slot).total_seconds()) <= window_min * 60:
            found.append(v["snippet"]["title"])
    return found


def _gh(method: str, path: str, body: dict | None = None):
    req = urllib.request.Request(GH + path, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                                          "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        txt = r.read()
    return json.loads(txt) if txt else {}


def busy(workflow: str) -> bool:
    repo = os.environ["GITHUB_REPOSITORY"]
    for st in ("in_progress", "queued", "pending"):
        if _gh("GET", f"/repos/{repo}/actions/workflows/{workflow}/runs?status={st}&per_page=5").get("total_count"):
            return True
    return False


def start(workflow: str, inputs: dict):
    repo = os.environ["GITHUB_REPOSITORY"]
    _gh("POST", f"/repos/{repo}/actions/workflows/{workflow}/dispatches", {"ref": "main", "inputs": inputs})


def failed_runs(hours: int = 24) -> list[str]:
    repo = os.environ["GITHUB_REPOSITORY"]
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    runs = _gh("GET", f"/repos/{repo}/actions/runs?status=failure&created=%3E{since}&per_page=20").get("workflow_runs", [])
    return [f"{r['name']} ({r['event']}, {dt.datetime.fromisoformat(r['created_at'].replace('Z', '+00:00')).astimezone(NY):%a %I:%M %p}) "
            f"<a href='{r['html_url']}'>open</a>" for r in runs if "watchdog" not in r["name"].lower()]


def run(bot: str, channels: list[tuple[str, object]], workflow: str, inputs_for, email, extra=None) -> int:
    """channels: [(channel name, YouTube object)], inputs_for(missing names) -> workflow inputs."""
    now = dt.datetime.now(dt.timezone.utc)
    slot = next_slot(now)
    print(f"[watchdog] {bot}: checking the {slot:%a %b %d %I:%M %p} videos")
    missing, errors, notes = [], [], []
    for name, yt in channels:
        try:
            got = scheduled_near(yt, slot)
            print(f"[watchdog] {name}: {'OK - ' + got[0] if got else 'NOTHING SCHEDULED'}")
            if not got:
                missing.append(name)
        except Exception as e:
            errors.append(f"{name}: could not check YouTube ({str(e)[:200]})")
            print(f"[watchdog] {name}: check failed: {e}")
    if missing:
        if busy(workflow):
            notes.append(f"Missing for {slot:%a %I:%M %p}: {', '.join(missing)} - the bot is already running, "
                         "so it was left to finish (the next watchdog check confirms).")
        else:
            start(workflow, inputs_for(missing))
            notes.append(f"Missing for {slot:%a %I:%M %p}: {', '.join(missing)} - the watchdog started the bot "
                         "again to make it.")
        print("[watchdog]", notes[-1])
    fails = failed_runs()
    if extra:
        try:
            notes += extra()
        except Exception as e:
            errors.append(f"extra checks failed: {e}")
    if missing or errors or fails or notes:
        html = f"<h3>{bot} - safety check {now.astimezone(NY):%a %b %d, %I:%M %p}</h3>"
        html += "".join(f"<p>⚠️ {n}</p>" for n in notes)
        html += "".join(f"<p>❗ {e}</p>" for e in errors)
        if fails:
            html += "<p><b>Runs that failed in the last 24 hours:</b></p><ul>" + "".join(f"<li>{f}</li>" for f in fails) + "</ul>"
        try:
            email(f"{bot}: safety check found something", html)
            print("[watchdog] report emailed")
        except Exception as e:
            print("[watchdog] email failed:", e)
    else:
        print("[watchdog] all good - nothing to report")
    return 0


if __name__ == "__main__":
    import yaml
    from . import google_io
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config.yaml")))
    chans = [(c["name"], google_io.YouTube(c["secret"]), key) for key, c in cfg["channels"].items()
             if os.environ.get(c.get("secret", ""))]
    keys = {name: key for name, _, key in chans}
    raise SystemExit(run("Content factory", [(n, y) for n, y, _ in chans], "factory.yml",
                         lambda missing: {"channel": ",".join(keys[n] for n in missing)},
                         lambda s, h: google_io.send_email(cfg["alert_email"], s, h)))
