"""Everything the panel shows about your PC: battery, clipboard history, volume, brightness,
power mode, to-do list, your apps and sites, weather, world clocks and answer history.
Everything slow runs in background threads; the screen only ever reads the cached values."""
import ctypes
import json
import os
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime

try:
    import psutil
except Exception:
    psutil = None

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
os.makedirs(DATA, exist_ok=True)
IS_WIN = os.name == "nt"
NO_WINDOW = 0x08000000 if IS_WIN else 0
LOCK = threading.RLock()


# ------------------------------------------------------------------ tiny json store
def load_json(name, default):
    try:
        with open(os.path.join(DATA, name), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(name, value):
    try:
        with open(os.path.join(DATA, name), "w", encoding="utf-8") as f:
            json.dump(value, f, indent=1)
    except Exception as e:
        print("Couldn't save", name, e)


def bg(fn, *args):
    """Runs something slow without freezing the screen."""
    threading.Thread(target=fn, args=args, daemon=True).start()


# ------------------------------------------------------------------ battery + toasts
BATT = {"percent": None, "plugged": None, "secs": None}


def battery_loop(notify):
    low_said, last_plugged, full_said = set(), None, False
    while True:
        try:
            b = psutil.sensors_battery() if psutil else None
            if b is not None:
                BATT.update(percent=int(b.percent), plugged=bool(b.power_plugged),
                            secs=b.secsleft if b.secsleft and b.secsleft > 0 else None)
                if last_plugged is not None and b.power_plugged != last_plugged:
                    if b.power_plugged:
                        notify("plug", "Charging", f"{int(b.percent)}% · plugged in")
                    else:
                        notify("unplug", "Unplugged", f"{int(b.percent)}% on battery")
                if b.power_plugged:
                    low_said.clear()
                    if b.percent >= 100 and not full_said:
                        notify("full", "Fully charged", "You can unplug now")
                        full_said = True
                    elif b.percent < 95:
                        full_said = False
                else:
                    for level in (20, 10, 5):
                        if b.percent <= level and level not in low_said:
                            low_said.add(level)
                            notify("low", "Battery low", f"{int(b.percent)}% left. Plug in soon")
                            break
                last_plugged = b.power_plugged
        except Exception:
            pass
        time.sleep(3)


def battery_text():
    p, plug = BATT["percent"], BATT["plugged"]
    if p is None:
        return "No battery"
    if plug:
        return "Plugged in" if p >= 99 else f"Charging · {p}%"
    s = BATT["secs"]
    left = f" · {s // 3600}h {s % 3600 // 60}m left" if s else ""
    return f"{p}% on battery{left}"


# ------------------------------------------------------------------ clipboard history
CLIP = {"items": [], "next": 1, "ignore_until": 0.0}
MAX_CLIP = 40


def _seq():
    try:
        return ctypes.windll.user32.GetClipboardSequenceNumber()
    except Exception:
        return None


def clip_loop(notify, enabled=lambda: True):
    import pyperclip
    for p in load_json("clip_pins.json", []):
        CLIP["items"].append({"id": CLIP["next"], "kind": "text", "text": p, "t": time.time(),
                              "pinned": True, "thumb": None, "full": None})
        CLIP["next"] += 1
    last_seq, last_text = _seq(), None
    while True:
        time.sleep(0.6)
        try:
            if not enabled():
                continue
            seq = _seq()
            if seq is not None and seq == last_seq:
                continue
            last_seq = seq
            if time.time() < CLIP["ignore_until"]:
                continue
            added = None
            try:
                from PIL import Image, ImageGrab
                got = ImageGrab.grabclipboard()
            except Exception:
                got = None
            if got is not None and hasattr(got, "size"):
                thumb = got.copy().convert("RGB")
                thumb.thumbnail((96, 64))
                added = {"kind": "image", "text": f"Picture, {got.size[0]} × {got.size[1]}",
                         "thumb": thumb, "full": got.copy()}
                last_text = None
            elif isinstance(got, list) and got:
                added = {"kind": "text", "text": "File: " + os.path.basename(str(got[0])),
                         "thumb": None, "full": None}
            else:
                text = pyperclip.paste()
                if text and text.strip() and text != last_text:
                    last_text = text
                    added = {"kind": "text", "text": text[:5000], "thumb": None, "full": None}
            if added:
                with LOCK:
                    CLIP["items"] = [i for i in CLIP["items"] if not (
                        i["kind"] == "text" and added["kind"] == "text" and i["text"] == added["text"]
                        and not i["pinned"])]
                    added.update(id=CLIP["next"], t=time.time(), pinned=False)
                    CLIP["next"] += 1
                    CLIP["items"].insert(sum(1 for i in CLIP["items"] if i["pinned"]), added)
                    unpinned = [i for i in CLIP["items"] if not i["pinned"]]
                    for extra in unpinned[MAX_CLIP:]:
                        CLIP["items"].remove(extra)
                preview = added["text"].replace("\n", " ")[:42]
                notify("copy", "Copied" if added["kind"] == "text" else "Copied picture", preview)
        except Exception:
            pass


def clip_age(t):
    s = time.time() - t
    if s < 20:
        return "Now"
    if s < 3600:
        return f"{max(1, int(s // 60))} min"
    if s < 86400:
        return f"{int(s // 3600)} h"
    return f"{int(s // 86400)} d"


def clip_copy_back(item):
    import pyperclip
    CLIP["ignore_until"] = time.time() + 1.5
    if item["kind"] == "text":
        pyperclip.copy(item["text"])
    elif item.get("full") is not None and IS_WIN:
        import io
        out = io.BytesIO()
        item["full"].convert("RGB").save(out, "BMP")
        data = out.getvalue()[14:]
        k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
        k32.GlobalAlloc.restype = ctypes.c_void_p
        k32.GlobalLock.restype = ctypes.c_void_p
        h = k32.GlobalAlloc(0x0042, len(data))
        p = k32.GlobalLock(ctypes.c_void_p(h))
        ctypes.memmove(p, data, len(data))
        k32.GlobalUnlock(ctypes.c_void_p(h))
        if u32.OpenClipboard(None):
            u32.EmptyClipboard()
            u32.SetClipboardData(8, ctypes.c_void_p(h))  # CF_DIB
            u32.CloseClipboard()


def clip_pin(item):
    item["pinned"] = not item["pinned"]
    with LOCK:
        CLIP["items"].sort(key=lambda i: (not i["pinned"], -i["t"]))
    save_json("clip_pins.json", [i["text"] for i in CLIP["items"] if i["pinned"] and i["kind"] == "text"])


def clip_remove(item):
    with LOCK:
        if item in CLIP["items"]:
            CLIP["items"].remove(item)
    save_json("clip_pins.json", [i["text"] for i in CLIP["items"] if i["pinned"] and i["kind"] == "text"])


def clip_clear():
    with LOCK:
        CLIP["items"] = [i for i in CLIP["items"] if i["pinned"]]


# ------------------------------------------------------------------ volume, mic, brightness, power
AUDIO = {"ok": None, "vol": 0.5, "mute": False, "mic_mute": False, "bright": None, "power": None}
POWER = {"Battery": "a1841308-3541-4fab-bc81-f71556f20b4a",
         "Balanced": "381b4222-f694-41f0-9685-ff5bb260df2e",
         "Performance": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"}


def _endpoint(capture=False):
    import comtypes
    from ctypes import POINTER, cast
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    comtypes.CoInitialize()
    if capture:
        try:
            dev = AudioUtilities.GetMicrophone()
        except Exception:
            dev = None
        if dev is None:
            from pycaw.constants import CLSID_MMDeviceEnumerator
            from pycaw.api.mmdeviceapi import IMMDeviceEnumerator
            enum = comtypes.CoCreateInstance(CLSID_MMDeviceEnumerator, IMMDeviceEnumerator,
                                             comtypes.CLSCTX_INPROC_SERVER)
            dev = enum.GetDefaultAudioEndpoint(1, 1)
    else:
        dev = AudioUtilities.GetSpeakers()
    ep = getattr(dev, "EndpointVolume", None)
    if ep is not None:
        return ep
    return cast(dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None), POINTER(IAudioEndpointVolume))


def refresh_controls():
    """Reads volume, mute, mic, brightness and power mode into AUDIO (run in a background thread)."""
    try:
        ep = _endpoint()
        AUDIO.update(ok=True, vol=float(ep.GetMasterVolumeLevelScalar()), mute=bool(ep.GetMute()))
    except Exception:
        AUDIO["ok"] = False
    try:
        AUDIO["mic_mute"] = bool(_endpoint(True).GetMute())
    except Exception:
        pass
    try:
        import screen_brightness_control as sbc
        AUDIO["bright"] = int(sbc.get_brightness()[0])
    except Exception:
        AUDIO["bright"] = None
    try:
        out = subprocess.run(["powercfg", "/getactivescheme"], capture_output=True, text=True,
                             creationflags=NO_WINDOW, timeout=4).stdout.lower()
        AUDIO["power"] = next((n for n, g in POWER.items() if g in out), "Balanced")
    except Exception:
        pass


def set_volume(v):
    v = max(0.0, min(1.0, float(v)))
    AUDIO["vol"] = v
    try:
        _endpoint().SetMasterVolumeLevelScalar(v, None)
    except Exception:
        pass


def set_mute(on):
    AUDIO["mute"] = bool(on)
    try:
        _endpoint().SetMute(int(on), None)
    except Exception:
        pass


def set_mic_mute(on):
    AUDIO["mic_mute"] = bool(on)
    try:
        _endpoint(True).SetMute(int(on), None)
    except Exception:
        pass


def set_brightness(pct):
    AUDIO["bright"] = int(pct)
    try:
        import screen_brightness_control as sbc
        sbc.set_brightness(int(pct))
    except Exception:
        pass


def set_power(name):
    AUDIO["power"] = name
    try:
        subprocess.run(["powercfg", "/setactive", POWER[name]], capture_output=True,
                       creationflags=NO_WINDOW, timeout=5)
    except Exception:
        pass


def open_settings_page(name):
    try:
        os.startfile({"wifi": "ms-settings:network-wifi", "bluetooth": "ms-settings:bluetooth",
                      "nightlight": "ms-settings:nightlight"}[name])
    except Exception:
        pass


def screenshot():
    import pyautogui
    folder = os.path.join(os.path.expanduser("~"), "Pictures", "Bravis")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, datetime.now().strftime("screenshot_%Y%m%d_%H%M%S.png"))
    pyautogui.screenshot().save(path)
    return path


def snip():
    import keyboard
    keyboard.send("windows+shift+s")


def lock_pc():
    try:
        ctypes.windll.user32.LockWorkStation()
    except Exception:
        pass


# ------------------------------------------------------------------ to-do, apps, sites, history
def todo_list():
    return load_json("todo.json", [])


def todo_add(text):
    items = todo_list()
    items.append({"text": text.strip(), "done": False})
    save_json("todo.json", items)


def todo_toggle(i):
    items = todo_list()
    if 0 <= i < len(items):
        items[i]["done"] = not items[i]["done"]
        save_json("todo.json", items)


def todo_remove(i):
    items = todo_list()
    if 0 <= i < len(items):
        items.pop(i)
        save_json("todo.json", items)


def apps_list():
    return load_json("apps.json", [])


def app_add(path):
    name = os.path.splitext(os.path.basename(path))[0].replace("_", " ")
    apps = apps_list()
    icon = os.path.join(DATA, f"icon_{abs(hash(path)) % 10**8}.png")
    entry = {"name": name, "path": path, "icon": icon}
    apps.append(entry)
    save_json("apps.json", apps)
    if IS_WIN:
        ps = ("Add-Type -AssemblyName System.Drawing; "
              f"[System.Drawing.Icon]::ExtractAssociatedIcon('{path}').ToBitmap().Save('{icon}')")
        try:
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True,
                           creationflags=NO_WINDOW, timeout=15)
        except Exception:
            pass
    return entry


def app_remove(i):
    apps = apps_list()
    if 0 <= i < len(apps):
        apps.pop(i)
        save_json("apps.json", apps)


def app_launch(entry):
    try:
        os.startfile(entry["path"])
    except Exception:
        pass


def find_user_target(name):
    """Your own app names and sites (Menu > App names / Your sites). Returns a path or URL."""
    n = name.lower().strip()
    for a in apps_list():
        if a["name"].lower() == n:
            return a["path"]
    return load_json("sites.json", {}).get(n)


def history_list():
    return load_json("history.json", [])


def history_add(title, question, page):
    items = history_list()
    items.insert(0, {"title": str(title)[:60], "question": question, "t": time.time(), "page": page})
    save_json("history.json", items[:60])


def history_clear():
    save_json("history.json", [])


# ------------------------------------------------------------------ weather + clocks
WEATHER = {"on": False, "data": None, "t": 0, "busy": False}
WMO = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Cloudy", 45: "Fog", 48: "Fog",
       51: "Drizzle", 53: "Drizzle", 55: "Drizzle", 61: "Rain", 63: "Rain", 65: "Heavy rain",
       71: "Snow", 73: "Snow", 75: "Heavy snow", 80: "Showers", 81: "Showers", 82: "Heavy showers",
       95: "Thunderstorm", 96: "Thunderstorm", 99: "Thunderstorm"}


def _get(url, timeout=6):
    req = urllib.request.Request(url, headers={"User-Agent": "Bravis/0.7"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def refresh_weather():
    if WEATHER["busy"] or time.time() - WEATHER["t"] < 900 and WEATHER["data"]:
        return
    WEATHER["busy"] = True
    try:
        where = _get("https://ipwho.is/")
        lat, lon = where["latitude"], where["longitude"]
        w = _get("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(
            {"latitude": lat, "longitude": lon, "current": "temperature_2m,weather_code",
             "timezone": "auto"}))["current"]
        WEATHER["data"] = {"city": where.get("city", ""), "temp": round(w["temperature_2m"]),
                           "desc": WMO.get(int(w["weather_code"]), "Weather")}
        WEATHER["t"] = time.time()
    except Exception:
        WEATHER["data"] = {"city": "", "temp": None, "desc": "Couldn't get the weather"}
    WEATHER["busy"] = False


def world_time(zone):
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo(zone))
    except Exception:
        return None


def start_monitors(notify, clip_enabled=lambda: True):
    bg(battery_loop, notify)
    bg(clip_loop, notify, clip_enabled)
    bg(refresh_controls)
