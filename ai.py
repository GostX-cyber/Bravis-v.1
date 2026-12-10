"""Bravis's brain. Two choices (Settings > AI):
  local   a free AI model running in Ollama on your PC (private, works offline)
  claude  Anthropic's Claude through your own API key (much better answers)"""
import json
import re
import urllib.error
import urllib.request
from datetime import datetime

from settings import S

OLLAMA = "http://localhost:11434"
CLAUDE_URL = "https://api.anthropic.com/v1/messages"
history = []


def using_claude():
    return S.get("brain") == "claude" and bool(str(S.get("anthropic_key") or "").strip())


def availability_error():
    """Explains why the configured AI backend cannot currently answer requests."""
    if S.get("brain") == "claude":
        if not str(S.get("anthropic_key") or "").strip():
            return "Claude is selected, but its API key is missing. Add it in Settings > AI."
        return ""
    try:
        with urllib.request.urlopen(OLLAMA + "/api/tags", timeout=2) as response:
            data = json.loads(response.read().decode())
    except Exception:
        return "Ollama isn't running. Start Ollama or install it, then try again."
    wanted = str(S.get("model") or "llama3.2").strip()
    installed = {
        str(item.get("name") or item.get("model") or "").strip()
        for item in data.get("models", [])
        if isinstance(item, dict)
    }
    if wanted not in installed and wanted + ":latest" not in installed:
        return f"Ollama is running, but '{wanted}' is not installed. Run: ollama pull {wanted}"
    return ""


def available():
    return not availability_error()


def warm_up():
    """Loads the local model into memory at startup so the first question isn't slow.
    Ollama otherwise unloads it after 5 idle minutes and reloading takes 5-20 seconds."""
    if using_claude():
        return
    try:
        body = {"model": S["model"], "keep_alive": "30m"}
        req = urllib.request.Request(OLLAMA + "/api/generate", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=120).read()
    except Exception:
        pass


def new_chat():
    history.clear()


def _ollama(messages, json_mode, timeout):
    body = {"model": S["model"], "messages": messages, "stream": False, "keep_alive": "30m",
            "options": {"temperature": 0.3}}
    if json_mode:
        body["format"] = "json"
    req = urllib.request.Request(OLLAMA + "/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())["message"]["content"]


def _claude(messages, json_mode, timeout):
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    if json_mode:
        system += "\n\nReply with one JSON object only: no markdown fences, no text before or after it."
    turns = [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] != "system"]
    body = {"model": S.get("claude_model") or "claude-haiku-5-5", "max_tokens": 4000,
            "system": system, "messages": turns, "temperature": 0.3}
    req = urllib.request.Request(CLAUDE_URL, data=json.dumps(body).encode(), headers={
        "Content-Type": "application/json", "x-api-key": str(S.get("anthropic_key", "")).strip(),
        "anthropic-version": "2023-06-01"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode())["error"]["message"]
        except Exception:
            msg = str(e)
        raise RuntimeError(f"Claude: {msg}") from None
    return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")


def _local_ready():
    """Fast check used to fall back to the installed offline model if cloud AI is unreachable."""
    try:
        with urllib.request.urlopen(OLLAMA + "/api/tags", timeout=1.2) as response:
            data = json.loads(response.read().decode())
        wanted = str(S.get("model") or "llama3.2").strip()
        installed = {str(m.get("name") or m.get("model") or "") for m in data.get("models", [])
                     if isinstance(m, dict)}
        return wanted in installed or wanted + ":latest" in installed
    except Exception:
        return False


def _chat(messages, json_mode=False, timeout=180):
    if not using_claude():
        return _ollama(messages, json_mode, timeout)
    try:
        return _claude(messages, json_mode, timeout)
    except Exception:
        # Cloud failure must not strand the user when a local model is installed.
        if _local_ready():
            return _ollama(messages, json_mode, min(timeout, 120))
        raise


def _json(text):
    """Parses the model's JSON, even if it wrapped it in fences or added a sentence around it."""
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(text).strip())
    try:
        return json.loads(t)
    except Exception:
        m = re.search(r"\{[\s\S]*\}", t)
        if m:
            return json.loads(m.group(0))
        raise


PLAN_PROMPT = """You control a Windows PC for the user. Turn their request into JSON
{"steps": [...]} using only these step types:
{"action":"open","target":"app name, website name or URL"}
{"action":"close","target":"app name, or this for the current window"}
{"action":"scroll","direction":"up|down|top|bottom","amount":1-10}
{"action":"click","text":"the words shown on the button or link to click"}
{"action":"type","text":"exact text to type"}
{"action":"keys","keys":"shortcut such as ctrl+t, enter, alt+tab, windows+d"}
{"action":"search","query":"Google search"}
{"action":"youtube","query":"YouTube search"}
{"action":"write","request":"what to write; Bravis drafts it and types it into the open app"}
{"action":"answer","question":"the user's question"}
{"action":"media","command":"playpause|next|previous"}
{"action":"volume","direction":"up|down|mute"}
{"action":"setvolume","percent":0-100}
{"action":"brightness","percent":0-100}
{"action":"timer","seconds":60,"label":"what the timer is for"}
{"action":"todo","text":"item to add to the user's to-do list"}
{"action":"page","name":"widgets|control|apps|clipboard|chat|menu"}  opens that page of Bravis's panel
{"action":"screenshot"}
{"action":"wait","seconds":2}
{"action":"autoscroll","direction":"up|down","speed":"slow|medium|fast"}  keeps scrolling until told to stop
{"action":"stopscroll"}
{"action":"playnth","n":2}  clicks the Nth video or result on the page
{"action":"where"}  says which app or website the user is on
{"action":"eyes","style":"round|pixel|happy|visor|bars|demonic|godly|cross|heart|star|diamond|cat"}
{"action":"customize"}  opens the look customizer
If the request is a question, or chat that is not an action on the PC, reply with one
answer step. Use several steps for requests with several parts (up to 20). Prefer available
PC actions over refusing a request. If an operation is unsupported or unsafe, do not invent
a tool: return an answer step explaining the limitation and a safe alternative. Never claim
an action succeeded unless the tool result confirms it. Reply with JSON only."""


def plan(text, context="", buttons=None):
    system = PLAN_PROMPT + (f"\nThe user is currently in: {context}." if context else "")
    if buttons:
        system += "\nButtons and links visible in that window: " + "; ".join(buttons[:40]) + "."
    data = _json(_chat([{"role": "system", "content": system},
                        {"role": "user", "content": text}], json_mode=True, timeout=90))
    if isinstance(data, dict) and isinstance(data.get("steps"), list):
        return [s for s in data["steps"] if isinstance(s, dict)][:20]
    if isinstance(data, dict) and "action" in data:
        return [data]
    return []


ANSWER_PROMPT = """You are Bravis, a friendly assistant on the user's Windows PC.
Today is {now}. Answer as JSON with these keys:
"title": a short title,
"summary": the direct answer in 1-2 sentences,
"sections": 0-4 items like {{"heading": "...", "text": "..."}} that explain more,
"code": {{"language": "...", "content": "..."}} when code helps or was asked for, otherwise null,
"diagram": a picture that explains the idea, or null if a picture wouldn't help. Shape:
   {{"type": "flow|cycle|mindmap|timeline|stack|compare|chart", "title": "...",
     "nodes": [{{"label": "2-4 words", "detail": "a few words", "items": ["for compare only"],
                "value": 0}}]}}
   flow = steps in order, cycle = steps that repeat, mindmap = parts of one topic,
   timeline = dates or eras, stack = layers or levels, compare = 2-3 things side by side
   (put their points in "items"), chart = numbers to compare (put the number in "value").
   Use 3 to 7 nodes,
"image": a Wikipedia article title whose photo would help (a place, animal, person, object), or null,
"speak": what you would say out loud: the answer in 1 to 4 short, natural spoken sentences
         (no lists, no symbols, no code).
Keep it clear and correct."""


def answer(question, context="", screen="", reference=""):
    prompt = ANSWER_PROMPT.format(now=datetime.now().strftime("%A %d %B %Y, %H:%M"))
    if context:
        prompt += f"\nThe user is currently in: {context}."
    if reference:
        prompt += ("\nReference from Wikipedia (use it for facts, and say so if it doesn't match "
                   "the question):\n" + reference)
    content = question
    if screen:
        content += "\n\nText that is on the user's screen right now (read by OCR, may have errors):\n" + screen
    msgs = [{"role": "system", "content": prompt}] + history[-6:] + [
        {"role": "user", "content": content}]
    data = _json(_chat(msgs, json_mode=True, timeout=300))
    if not isinstance(data, dict):
        data = {"summary": str(data)}
    history.extend([{"role": "user", "content": question},
                    {"role": "assistant", "content": str(data.get("summary", ""))}])
    return data


def write(request):
    out = _chat([{"role": "system", "content":
                  "Write exactly what the user asks for, text or code. Output only the "
                  "content itself: no intro, no explanation, no markdown fences."},
                 {"role": "user", "content": request}], timeout=300).strip()
    return re.sub(r"^```[\w+-]*\n|\n?```$", "", out).strip()
