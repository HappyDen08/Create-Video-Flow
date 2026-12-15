"""The video and the cover, drawn by the remotion service from the animation Claude wrote and the timeline."""

import json
import math
import urllib.error
import urllib.request
from typing import Literal

from app.plans import Animation
from app.store import VIDEOS, ApiError, Video, new_file

REMOTION = "http://remotion:3000"
REMOTION_TIMEOUT = 1500
FPS = 30
WIDTH, HEIGHT = 1080, 1920
# the preview only has to show the edit; half the size renders about four times faster
SCALES = {"preview": 0.5, "final": 1.0}
Quality = Literal["preview", "final"]


def call(route: str, body: dict) -> dict:
    request = urllib.request.Request(f"{REMOTION}/{route}", json.dumps(body).encode(),
                                     {"content-type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=REMOTION_TIMEOUT) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as e:
        # a 422 is the animation's own fault, for Claude to fix
        raise ApiError(422 if e.code == 422 else 500, f"remotion: {json.loads(e.read()).get('detail')}") from e


def beats(video: Video) -> list[dict]:
    """Frames of each beat: it starts where its beat starts and lasts until the next one, so the pauses belong to it."""
    total = math.ceil(video.timeline.total * FPS)
    starts = [0] + [round(b.start * FPS) for b in video.timeline.beats[1:]]
    return [{"from": start, "frames": end - start} for start, end in zip(starts, [*starts[1:], total], strict=True)]


def props(video: Video, animation: Animation) -> dict:
    timeline = video.timeline
    captions = [
        {"text": c.text, "from": round(c.start * FPS), "frames": max(round((c.end - c.start) * FPS), 1)}
        for c in timeline.captions
    ]
    return {
        "fps": FPS, "width": WIDTH, "height": HEIGHT, "total": math.ceil(timeline.total * FPS),
        "audio": f"{video.id}/{timeline.audio}", "code": animation.code, "beats": beats(video), "captions": captions,
    }


def check(video: Video, animation: Animation) -> None:
    """Draws the middle of every beat, so an animation that breaks goes back to Claude, not to the long render."""
    middles = [b["from"] + b["frames"] // 2 for b in beats(video)]
    call("check", {"props": props(video, animation), "frames": middles})


def video_file(video: Video, quality: Quality) -> str:
    if not (video.timeline and video.animation):
        raise ApiError(409, f"у відео {video.id} ще немає озвучки або анімації")
    output = new_file(video, quality, "mp4")
    call("render", {"props": props(video, video.animation), "output": str(output.relative_to(VIDEOS)),
                    "scale": SCALES[quality]})
    return output.name


def thumbnail_file(video: Video) -> str:
    output = new_file(video, "cover", "jpg")
    call("still", {
        "props": {**props(video, video.animation), "text": video.meta.thumbnail_text},
        "output": str(output.relative_to(VIDEOS)),
    })
    return output.name
