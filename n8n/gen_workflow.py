"""Writes the bot's n8n workflow: python3 n8n/gen_workflow.py n8n/workflow.json

The renderer keeps each video's state and writes the bot's texts and buttons; the workflow reads Telegram,
calls the renderer and Claude, and sends what the renderer answers."""

import json
import sys
import uuid

TG = {"telegramApi": {"id": "shortsTelegram001", "name": "Telegram local"}}
AN = {"anthropicApi": {"id": "shortsAnthropic01", "name": "Anthropic"}}
R = "http://renderer:8000"
TG_PROXY = "http://tg-proxy:8080/"
P = "$('Parse').first().json"
ESC = ".replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')"
# what the renderer answers on success always has one of these; an error has detail instead
FAILED = "!($json.message || $json.media || $json.id)"
PROBLEM = "String($json.detail ?? JSON.stringify($json)).slice(0, 800)"
ACTIONS = ["say", "topic", "narrator", "ai", "voice", "final", "own", "cover", "publish", "ask", "channel",
           "setchannel", "clearchannel", "ignore"]
# the bot keeps no state in Telegram: a reply to a message that starts "Відео N · <label>." is that edit
ASKS = {
    "script": ("правки сценарію", "Відповідай на це повідомлення: що змінити в сценарії."),
    "scenes": ("правки анімації", "Відповідай на це повідомлення: що змінити в кадрах — героїв, місце дії, рухи, написи."),
    "title": ("правки назви", "Відповідай на це повідомлення: якою має бути назва."),
    "description": ("правки опису", "Відповідай на це повідомлення: що змінити в описі."),
    "tags": ("правки тегів", "Відповідай на це повідомлення: які теги додати чи прибрати."),
    "thumbnail": ("правки обкладинки", "Відповідай на це повідомлення: який текст має бути на обкладинці."),
    "own_title": ("своя назва", "Відповідай на це повідомлення своєю назвою, до 100 символів."),
    "own_description": ("свій опис", "Відповідай на це повідомлення своїм описом."),
    "own_tags": ("свої теги", "Відповідай на це повідомлення тегами через кому."),
    "own_thumbnail": ("своя обкладинка", "Відповідай на це повідомлення картинкою, краще вертикальною 1080×1920."),
    "schedule": ("час публікації", ("Відповідай на це повідомлення датою й часом за Києвом, наприклад "
                                    "2026-12-20 18:00. До того часу відео буде приватним.")),
}
CHANNEL_REQUEST = "Інструкції каналу."
CHANNEL_ASK = (CHANNEL_REQUEST + " Відповідай на це повідомлення інструкціями для всіх відео: тема каналу, "
               "аудиторія, тон, що робити завжди і чого ніколи. Можна будь-якою мовою.")
HELP = ("Напиши тему й напрям відео одним повідомленням. Я напишу сценарій, озвучу, змонтую й підготую назву, опис, "
        "теги та обкладинку для YouTube. На кожному кроці можна внести правки.\n\n"
        "/channel — інструкції для всіх відео: стиль, тон, аудиторія.")
NOT_A_TOPIC = ("Щоб внести правки, натисни кнопку під потрібним повідомленням. "
               "Нову тему надсилай окремим повідомленням, не відповіддю.")
INACTIVE_DAYS = 7

nodes, connections = [], {}


def node(name, type_, version, params, pos, creds=None, **extra):
    n = {
        "id": str(uuid.uuid5(uuid.NAMESPACE_URL, "shorts/" + name)),
        "name": name,
        "type": "n8n-nodes-base." + type_,
        "typeVersion": version,
        "position": pos,
        "parameters": params,
    }
    if creds:
        n["credentials"] = creds
    n.update(extra)
    nodes.append(n)
    return name


def link(src, dst, output=0):
    outs = connections.setdefault(src, {"main": []})["main"]
    while len(outs) <= output:
        outs.append([])
    outs[output].append({"node": dst, "type": "main", "index": 0})


def http(name, method, url, pos, body=None, timeout=None, never_error=False, **extra):
    params = {"method": method, "url": "=" + url, "options": {}}
    if body:
        params.update(sendBody=True, specifyBody="json", jsonBody="={{ JSON.stringify(" + body + ") }}")
    if timeout:
        params["options"]["timeout"] = timeout
    if never_error:
        params["options"]["response"] = {"response": {"neverError": True}}
    return node(name, "httpRequest", 4.2, params, pos, **extra)


def renderer(name, method, path, pos, body=None, timeout=None):
    """Its own errors come back as {detail}, for the next node to show; not reaching it goes to Send Failed."""
    http(name, method, R + path, pos, body=body, timeout=timeout, never_error=True, onError="continueErrorOutput")
    link(name, "Send Failed", 1)
    return name


def claude(name, pos):
    """Sends the request the renderer built; an API error comes back as the body, for the renderer to explain."""
    node(name, "httpRequest", 4.2, {
        "method": "POST",
        "url": "https://api.anthropic.com/v1/messages",
        "authentication": "predefinedCredentialType",
        "nodeCredentialType": "anthropicApi",
        "sendHeaders": True,
        "headerParameters": {"parameters": [{"name": "anthropic-version", "value": "2023-06-01"}]},
        "sendBody": True,
        "specifyBody": "json",
        "jsonBody": "={{ JSON.stringify($json) }}",
        # the animation is a long answer: tens of thousands of tokens
        "options": {"timeout": 1800000, "response": {"response": {"neverError": True}}},
    }, pos, AN, onError="continueErrorOutput")
    link(name, "Send Failed", 1)
    return name


def switch(name, expr, outputs, pos):
    return node(name, "switch", 3.2, {"mode": "expression", "numberOutputs": outputs, "output": "={{ " + expr + " }}"}, pos)


def proxy(name, method, body, pos, **extra):
    """A Bot API call through tg-proxy: n8n's Telegram node cannot send a keyboard that changes from message to message."""
    return http(name, "POST", TG_PROXY + method, pos, body=body, **extra)


PARSE = r"""
const ASKS = __ASKS__;
const LABELS = Object.fromEntries(Object.entries(ASKS).map(([target, [label]]) => [label, target]));
const META_FIELDS = ['title', 'description', 'tags', 'thumbnail'];
const u = $json;
const out = { kind: 'ignore' };
const set = (fields) => Object.assign(out, fields);
const ai = (kind, mode, notice, instruction = null, field = null) =>
  set({ kind: 'ai', ai: { kind, mode, instruction, field }, notice });
if (u.callback_query) {
  const q = u.callback_query;
  out.query_id = q.id;
  out.chat_id = q.message?.chat?.id;
  const [, action, id, a, b] = /^([a-z]{1,2}):(\d{1,9})(?:-([a-z_]{1,20}))?(?:-([a-z]{1,20}))?$/.exec(q.data ?? '') ?? [];
  out.video_id = Number(id);
  if (!out.chat_id) out.kind = 'ignore';
  else if (q.data === 'c:edit') set({ kind: 'ask', prompt: '__CHANNEL_ASK__' });
  else if (q.data === 'c:clear') out.kind = 'clearchannel';
  else if (action === 'v' && ['uk', 'ru', 'en'].includes(a) && b) {
    set({ kind: 'narrator', lang: a, voice: b, notice: 'Пишу сценарій.' });
    out.ai = { kind: 'script', mode: 'new', instruction: null, field: null };
  }
  else if (action === 'sa' || action === 'vo') set({ kind: 'voice', next: action === 'vo', notice: 'Озвучую.' });
  else if (action === 'sr') ai('script', 'variant', 'Пишу інший варіант.');
  else if (action === 'va' || action === 'pr') {
    ai('scenes', action === 'va' ? 'new' : 'variant', 'Малюю анімацію й рендерю превʼю: до пів години.');
  }
  else if (action === 'pa') {
    set({ kind: 'final', notice: 'Рендерю фінальну версію: кілька хвилин.' });
    out.ai = { kind: 'meta', mode: 'new', instruction: null, field: null };
  }
  else if (action === 'mr') ai('meta', 'variant', 'Пишу інший варіант.');
  else if (action === 'p' && ['public', 'unlisted'].includes(a)) set({ kind: 'publish', privacy: a, notice: 'Завантажую на YouTube.' });
  else if (action === 'e' && ASKS[a]) set({ kind: 'ask', prompt: `Відео ${id} · ${ASKS[a][0]}. ${ASKS[a][1]}` });
} else if (u.message) {
  const msg = u.message;
  out.chat_id = msg.chat.id;
  const text = (msg.text ?? '').trim();
  const command = text.split('@')[0];
  const reply = msg.reply_to_message?.from?.is_bot ? (msg.reply_to_message.text ?? '') : null;
  const asked = /^Відео (\d{1,9}) · ([^.\n]{1,40})\./.exec(reply ?? '');
  const target = asked ? LABELS[asked[2]] : null;
  if (asked) out.video_id = Number(asked[1]);
  const image = msg.photo?.at(-1)?.file_id
    ?? (/^image\//.test(msg.document?.mime_type ?? '') ? msg.document.file_id : null);
  if (command === '/start' || command === '/help') set({ kind: 'say', text: '__HELP__' });
  else if (command === '/channel') out.kind = 'channel';
  else if (reply?.startsWith('__CHANNEL_REQUEST__')) {
    set(text ? { kind: 'setchannel', text } : { kind: 'say', text: 'Потрібен текст інструкцій.' });
  }
  else if (target === 'own_thumbnail') {
    set(image ? { kind: 'cover', file_id: image } : { kind: 'say', text: 'Надішли картинку у відповідь на те повідомлення.' });
  }
  else if (target && !text) set({ kind: 'say', text: 'Потрібна текстова відповідь.' });
  else if (target === 'schedule') set({ kind: 'publish', publish_at: text });
  else if (target?.startsWith('own_')) set({ kind: 'own', field: target.slice(4), value: text });
  else if (target) {
    const meta = META_FIELDS.includes(target);
    ai(meta ? 'meta' : target, 'edit', '', text, meta ? target : null);
  }
  else if (reply !== null) set({ kind: 'say', text: '__NOT_A_TOPIC__' });
  else if (text && !text.startsWith('/')) set({ kind: 'topic', text });
}
return { json: out };
""".strip().replace("__ASKS__", json.dumps(ASKS, ensure_ascii=False)) \
    .replace("__CHANNEL_ASK__", CHANNEL_ASK).replace("__CHANNEL_REQUEST__", CHANNEL_REQUEST) \
    .replace("__HELP__", HELP.replace("\n", "\\n")).replace("__NOT_A_TOPIC__", NOT_A_TOPIC)

ALLOWED = (
    "'__ALLOWED_TG_USER_IDS__'.split(',').includes("
    "String($json.message?.from?.id ?? $json.callback_query?.from?.id))"
)

# --- entry
node("Telegram Trigger", "telegramTrigger", 1.5,
     {"updates": ["message", "callback_query"], "additionalFields": {"userIds": "__ALLOWED_TG_USER_IDS__"}},
     [0, 600], TG, webhookId="7c0e2b1a-4d5f-4b8e-9a61-3e2f9c8d1b47")
node("Allowed", "if", 2.2, {
    "conditions": {
        "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "strict", "version": 2},
        "conditions": [{
            "id": "0d6a3c2e-5b41-4f7a-8e19-6c2b7d4a9f30",
            "leftValue": "={{ " + ALLOWED + " }}",
            "rightValue": "",
            "operator": {"type": "boolean", "operation": "true", "singleValue": True},
        }],
        "combinator": "and",
    },
    "options": {},
}, [220, 600])
node("Parse", "code", 2, {"mode": "runOnceForEachItem", "jsCode": PARSE}, [440, 600])
# above Route, so the button stops spinning before the long work starts
switch("Has Query", "$json.query_id ? 0 : 1", 2, [660, 400])
# a query older than a few minutes cannot be answered; the action itself still runs
proxy("Answer Callback", "answerCallbackQuery", "{ callback_query_id: $json.query_id, text: $json.notice ?? '' }",
      [880, 400], onError="continueRegularOutput")
switch("Route", str(ACTIONS) + ".indexOf($json.kind)", len(ACTIONS), [660, 700])
link("Telegram Trigger", "Allowed")
link("Allowed", "Parse")
link("Parse", "Has Query")
link("Parse", "Route")
link("Has Query", "Answer Callback")

# --- what the renderer answers: a voiceover, a video or a cover, then the message with its buttons
proxy("Send Failed", "sendMessage",
      "{ chat_id: " + P + ".chat_id, parse_mode: 'HTML', "
      "text: ('Помилка: ' + String($json.error?.message ?? 'невідома помилка').slice(0, 500))" + ESC + " }",
      [3300, 1500])
node("Result", "noOp", 1, {}, [2860, 700])
switch("Reply", FAILED + " ? 0 : $json.media ? 1 : 2", 3, [3080, 700])
proxy("Send Problem", "sendMessage",
      "{ chat_id: " + P + ".chat_id, parse_mode: 'HTML', text: ('Не вийшло: ' + " + PROBLEM + ")" + ESC + " }",
      [3300, 540])
# the local Bot API server reads the file from the shared folder
http("Send Media", "POST", TG_PROXY + "{{ $json.media.method }}", [3300, 700],
     body="{ chat_id: " + P + ".chat_id, [$json.media.field]: 'file://' + $json.media.path, caption: $json.media.caption }",
     timeout=600000)
MESSAGE = "$('Result').first().json.message"
proxy("Send Message", "sendMessage",
      "{ chat_id: " + P + ".chat_id, text: " + MESSAGE + ".text, parse_mode: 'HTML', "
      "...(" + MESSAGE + ".buttons.length ? { reply_markup: { inline_keyboard: " + MESSAGE + ".buttons } } : {}) }",
      [3520, 780])
link("Result", "Reply")
link("Reply", "Send Problem", 0)
link("Reply", "Send Media", 1)
link("Send Media", "Send Message")
link("Reply", "Send Message", 2)

# --- /start, and replies the bot cannot use
proxy("Send Text", "sendMessage", "{ chat_id: $json.chat_id, text: $json.text }", [900, 0])
link("Route", "Send Text", ACTIONS.index("say"))

# --- any other text: a new video on that topic; its first step is the language and the voice
renderer("Create Video", "POST", "/videos", [900, 160], body="{ chat_id: $json.chat_id, topic: $json.text }")
link("Route", "Create Video", ACTIONS.index("topic"))
link("Create Video", "Result")

# --- v:<id>-<lang>-<voice>: then the script
renderer("Set Narrator", "PUT", "/videos/{{ $json.video_id }}/narrator", [900, 320],
         body="{ lang: $json.lang, voice: $json.voice }")
switch("Narrator Set", FAILED + " ? 1 : 0", 2, [1120, 320])
link("Route", "Set Narrator", ACTIONS.index("narrator"))
link("Set Narrator", "Narrator Set")
link("Narrator Set", "Build", 0)
link("Narrator Set", "Result", 1)

# --- a script, an animation or metadata from Claude: new, another variant, or the owner's edits.
# An answer the renderer rejects goes back to Claude once, with the reason.
AI = P + ".ai"
ASK_BODY = "{ mode: " + AI + ".mode, instruction: " + AI + ".instruction, field: " + AI + ".field"
REQUEST_PATH = "/videos/{{ " + P + ".video_id }}/requests/{{ " + AI + ".kind }}"
SAVE_PATH = "/videos/{{ " + P + ".video_id }}/{{ " + AI + ".kind }}"
renderer("Build", "POST", REQUEST_PATH, [1340, 700], body=ASK_BODY + " }")
switch("Built", "$json.model ? 0 : 1", 2, [1560, 700])
claude("Claude", [1780, 620])
# saving an animation draws a frame of every beat first
renderer("Save", "PUT", SAVE_PATH, [2000, 620], body="{ response: $json, field: " + AI + ".field }", timeout=600000)
switch("Saved", FAILED + " ? 1 : 0", 2, [2220, 620])
renderer("Build Fix", "POST", REQUEST_PATH, [1340, 900],
         body=ASK_BODY + ", rejected: { response: $('Claude').first().json, error: $json.detail ?? $json } }")
switch("Built Fix", "$json.model ? 0 : 1", 2, [1560, 900])
claude("Claude Fix", [1780, 900])
renderer("Save Fix", "PUT", SAVE_PATH, [2000, 900], body="{ response: $json, field: " + AI + ".field }", timeout=600000)
# an animation is shown as a preview
switch("After AI", "!(" + FAILED + ") && " + AI + ".kind === 'scenes' ? 0 : 1", 2, [2440, 700])
renderer("Render Preview", "POST", "/videos/{{ " + P + ".video_id }}/render", [2660, 620],
         body="{ quality: 'preview' }", timeout=1800000)
link("Route", "Build", ACTIONS.index("ai"))
link("Build", "Built")
link("Built", "Claude", 0)
link("Built", "Result", 1)
link("Claude", "Save")
link("Save", "Saved")
link("Saved", "After AI", 0)
link("Saved", "Build Fix", 1)
link("Build Fix", "Built Fix")
link("Built Fix", "Claude Fix", 0)
link("Built Fix", "Result", 1)
link("Claude Fix", "Save Fix")
link("Save Fix", "After AI")
link("After AI", "Render Preview", 0)
link("After AI", "Result", 1)
link("Render Preview", "Result")

# --- sa:<id> voice the script; vo:<id> the other voice of the language
renderer("Make Voice", "POST", "/videos/{{ $json.video_id }}/voice", [900, 1100], body="{ next: $json.next }",
         timeout=600000)
link("Route", "Make Voice", ACTIONS.index("voice"))
link("Make Voice", "Result")

# --- pa:<id>: the final video, then its title, description, tags and cover, written once
renderer("Render Final", "POST", "/videos/{{ $json.video_id }}/render", [900, 1260], body="{ quality: 'final' }",
         timeout=1800000)
switch("Rendered", FAILED + " ? 1 : 0", 2, [1120, 1260])
http("Send Final", "POST", TG_PROXY + "sendVideo", [1340, 1260],
     body="{ chat_id: " + P + ".chat_id, video: 'file://' + $json.media.path, caption: $json.media.caption }",
     timeout=600000)
switch("Has Meta", "$('Render Final').first().json.has_meta ? 0 : 1", 2, [1560, 1260])
renderer("Package", "POST", "/videos/{{ " + P + ".video_id }}/package", [1780, 1260])
link("Route", "Render Final", ACTIONS.index("final"))
link("Render Final", "Rendered")
link("Rendered", "Send Final", 0)
link("Rendered", "Result", 1)
link("Send Final", "Has Meta")
link("Has Meta", "Package", 0)
link("Has Meta", "Build", 1)
link("Package", "Result")

# --- the owner's own title, description or tags
renderer("Own Meta", "PUT", "/videos/{{ $json.video_id }}/meta/{{ $json.field }}", [900, 1420],
         body="{ value: $json.value }")
link("Route", "Own Meta", ACTIONS.index("own"))
link("Own Meta", "Result")

# --- the owner's own cover
node("Get File", "telegram", 1.2, {"resource": "file", "operation": "get", "fileId": "={{ $json.file_id }}",
                                   "download": False}, [900, 1580], TG, onError="continueErrorOutput")
renderer("Own Cover", "PUT", "/videos/{{ " + P + ".video_id }}/thumbnail", [1120, 1580],
         body="{ src: $json.result.file_path }")
link("Route", "Get File", ACTIONS.index("cover"))
link("Get File", "Own Cover")
link("Get File", "Send Failed", 1)
link("Own Cover", "Result")

# --- p:<id>-public|unlisted now, or at the time the owner wrote
renderer("Publish", "POST", "/videos/{{ $json.video_id }}/publish", [900, 1740],
         body="$json.publish_at ? { publish_at: $json.publish_at } : { privacy: $json.privacy }", timeout=1800000)
link("Route", "Publish", ACTIONS.index("publish"))
link("Publish", "Result")

# --- e:<id>-<what>: the owner answers this message with the edit
proxy("Send Ask", "sendMessage", "{ chat_id: $json.chat_id, text: $json.prompt, reply_markup: { force_reply: true } }",
      [900, 1900])
link("Route", "Send Ask", ACTIONS.index("ask"))

# --- /channel: instructions for every video
renderer("Get Channel", "GET", "/channel", [900, 2060])
proxy("Send Channel", "sendMessage",
      "{ chat_id: " + P + ".chat_id, text: 'Інструкції для всіх відео:\\n\\n' + ($json.text || 'поки немає'), "
      "reply_markup: { inline_keyboard: [[{ text: 'Змінити', callback_data: 'c:edit' }, "
      "{ text: 'Очистити', callback_data: 'c:clear' }]] } }", [1120, 2060])
link("Route", "Get Channel", ACTIONS.index("channel"))
link("Get Channel", "Send Channel")
renderer("Put Channel", "PUT", "/channel", [900, 2220], body="{ text: $json.text }")
proxy("Send Channel Saved", "sendMessage",
      "{ chat_id: " + P + ".chat_id, text: $json.detail ? 'Не збережено: ' + " + PROBLEM + " "
      ": 'Збережено. Нові сценарії, сцени й описи враховуватимуть ці інструкції.' }", [1120, 2220])
link("Route", "Put Channel", ACTIONS.index("setchannel"))
link("Put Channel", "Send Channel Saved")
renderer("Delete Channel", "DELETE", "/channel", [900, 2380])
proxy("Send Channel Cleared", "sendMessage", "{ chat_id: " + P + ".chat_id, text: 'Інструкції очищено.' }",
      [1120, 2380])
link("Route", "Delete Channel", ACTIONS.index("clearchannel"))
link("Delete Channel", "Send Channel Cleared")

# --- every night: videos nobody touched for a week go, with their files
node("Daily", "scheduleTrigger", 1.2, {"rule": {"interval": [{"triggerAtHour": 4}]}}, [0, 2600])
http("Delete Old Videos", "DELETE", R + f"/videos?inactive_days={INACTIVE_DAYS}", [220, 2600])
link("Daily", "Delete Old Videos")

workflow = [{
    "id": "shortsWorkflow001",
    "name": "Shorts Telegram",
    "active": False,
    "nodes": nodes,
    "connections": connections,
    "settings": {"executionOrder": "v1", "saveDataSuccessExecution": "none"},
}]
with open(sys.argv[1], "w") as f:
    json.dump(workflow, f, indent=2, ensure_ascii=False)
    f.write("\n")
print(len(nodes), "nodes")
