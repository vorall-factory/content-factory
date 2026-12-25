"""Google Drive, YouTube and Gmail access.

Secrets (set once in GitHub -> Settings -> Secrets and variables -> Actions):
  GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET  - the "DFZ Engine" OAuth client (Vorall project)
  DFZ_DRIVE_REFRESH_TOKEN  - jimmy@voralltech.com: Drive library + email notice
  DFZ_YT_REFRESH_TOKEN     - signed in with the Discipline Frequency Zone channel selected
"""
from __future__ import annotations

import io
import json
import os
from email.mime.text import MIMEText
import base64
import time
import datetime as dt

from google.auth.exceptions import TransportError
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload, MediaIoBaseUpload

DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive", "https://www.googleapis.com/auth/gmail.send"]
YT_SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube",
             "https://www.googleapis.com/auth/youtube.force-ssl"]   # force-ssl = reply to comments
FOLDER = "application/vnd.google-apps.folder"


class _Login(Credentials):
    """The Google login. When the internet drops for a moment it asks again (up to about 5 minutes) instead of stopping the
    whole video, as happened on Dec 25, 2026. A login that Google refuses still stops at once: waiting can't fix that."""

    def refresh(self, request):
        for wait in (10, 30, 60, 90, 120, None):
            try:
                return super().refresh(request)
            except (TransportError, OSError) as e:
                if wait is None:
                    raise
                print(f"[google] no connection ({str(e)[:80]}) - trying again in {wait} s")
                time.sleep(wait)


def _creds(env: str, scopes: list[str]) -> Credentials:
    missing = [k for k in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", env) if not os.environ.get(k)]
    if missing:
        raise RuntimeError(f"Missing secret(s): {', '.join(missing)}")
    return _Login(None, refresh_token=os.environ[env].strip(),
                  client_id=os.environ["GOOGLE_CLIENT_ID"].strip(),
                  client_secret=os.environ["GOOGLE_CLIENT_SECRET"].strip(),
                  token_uri="https://oauth2.googleapis.com/token", scopes=scopes)


# ---------------------------------------------------------------- Drive
def _fresh(api: str, version: str, creds: Credentials):
    """A new API client with its own fresh network connection.

    Videos take an hour or more to render. A connection opened before the render
    goes stale while idle and then fails with 'Broken pipe' (that is what broke
    the Dec 16 run). Building the client fresh for every call avoids that for good;
    the login (credentials) is shared, so the token is only refreshed when needed."""
    return build(api, version, credentials=creds, cache_discovery=False, static_discovery=True)


class Drive:
    def __init__(self, env: str = "DRIVE_REFRESH_TOKEN"):
        self._creds = _creds(env, DRIVE_SCOPES)

    @property
    def svc(self):
        return _fresh("drive", "v3", self._creds)

    def find_folder(self, name: str, parent: str | None = None) -> str | None:
        q = f"name = '{name}' and mimeType = '{FOLDER}' and trashed = false"
        if parent:
            q += f" and '{parent}' in parents"
        r = self.svc.files().list(q=q, fields="files(id)", supportsAllDrives=True,
                                  includeItemsFromAllDrives=True).execute(num_retries=3)
        return r["files"][0]["id"] if r["files"] else None

    def ensure_folder(self, name: str, parent: str) -> str:
        fid = self.find_folder(name, parent)
        if fid:
            return fid
        return self.svc.files().create(body={"name": name, "mimeType": FOLDER, "parents": [parent]},
                                       fields="id", supportsAllDrives=True).execute(num_retries=3)["id"]

    def list_tree(self, folder_id: str) -> list[dict]:
        """All files under a folder (recursive), with size and video duration."""
        out, stack = [], [(folder_id, "")]
        while stack:
            fid, fname = stack.pop()
            token = None
            while True:
                r = self.svc.files().list(
                    q=f"'{fid}' in parents and trashed = false", pageToken=token, pageSize=1000,
                    fields="nextPageToken, files(id,name,mimeType,size,videoMediaMetadata(durationMillis))",
                    supportsAllDrives=True, includeItemsFromAllDrives=True).execute(num_retries=3)
                for f in r["files"]:
                    if f["mimeType"] == FOLDER:
                        stack.append((f["id"], f["name"]))
                    else:
                        f["folder"] = fname
                        out.append(f)
                token = r.get("nextPageToken")
                if not token:
                    break
        return out

    def download(self, file_id: str, dest: str) -> str:
        if os.path.exists(dest):
            return dest
        req = self.svc.files().get_media(fileId=file_id, supportsAllDrives=True)
        with open(dest + ".part", "wb") as fh:
            dl = MediaIoBaseDownload(fh, req, chunksize=32 * 1024 * 1024)
            done = False
            while not done:
                _, done = dl.next_chunk(num_retries=5)
        os.replace(dest + ".part", dest)
        return dest

    def read_json(self, folder_id: str, name: str, default):
        return patiently(lambda: self._read_json_once(folder_id, name, default))

    def write_json(self, folder_id: str, name: str, obj):
        return patiently(lambda: self._write_json_once(folder_id, name, obj))

    def _read_json_once(self, folder_id: str, name: str, default):
        r = self.svc.files().list(q=f"name = '{name}' and '{folder_id}' in parents and trashed = false",
                                  fields="files(id)", supportsAllDrives=True,
                                  includeItemsFromAllDrives=True).execute(num_retries=3)
        if not r["files"]:
            return default
        data = self.svc.files().get_media(fileId=r["files"][0]["id"]).execute(num_retries=3)
        return json.loads(data)

    def upload_file(self, path: str, folder_id: str, mimetype: str = "video/mp4") -> str:
        media = MediaFileUpload(path, mimetype=mimetype, resumable=True, chunksize=32 * 1024 * 1024)
        req = self.svc.files().create(body={"name": os.path.basename(path), "parents": [folder_id]},
                                      media_body=media, fields="id", supportsAllDrives=True)
        resp = None
        while resp is None:
            _, resp = req.next_chunk(num_retries=5)
        return resp["id"]

    def delete(self, file_id: str):
        self.svc.files().delete(fileId=file_id, supportsAllDrives=True).execute(num_retries=3)

    def _write_json_once(self, folder_id: str, name: str, obj):
        body = io.BytesIO(json.dumps(obj, indent=1).encode())
        media = MediaIoBaseUpload(body, mimetype="application/json", resumable=False)
        r = self.svc.files().list(q=f"name = '{name}' and '{folder_id}' in parents and trashed = false",
                                  fields="files(id)", supportsAllDrives=True,
                                  includeItemsFromAllDrives=True).execute(num_retries=3)
        if r["files"]:
            self.svc.files().update(fileId=r["files"][0]["id"], media_body=media,
                                    supportsAllDrives=True).execute(num_retries=3)
        else:
            self.svc.files().create(body={"name": name, "parents": [folder_id]}, media_body=media,
                                    supportsAllDrives=True).execute(num_retries=3)


def send_email(to: str, subject: str, html: str):
    svc = _fresh("gmail", "v1", _creds("DRIVE_REFRESH_TOKEN", DRIVE_SCOPES))
    msg = MIMEText(html, "html")
    msg["to"], msg["subject"] = to, subject
    svc.users().messages().send(userId="me", body={"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()}).execute(num_retries=3)


# ---------------------------------------------------------------- YouTube

def safe_meta(meta: dict) -> dict:
    """Title and description YouTube will accept: no < or >, title 1-100 chars, description under 5000 bytes, no hashtags, no tags."""
    import re as _re
    def clean(t):
        t = _re.sub(r"</?[A-Za-z][^<>]*>", "", str(t or ""))
        return _re.sub(r"\s*>\s*", " over ", _re.sub(r"\s*<\s*", " under ", t))
    m = dict(meta)
    title = _re.sub(r"\s+", " ", no_hashtags(clean(m.get("title")))).strip()[:100].strip()
    m["title"] = title or "New video"
    desc = no_hashtags(clean(m.get("description")))
    while len(desc.encode("utf-8")) > 4900:
        desc = desc[:-200]
    m["description"] = desc
    m["tags"] = []                             # OWNER RULE (Dec 25, 2026): no tags on any video
    return m


# OWNER RULE (Dec 25, 2026, all channels): no tags and no hashtags on any video, only a brief description. This is the last
# step before YouTube, so it holds whatever the AI writes.
def no_hashtags(text: str) -> str:
    """Takes every #word out (a # inside a link and a number like #1 stay)."""
    import re as _re
    t = _re.sub(r"(?<![\w/&?=.-])#[^\W\d]\w*", "", str(text or ""))
    t = _re.sub(r"[ \t]{2,}", " ", t)
    return _re.sub(r"\n{3,}", "\n\n", "\n".join(line.strip() for line in t.split("\n"))).strip()


def is_short(snippet: dict) -> bool:
    """A Short has the link to its full video in the description (the older ones have #shorts in the title)."""
    return "#shorts" in snippet.get("title", "").lower() or "youtu.be/" in snippet.get("description", "")


def brief(text: str, most: int = 320) -> str:
    """The first few sentences: a description is short."""
    import re as _re
    out = ""
    for x in _re.split(r"(?<=[.!?])\s+", " ".join(str(text or "").split())):
        if out and len(out) + len(x) + 1 > most:
            break
        out = f"{out} {x}".strip()
    return out if len(out) <= most + 200 else out[:most].rsplit(" ", 1)[0] + "…"

# ---------------------------------------------------------------- crash protection
# Errors that trying again today can't fix: an expired login or a used-up YouTube limit.
FATAL = ("invalid_grant", "quotaexceeded", "uploadlimitexceeded", "youtubesignuprequired", "insufficientpermissions",
         "insufficient authentication scopes", "accountsuspended", "channelclosed")


def is_fatal(err) -> bool:
    return any(w in str(err).lower() for w in FATAL)


def patiently(step, tries: int = 4):
    """A small step that must not be lost: tried again for a few minutes when Google has a hiccup."""
    for i in range(1, tries + 1):
        try:
            return step()
        except Exception as e:
            if i == tries or is_fatal(e):
                raise
            print(f"[safety] {str(e)[:150]} - trying again")
            time.sleep(20 * i)


class YouTube:
    def __init__(self, env: str):
        self._creds = _creds(env, YT_SCOPES)

    @property
    def svc(self):
        return _fresh("youtube", "v3", self._creds)

    def channel(self) -> dict:
        r = self.svc.channels().list(part="snippet,contentDetails", mine=True).execute(num_retries=3)
        return r["items"][0]

    def comment_threads(self, channel_id: str, page_token: str | None = None) -> dict:
        """One page (up to 100) of comment threads on all the channel's videos, newest first."""
        return self.svc.commentThreads().list(
            part="snippet,replies", allThreadsRelatedToChannelId=channel_id, maxResults=100,
            order="time", textFormat="plainText", pageToken=page_token).execute(num_retries=3)

    def thread_replies(self, parent_id: str) -> list[dict]:
        r = self.svc.comments().list(part="snippet", parentId=parent_id, maxResults=100,
                                     textFormat="plainText").execute(num_retries=3)
        return r.get("items", [])

    def reply(self, parent_id: str, text: str) -> str:
        r = self.svc.comments().insert(part="snippet", body={
            "snippet": {"parentId": parent_id, "textOriginal": text}}).execute(num_retries=2)
        return r["id"]

    def video_titles(self, ids: list[str]) -> dict[str, str]:
        out = {}
        for i in range(0, len(ids), 50):
            r = self.svc.videos().list(part="snippet", id=",".join(ids[i:i + 50])).execute(num_retries=3)
            out |= {v["id"]: v["snippet"]["title"] for v in r.get("items", [])}
        return out

    def top_titles(self, n: int = 12, scan: int = 150) -> list[str]:
        """Titles of the channel's most-viewed recent uploads (style examples for Gemini)."""
        uploads = self.channel()["contentDetails"]["relatedPlaylists"]["uploads"]
        ids, token = [], None
        while len(ids) < scan:
            r = self.svc.playlistItems().list(part="contentDetails", playlistId=uploads,
                                              maxResults=50, pageToken=token).execute(num_retries=3)
            ids += [i["contentDetails"]["videoId"] for i in r["items"]]
            token = r.get("nextPageToken")
            if not token:
                break
        vids = []
        for i in range(0, len(ids), 50):
            r = self.svc.videos().list(part="snippet,statistics", id=",".join(ids[i:i + 50])).execute(num_retries=3)
            vids += r["items"]
        vids.sort(key=lambda v: int(v["statistics"].get("viewCount", 0)), reverse=True)
        return [v["snippet"]["title"] for v in vids[:n]]

    def video_at(self, when, minutes: int = 5) -> dict | None:
        """{"id", "title"} of the channel's full video (not a Short) set to go public at that time, or None."""
        uploads = self.channel()["contentDetails"]["relatedPlaylists"]["uploads"]
        ids = [i["contentDetails"]["videoId"] for i in self.svc.playlistItems().list(
            part="contentDetails", playlistId=uploads, maxResults=50).execute(num_retries=3).get("items", [])]
        for v in self.svc.videos().list(part="status,snippet", id=",".join(ids)).execute(num_retries=3).get("items", []) if ids else []:
            at = v["status"].get("publishAt")
            if (at and not is_short(v["snippet"])
                    and abs((dt.datetime.fromisoformat(at.replace("Z", "+00:00")) - when).total_seconds()) <= minutes * 60):
                return {"id": v["id"], "title": v["snippet"]["title"]}
        return None

    def upload(self, path: str, meta: dict, publish_at_iso: str, **k) -> str:
        """The video is already made, so when an upload stops only the upload is tried again. Before each new try it looks
        whether YouTube got the video after all - never two copies."""
        for n in (1, 2, 3):
            try:
                return self._upload_once(path, meta, publish_at_iso, **k)
            except Exception as e:
                if n == 3 or is_fatal(e):
                    raise
                print(f"[safety] upload stopped ({str(e)[:150]}) - trying the upload again")
                time.sleep(60 * n)
                if not is_short(meta):
                    got = patiently(lambda: self.video_at(dt.datetime.fromisoformat(publish_at_iso.replace("Z", "+00:00"))))
                    if got and got["title"] == safe_meta(meta)["title"]:
                        print("[safety] YouTube already has it")
                        return got["id"]

    def _upload_once(self, path: str, meta: dict, publish_at_iso: str, category_id: str = "10",
               ai_disclosure: bool = False, notify: bool = True) -> str:
        meta = safe_meta(meta)                     # YouTube rejects < > and over-long titles
        body = {
            "snippet": {"title": meta["title"], "description": meta["description"],
                        "tags": meta["tags"], "categoryId": category_id},
            "status": {"privacyStatus": "private", "publishAt": publish_at_iso,
                       "selfDeclaredMadeForKids": False, "containsSyntheticMedia": ai_disclosure},
        }
        media = MediaFileUpload(path, chunksize=64 * 1024 * 1024, resumable=True, mimetype="video/mp4")
        req = self.svc.videos().insert(part="snippet,status", body=body, media_body=media,
                                       notifySubscribers=notify)
        resp = None
        while resp is None:
            _, resp = req.next_chunk(num_retries=5)
        return resp["id"]

    def set_thumbnail(self, video_id: str, jpg: str):
        self.svc.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(jpg, mimetype="image/jpeg")).execute(num_retries=3)

    def add_to_playlist(self, video_id: str, playlist_id: str):
        self.svc.playlistItems().insert(part="snippet", body={"snippet": {
            "playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}}).execute(num_retries=3)

    def views(self, video_ids: list[str]) -> dict[str, int]:
        out = {}
        for i in range(0, len(video_ids), 50):
            r = self.svc.videos().list(part="statistics", id=",".join(video_ids[i:i + 50])).execute(num_retries=3)
            out |= {v["id"]: int(v["statistics"].get("viewCount", 0)) for v in r["items"]}
        return out

    def ensure_playlist(self, title: str, description: str = "") -> str:
        """Find a playlist on the channel by title, or create it (public)."""
        token = None
        while True:
            r = self.svc.playlists().list(part="snippet", mine=True, maxResults=50, pageToken=token).execute(num_retries=3)
            for pl in r["items"]:
                if pl["snippet"]["title"].strip().lower() == title.strip().lower():
                    return pl["id"]
            token = r.get("nextPageToken")
            if not token:
                break
        return self.svc.playlists().insert(part="snippet,status", body={
            "snippet": {"title": title, "description": description},
            "status": {"privacyStatus": "public"}}).execute(num_retries=3)["id"]

    def channel_playlist(self, old_ids=()) -> tuple[str, list[str]]:
        """The channel's one playlist: titled exactly as the channel, with the channel's own description.
        Reuses (and renames) a playlist the bot made before, so no duplicate is created.
        Returns (playlist id, titles of any other playlists the bot made earlier that are still there)."""
        ch = self.channel()["snippet"]
        title = ch["title"].strip()[:150]
        desc = (ch.get("description") or "").replace("<", "").replace(">", "")[:4900]
        mine, token = [], None
        while True:
            r = self.svc.playlists().list(part="snippet", mine=True, maxResults=50, pageToken=token).execute(num_retries=3)
            mine += r["items"]
            token = r.get("nextPageToken")
            if not token:
                break
        old = [p for p in mine if p["id"] in set(old_ids)]
        same = [p for p in mine if p["snippet"]["title"].strip().lower() == title.lower()]
        keep = (same or old or [None])[0]
        if keep is None:
            pid = self.svc.playlists().insert(part="snippet,status", body={
                "snippet": {"title": title, "description": desc},
                "status": {"privacyStatus": "public"}}).execute(num_retries=3)["id"]
        else:
            pid = keep["id"]
            sn = keep["snippet"]
            if sn["title"] != title or (sn.get("description") or "") != desc:
                self.svc.playlists().update(part="snippet", body={"id": pid, "snippet": {
                    "title": title, "description": desc}}).execute(num_retries=3)
        leftover = [p["snippet"]["title"] for p in old if p["id"] != pid]
        return pid, leftover

    def processing_status(self, video_id: str) -> str:
        r = self.svc.videos().list(part="processingDetails,status", id=video_id).execute(num_retries=3)
        if not r["items"]:
            return "missing"
        return r["items"][0].get("processingDetails", {}).get("processingStatus", "unknown")
