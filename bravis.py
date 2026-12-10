"""
Bravis v0.7 - a voice assistant for Windows that lives at the top of your screen.

  Hold RIGHT ALT, speak, release -> uses your current mode:
      Dictate: types what you said      Command: does what you said
      Ask:     answers in a window with explainer boxes, drawings and code
  Hold RIGHT CTRL, speak, release -> always a command
  Click the notch  -> panel: music and lyrics, chat, widgets, control center, apps,
                      clipboard history and the menu
  Right-click it   -> modes, customize, settings, quit
  Esc while it's thinking -> cancel
"""
import ctypes
import math
import os
import queue
import re
import subprocess
import sys
import threading
import time

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # sharp on high-DPI screens
except Exception:
    pass

import numpy as np
import sounddevice as sd
import keyboard
import pyperclip

import actions
import ai
import answer_window
import context
import eyes
import knowledge
import media
import settings
import system
import ui as ui_module
import visuals
import voice
from media import fmt
from settings import S

try:
    import winsound
except ImportError:
    winsound = None

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE_RATE = 16000
DICTATE_KEY, COMMAND_KEY = "right alt", "right ctrl"
MODES = ("dictate", "command", "ask")
MODE_NAMES = {"dictate": "Dictate", "command": "Command", "ask": "Ask"}
ui_queue = queue.Queue()
LEVEL = 0.0  # mic loudness 0..1, drives the animation
BUSY = {"since": None, "job": 0}  # set while Bravis is thinking; Esc cancels
COMMAND_CANCEL = threading.Event()


def ui(state, text=""):
    ui_queue.put((state, text))


def notify(kind, title, text=""):
    """A small alert that slides out of the notch (battery, copy, timers...)."""
    ui_queue.put(("toast", kind, title, text))


def start_busy():
    BUSY["job"] += 1
    BUSY["since"] = time.time()
    return BUSY["job"]


def still_wanted(job):
    """False if you pressed Esc (or something newer started) while Bravis was thinking."""
    return BUSY["job"] == job


def end_busy(job):
    if BUSY["job"] == job:
        BUSY["since"] = None


def cancel_busy():
    if BUSY["since"]:
        BUSY["job"] += 1
        BUSY["since"] = None
        ui("done", "Cancelled")
        return True
    return False


def set_mode(mode):
    if mode in MODES:
        S["mode"] = mode
        settings.save(S)
        ui("done", f"{MODE_NAMES[mode]} mode")


# ---------------------------------------------------------------- speech
model = None


def load_model():
    global model
    ui("loading", "Loading speech model...")
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel(os.environ.get("BRAVIS_MODEL", S["whisper_model"]),
                             device="cpu", compute_type="int8")
        ui("done", "Bravis is ready")
    except Exception as e:
        ui("error", f"Speech model failed: {e}")


class Recorder:
    def __init__(self):
        self.frames, self.stream, self.mode = [], None, None
        self.lock = threading.Lock()
        self.auto, self.quiet, self.t0, self.ending = None, 0.0, 0.0, False

    @property
    def active(self):
        return self.stream is not None

    def start(self, mode, preroll=None, auto=None):
        """preroll: audio from just before (so the first words aren't lost).
        auto: loudness below which we count as silence; stops by itself after a pause."""
        with self.lock:
            if self.stream:
                return
            self.mode, self.frames = mode, list(preroll or [])
            self.auto, self.quiet, self.t0, self.ending = auto, 0.0, time.time(), False
            try:
                stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1,
                                        dtype="float32", callback=self._cb)
                stream.start()
            except Exception as e:
                ui("error", f"Microphone not available: {e}")
                return
            self.stream = stream
        ui("listening", MODE_NAMES[mode])

    def _cb(self, indata, frames, t, status):
        global LEVEL
        self.frames.append(indata.copy())
        rms = float(np.sqrt(np.mean(indata ** 2)))
        LEVEL = min(1.0, rms * 12)
        if self.auto and not self.ending:
            self.quiet = 0.0 if rms > self.auto else self.quiet + frames / SAMPLE_RATE
            if self.quiet > 1.1 or time.time() - self.t0 > 25:
                self.ending = True
                threading.Thread(target=finish, daemon=True).start()

    def stop(self):
        global LEVEL
        with self.lock:
            if not self.stream:
                return None, None
            self.stream.stop()
            self.stream.close()
            self.stream = None
            self.auto = None
            LEVEL = 0.0
            audio = (np.concatenate(self.frames).flatten() if self.frames
                     else np.zeros(0, dtype=np.float32))
            return self.mode, audio

    def cancel(self):
        self.stop()
        ui("done", "Cancelled")
        after_interrupt()


rec = Recorder()


def transcribe(audio):
    if len(audio) < SAMPLE_RATE * 0.3:
        return ""
    segments, _ = model.transcribe(audio, language="en", beam_size=1, vad_filter=True)
    return " ".join(s.text.strip() for s in segments).strip()


FILLERS = re.compile(r"\b(um+|uh+|erm+|uhm+|hmm+)\b[,.]?\s*", re.I)


def clean(text):
    text = re.sub(r"\s{2,}", " ", FILLERS.sub("", text)).strip()
    return text[:1].upper() + text[1:] if text else text


def type_text(text, trailing=" "):
    try:
        old = pyperclip.paste()
    except Exception:
        old = None
    pyperclip.copy(text + trailing)
    time.sleep(0.05)
    keyboard.send("ctrl+v")
    time.sleep(0.4)
    if old is not None:
        try:
            pyperclip.copy(old)
        except Exception:
            pass


# -------------------------------------------------------------- doing things
def alarm(msg):
    ui("alert", msg)
    notify("timer", "Timer", msg)
    if winsound:
        for _ in range(3):
            winsound.Beep(880, 300)
            time.sleep(0.15)


def context_line():
    """Short description of the window the user is in, for the AI. Never raises."""
    try:
        info = context.current()
        if not info:
            return ""
        where = info.get("site") or info.get("app") or ""
        title = info.get("title") or ""
        return f"{where}: {title}".strip(": ")
    except Exception:
        return ""


def show_answer(data, question, extras=None):
    path = answer_window.save(data, question, extras)
    subprocess.Popen([sys.executable, os.path.join(HERE, "answer_window.py"), path])
    system.history_add(data.get("title") or question, question, path)
    ui("done", str(data.get("summary") or "Here you go"))
    greeting = settings.user_greeting()
    if greeting:
        ui("done", f"{greeting} · {data.get('summary') or 'Here you go'}")
    if S.get("speak_answers"):
        spoken = data.get("speak") or data.get("summary", "")
        voice.say(f"{greeting}, {spoken}" if greeting else spoken)


def do_answer(question, screen=False):
    quick = None if screen else knowledge.quick_answer(question)
    if quick:  # maths, the time, the date: exact and instant, no AI needed
        greeting = settings.user_greeting()
        ui("done", f"{greeting} · {quick}" if greeting else quick)
        if S.get("speak_answers"):
            voice.say(f"{greeting}, {quick}" if greeting else quick)
        return
    job = start_busy()
    try:
        _answer(question, screen, job)
    finally:
        end_busy(job)


def _answer(question, screen, job):
    text = ""
    if screen:
        ui("thinking", "Reading the screen...")
        try:
            text = actions.screen_text()
        except Exception:
            text = ""
    ui("thinking", "Thinking..." if screen else "Preparing a quick answer...")
    ai_ready = ai.available()
    ref = None
    lookup_result = {}
    lookup_thread = None
    if not screen:
        lookup_thread = threading.Thread(
            target=lambda: lookup_result.update(ref=knowledge.lookup(question)), daemon=True)
        lookup_thread.start()
        if not ai_ready:
            lookup_thread.join(1.0)
            ref = lookup_result.get("ref")
    if not still_wanted(job):
        return
    extras = {"links": []}
    if ref:
        extras["links"].append((f"Wikipedia: {ref['title']}", ref["url"]))
    if not ai_ready:
        if ref and ref.get("extract"):
            first = re.split(r"(?<=[.!?])\\s", ref["extract"], maxsplit=2)
            data = {"title": ref["title"], "summary": " ".join(first[:2]),
                    "sections": [{"heading": "From Wikipedia", "text": ref["extract"]}]}
            _add_photo(extras, ref)
            show_answer(data, question, extras)
        else:
            ui("error", ai.availability_error() or "AI is unavailable. Check Settings > AI.")
        return
    ui("thinking", "Thinking...")
    photo = {}
    fetcher = None
    if ref and ref.get("image"):
        fetcher = threading.Thread(target=lambda: _add_photo(photo, ref), daemon=True)
        fetcher.start()
    try:
        if lookup_thread and ref is None:
            lookup_thread.join(0.35)
            ref = lookup_result.get("ref")
            if ref:
                extras["links"].append((f"Wikipedia: {ref['title']}", ref["url"]))
        data = ai.answer(question, context=context_line(), screen=text,
                         reference=(ref or {}).get("extract", ""))
    except Exception as e:
        if still_wanted(job):
            ui("error", f"AI error: {e}")
        return
    if not still_wanted(job):
        return
    if isinstance(data.get("diagram"), dict):
        extras["diagram"] = visuals.diagram_svg(data["diagram"])
    if data.get("image"):
        hit = knowledge.image_for(data["image"])
        if hit:
            _add_photo(extras, {"image": hit[0], "url": hit[1], "title": hit[2]})
    if "image" not in extras and fetcher:
        fetcher.join(8)
        extras.update(photo)
    if still_wanted(job):
        show_answer(data, question, extras)


def _add_photo(extras, ref):
    if ref.get("image"):
        uri = knowledge.fetch_image(ref["image"])
        if uri:
            extras.update(image=uri, image_title=ref.get("title", ""), image_link=ref.get("url"))


def execute(steps, original):
    reply = "Done"
    for i, st in enumerate(steps):
        if COMMAND_CANCEL.is_set():
            return "Stopped"
        a = str(st.get("action", "")).lower()
        if a == "open":
            reply = actions.open_target(str(st.get("target", "")))
        elif a == "close":
            reply = actions.close_app(str(st.get("target") or "this"))
        elif a == "scroll":
            reply = actions.scroll(str(st.get("direction", "down")), st.get("amount", 5),
                                   hwnd=context.target_window())
        elif a == "autoscroll":
            reply = actions.auto_scroll(str(st.get("direction") or "down"),
                                        hwnd=context.target_window(),
                                        speed=str(st.get("speed") or "medium"))
        elif a == "scrollspeed":
            reply = actions.scroll_speed(str(st.get("change") or "faster"))
        elif a == "playnth":
            ui("thinking", "Finding it on the page...")
            reply = actions.play_nth(int(float(st.get("n") or 1)), hwnd=context.target_window())
        elif a == "eyes":
            style = eyes.style_from(str(st.get("style", "")))
            if style:
                S["eyes"] = style
                settings.save(S)
                reply = f"Eyes: {style}"
            else:
                reply = "I don't know that eye style"
        elif a == "blink":
            if st.get("seconds"):
                S["blink_every"] = max(0.5, min(30.0, float(st["seconds"])))
            elif st.get("factor"):
                S["blink_every"] = max(0.5, min(30.0, float(S.get("blink_every", 4.0)) * float(st["factor"])))
            settings.save(S)
            reply = f"Blinking every {S['blink_every']:.1f} seconds"
        elif a == "customize":
            ui_queue.put(("open_customize", ""))
            return None
        elif a == "hush":
            voice.speaker.hush()
            ui("done", "Okay")
            return None
        elif a == "holdtalk":
            voice.speaker.held = True
            reply = "Okay, I'll wait. Say continue when you're ready"
        elif a == "continue":
            voice.speaker.held = False
            if not voice.speaker.resume():
                reply = "I wasn't in the middle of anything"
            else:
                return None
        elif a == "stopscroll":
            reply = actions.stop_scroll()
        elif a == "where":
            reply = context.describe(context.current())
            if S.get("speak_answers"):
                voice.say(reply)
        elif a == "click":
            ui("thinking", "Looking at the screen...")
            target = str(st.get("text", ""))
            if context.click_element(context.target_window(), target):
                reply = f"Clicked {target}"
            else:
                reply = actions.click_text(target)
        elif a == "type":
            type_text(str(st.get("text", "")))
            reply = "Typed it"
        elif a == "keys":
            reply = actions.press(str(st.get("keys", "")))
        elif a == "search":
            reply = actions.web_search(str(st.get("query", "")))
        elif a == "youtube":
            reply = actions.youtube(str(st.get("query", "")))
        elif a == "media":
            reply = actions.media(str(st.get("command", "playpause")))
        elif a == "volume":
            reply = actions.volume(str(st.get("direction", "up")))
        elif a == "timer":
            secs = int(float(st.get("seconds", 60)))
            t = threading.Timer(secs, alarm, args=(str(st.get("label") or "Timer done"),))
            t.daemon = True
            t.start()
            reply = f"Timer set for {fmt(secs)}"
        elif a == "wait":
            time.sleep(min(10.0, float(st.get("seconds", 1))))
        elif a == "write":
            if not ai.available():
                return "AI is off. See installer.txt, step 4"
            ui("thinking", "Writing...")
            type_text(ai.write(str(st.get("request") or original)), trailing="")
            reply = "Done writing"
        elif a == "answer":
            do_answer(str(st.get("question") or original), screen=bool(st.get("screen")))
            return None
        elif a == "mode":
            set_mode(str(st.get("mode")))
            return None
        elif a == "lock":
            actions.lock()
            reply = "Locked"
        elif a == "todo":
            item = str(st.get("text") or "").strip()
            if item:
                system.todo_add(item)
                notify("info", "Added to your to-do", item)
                reply = f"Added {item} to your to-do list"
        elif a == "page":
            ui_queue.put(("page", str(st.get("name") or "widgets")))
            return None
        elif a == "setvolume":
            pct = max(0, min(100, int(float(st.get("percent", 50)))))
            system.set_volume(pct / 100)
            reply = f"Volume {pct}%"
        elif a == "brightness":
            pct = max(0, min(100, int(float(st.get("percent", 70)))))
            system.set_brightness(pct)
            reply = f"Brightness {pct}%"
        elif a == "screenshot":
            path = system.screenshot()
            notify("shot", "Screenshot saved", os.path.basename(path))
            reply = "Screenshot saved in Pictures, Bravis"
        elif a == "newchat":
            ai.new_chat()
            reply = "Okay, new chat"
        else:
            continue
        if i < len(steps) - 1:
            if COMMAND_CANCEL.wait(2.5 if a == "open" else 0.6):
                return "Stopped"
    return reply


def validate_ai_plan(steps):
    """Reject malformed or unsupported AI-generated PC actions before execution."""
    if not isinstance(steps, list) or len(steps) > 20:
        return None

    allowed = {
        "open", "close", "scroll", "click", "type", "keys", "search", "youtube",
        "write", "answer", "media", "volume", "setvolume", "brightness", "timer",
        "todo", "page", "screenshot", "wait", "autoscroll", "stopscroll",
        "playnth", "where", "eyes", "customize", "scrollspeed", "lock", "newchat",
        "mode", "hush", "holdtalk", "continue", "blink",
    }
    pages = {"widgets", "control", "apps", "clipboard", "chat", "menu"}
    eye_styles = {"round", "pixel", "happy", "visor", "bars", "demonic", "godly",
                  "cross", "heart", "star", "diamond", "cat"}

    def text_field(value, limit):
        return (isinstance(value, str) and 0 < len(value.strip()) <= limit
                and not any(ord(ch) < 32 and ch not in "\n\t" for ch in value))

    def number_field(value, low, high):
        return (isinstance(value, (int, float)) and not isinstance(value, bool)
                and low <= value <= high)

    if not steps:
        return []
    clean = []
    for step in steps:
        if not isinstance(step, dict):
            return None
        action = step.get("action")
        if not isinstance(action, str) or action.lower() not in allowed:
            return None
        action = action.lower()
        item = dict(step)
        item["action"] = action

        if action == "open":
            target = item.get("target")
            if not text_field(target, 160):
                return None
            target = target.strip()
            if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target):
                if not re.match(r"^https?://", target, re.I):
                    return None
            elif not re.fullmatch(r"[\w .()+-]{1,160}", target):
                return None
        elif action == "close":
            target = item.get("target", "this")
            if not text_field(target, 100):
                return None
        elif action == "scroll":
            if item.get("direction") not in {"up", "down", "top", "bottom"}:
                return None
            if "amount" in item and not number_field(item["amount"], 1, 10):
                return None
        elif action == "click":
            if not text_field(item.get("text"), 120):
                return None
        elif action == "type":
            if not text_field(item.get("text"), 2000):
                return None
        elif action == "keys":
            keys = item.get("keys")
            if not text_field(keys, 40) or not re.fullmatch(r"[a-zA-Z0-9_ +.-]+", keys):
                return None
        elif action in {"search", "youtube"}:
            field = "query"
            if not text_field(item.get(field), 300):
                return None
        elif action == "write":
            if not text_field(item.get("request"), 1200):
                return None
        elif action == "answer":
            if not text_field(item.get("question"), 1200):
                return None
        elif action == "media":
            if item.get("command") not in {"playpause", "next", "previous"}:
                return None
        elif action == "volume":
            if item.get("direction") not in {"up", "down", "mute"}:
                return None
        elif action in {"setvolume", "brightness"}:
            if not number_field(item.get("percent"), 0, 100):
                return None
        elif action == "timer":
            if not number_field(item.get("seconds", 60), 1, 86400):
                return None
            if "label" in item and not text_field(item["label"], 100):
                return None
        elif action == "todo":
            if not text_field(item.get("text"), 300):
                return None
        elif action == "page":
            if item.get("name") not in pages:
                return None
        elif action == "wait":
            if not number_field(item.get("seconds", 1), 0, 10):
                return None
        elif action == "autoscroll":
            if item.get("direction") not in {"up", "down"}:
                return None
            if item.get("speed", "medium") not in {"slow", "medium", "fast"}:
                return None
        elif action == "playnth":
            if not number_field(item.get("n"), 1, 20):
                return None
        elif action == "eyes":
            if item.get("style") not in eye_styles:
                return None
        elif action == "scrollspeed":
            if item.get("change") not in {"faster", "slower"}:
                return None
        elif action == "mode":
            if item.get("mode") not in {"dictate", "command", "ask"}:
                return None
        elif action == "blink":
            if "seconds" in item and not number_field(item["seconds"], 0.5, 30):
                return None
            if "factor" in item and not number_field(item["factor"], 0.2, 3):
                return None
        clean.append(item)
    return clean


def handle_command(text):
    # Stop is a global interrupt, handled before AI planning or other command parsing.
    stop_text = re.sub(r"[^a-z ]", "", str(text).lower()).strip()
    if stop_text in {"stop", "sto", "stp", "stop it", "stop now", "stop scrolling",
                     "stop scroll", "cancel", "cancel that", "never mind"} and (
                     actions.AUTO.get("on") or BUSY.get("since") or voice.speaker.talking()
                     or stop_text in {"stop", "sto", "stp", "stop scrolling", "stop scroll"}):
        COMMAND_CANCEL.set()
        actions.stop_scroll()
        cancel_busy()
        voice.speaker.hush()
        ui("done", "Stopped")
        return "Stopped"

    COMMAND_CANCEL.clear()
    steps = actions.parse(text)
    if steps is None:
        if ai.available():
            ui("thinking", "Planning...")
            job = start_busy()
            try:
                buttons = visible_buttons()
                planned_steps = ai.plan(text, context_line(), buttons)
                steps = validate_ai_plan(planned_steps)
            except Exception:
                steps = []
                planned_steps = []
            finally:
                end_busy(job)
            if not still_wanted(job):
                return None
            if steps is None:
                return "I understood the request, but need a clearer target before carrying out those PC actions safely."
        else:
            parts = re.split(r"\s+(?:and then|then|and)\s+", text, flags=re.I)
            steps = [s for p in parts for s in (actions.parse(p) or [])]
    if not steps:
        if ai.available() and len(text.split()) >= 1:
            do_answer(text)
            return None
        return "I heard you. Enable your configured AI provider in Settings > AI so I can interpret this request."
    return execute(steps, text)


def handle_text(mode, text):
    try:
        # A stop command must work even when the current mode is Dictate or Ask.
        stop_text = re.sub(r"[^a-z ]", "", str(text).lower()).strip()
        if stop_text in {"stop", "sto", "stp", "stop scrolling", "stop scroll"} and (
                actions.AUTO.get("on") or stop_text in {"stop", "sto", "stp"}):
            handle_command(text)
            return
        if mode != "ask":
            context.focus_target()  # if you typed in Bravis, return to your own window first
        if mode == "dictate":
            text = clean(text)
            type_text(text)
            ui("done", text)
        elif mode == "ask":
            do_answer(text)
        else:
            reply = handle_command(text)
            if reply:
                ui("done", reply)
                if S.get("voice_replies", True):
                    greeting = settings.user_greeting()
                    voice.say(f"{greeting}, {reply}" if greeting else reply)
    except Exception as e:
        ui("error", f"Error: {e}")


def after_interrupt():
    """If you cut Bravis off, carry on with what it was saying once your request is dealt with."""
    if voice.speaker.paused_count() and not voice.speaker.held:
        voice.speaker.resume()


def process(mode, audio):
    try:
        _process(mode, audio)
    finally:
        after_interrupt()


def _process(mode, audio):
    if model is None:
        ui("loading", "Still loading the speech model...")
        return
    ui("thinking", "Thinking...")
    try:
        text = transcribe(audio)
    except Exception as e:
        ui("error", f"Error: {e}")
        return
    if not text:
        ui("done", "Didn't hear anything")
    else:
        handle_text(mode, text)


# --------------------------------------------------------------- hotkeys
def finish():
    mode, audio = rec.stop()
    if mode:
        threading.Thread(target=process, args=(mode, audio), daemon=True).start()


def on_dictate_key(e):
    if e.event_type == "down":
        cut_in = voice.speaker.interrupt()
        rec.start("command" if cut_in else S["mode"])  # cutting in is always a request, not typing
    else:
        finish()
    return False  # swallow Right Alt so apps don't open their menus


def on_any_key(e):
    name = (e.name or "").lower()
    if name in (DICTATE_KEY, "alt gr"):
        return
    if name in ("esc", "escape") and e.event_type == "down" and not rec.active and cancel_busy():
        return
    if name == COMMAND_KEY:
        if e.event_type == "down":
            voice.speaker.interrupt()
            rec.start("command")
        else:
            finish()
    elif e.event_type == "down" and rec.active:
        rec.cancel()  # a shortcut like Ctrl+C, not a voice command


def toggle_assistant_window():
    """Alt+Shift toggles the compact assistant window without terminating it."""
    try:
        if notch.root.state() == "withdrawn":
            notch.root.deiconify()
            notch.root.lift()
            notch.root.attributes("-topmost", True)
        else:
            notch.root.withdraw()
    except Exception as e:
        ui("error", f"Couldn't toggle the assistant window: {e}")


def setup_hotkeys():
    # Keep the window toggle independent so a failed shortcut registration does not
    # disable the existing push-to-talk hooks.
    try:
        keyboard.add_hotkey("alt+shift", toggle_assistant_window, suppress=False,
                            trigger_on_release=True)
    except Exception as e:
        ui("error", f"Alt+Shift shortcut unavailable: {e}")
    try:
        keyboard.hook_key(DICTATE_KEY, on_dictate_key, suppress=True)
        keyboard.hook(on_any_key)
    except Exception:
        def fallback(e):
            if (e.name or "").lower() in (DICTATE_KEY, "alt gr"):
                if e.event_type == "down":
                    rec.start("command" if voice.speaker.interrupt() else S["mode"])
                else:
                    finish()
            else:
                on_any_key(e)
        keyboard.hook(fallback)


def barge_in(frames, level):
    """You started talking while Bravis was speaking: stop it and listen."""
    if rec.active or not voice.speaker.interrupt():
        return
    rec.start("command", preroll=frames, auto=max(0.012, level * 0.4))


def keep_ai_warm():
    while True:
        ai.warm_up()
        time.sleep(25 * 60)


def visible_buttons(wait=1.0):
    """Button names in your window, but never waits more than a second for them."""
    out = []

    def read():
        try:
            out.extend(context.elements(context.target_window()))
        except Exception:
            pass

    t = threading.Thread(target=read, daemon=True)
    t.start()
    t.join(wait)
    return list(out)


notch = None


def main():
    global notch
    ui_module.app = sys.modules[__name__]  # the panel calls back into this module
    notch = ui_module.Notch()
    system.start_monitors(notify, lambda: S.get("clipboard_history", True))
    voice.speaker.configure(S.get("voice"), S.get("voice_rate", 0))
    voice.speaker.start()
    voice.Monitor(lambda: S, barge_in).start()
    threading.Thread(target=load_model, daemon=True).start()
    threading.Thread(target=keep_ai_warm, daemon=True).start()
    threading.Thread(target=media.media_thread, daemon=True).start()
    import music_visualizer
    music_visualizer.start()
    setup_hotkeys()
    notch.root.mainloop()


if __name__ == "__main__":
    main()
