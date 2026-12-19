"""What's already working in the niche: the most-viewed recent videos for the channel's
search terms and on its model channels. The script writer picks a topic with proven
demand from this list and gives it its own angle (never copies a title or script).
Uses the channel's YouTube login (about 500 of the 10,000 free daily API units)."""
from __future__ import annotations

import datetime as dt


def popular(yt, ch: dict, months: int = 12, k: int = 30, views_range: list | None = None) -> list[dict]:
    svc = yt.svc
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30 * months)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids: set[str] = set()

    def search(**kw):
        try:
            r = svc.search().list(part="id", type="video", maxResults=50, order="viewCount",
                                  relevanceLanguage="en", **kw).execute(num_retries=2)
            ids.update(i["id"]["videoId"] for i in r.get("items", []))
        except Exception as e:
            print(f"[trends] search skipped: {e}")

    for q in ch.get("search_terms", [])[:3]:
        search(q=q, publishedAfter=since, videoDuration="medium")
    for name in ch.get("models", [])[:2]:            # the model channels' biggest videos
        try:
            r = svc.search().list(part="id", type="channel", q=name, maxResults=1).execute(num_retries=2)
            if r.get("items"):
                search(channelId=r["items"][0]["id"]["channelId"])
        except Exception as e:
            print(f"[trends] channel lookup skipped: {e}")
    vids, idl = [], sorted(ids)
    for i in range(0, len(idl), 50):
        r = svc.videos().list(part="snippet,statistics", id=",".join(idl[i:i + 50])).execute(num_retries=2)
        for v in r.get("items", []):
            vids.append({"title": v["snippet"]["title"], "channel": v["snippet"]["channelTitle"],
                         "views": int(v["statistics"].get("viewCount", 0))})
    vids.sort(key=lambda v: v["views"], reverse=True)
    lo, hi = (ch.get("views_range") or views_range or [0, 0])[:2]
    lo, hi = int(lo or 0), int(hi or 0)     # hi 0 = no upper limit
    if lo or hi:                             # learn only from videos with at least `lo` views (200k+)
        ok = lambda n: n >= lo and (not hi or n <= hi)
        inside = [v for v in vids if ok(v["views"])]
        print(f"[trends] {len(inside)} of {len(vids)} videos have {lo:,}+{f' to {hi:,}' if hi else ''} views")
        if len(inside) >= 5:
            vids = inside
        else:                                # too few: keep the closest ones to the range
            vids = sorted(vids, key=lambda v: 0 if ok(v["views"]) else
                          (lo - v["views"] if v["views"] < lo else v["views"] - hi))[:k]
    print(f"[trends] {len(vids)} popular videos found")
    return vids[:k]


def as_text(vids: list[dict]) -> str:
    return "\n".join(f'- "{v["title"]}" ({v["channel"]}, {v["views"]:,} views)' for v in vids)
