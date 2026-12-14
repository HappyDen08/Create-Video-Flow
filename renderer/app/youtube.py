"""Publishing to YouTube with the channel's OAuth refresh token (scripts/youtube_auth.py makes it)."""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from app.plans import Meta
from app.store import ApiError

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
THUMBNAIL_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
ENV = ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN")
# People & Blogs; the API needs a category and the bot does not ask for one
CATEGORY = "22"
KYIV = ZoneInfo("Europe/Kyiv")
PROCESSING_TIMEOUT = 900
PROCESSING_POLL = 15
UPLOAD_TIMEOUT = 900


def call(request: urllib.request.Request, timeout: float = 60) -> tuple[dict, dict]:
    """The JSON body and the headers of a Google API answer; its own error message when it fails."""
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
            return (json.loads(body) if body else {}), dict(response.headers)
    except urllib.error.HTTPError as e:
        raw = e.read()[:1000].decode(errors="replace")
        try:
            error = json.loads(raw).get("error")
            message = error.get("message") if isinstance(error, dict) else f"{error}: {json.loads(raw).get('error_description')}"
        except (ValueError, AttributeError):
            message = raw
        raise ApiError(502, f"YouTube відповів {e.code}: {message}") from e
    except urllib.error.URLError as e:
        raise ApiError(502, f"YouTube недоступний: {e.reason}") from e


def access_token() -> str:
    missing = [name for name in ENV if not os.environ.get(name)]
    if missing:
        raise ApiError(409, "YouTube не налаштовано: у .env немає " + ", ".join(missing))
    body = urllib.parse.urlencode({
        "client_id": os.environ["YOUTUBE_CLIENT_ID"], "client_secret": os.environ["YOUTUBE_CLIENT_SECRET"],
        "refresh_token": os.environ["YOUTUBE_REFRESH_TOKEN"], "grant_type": "refresh_token",
    }).encode()
    try:
        data, _ = call(urllib.request.Request(TOKEN_URL, body))
    except ApiError as e:
        if "invalid_grant" in e.detail:
            raise ApiError(409, "доступ до YouTube відкликано або він протермінувався: "
                                "запусти scripts/youtube_auth.py і онови YOUTUBE_REFRESH_TOKEN") from e
        raise
    return data["access_token"]


def schedule_time(text: str) -> str:
    """Kyiv time as the owner writes it, YYYY-MM-DD HH:MM, in UTC as YouTube wants it."""
    try:
        local = datetime.strptime(text.strip(), "%Y-%m-%d %H:%M").replace(tzinfo=KYIV)
    except ValueError as e:
        raise ApiError(422, "час публікації пиши так: 2026-12-20 18:00 (за Києвом)") from e
    if local < datetime.now(KYIV) + timedelta(minutes=15):
        raise ApiError(422, "час публікації має бути щонайменше на 15 хвилин у майбутньому")
    return local.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def resource(meta: Meta, lang: str, privacy: str, publish_at: str | None) -> dict:
    status = {
        "privacyStatus": privacy, "embeddable": True, "license": "youtube",
        "selfDeclaredMadeForKids": False,
        # a narrator voice that imitates no real person and drawn graphics are not realistic altered content
        "containsSyntheticMedia": False,
    }
    if publish_at:
        status["publishAt"] = publish_at
    return {
        "snippet": {
            "title": meta.title, "description": meta.description, "tags": meta.tags, "categoryId": CATEGORY,
            "defaultLanguage": lang, "defaultAudioLanguage": lang,
        },
        "status": status,
        # since November 2026 YouTube no longer assumes there is none
        "paidProductPlacementDetails": {"hasPaidProductPlacement": False},
    }


def upload(token: str, video: Path, body: dict) -> str:
    """A resumable upload in one request: a Short is small enough to send whole."""
    query = urllib.parse.urlencode({"uploadType": "resumable", "part": ",".join(body), "notifySubscribers": "true"})
    size = video.stat().st_size
    start = urllib.request.Request(f"{UPLOAD_URL}?{query}", json.dumps(body).encode(), {
        "Authorization": "Bearer " + token, "Content-Type": "application/json; charset=UTF-8",
        "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/mp4",
    })
    _, headers = call(start)
    session = headers.get("Location") or headers.get("location")
    if not session:
        raise ApiError(502, "YouTube не дав адресу для завантаження відео")
    with video.open("rb") as f:
        put = urllib.request.Request(session, f, {"Content-Type": "video/mp4", "Content-Length": str(size)},
                                     method="PUT")
        data, _ = call(put, timeout=UPLOAD_TIMEOUT)
    return data["id"]


def wait_processed(token: str, video_id: str) -> None:
    """Shorts take a custom cover only once YouTube has processed them."""
    query = urllib.parse.urlencode({"part": "processingDetails", "id": video_id})
    deadline = time.monotonic() + PROCESSING_TIMEOUT
    while True:
        data, _ = call(urllib.request.Request(f"{VIDEOS_URL}?{query}", headers={"Authorization": "Bearer " + token}))
        items = data.get("items") or []
        status = items[0].get("processingDetails", {}).get("processingStatus") if items else None
        if status == "succeeded":
            return
        if status in ("failed", "terminated"):
            raise ApiError(502, f"YouTube не зміг обробити відео ({status})")
        if time.monotonic() > deadline:
            raise ApiError(504, f"YouTube обробляє відео довше {PROCESSING_TIMEOUT // 60} хв")
        time.sleep(PROCESSING_POLL)


def set_thumbnail(token: str, video_id: str, cover: Path) -> None:
    query = urllib.parse.urlencode({"videoId": video_id})
    call(urllib.request.Request(f"{THUMBNAIL_URL}?{query}", cover.read_bytes(),
                                {"Authorization": "Bearer " + token, "Content-Type": "image/jpeg"}))


def publish(video: Path, cover: Path, meta: Meta, lang: str, privacy: str, publish_at: str | None,
            uploaded) -> str | None:
    """Uploads the video and sets its cover; uploaded(youtube_id) records it before the wait for processing,
    so a failed cover never leads to a second upload. Returns why the cover was not set, if it was not."""
    token = access_token()
    youtube_id = upload(token, video, resource(meta, lang, privacy, publish_at))
    uploaded(youtube_id)
    try:
        wait_processed(token, youtube_id)
        set_thumbnail(token, youtube_id, cover)
    except ApiError as e:
        return e.detail
    return None
