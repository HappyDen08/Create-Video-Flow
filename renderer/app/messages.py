"""What the bot says at each step, with its buttons, in the form the Bot API takes them."""

from html import escape

from app.plans import LANGUAGES, VOICE_LABELS, VOICES, lint
from app.store import Video

MAX_TEXT = 4000  # Telegram allows 4096
MAX_DESCRIPTION_SHOWN = 1500
LANG_LABELS = {"uk": "УКР", "ru": "РУС", "en": "ENG"}


def button(text: str, data: str) -> dict:
    return {"text": text, "callback_data": data}


def message(text: str, *rows: list[dict]) -> dict:
    # cut between blocks, never inside an HTML tag or entity, which Telegram would reject
    if len(text) > MAX_TEXT:
        text = text[:text.rfind("\n\n", 0, MAX_TEXT - 2)] + "\n\n…"
    return {"text": text, "buttons": [list(row) for row in rows]}


def header(video: Video, step: str) -> str:
    return f"<b>Відео {video.id} · {step}</b>\n\n"


def choose_voice(video: Video) -> dict:
    rows = [
        [button(f"{LANG_LABELS[lang]} · {VOICE_LABELS[v]}", f"v:{video.id}-{lang}-{v}") for v in voices]
        for lang, voices in VOICES.items()
    ]
    return message(header(video, "мова і голос") + "Якою мовою й яким голосом озвучити?", *rows)


def script(video: Video) -> dict:
    lines = [f"{i + 1}. {escape(b.voice)}\n   <i>{escape(b.screen)}</i>" for i, b in enumerate(video.script.beats)]
    chars = sum(len(b.voice) for b in video.script.beats)
    return message(
        header(video, "сценарій") + "\n\n".join(lines) + f"\n\n{chars} символів, мова: {LANGUAGES[video.lang]}.",
        [button("Озвучити", f"sa:{video.id}")],
        [button("Правки", f"e:{video.id}-script"), button("Інший варіант", f"sr:{video.id}")],
    )


def voice(video: Video) -> tuple[dict, dict]:
    media = {"method": "sendAudio", "field": "audio", "path": f"/data/videos/{video.id}/{video.timeline.audio}",
             "caption": f"Відео {video.id}: озвучка, {VOICE_LABELS[video.voice]}"}
    return media, message(
        header(video, "озвучка") + f"Тривалість {video.timeline.total:.0f} с. Далі я підберу сцени й зроблю превʼю.",
        [button("Далі: превʼю", f"va:{video.id}")],
        [button("Правки тексту", f"e:{video.id}-script"), button("Інший голос", f"vo:{video.id}")],
    )


def preview(video: Video) -> tuple[dict, dict]:
    media = {"method": "sendVideo", "field": "video", "path": f"/data/videos/{video.id}/{video.preview}",
             "caption": f"Відео {video.id}: превʼю в половинній якості"}
    kinds = ", ".join(s.type for s in video.scenes.scenes)
    return media, message(
        header(video, "превʼю") + f"Сцени: {kinds}. Палітра: {video.scenes.palette}.\n"
        "Затвердиш — зроблю фінальний рендер і назву, опис, теги, обкладинку.",
        [button("Затвердити", f"pa:{video.id}")],
        [button("Правки", f"e:{video.id}-scenes"), button("Інший варіант", f"pr:{video.id}")],
    )


def final(video: Video) -> dict:
    return {"method": "sendVideo", "field": "video", "path": f"/data/videos/{video.id}/{video.final}",
            "caption": f"Відео {video.id}: фінальна версія"}


def package(video: Video) -> tuple[dict, dict]:
    meta = video.meta
    media = {"method": "sendPhoto", "field": "photo", "path": f"/data/videos/{video.id}/{video.thumbnail}",
             "caption": f"Відео {video.id}: обкладинка" + ("" if video.own_thumbnail else f" «{meta.thumbnail_text}»")}
    description = meta.description
    if len(description) > MAX_DESCRIPTION_SHOWN:
        description = description[:MAX_DESCRIPTION_SHOWN] + "… (на YouTube піде повністю)"
    notes = lint(meta) if not video.own_thumbnail else [n for n in lint(meta) if "обкладинка" not in n]
    text = (
        header(video, "публікація")
        + f"<b>Назва:</b> {escape(meta.title)}\n\n<b>Опис:</b>\n{escape(description)}\n\n"
        + f"<b>Теги:</b> {escape(', '.join(meta.tags)) or '—'}"
        + ("\n\n<b>Порада:</b>\n" + "\n".join("• " + escape(n) for n in notes) if notes else "")
    )
    v = video.id
    return media, message(
        text,
        [button("Опублікувати", f"p:{v}-public"), button("Unlisted", f"p:{v}-unlisted"),
         button("Запланувати", f"e:{v}-schedule")],
        [button("Назва: правки", f"e:{v}-title"), button("Назва: своя", f"e:{v}-own_title")],
        [button("Опис: правки", f"e:{v}-description"), button("Опис: свій", f"e:{v}-own_description")],
        [button("Теги: правки", f"e:{v}-tags"), button("Теги: свої", f"e:{v}-own_tags")],
        [button("Обкладинка: правки", f"e:{v}-thumbnail"), button("Обкладинка: своя", f"e:{v}-own_thumbnail")],
        [button("Інший варіант усього", f"mr:{v}")],
    )


def published(video: Video, privacy: str | None, scheduled: str | None, cover_problem: str | None) -> dict:
    """scheduled: the Kyiv time the owner gave, for a video that stays private until then."""
    when = f"стане публічним {scheduled} за Києвом" if scheduled else {"public": "публічне", "unlisted": "за посиланням"}[privacy]
    text = header(video, "опубліковано") + f"https://youtu.be/{video.youtube_id}\nДоступ: {when}."
    if cover_problem:
        text += f"\n\nОбкладинку не поставив: {escape(cover_problem)}. Її можна поставити вручну в YouTube Studio."
    return message(text)
