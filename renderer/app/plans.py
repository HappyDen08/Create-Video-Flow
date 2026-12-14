"""What the model plans (script, scenes, metadata) and what the renderer measures (timeline), with their limits."""

import re
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, model_validator

Lang = Literal["uk", "ru", "en"]
LANGUAGES = {"uk": "Ukrainian", "ru": "Russian", "en": "English"}
# Deepgram Flux voices; the first is the default, "Інший голос" switches to the next
VOICES = {"uk": ("denys", "solomiya"), "ru": ("andrei", "natalia"), "en": ("jordan", "sienna")}
VOICE_LABELS = {
    "denys": "Денис", "solomiya": "Соломія", "andrei": "Андрій", "natalia": "Наталя",
    "jordan": "Jordan", "sienna": "Sienna",
}
MAX_SECONDS = 180  # a Short
MAX_SCRIPT_CHARS = 2400

SCENE_TYPES = ("title", "number", "list", "compare", "quote", "icon", "chart")
PALETTES = ("midnight", "sunset", "ocean", "forest", "candy", "mono")
BACKGROUNDS = ("gradient", "grid", "dots", "rays")
TRANSITIONS = ("cut", "fade", "slide", "zoom", "wipe")
DIRECTIONS = ("left", "right", "up", "down")


def no_angle_brackets(value: str) -> str:
    if "<" in value or ">" in value:
        raise ValueError("YouTube does not allow < or >")
    return value


class Beat(BaseModel):
    voice: str = Field(min_length=1, max_length=400)
    screen: str = Field(min_length=1, max_length=200)


class Script(BaseModel):
    beats: list[Beat] = Field(min_length=3, max_length=20)

    @model_validator(mode="after")
    def fits_a_short(self):
        chars = sum(len(b.voice) for b in self.beats)
        if chars > MAX_SCRIPT_CHARS:
            raise ValueError(f"the voiceover has {chars} characters, at most {MAX_SCRIPT_CHARS} fit in a Short")
        return self


def check_script(script: Script, lang: Lang) -> None:
    # Deepgram reads Ukrainian numbers as written, so they must already be words
    if lang == "uk":
        with_digits = [i + 1 for i, b in enumerate(script.beats) if re.search(r"\d", b.voice)]
        if with_digits:
            raise ValueError(f"beats {with_digits} have digits in the voice text; write every number in words")


class Span(BaseModel):
    start: float
    end: float


class Caption(Span):
    text: str


class Timeline(BaseModel):
    audio: str
    total: float
    beats: list[Span]
    captions: list[Caption]


class Bar(BaseModel):
    label: str = Field(min_length=1, max_length=14)
    value: float = Field(ge=0, le=1e12)


class Scene(BaseModel):
    type: Literal[SCENE_TYPES]
    background: Literal[BACKGROUNDS]
    transition: Literal[TRANSITIONS]
    direction: Literal[DIRECTIONS]
    kicker: str = Field(max_length=32)
    title: str = Field(max_length=90)
    value: str = Field(max_length=10)
    label: str = Field(max_length=40)
    items: list[Annotated[str, Field(min_length=1, max_length=32)]] = Field(max_length=4)
    left: str = Field(max_length=24)
    right: str = Field(max_length=24)
    emoji: str = Field(max_length=8)
    bars: list[Bar] = Field(max_length=5)

    @model_validator(mode="after")
    def has_what_its_type_shows(self):
        missing = [name for name in REQUIRED[self.type] if not getattr(self, name)]
        if missing:
            raise ValueError(f"a {self.type} scene needs {', '.join(missing)}")
        if self.type in ("title", "icon") and len(self.title) > 48:
            raise ValueError(f"the title of a {self.type} scene has more than 48 characters")
        if self.type == "list" and len(self.items) < 2:
            raise ValueError("a list scene needs 2 to 4 items")
        if self.type == "chart" and len(self.bars) < 2:
            raise ValueError("a chart scene needs 2 to 5 bars")
        if self.emoji and re.search(r"[\w\s]", self.emoji):
            raise ValueError("emoji must be one emoji, without letters, digits or spaces")
        return self


REQUIRED = {
    "title": ("title",),
    "number": ("value", "label"),
    "list": ("title", "items"),
    "compare": ("left", "right"),
    "quote": ("title",),
    "icon": ("emoji", "title"),
    "chart": ("title", "bars"),
}


class Scenes(BaseModel):
    palette: Literal[PALETTES]
    scenes: list[Scene]


def check_scenes(scenes: Scenes, beats: int) -> None:
    if len(scenes.scenes) != beats:
        raise ValueError(f"there are {len(scenes.scenes)} scenes for {beats} beats; give exactly one scene per beat")


def tags_length(tags: list[str]) -> int:
    """As YouTube counts it: the commas between tags count, and a tag with a space counts as if quoted."""
    return sum(len(t) + (2 if " " in t else 0) for t in tags) + max(len(tags) - 1, 0)


def clean_tag(tag: str) -> str:
    return tag.strip().lstrip("#").strip()


class Meta(BaseModel):
    title: Annotated[str, AfterValidator(no_angle_brackets)] = Field(min_length=1, max_length=100)
    description: Annotated[str, AfterValidator(no_angle_brackets)] = Field(min_length=1, max_length=5000)
    # YouTube drops one-character tags and tags over 100 characters without an error
    tags: list[Annotated[str, Field(min_length=2, max_length=100)]] = Field(max_length=15)
    thumbnail_text: str = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def within_youtube_limits(self):
        if tags_length(self.tags) > 500:
            raise ValueError(f"the tags take {tags_length(self.tags)} characters as YouTube counts them, at most 500")
        if len(self.thumbnail_text.split()) > 3:
            raise ValueError("the cover text has more than 3 words")
        return self


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) > 2}


def lint(meta: Meta) -> list[str]:
    """Advice on the title and cover, after the title linter of youtube-agent-skill (MIT, Jake Schincariol)."""
    notes = []
    if len(meta.title) > 60:
        notes.append(f"назва {len(meta.title)} символів: пошук на компʼютері обріже її після ~60")
    elif len(meta.title) > 40:
        notes.append(f"назва {len(meta.title)} символів: мобільна стрічка покаже лише ~40")
    caps = [w for w in meta.title.split() if len(w) > 2 and w.isupper()]
    if len(caps) > 2:
        notes.append(f"{len(caps)} слів великими літерами: більше двох виглядає як спам")
    shared = words(meta.title) & words(meta.thumbnail_text)
    if shared:
        notes.append("обкладинка повторює назву (" + ", ".join(sorted(shared)) + "): краще, щоб вона казала інше")
    return notes
