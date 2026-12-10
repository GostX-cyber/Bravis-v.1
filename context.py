"""Knows what you're looking at: the app, the window title and, in browsers, the website."""
import ctypes
import os
import re
import time
from ctypes import wintypes

try:
    import psutil
except Exception:
    psutil = None

user32 = ctypes.windll.user32 if os.name == "nt" else None
LAST = {"hwnd": None}
BROWSERS = {"chrome": "Chrome", "msedge": "Edge", "firefox": "Firefox", "brave": "Brave",
            "opera": "Opera", "vivaldi": "Vivaldi"}
APP_NAMES = {"winword": "Word", "excel": "Excel", "powerpnt": "PowerPoint", "code": "VS Code",
             "explorer": "File Explorer", "notepad": "Notepad", "spotify": "Spotify",
             "whatsapp": "WhatsApp", "applicationframehost": "a Windows app"}


def _pid(hwnd):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _title(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _is_ours(hwnd):
    return not hwnd or _pid(hwnd) == os.getpid() or _title(hwnd) in ("Bravis", "Bravis settings")


def remember_foreground():
    """Called often by the UI: keeps track of the last window you used that isn't Bravis."""
    if not user32:
        return
    h = user32.GetForegroundWindow()
    if h and not _is_ours(h) and _title(h):
        LAST["hwnd"] = h


def target_window():
    h = LAST["hwnd"]
    if h and user32.IsWindow(h):
        return h
    return user32.GetForegroundWindow()


def focus_target():
    """If Bravis has focus (you clicked or typed in it), give focus back to your window."""
    if not user32:
        return
    h = LAST["hwnd"]
    if _is_ours(user32.GetForegroundWindow()) and h and user32.IsWindow(h):
        user32.SetForegroundWindow(h)
        time.sleep(0.25)


def browser_url(hwnd):
    try:
        import uiautomation as auto
        with auto.UIAutomationInitializerInThread():
            win = auto.ControlFromHandle(hwnd)
            bar = win.EditControl(searchDepth=14, RegexName=r"(?i)address|search or enter|enter address")
            if bar.Exists(1.0, 0.1):
                return bar.GetValuePattern().Value or ""
    except Exception:
        pass
    return ""


def current():
    h = target_window()
    if not h:
        return {}
    title, pname = _title(h), ""
    if psutil:
        try:
            pname = psutil.Process(_pid(h)).name().lower().removesuffix(".exe")
        except Exception:
            pass
    info = {"app": BROWSERS.get(pname) or APP_NAMES.get(pname) or pname.capitalize(),
            "title": title, "url": "", "site": "", "browser": pname in BROWSERS}
    if info["browser"]:
        info["title"] = re.sub(r"\s+[-–—]\s+(Google Chrome|Microsoft\u200b? Edge|Mozilla Firefox|"
                               r"Brave|Opera|Vivaldi).*$", "", title)
        info["title"] = re.sub(r"\s+and \d+ more pages?$", "", info["title"])
        url = browser_url(h)
        info["url"] = url
        m = re.match(r"(?:\w+://)?(?:www\.)?([^/\s?#]+)", url)
        info["site"] = m.group(1) if m else ""
    return info


def describe(info):
    if not info:
        return "I can't tell which window you're in"
    if info.get("site"):
        return f"You're on {info['site']}: {info['title']}"
    if info.get("browser"):
        return f"You're in {info['app']}: {info['title']}"
    return f"You're in {info['app']}" + (f": {info['title']}" if info.get("title") else "")


def nth_result(hwnd, n, timeout=8.0):
    """Finds the Nth video/result link on a web page (like YouTube search results) by reading
    the browser's accessibility tree. Returns (x, y, name) or None."""
    try:
        import uiautomation as auto
        found = {}
        with auto.UIAutomationInitializerInThread():
            win = auto.ControlFromHandle(hwnd)
            top = win.BoundingRectangle.top + 130  # skip the toolbar and site header
            start = time.time()
            for c, _ in auto.WalkControl(win, includeTop=False, maxDepth=30):
                if time.time() - start > timeout:
                    break
                if c.ControlTypeName != "HyperlinkControl":
                    continue
                name, r = (c.Name or "").strip(), c.BoundingRectangle
                if len(name) < 14 or r.width() < 200 or r.height() < 14 or r.top < top:
                    continue
                key = name[:25].lower()
                if key not in found:
                    found[key] = (r.top, r.left, (r.left + r.right) // 2, (r.top + r.bottom) // 2, name)
        items = sorted(found.values(), key=lambda v: (v[0] // 12, v[1]))
        if 1 <= n <= len(items):
            return items[n - 1][2], items[n - 1][3], items[n - 1][4]
    except Exception:
        pass
    return None


CLICKABLE = {"ButtonControl", "HyperlinkControl", "MenuItemControl", "TabItemControl", "ListItemControl",
             "CheckBoxControl", "RadioButtonControl", "EditControl", "ComboBoxControl", "SplitButtonControl",
             "TreeItemControl", "DataItemControl"}
_ELEMENTS = {"hwnd": None, "t": 0.0, "names": []}


def _visible_controls(hwnd, timeout=3.0, limit=400):
    import uiautomation as auto
    win = auto.ControlFromHandle(hwnd)
    wr = win.BoundingRectangle
    start, n = time.time(), 0
    for c, _ in auto.WalkControl(win, includeTop=False, maxDepth=30):
        if time.time() - start > timeout or n >= limit:
            break
        try:
            if c.ControlTypeName not in CLICKABLE:
                continue
            name = (c.Name or "").strip()
            r = c.BoundingRectangle
            if not name or r.width() < 6 or r.height() < 6 or c.IsOffscreen:
                continue
            if r.bottom < wr.top or r.top > wr.bottom or r.right < wr.left or r.left > wr.right:
                continue
        except Exception:
            continue
        n += 1
        yield c, name


def elements(hwnd, limit=70):
    """Names of the buttons, links and fields you can see in this window (cached for a few seconds)."""
    if _ELEMENTS["hwnd"] == hwnd and time.time() - _ELEMENTS["t"] < 4:
        return _ELEMENTS["names"][:limit]
    names, seen = [], set()
    try:
        import uiautomation as auto
        with auto.UIAutomationInitializerInThread():
            for _, name in _visible_controls(hwnd):
                key = name.lower()[:50]
                if key not in seen:
                    seen.add(key)
                    names.append(name[:60])
    except Exception:
        pass
    _ELEMENTS.update(hwnd=hwnd, t=time.time(), names=names)
    return names[:limit]


def click_element(hwnd, text):
    """Clicks the control whose name best matches the words you said. True if it found one."""
    import difflib
    want = re.sub(r"[^\w\s]", "", text.lower()).strip()
    if not want:
        return False
    try:
        import uiautomation as auto
        best, pick = 0.0, None
        with auto.UIAutomationInitializerInThread():
            for c, name in _visible_controls(hwnd):
                n = re.sub(r"[^\w\s]", "", name.lower()).strip()
                if n == want:
                    score = 3.0
                elif want in n or n in want and len(n) > 3:
                    score = 1.5 + len(want) / (len(n) + 1) * 0.4
                else:
                    score = difflib.SequenceMatcher(None, want, n).ratio()
                if score > best:
                    best, pick = score, c
            if pick is None or best < 0.62:
                return False
            try:
                pick.GetInvokePattern().Invoke()
            except Exception:
                pick.Click(simulateMove=False)
            return True
    except Exception:
        return False
