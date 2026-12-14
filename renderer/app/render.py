"""The video and the cover, drawn by the remotion service from the scenes and the timeline."""

import json
import math
import urllib.error
import urllib.request
from typing import Literal

from app.store import VIDEOS, ApiError, Video, new_file

REMOTION = "http://remotion:3000"
REMOTION_TIMEOUT = 1500
FPS = 30
WIDTH, HEIGHT = 1080, 1920
TRANSITION_FRAMES = 10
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
        raise ApiError(500, f"remotion: {json.loads(e.read()).get('detail')}") from e


def props(video: Video) -> dict:
    timeline, scenes = video.timeline, video.scenes
    total = math.ceil(timeline.total * FPS)
    # a scene starts where its beat starts and lasts until the next one, so the pauses belong to the scene before
    starts = [0] + [round(b.start * FPS) for b in timeline.beats[1:]]
    ends = [*starts[1:], total]
    shots = [
        {**scene.model_dump(), "from": start, "frames": end - start,
         "tframes": 0 if i == 0 or scene.transition == "cut" else TRANSITION_FRAMES}
        for i, (scene, start, end) in enumerate(zip(scenes.scenes, starts, ends, strict=True))
    ]
    captions = [
        {"text": c.text, "from": round(c.start * FPS), "frames": max(round((c.end - c.start) * FPS), 1)}
        for c in timeline.captions
    ]
    return {
        "fps": FPS, "width": WIDTH, "height": HEIGHT, "total": total, "palette": scenes.palette,
        "audio": f"{video.id}/{timeline.audio}", "scenes": shots, "captions": captions,
    }


def video_file(video: Video, quality: Quality) -> str:
    if not (video.timeline and video.scenes):
        raise ApiError(409, f"у відео {video.id} ще немає озвучки або сцен")
    output = new_file(video, quality, "mp4")
    call("render", {"props": props(video), "output": str(output.relative_to(VIDEOS)), "scale": SCALES[quality]})
    return output.name


def thumbnail_file(video: Video) -> str:
    output = new_file(video, "cover", "jpg")
    scene = video.scenes.scenes[0]
    call("still", {
        "props": {"width": WIDTH, "height": HEIGHT, "palette": video.scenes.palette, "background": scene.background,
                  "text": video.meta.thumbnail_text, "emoji": next((s.emoji for s in video.scenes.scenes if s.emoji), "")},
        "output": str(output.relative_to(VIDEOS)),
    })
    return output.name
