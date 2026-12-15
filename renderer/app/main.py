import logging
from typing import Literal

from app import claude, messages, render, store, voice, youtube
from app.plans import (
    VOICES,
    Animation,
    Lang,
    Meta,
    Script,
    check_animation,
    check_script,
    clean_tag,
)
from app.store import MAX_CHANNEL, ApiError, Video, directory
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ValidationError, model_validator

TG_FILES = store.DATA / "tg"
MAX_COVER_BYTES = 50 * 1024 * 1024
MIN_COVER_HEIGHT = 640
MetaField = Literal["title", "description", "tags", "thumbnail"]

logger = logging.getLogger(__name__)
app = FastAPI()


def describe(error: ValueError) -> str:
    if isinstance(error, ValidationError):
        return "; ".join(f"{'.'.join(map(str, e['loc'])) or 'answer'}: {e['msg']}" for e in error.errors()[:10])
    return str(error)


@app.exception_handler(ApiError)
def api_error(request: Request, exc: ApiError):
    logger.warning("%s %s: %s", request.method, request.url.path, exc.detail)
    return JSONResponse(status_code=exc.status, content={"detail": exc.detail})


@app.exception_handler(RequestValidationError)
def validation_error(request: Request, exc: RequestValidationError):
    detail = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:10])
    logger.warning("%s %s: %s", request.method, request.url.path, detail)
    return JSONResponse(status_code=422, content={"detail": detail})


class NewVideo(BaseModel):
    chat_id: int
    topic: str = Field(min_length=1, max_length=1500)


class Narrator(BaseModel):
    lang: Lang
    voice: str

    @model_validator(mode="after")
    def known_voice(self):
        if self.voice not in VOICES[self.lang]:
            raise ValueError(f"voice {self.voice} does not speak {self.lang}")
        return self


class Rejected(BaseModel):
    response: dict
    error: str | dict | list


class Ask(BaseModel):
    mode: claude.Mode
    instruction: str | None = Field(default=None, min_length=1, max_length=2000)
    field: MetaField | None = None
    rejected: Rejected | None = None


class Answer(BaseModel):
    response: dict
    # the metadata field an edit was for: an edit of another field keeps the owner's own cover
    field: MetaField | None = None


class VoiceChoice(BaseModel):
    next: bool = False


class RenderBody(BaseModel):
    quality: render.Quality


class OwnValue(BaseModel):
    value: str = Field(min_length=1, max_length=5000)


class OwnCover(BaseModel):
    src: str


class PublishBody(BaseModel):
    privacy: Literal["public", "unlisted"] | None = None
    # Kyiv time, YYYY-MM-DD HH:MM; the video stays private until then
    publish_at: str | None = None

    @model_validator(mode="after")
    def one_way(self):
        if (self.privacy is None) == (self.publish_at is None):
            raise ValueError("give either privacy or publish_at")
        return self


class ChannelText(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_CHANNEL)


def answer(response: dict, model: type[BaseModel]):
    try:
        return model.model_validate(claude.parse(response))
    except ValueError as e:
        raise ApiError(422, describe(e)) from e


def check(fn, *args) -> None:
    try:
        fn(*args)
    except ValueError as e:
        raise ApiError(422, describe(e)) from e


def with_media(media: dict, message: dict) -> dict:
    return {"media": media, "message": message}


def package(video: Video) -> dict:
    if not video.thumbnail:
        video.thumbnail = render.thumbnail_file(video)
    return with_media(*messages.package(video))


@app.post("/videos", status_code=201)
def create_video(body: NewVideo):
    video = store.create(body.chat_id, body.topic)
    return {"id": video.id, "message": messages.choose_voice(video)}


@app.put("/videos/{video_id}/narrator")
def choose_narrator(video_id: int, body: Narrator):
    with store.editing(video_id) as video:
        if video.script and body.lang != video.lang:
            raise ApiError(409, "мову обирають до сценарію: для іншої мови почни нове відео")
        if body.voice != video.voice:
            store.set_timeline(video, None)
        video.lang, video.voice = body.lang, body.voice
        return {"id": video.id}


@app.post("/videos/{video_id}/requests/{kind}")
def claude_request(video_id: int, kind: claude.Kind, body: Ask):
    if body.mode == "edit" and not body.instruction:
        raise ApiError(422, "для правок потрібен текст правок")
    video = store.load(video_id)
    rejected = body.rejected.model_dump() if body.rejected else None
    return claude.request(kind, video, body.mode, body.instruction, body.field, rejected)


@app.put("/videos/{video_id}/script")
def save_script(video_id: int, body: Answer):
    script = answer(body.response, Script)
    with store.editing(video_id) as video:
        check(check_script, script, video.lang)
        store.set_script(video, script)
        return {"message": messages.script(video)}


@app.post("/videos/{video_id}/voice")
def make_voice(video_id: int, body: VoiceChoice):
    with store.editing(video_id) as video:
        if not video.script:
            raise ApiError(409, f"у відео {video_id} ще немає сценарію")
        if body.next:
            voices = VOICES[video.lang]
            video.voice = voices[(voices.index(video.voice) + 1) % len(voices)]
        timeline = voice.build(video, video.script)
        store.set_timeline(video, timeline)
        return with_media(*messages.voice(video))


@app.put("/videos/{video_id}/scenes")
def save_animation(video_id: int, body: Answer):
    animation = answer(body.response, Animation)
    with store.editing(video_id) as video:
        if not video.timeline:
            raise ApiError(409, f"у відео {video_id} ще немає озвучки")
        check(check_animation, animation)
        render.check(video, animation)
        store.set_animation(video, animation)
        return {"id": video.id}


@app.post("/videos/{video_id}/render")
def render_video(video_id: int, body: RenderBody):
    with store.editing(video_id) as video:
        name = render.video_file(video, body.quality)
        old = video.preview if body.quality == "preview" else video.final
        store.remove_file(video, old)
        if body.quality == "preview":
            video.preview = name
            return with_media(*messages.preview(video))
        video.final = name
        return {"media": messages.final(video), "has_meta": video.meta is not None}


@app.put("/videos/{video_id}/meta")
def save_meta(video_id: int, body: Answer):
    meta = answer(body.response, Meta)
    with store.editing(video_id) as video:
        if not video.animation:
            raise ApiError(409, f"у відео {video_id} ще немає анімації")
        cover_changed = video.meta is None or meta.thumbnail_text != video.meta.thumbnail_text
        video.meta = meta
        if cover_changed and (body.field == "thumbnail" or not video.own_thumbnail):
            store.remove_thumbnail(video)
        return package(video)


@app.post("/videos/{video_id}/package")
def show_package(video_id: int):
    with store.editing(video_id) as video:
        if not video.meta:
            raise ApiError(409, f"у відео {video_id} ще немає назви й опису")
        return package(video)


@app.put("/videos/{video_id}/meta/{field}")
def own_meta(video_id: int, field: MetaField, body: OwnValue):
    with store.editing(video_id) as video:
        if not video.meta:
            raise ApiError(409, f"у відео {video_id} ще немає назви й опису")
        value = [t for t in map(clean_tag, body.value.replace("\n", ",").split(",")) if t] if field == "tags" \
            else body.value.strip()
        data = video.meta.model_dump() | {claude.FIELD_NAMES[field]: value}
        try:
            video.meta = Meta.model_validate(data)
        except ValidationError as e:
            raise ApiError(422, describe(e)) from e
        if field == "thumbnail":
            store.remove_thumbnail(video)
        return package(video)


@app.put("/videos/{video_id}/thumbnail")
def own_cover(video_id: int, body: OwnCover):
    src = (TG_FILES / body.src).resolve()
    if not src.is_relative_to(TG_FILES) or not src.is_file():
        raise ApiError(422, "файл обкладинки не знайдено")
    if src.stat().st_size > MAX_COVER_BYTES:
        raise ApiError(413, "обкладинка більша за 50 МБ")
    with store.editing(video_id) as video:
        if not video.meta:
            raise ApiError(409, f"у відео {video_id} ще немає назви й опису")
        cover = store.new_file(video, "cover", "jpg")
        # only the image demuxer: a playlist sent as a picture must not make ffmpeg read other files
        voice.run(["ffmpeg", "-v", "error", "-y", "-f", "image2", "-i", str(src), "-frames:v", "1", "-q:v", "2", str(cover)])
        size = voice.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=height",
                          "-of", "csv=p=0", str(cover)])
        if int(size.decode().strip()) < MIN_COVER_HEIGHT:
            cover.unlink()
            raise ApiError(422, f"обкладинка має бути щонайменше {MIN_COVER_HEIGHT} пікселів заввишки")
        store.remove_thumbnail(video)
        video.thumbnail, video.own_thumbnail = cover.name, True
        return package(video)


@app.post("/videos/{video_id}/publish")
def publish(video_id: int, body: PublishBody):
    with store.editing(video_id) as video:
        if not (video.final and video.meta and video.thumbnail):
            raise ApiError(409, f"відео {video_id} ще не готове до публікації")
        publish_at = youtube.schedule_time(body.publish_at) if body.publish_at else None

        def uploaded(youtube_id: str) -> None:
            video.youtube_id = youtube_id
            store.save(video)

        folder = directory(video_id)
        problem = youtube.publish(folder / video.final, folder / video.thumbnail, video.meta, video.lang,
                                  body.privacy or "private", publish_at, uploaded)
        return {"message": messages.published(video, body.privacy, body.publish_at, problem)}


@app.get("/channel")
def get_channel():
    return {"text": store.channel()}


@app.put("/channel")
def put_channel(body: ChannelText):
    store.set_channel(body.text.strip())
    return {"text": store.channel()}


@app.delete("/channel", status_code=204)
def delete_channel():
    store.set_channel("")


@app.delete("/videos")
def delete_inactive(inactive_days: int = Query(ge=1, le=365)):
    removed = store.delete_inactive(inactive_days)
    logger.info("deleted videos inactive for %s days: %s", inactive_days, removed)
    return {"removed": removed}
