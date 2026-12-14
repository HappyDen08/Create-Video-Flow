"""The voiceover: each beat synthesized by Deepgram, trimmed, joined with pauses and levelled; subtitles timed to it."""

import json
import os
import re
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.plans import MAX_SECONDS, Caption, Script, Span, Timeline
from app.store import ApiError, Video, new_file

DEEPGRAM = "https://api.deepgram.com/v2/speak"
SAMPLE_RATE = 48000
LEAD = 0.2  # seconds before the first word
GAP = 0.3  # between beats
TAIL = 0.8  # after the last word
TRIM = "silenceremove=start_periods=1:start_threshold=-50dB"
MAX_CAPTION_CHARS = 22
MAX_CAPTION_WORDS = 4
FFMPEG_TIMEOUT = 300
PARALLEL = 4


def run(args: list[str]) -> bytes:
    try:
        result = subprocess.run(args, capture_output=True, timeout=FFMPEG_TIMEOUT, check=False)
    except subprocess.TimeoutExpired as e:
        raise ApiError(500, f"{args[0]} не завершився за {FFMPEG_TIMEOUT} с") from e
    if result.returncode != 0:
        raise ApiError(500, f"{args[0]}: {result.stderr.decode(errors='replace')[-500:]}")
    return result.stdout


def duration(path: Path) -> float:
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)])
    return float(out.decode().strip())


def speak(text: str, lang: str, voice: str) -> bytes:
    key = os.environ.get("DEEPGRAM_API_KEY")
    if not key:
        raise ApiError(409, "озвучка не налаштована: у .env немає DEEPGRAM_API_KEY")
    query = urllib.parse.urlencode({
        "model": f"flux-{voice}-{lang}", "encoding": "linear16", "container": "wav",
        "sample_rate": SAMPLE_RATE, "mip_opt_out": "true",
    })
    request = urllib.request.Request(
        f"{DEEPGRAM}?{query}", json.dumps({"text": text}).encode(),
        {"Authorization": "Token " + key, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            return response.read()
    except urllib.error.HTTPError as e:
        raise ApiError(502, f"Deepgram відповів {e.code}: {e.read()[:300].decode(errors='replace')}") from e
    except urllib.error.URLError as e:
        raise ApiError(502, f"Deepgram недоступний: {e.reason}") from e


def trimmed(raw: bytes, path: Path) -> float:
    """The beat without the silence Deepgram leaves around it, as mono wav; its length."""
    src = path.with_suffix(".raw.wav")
    src.write_bytes(raw)
    run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-af", f"{TRIM},areverse,{TRIM},areverse",
         "-ac", "1", "-ar", str(SAMPLE_RATE), str(path)])
    return duration(path)


def silence(path: Path, seconds: float) -> None:
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"anullsrc=r={SAMPLE_RATE}:cl=mono",
         "-t", f"{seconds:.3f}", str(path)])


def chunks(text: str) -> list[str]:
    """Subtitle lines: a few words each, broken after punctuation."""
    lines, line = [], []
    for word in text.split():
        candidate = " ".join([*line, word])
        if line and (len(candidate) > MAX_CAPTION_CHARS or len(line) >= MAX_CAPTION_WORDS):
            # a one- or two-letter word ("і", "в", "to") belongs with the word after it
            carry = [line.pop()] if len(line) > 1 and len(line[-1]) <= 2 else []
            lines.append(" ".join(line))
            line = carry
        line.append(word)
        if re.search(r"[.!?,;:—]$", word):
            lines.append(" ".join(line))
            line = []
    if line:
        lines.append(" ".join(line))
    return lines


def captions(text: str, span: Span) -> list[Caption]:
    """Without word timings from Deepgram, each line gets a share of the beat in proportion to its length."""
    lines = chunks(text)
    total = sum(len(line) for line in lines)
    result, at = [], span.start
    for line in lines:
        end = at + (span.end - span.start) * len(line) / total
        result.append(Caption(text=line, start=round(at, 3), end=round(end, 3)))
        at = end
    return result


def build(video: Video, script: Script) -> Timeline:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        with ThreadPoolExecutor(PARALLEL) as pool:
            raws = list(pool.map(lambda b: speak(b.voice, video.lang, video.voice), script.beats))
        lengths = [trimmed(raw, work / f"{i:02d}.wav") for i, raw in enumerate(raws)]
        silence(work / "lead.wav", LEAD)
        silence(work / "gap.wav", GAP)
        silence(work / "tail.wav", TAIL)
        parts, spans, at = ["lead.wav"], [], LEAD
        for i, length in enumerate(lengths):
            if i:
                parts.append("gap.wav")
                at += GAP
            parts.append(f"{i:02d}.wav")
            spans.append(Span(start=round(at, 3), end=round(at + length, 3)))
            at += length
        parts.append("tail.wav")
        total = at + TAIL
        if total > MAX_SECONDS:
            raise ApiError(422, f"озвучка вийшла {total:.0f} с, а Short має бути до {MAX_SECONDS} с: скороти сценарій")
        (work / "list.txt").write_text("".join(f"file '{p}'\n" for p in parts))
        audio = new_file(video, "voice", "m4a")
        run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(work / "list.txt"),
             "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", str(SAMPLE_RATE), "-c:a", "aac", "-b:a", "192k",
             str(audio)])
    lines = [c for beat, span in zip(script.beats, spans, strict=True) for c in captions(beat.voice, span)]
    return Timeline(audio=audio.name, total=round(total, 3), beats=spans, captions=lines)
