"""Requests to Claude for the script, the scenes and the metadata, and the parsing of its answers.

n8n sends the request with its Anthropic credential; the renderer builds it and checks the answer."""

import json
import os
from pathlib import Path
from typing import Literal

from app import plans
from app.plans import LANGUAGES
from app.store import ApiError, Video, channel

Kind = Literal["script", "scenes", "meta"]
Mode = Literal["new", "variant", "edit"]
PROMPTS = Path("/data/prompts")
MAX_TOKENS = 16000

STRING = {"type": "string"}


def array(items: dict) -> dict:
    return {"type": "array", "items": items}


def strict(properties: dict) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


SCHEMAS = {
    "script": strict({"beats": array(strict({"voice": STRING, "screen": STRING}))}),
    "scenes": strict({
        "palette": {"type": "string", "enum": list(plans.PALETTES)},
        "scenes": array(strict({
            "type": {"type": "string", "enum": list(plans.SCENE_TYPES)},
            "background": {"type": "string", "enum": list(plans.BACKGROUNDS)},
            "transition": {"type": "string", "enum": list(plans.TRANSITIONS)},
            "direction": {"type": "string", "enum": list(plans.DIRECTIONS)},
            "kicker": STRING, "title": STRING, "value": STRING, "label": STRING,
            "items": array(STRING), "left": STRING, "right": STRING, "emoji": STRING,
            "bars": array(strict({"label": STRING, "value": {"type": "number"}})),
        })),
    }),
    "meta": strict({"title": STRING, "description": STRING, "tags": array(STRING), "thumbnail_text": STRING}),
}
FIELD_NAMES = {"title": "title", "description": "description", "tags": "tags", "thumbnail": "thumbnail_text"}


def system(kind: Kind) -> str:
    text = (PROMPTS / f"{kind}_system.txt").read_text()
    owner = channel()
    if owner:
        text += (
            "\n\nInstructions from the channel owner. Follow them over the guidance above, except the hard limits. "
            "They may be written in any language; that alone does not change the language of the video.\n" + owner
        )
    return text


def beats_text(video: Video) -> str:
    lines = []
    for i, beat in enumerate(video.script.beats):
        timing = ""
        if video.timeline:
            span = video.timeline.beats[i]
            timing = f" ({span.start:.1f}-{span.end:.1f} s, {span.end - span.start:.1f} s)"
        lines.append(f"{i + 1}.{timing} voice: {beat.voice}\n   on screen: {beat.screen}")
    return "\n".join(lines)


def context(kind: Kind, video: Video) -> str:
    text = f"Topic and direction from the owner:\n{video.topic}\n\nLanguage of the video: {LANGUAGES[video.lang]}."
    if kind == "scenes":
        text += "\n\nThe script, with the exact time each beat is spoken:\n" + beats_text(video)
    elif kind == "meta":
        text += "\n\nThe script of the Short:\n" + beats_text(video)
    return text


def current(kind: Kind, video: Video) -> str:
    value = {"script": video.script, "scenes": video.scenes, "meta": video.meta}[kind]
    if value is None:
        raise ApiError(409, f"у відео {video.id} ще немає цього кроку, щоб його змінювати")
    return value.model_dump_json()


def ask(kind: Kind, video: Video, mode: Mode, instruction: str | None, field: str | None) -> str:
    if mode == "variant":
        return (
            f"\n\nThe owner turned down this version and wants a clearly different one, not a small rewording:\n"
            f"{current(kind, video)}"
        )
    if mode == "edit":
        only = f" Change only the {FIELD_NAMES[field]}; return every other field exactly as it is." if field else ""
        return (
            f"\n\nThe current version:\n{current(kind, video)}\n\nChanges the owner asks for. Apply exactly these "
            f"and keep everything else.{only}\n{instruction}"
        )
    return ""


def answer_text(response: dict) -> str:
    """The text of a Messages API response, or why there is none."""
    if response.get("type") == "error" or "error" in response:
        error = response.get("error") or {}
        message = error.get("message") if isinstance(error, dict) else str(error)
        raise ValueError(f"Claude API error: {message or json.dumps(response)[:300]}")
    if response.get("stop_reason") == "refusal":
        raise ValueError("the model refused the request")
    if response.get("stop_reason") == "max_tokens":
        raise ValueError("the answer was cut off at the token limit")
    texts = [b.get("text", "") for b in response.get("content") or [] if b.get("type") == "text"]
    if not texts:
        raise ValueError(f"the answer has no text (stop reason: {response.get('stop_reason')})")
    return texts[-1]


def request(kind: Kind, video: Video, mode: Mode, instruction: str | None, field: str | None,
            rejected: dict | None) -> dict:
    if not video.lang:
        raise ApiError(409, f"для відео {video.id} ще не обрано мову й голос")
    text = context(kind, video) + ask(kind, video, mode, instruction, field)
    if rejected:
        try:
            previous = answer_text(rejected["response"])
        except ValueError as e:
            previous = f"(no answer: {e})"
        text += (
            f"\n\nYour previous answer was:\n{previous}\n\nIt was rejected: {str(rejected['error'])[:1500]}\n"
            "Return a corrected answer."
        )
    return {
        "model": os.environ["ANTHROPIC_MODEL"],
        "max_tokens": MAX_TOKENS,
        "thinking": {"type": "adaptive"},
        "system": system(kind),
        "output_config": {"effort": "high", "format": {"type": "json_schema", "schema": SCHEMAS[kind]}},
        "messages": [{"role": "user", "content": [{"type": "text", "text": text}]}],
    }


def parse(response: dict) -> dict:
    """The JSON the model answered with; a ValueError says what is wrong, for the owner or for the fix."""
    text = answer_text(response)
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"the answer is not valid JSON: {e}") from e
