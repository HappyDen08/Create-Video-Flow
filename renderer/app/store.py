import secrets
import shutil
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app.plans import Animation, Lang, Meta, Script, Timeline
from pydantic import BaseModel

DATA = Path("/data")
VIDEOS = DATA / "videos"
# ids are never reused, so a button of a deleted video cannot act on a new one
LAST_ID = VIDEOS / "last_id"
VIDEO_FILE = "video.json"
CHANNEL = DATA / "channel.txt"
MAX_CHANNEL = 2000


class ApiError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


class Video(BaseModel):
    id: int
    chat_id: int
    topic: str
    lang: Lang | None = None
    voice: str | None = None
    script: Script | None = None
    timeline: Timeline | None = None
    animation: Animation | None = None
    preview: str | None = None
    final: str | None = None
    meta: Meta | None = None
    thumbnail: str | None = None
    own_thumbnail: bool = False
    youtube_id: str | None = None


_global_lock = threading.Lock()
_locks: dict[int, threading.Lock] = {}


def directory(video_id: int) -> Path:
    return VIDEOS / str(video_id)


def create(chat_id: int, topic: str) -> Video:
    with _global_lock:
        VIDEOS.mkdir(parents=True, exist_ok=True)
        video_id = (int(LAST_ID.read_text()) if LAST_ID.is_file() else 0) + 1
        LAST_ID.write_text(str(video_id))
    directory(video_id).mkdir()
    video = Video(id=video_id, chat_id=chat_id, topic=topic)
    save(video)
    return video


def load(video_id: int) -> Video:
    path = directory(video_id) / VIDEO_FILE
    if not path.is_file():
        raise ApiError(404, f"відео {video_id} немає: його видалено за давністю або воно не існувало")
    return Video.model_validate_json(path.read_text())


def save(video: Video) -> None:
    path = directory(video.id) / VIDEO_FILE
    tmp = path.with_suffix(".tmp")
    tmp.write_text(video.model_dump_json())
    tmp.replace(path)


@contextmanager
def editing(video_id: int) -> Iterator[Video]:
    """The video, held against other changes until the block ends; it is saved only if the block succeeds.

    Long work (voice, render, publish) runs inside, so a second press of the same button waits for the first."""
    with _global_lock:
        lock = _locks.setdefault(video_id, threading.Lock())
    with lock:
        video = load(video_id)
        if video.youtube_id:
            raise ApiError(409, f"відео {video_id} вже опубліковано: https://youtu.be/{video.youtube_id}")
        yield video
        save(video)


def new_file(video: Video, stem: str, ext: str) -> Path:
    """A name the file never had: given a path it sent before, the local Bot API can send the old upload."""
    return directory(video.id) / f"{stem}-{secrets.token_hex(4)}.{ext}"


def remove_file(video: Video, name: str | None) -> None:
    if name:
        (directory(video.id) / name).unlink(missing_ok=True)


def set_script(video: Video, script: Script) -> None:
    video.script = script
    set_timeline(video, None)
    video.meta = None
    remove_thumbnail(video)


def set_timeline(video: Video, timeline: Timeline | None) -> None:
    if video.timeline:
        remove_file(video, video.timeline.audio)
    video.timeline = timeline
    set_animation(video, None)


def set_animation(video: Video, animation: Animation | None) -> None:
    video.animation = animation
    for name in (video.preview, video.final):
        remove_file(video, name)
    video.preview = video.final = None
    # a generated cover is a frame of the animation
    if not video.own_thumbnail:
        remove_thumbnail(video)


def remove_thumbnail(video: Video) -> None:
    remove_file(video, video.thumbnail)
    video.thumbnail = None
    video.own_thumbnail = False


def delete_inactive(days: int) -> list[int]:
    """Videos whose files nobody touched for days; their ids."""
    limit = time.time() - days * 86400
    removed = []
    for path in VIDEOS.iterdir() if VIDEOS.is_dir() else []:
        if not path.name.isdigit():
            continue
        touched = [path, *path.iterdir()]
        if max(p.stat().st_mtime for p in touched) > limit:
            continue
        shutil.rmtree(path)
        removed.append(int(path.name))
    return sorted(removed)


def channel() -> str:
    return CHANNEL.read_text() if CHANNEL.is_file() else ""


def set_channel(text: str) -> None:
    if text:
        CHANNEL.write_text(text)
    else:
        CHANNEL.unlink(missing_ok=True)
