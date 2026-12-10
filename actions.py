"""Things Bravis can do on your PC, plus quick rules for understanding common commands."""
import asyncio
import ctypes
import difflib
import os
import re
import subprocess
import threading
import time
import urllib.parse
import webbrowser

import keyboard

import eyes
import system
import voice

try:
    import pyautogui
    pyautogui.FAILSAFE = False
except Exception:
    pyautogui = None
try:
    import psutil
except Exception:
    psutil = None

SITES = {"youtube": "youtube.com", "google": "google.com", "gmail": "mail.google.com",
         "facebook": "facebook.com", "instagram": "instagram.com", "x": "x.com",
         "twitter": "x.com", "whatsapp web": "web.whatsapp.com", "claude": "claude.ai",
         "netflix": "netflix.com", "linkedin": "linkedin.com", "github": "github.com",
         "chatgpt": "chatgpt.com", "tiktok": "tiktok.com", "maps": "maps.google.com",
         "google maps": "maps.google.com", "spotify web": "open.spotify.com"}
APPS = {"notepad": "notepad", "calculator": "calc", "paint": "mspaint",
        "file explorer": "explorer", "explorer": "explorer", "files": "explorer",
        "my files": "explorer", "settings": "ms-settings:", "task manager": "taskmgr",
        "command prompt": "cmd", "terminal": "wt", "chrome": "chrome", "google chrome": "chrome",
        "edge": "msedge", "word": "winword", "excel": "excel", "powerpoint": "powerpnt",
        "spotify": "spotify:", "camera": "microsoft.windows.camera:", "store": "ms-windows-store:",
        "vs code": "code", "vscode": "code", "visual studio code": "code"}
PROCESS = {"chrome": "chrome", "google chrome": "chrome", "edge": "msedge", "word": "winword",
           "excel": "excel", "powerpoint": "powerpnt", "spotify": "spotify",
           "notepad": "notepad", "calculator": "calculatorapp", "whatsapp": "whatsapp",
           "vs code": "code", "vscode": "code", "visual studio code": "code",
           "teams": "ms-teams", "discord": "discord", "telegram": "telegram",
           "task manager": "taskmgr", "paint": "mspaint", "file explorer": "explorer",
           "explorer": "explorer", "files": "explorer"}
NUM_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
             "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "fifteen": 15,
             "twenty": 20, "thirty": 30, "forty": 40, "sixty": 60}
SHORTCUTS = {"go back": "alt+left", "back": "alt+left", "go forward": "alt+right",
             "new tab": "ctrl+t", "open a new tab": "ctrl+t", "close tab": "ctrl+w",
             "close this tab": "ctrl+w", "close the tab": "ctrl+w", "reopen tab": "ctrl+shift+t",
             "next tab": "ctrl+tab", "previous tab": "ctrl+shift+tab",
             "refresh": "f5", "reload": "f5", "refresh the page": "f5", "reload the page": "f5",
             "minimize": "windows+down", "minimise": "windows+down", "minimize this": "windows+down",
             "minimize this window": "windows+down", "maximize": "windows+up",
             "maximise": "windows+up", "maximize this": "windows+up",
             "maximize this window": "windows+up", "switch window": "alt+tab",
             "switch windows": "alt+tab", "switch apps": "alt+tab", "show desktop": "windows+d",
             "copy": "ctrl+c", "copy that": "ctrl+c", "copy this": "ctrl+c", "paste": "ctrl+v",
             "paste it": "ctrl+v", "paste that": "ctrl+v", "undo": "ctrl+z", "undo that": "ctrl+z",
             "redo": "ctrl+y", "select all": "ctrl+a", "save": "ctrl+s", "save it": "ctrl+s",
             "save this": "ctrl+s", "full screen": "f", "fullscreen": "f", "go full screen": "f",
             "exit full screen": "esc", "snip": "windows+shift+s", "snip the screen": "windows+shift+s", "zoom in": "ctrl+plus",
             "zoom out": "ctrl+minus", "find on page": "ctrl+f"}
KEY_WORDS = {"ctrl", "control", "alt", "shift", "windows", "win", "enter", "return", "tab",
             "escape", "esc", "space", "backspace", "delete", "up", "down", "left", "right",
             "home", "end", "page", "plus", "minus"} | {f"f{i}" for i in range(1, 13)} | \
            set("abcdefghijklmnopqrstuvwxyz0123456789")
QUESTION = re.compile(r"^(what|who|whom|whose|why|how|when|where|which|is|are|was|were|can|"
                      r"could|should|would|will|does|do|did|explain|tell me|define|describe|"
                      r"give me|teach me|show me how)\b")
user32 = ctypes.windll.user32 if os.name == "nt" else None


def step(action, **kw):
    return {"action": action, **kw}


# ------------------------------------------------------------ understanding
def parse_duration(t):
    m = re.search(r"(\d+|[a-z]+)\s*(second|minute|hour)", t)
    if not m:
        return None
    n = int(m.group(1)) if m.group(1).isdigit() else NUM_WORDS.get(m.group(1))
    if not n:
        return None
    unit = m.group(2)
    return n * {"second": 1, "minute": 60, "hour": 3600}[unit], f"{n} {unit}{'s' if n != 1 else ''}"


ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6,
            "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10, "one": 1, "two": 2, "three": 3,
            "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def ordinal(w):
    w = w.split()[-1]
    return ORDINALS.get(w) or int(re.sub(r"\D", "", w) or 1)


HUSH_ALWAYS = {"stop talking", "stop speaking", "be quiet", "be silent", "shut up", "quiet",
               "silence", "hush", "stop talking please", "please be quiet"}
HUSH_IF_TALKING = {"stop", "stop it", "enough", "that's enough", "never mind", "nevermind",
                   "forget it", "cancel", "cancel that", "okay stop", "ok stop"}
HOLD_TALK = {"hold on", "wait", "wait a second", "wait a moment", "one second", "one moment",
             "hang on", "give me a second", "give me a moment"}
CONTINUE_TALK = {"continue", "go on", "carry on", "keep talking", "keep speaking", "go ahead",
                 "continue talking", "please continue", "as you were", "resume talking"}


def is_keys(k):
    words = k.replace("+", " ").split()
    return bool(words) and all(w in KEY_WORDS for w in words) and len(words) <= 4


def parse(text):
    """Quick rules for common commands. Returns a list of steps, or None when unsure."""
    o = text.strip().rstrip(".!?")
    o = re.sub(r"^(hey |ok |okay )?(bravis|travis|bravo)[,.!]?\s*", "", o, flags=re.I)
    o = re.sub(r"^((please|can you|could you|would you)\s+)+", "", o, flags=re.I).strip()
    t = o.lower()
    if not t:
        return []

    def tail(m, g=1):
        return o[m.start(g):m.end(g)].strip()

    if t in SHORTCUTS:
        return [step("keys", keys=SHORTCUTS[t])]
    m = re.fullmatch(r"(?:switch to |use |go to |change to )?(dictate|dictation|command|ask|question)s? mode", t)
    if m:
        return [step("mode", mode={"dictation": "dictate", "question": "ask"}.get(m.group(1), m.group(1)))]
    if re.fullmatch(r"lock (?:the |my |this )?(?:pc|computer|screen|laptop)", t):
        return [step("lock")]
    # Speech recognition sometimes clips the final consonant ("sto" instead of "stop").
    if t in {"stop", "sto", "stp", "stop it", "stop now", "stop scroll",
             "stop scrolling", "cancel scrolling", "enough", "that's enough"} and (
             AUTO["on"] or "scroll" in t or t in {"stop", "sto", "stp"}):
        return [step("stopscroll")]
    if (t in HUSH_ALWAYS or (t in HUSH_IF_TALKING and voice.speaker.talking())) and not AUTO["on"]:
        return [step("hush")]
    if t in HOLD_TALK:
        return [step("holdtalk")]
    if t in CONTINUE_TALK:
        return [step("continue")]
    if re.search(r"^(where am i|what (website|site|page|app|tab|window) (am i on|am i in|is this|is open|is that)|"
                 r"which (website|site|app|page) (is this|am i on|am i in))", t):
        return [step("where")]
    m = re.fullmatch(r"(?:keep |start )?scroll(?:ing)?(?: the page)?(?: (up|down))?"
                     r"(?: (very slowly|really slowly|slowly|slow|gently|really fast|fast|quickly|faster))"
                     r"(?: (up|down))?", t)
    if m:
        if m.group(2) == "faster" and AUTO["on"]:
            return [step("scrollspeed", change="faster")]
        speed = "slow" if re.search(r"slow|gentl", m.group(2)) else "fast"
        return [step("autoscroll", direction=m.group(1) or m.group(3) or "down", speed=speed)]
    m = re.fullmatch(r"(?:keep scrolling|auto ?scroll|start scrolling|keep going)(?: (up|down))?", t)
    if m:
        return [step("autoscroll", direction=m.group(1) or "down", speed="medium")]
    m = re.fullmatch(r"(?:go |scroll |a bit |a little |much )?(faster|slower|speed up|slow down)", t)
    if m and AUTO["on"]:
        return [step("scrollspeed", change="faster" if m.group(1) in ("faster", "speed up") else "slower")]
    if re.fullmatch(r"(?:open |show |launch )?(?:the )?customi[sz]e(?:r)?(?: (?:my |the |your )?(?:eyes?|bravis|look))?", t):
        return [step("customize")]
    m = re.fullmatch(r"blink(?:ing)?(?: every)?\s+(\d+(?:\.\d+)?)\s*(?:seconds?|secs?|s)", t)
    if m:
        return [step("blink", seconds=float(m.group(1)))]
    m = re.fullmatch(r"(?:make |let |have )?(?:your |my |the )?(?:eyes? )?blink(?:ing)? (faster|more|slower|less)(?: often)?", t)
    if m:
        return [step("blink", factor=0.6 if m.group(1) in ("faster", "more") else 1.6)]
    if re.match(r"(?:make|change|set|turn|switch|give|use|put)\b", t) and re.search(r"\beyes?\b", t):
        style = eyes.style_from(t)
        return [step("eyes", style=style)] if style else [step("customize")]
    m = re.fullmatch(r"(?:go |look |be |become |turn )?([a-z]+?)(?: eyes| mode| look)?", t)
    if m and (m.group(1) in eyes.ALIASES or m.group(1) in eyes.STYLES) and m.group(1) not in ("plus", "slit", "hell"):
        return [step("eyes", style=eyes.style_from(m.group(1)))]
    m = re.fullmatch(r"(?:play|open|click|watch|select|choose|start|go to|pick)(?: on)?(?: the)?\s+"
                     r"(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|\d+(?:st|nd|rd|th)|"
                     r"(?:number|video|result|song|link)\s+(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten))"
                     r"(?: one| video| result| song| link| item| thing)?(?: on (?:the )?(?:page|list|screen))?", t)
    if m:
        return [step("playnth", n=ordinal(m.group(1)))]
    if re.search(r"\b(summari[sz]e|explain|read|translate|what does|what's on|what is on|tell me about|"
                 r"what is this|what's this)\b.*\b(this page|the page|this site|this website|my screen|"
                 r"the screen|this article|this video|this tab|this post|this email|this)$", t):
        return [step("answer", question=o, screen=True)]
    m = re.fullmatch(r"(?:add|put)\s+(.+?)\s+(?:to|on) (?:my |the )?(?:to-?do|todo)(?: list)?", t)
    if m:
        return [step("todo", text=tail(m))]
    m = re.fullmatch(r"(?:open|show|show me|go to)(?: my| the)? (clipboard|clipboard history|widgets|"
                     r"control cent(?:er|re)|controls|apps|history|chat history|menu|to-?do(?: list)?)", t)
    if m:
        page = {"clipboard history": "clipboard", "control center": "control", "control centre": "control",
                "controls": "control", "history": "chat", "chat history": "chat"}.get(m.group(1), m.group(1))
        return [step("page", name="widgets" if page.startswith("to") else page)]
    m = re.fullmatch(r"(?:set|change|turn)(?: the)? (volume|brightness)(?: to)? (\d{1,3})(?: ?%| percent)?", t)
    if m:
        return [step("setvolume" if m.group(1) == "volume" else "brightness", percent=int(m.group(2)))]
    if re.fullmatch(r"(?:take a |take |grab a )?(?:full )?screenshot(?: of (?:the|my) (?:whole )?screen)?", t) \
            and "snip" not in t:
        return [step("screenshot")]
    if t in ("new chat", "start a new chat", "start over", "forget this conversation", "clear the chat"):
        return [step("newchat")]
    if re.search(r"\b(timer|remind me)\b", t):
        d = parse_duration(t)
        if d:
            what = re.search(r"remind me to (.+?) in ", t)
            label = tail(what).capitalize() if what else f"{d[1]} timer done"
            return [step("timer", seconds=d[0], label=label)]
    if re.search(r"\s(and then|then|and)\s", t) and not re.match(
            r"(type|write|draft|search|google|look up|play)\b", t) and not QUESTION.match(t):
        return None  # several things at once: let the AI plan it

    m = re.fullmatch(r"(?:scroll |go |jump )?(?:up |down )?(?:to )?(?:the )?(top|bottom)(?: of (?:the|this) page)?", t)
    if m:
        return [step("scroll", direction=m.group(1))]
    m = re.fullmatch(r"scroll(?: the page)?(?: (up|down))?(?: (a lot|a little|a bit|more|\d+)(?: times)?)?", t)
    if m:
        amt = m.group(2) or "5"
        amount = {"a lot": 10, "a little": 2, "a bit": 2, "more": 5}.get(amt) or int(amt)
        return [step("scroll", direction=m.group(1) or "down", amount=amount)]
    m = (re.fullmatch(r"(?:play|search for|search|find|look up|watch|show me)\s+(.+?)\s+on youtube", t)
         or re.fullmatch(r"youtube\s+(.+)", t))
    if m:
        return [step("youtube", query=tail(m))]
    m = re.fullmatch(r"(?:close|quit|exit|kill|shut down)(?: the)?(?: (.+))?", t)
    if m:
        return [step("close", target=tail(m) if m.group(1) else "this")]
    m = re.fullmatch(r"(?:open|launch|start|run|go to)\s+(.+)", t)
    if m:
        return [step("open", target=tail(m))]
    m = re.fullmatch(r"press\s+(.+)", t)
    if m and is_keys(m.group(1)):
        return [step("keys", keys=m.group(1))]
    m = re.fullmatch(r"(?:click|tap|press|hit|select)(?: on)?(?: the)?\s+(.+?)(?: button| link)?", t)
    if m:
        return [step("click", text=tail(m))]
    m = re.fullmatch(r"type\s+(.+)", t)
    if m:
        return [step("type", text=tail(m))]
    if re.match(r"(write|draft|compose|code)\s+", t):
        return [step("write", request=o)]
    m = re.fullmatch(r"(?:search|google|look up)(?: for)?\s+(.+)", t)
    if m:
        return [step("search", query=tail(m))]
    if re.fullmatch(r"(next|skip)(?: (?:the |this |that |my )?(?:song|track|video|music|one|this|that|it))?", t):
        return [step("media", command="next")]
    if re.fullmatch(r"previous(?: (?:the |this |that )?(?:song|track|video|one))?|"
                    r"(?:last|go back a)(?: (?:the )?(?:song|track|video))", t):
        return [step("media", command="previous")]
    if re.fullmatch(r"(pause|play|resume|stop)(?: (?:the |this |that |my )?(?:music|song|video|track|it|this|that))?", t):
        return [step("media", command="playpause")]
    m = re.fullmatch(r"play\s+(.+)", t)
    if m and m.group(1) not in ("music", "the music", "it", "song", "the song", "video",
                                "the video", "again", "my music"):
        return [step("youtube", query=tail(m))]
    m = re.fullmatch(r"(?:turn|put)(?: it| the volume| the music| the sound)? (up|down)", t)
    if m:
        return [step("volume", direction=m.group(1))]
    if re.search(r"\b(unmute|mute)\b", t):
        return [step("volume", direction="mute")]
    if re.search(r"\b(volume|louder|quieter|softer)\b", t):
        down = re.search(r"\b(down|lower|quieter|softer|reduce|decrease)\b", t)
        return [step("volume", direction="down" if down else "up")]
    if QUESTION.match(t):
        return [step("answer", question=o)]
    return None


# --------------------------------------------------------------- doing
def launch(target):
    subprocess.Popen(["cmd", "/c", "start", "", target], creationflags=0x08000000)


def open_via_start_menu(name):
    keyboard.send("windows")
    time.sleep(0.7)
    keyboard.write(name)
    time.sleep(1.0)
    keyboard.send("enter")


def open_target(name):
    raw = name.strip()
    name = re.sub(r"^(the|my)\s+", "", raw.lower()).strip()
    name = re.sub(r"\s+(app|application|website|site)$", "", name)
    mine = system.find_user_target(name)
    if mine:
        if str(mine).startswith("http"):
            webbrowser.open(mine)
        else:
            system.app_launch({"path": mine})
        return f"Opening {name}"
    if name.startswith("http"):
        webbrowser.open(raw)
    elif name in SITES:
        webbrowser.open("https://" + SITES[name])
    elif re.fullmatch(r"[\w-]+(\.[\w-]+)+(/\S*)?", name):
        webbrowser.open("https://" + name)
    elif name in APPS:
        launch(APPS[name])
    else:
        open_via_start_menu(name)
    return f"Opening {name}"


def _windows():
    from ctypes import wintypes
    out = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                out.append((hwnd, buf.value, pid.value))
        return True

    user32.EnumWindows(proto(cb), 0)
    return out


def close_app(name):
    name = re.sub(r"^(the|my)\s+", "", name.lower().strip())
    name = re.sub(r"\s+(app|application|window)$", "", name)
    if name in ("this", "it", "that", "window", "this window", "current window", "this app"):
        keyboard.send("alt+f4")
        return "Closed this window"
    want = PROCESS.get(name, name.replace(" ", ""))
    closed = 0
    for hwnd, title, pid in _windows():
        if pid == os.getpid() or title in ("Program Manager", "Bravis", "Bravis settings"):
            continue
        pname = ""
        if psutil:
            try:
                pname = psutil.Process(pid).name().lower().removesuffix(".exe")
            except Exception:
                pass
        if (pname and want in pname) or (len(name) >= 3 and name in title.lower()):
            user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE: asks the app to close normally
            closed += 1
    return f"Closed {name}" if closed else f"Couldn't find {name} open"


AUTO = {"on": False, "speed": "medium", "dir": 1}
AUTO_LOCK = threading.RLock()
AUTO_STOP = threading.Event()
AUTO_STOP.set()


def _wheel(delta):
    user32.mouse_event(0x0800, 0, 0, ctypes.c_uint32(delta).value, 0)


def _point_into(hwnd):
    from ctypes import wintypes
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd or user32.GetForegroundWindow(), ctypes.byref(r))
    user32.SetCursorPos((r.left + r.right) // 2, (r.top + r.bottom) // 2 + 60)


def scroll(direction="down", amount=5, hwnd=None):
    if direction in ("top", "bottom"):
        stop_scroll()
        keyboard.send("home" if direction == "top" else "end")
        return f"Went to the {direction}"
    try:
        amount = max(1, min(30, int(amount)))
    except Exception:
        amount = 5
    stop_scroll()
    _point_into(hwnd)
    for _ in range(amount):
        _wheel(120 if direction == "up" else -120)
        time.sleep(0.035)
    return f"Scrolled {direction}"


SPEEDS = ("slow", "medium", "fast")
WHEEL_PER_TICK = {"slow": 5, "medium": 10, "fast": 40}  # wheel units every 0.05 s (120 = one notch)


def auto_scroll(direction="down", hwnd=None, speed="medium"):
    with AUTO_LOCK:
        AUTO["speed"] = speed if speed in SPEEDS else "medium"
        AUTO["dir"] = -1 if direction == "up" else 1
        if AUTO["on"]:
            return f"Scrolling {AUTO['speed']}"
        AUTO["on"] = True
        AUTO_STOP.clear()
    try:
        _point_into(hwnd)
    except Exception:
        stop_scroll()
        raise

    def run():
        try:
            while not AUTO_STOP.is_set():
                with AUTO_LOCK:
                    if not AUTO["on"]:
                        break
                    delta = -AUTO["dir"] * WHEEL_PER_TICK[AUTO["speed"]]
                _wheel(delta)
                if AUTO_STOP.wait(0.05):
                    break
        finally:
            with AUTO_LOCK:
                AUTO["on"] = False

    threading.Thread(target=run, name="BravisAutoScroll", daemon=True).start()
    return "Scrolling. Say stop at any time to stop immediately"


def scroll_speed(change):
    with AUTO_LOCK:
        if not AUTO["on"]:
            return "I'm not scrolling right now"
        i = SPEEDS.index(AUTO["speed"]) + (1 if change == "faster" else -1)
        AUTO["speed"] = SPEEDS[max(0, min(len(SPEEDS) - 1, i))]
        return f"Scrolling {AUTO['speed']}"


def play_nth(n, hwnd=None):
    """Clicks the Nth video/result on the page (YouTube search results, a playlist, and so on)."""
    import context
    hwnd = hwnd or user32.GetForegroundWindow()
    hit = context.nth_result(hwnd, int(n))
    if not hit:
        return f"Couldn't find result {n}. Open a page with a list of videos first"
    pyautogui.click(hit[0], hit[1])
    return f"Playing result {n}"


def stop_scroll():
    AUTO_STOP.set()
    with AUTO_LOCK:
        AUTO["on"] = False
    return "Stopped scrolling"


def screen_text():
    """All the words on screen, read with Windows' built-in text recognition."""
    from PIL import ImageGrab
    img = ImageGrab.grab().convert("RGBA")
    sw, out = img.size[0], []
    for words in asyncio.run(_ocr(img)):
        if not words:
            continue
        r = words[0][1]
        if r.y < 60 and abs(r.x - sw / 2) < 340:
            continue
        out.append(" ".join(w for w, _ in words))
    return "\n".join(out)[:6000]


async def _ocr(img):
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat, BitmapAlphaMode
    from winrt.windows.storage.streams import DataWriter
    w, h = img.size
    writer = DataWriter()
    writer.write_bytes(img.tobytes("raw", "BGRA"))
    bmp = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8,
                                                 w, h, BitmapAlphaMode.PREMULTIPLIED)
    result = await OcrEngine.try_create_from_user_profile_languages().recognize_async(bmp)
    return [[(wd.text, wd.bounding_rect) for wd in line.words] for line in result.lines]


def click_text(target):
    """Reads the screen with Windows' built-in text recognition and clicks the best match."""
    from PIL import ImageGrab
    img = ImageGrab.grab().convert("RGBA")
    lines = asyncio.run(_ocr(img))
    want = target.lower().strip(" .!?\"'")
    n = max(1, len(want.split()))
    sw = img.size[0]
    best, spot = 0.0, None
    for words in lines:
        for i in range(len(words)):
            for k in (n - 1, n, n + 1):
                if k < 1 or i + k > len(words):
                    continue
                chunk = words[i:i + k]
                r0, r1 = chunk[0][1], chunk[-1][1]
                cx, cy = (r0.x + r1.x + r1.width) / 2, r0.y + r0.height / 2
                if cy < 60 and abs(cx - sw / 2) < 340:
                    continue  # skip Bravis's own notch
                text = " ".join(w for w, _ in chunk).lower()
                score = 2.0 if text == want else difflib.SequenceMatcher(None, want, text).ratio()
                if score > best:
                    best, spot = score, (cx, cy)
    if best < 0.6 or not spot:
        return f"Couldn't find \"{target}\" on screen"
    pyautogui.click(*spot)
    return f"Clicked {target}"


def press(keys):
    k = keys.lower().replace("control", "ctrl").replace("escape", "esc").replace("return", "enter")
    k = re.sub(r"\bwin\b", "windows", k)
    words = re.split(r"\s*\+\s*|\s+", k.strip())
    combo, i = [], 0
    while i < len(words):
        if words[i] == "page" and i + 1 < len(words):
            combo.append("page " + words[i + 1])
            i += 2
        else:
            combo.append(words[i])
            i += 1
    keyboard.send("+".join(w for w in combo if w))
    return f"Pressed {keys}"


def web_search(q):
    webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(q))
    return f"Searching {q}"


def youtube(q):
    webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote(q))
    return f"YouTube: {q}"


def media(command):
    keyboard.send({"next": "next track", "previous": "previous track"}.get(command, "play/pause media"))
    return {"next": "Next track", "previous": "Previous track"}.get(command, "Play/pause")


def volume(direction):
    if direction == "mute":
        keyboard.send("volume mute")
        return "Mute toggled"
    for _ in range(5):
        keyboard.send("volume down" if direction == "down" else "volume up")
    return f"Volume {direction}"


def lock():
    user32.LockWorkStation()
