"""Bravis's face: the notch at the top of your screen and the panel that opens from it.

Pages (icons in the top bar): music / chat, widgets, control center, apps, clipboard, history, menu.
Alerts (battery, copy, timers, new song) slide out of the notch with an icon."""
import collections
import ctypes
import math
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from datetime import datetime

import actions
import ai
import answer_window
import eyes
import settings
import system
import voice
import music_visualizer
from media import NOW, now_pos, line_index, fmt
from settings import S
from ui_windows import Windows, SIZES

try:
    from PIL import Image, ImageDraw, ImageOps, ImageTk
except Exception:
    Image = None

app = None  # the bravis module; set by bravis.py before Notch() is created
HERE = os.path.dirname(os.path.abspath(__file__))
PLACEHOLDER = "Ask..."
PAGES = ("widgets", "control", "apps", "clipboard", "chat", "menu")
GRAY, DIM, LINE = "#9ca3af", "#6b7280", "#1d1d23"
BLUE = "#60a5fa"


def mix(a, b, t):
    a, b = a.lstrip("#"), b.lstrip("#")
    ca = [int(a[i:i + 2], 16) for i in (0, 2, 4)]
    cb = [int(b[i:i + 2], 16) for i in (0, 2, 4)]
    return "#%02x%02x%02x" % tuple(int(x + (y - x) * t) for x, y in zip(ca, cb))


class Notch(Windows):
    KEY = "#ff00fe"  # painted areas in this color are see-through and click-through
    W, H = 720, 470
    PW = 660

    def __init__(self):
        self.app = app
        r = self.root = tk.Tk()
        try:
            self.K = ctypes.windll.user32.GetDpiForSystem() / 96
        except Exception:
            self.K = 1.0
        K = self.K
        self.assistant_name = str(S.get("assistant_name", "Bravis")).strip() or "Assistant"
        r.title(self.assistant_name)
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        r.configure(bg=self.KEY)
        try:
            r.attributes("-transparentcolor", self.KEY)
        except tk.TclError:
            pass
        ww, wh = int(self.W * K), int(self.H * K)
        r.geometry(f"{ww}x{wh}+{(r.winfo_screenwidth() - ww) // 2}+0")
        self.c = tk.Canvas(r, width=ww, height=wh, bg=self.KEY, highlightthickness=0)
        self.c.pack()

        def F(px, bold=False, family="Segoe UI"):
            return tkfont.Font(family=family, size=-int(px * K), weight="bold" if bold else "normal")

        self.font, self.small, self.chip = F(13), F(12), F(12, True)
        self.bold, self.lyric, self.icon = F(16, True), F(17, True), F(18, family="Segoe UI Symbol")
        self.big, self.mid, self.tiny = F(46, family="Segoe UI Light"), F(16), F(11, True)
        self.entry = tk.Entry(r, bg="#15151a", fg=DIM, insertbackground="white", relief="flat",
                              font=F(14), highlightthickness=0)
        self.entry.bind("<Button-1>", self.focus_entry)
        self.entry.bind("<Return>", self.submit)
        self.entry.bind("<Escape>", lambda e: self.collapse())
        self.entry_shown, self.ph = False, True
        self.set_placeholder()

        self.state, self.msg = "loading", ""
        self.blinker, self.op, self.cwin, self.win = eyes.Blinker(), 1.0, None, None
        self.width, self.height, self.level, self.t, self.look = 110.0, 38.0, 0.0, 0, 0.0
        self.music_bands, self.music_beat, self.music_energy = [0.08] * 24, 0.0, 0.0
        self.expanded, self.reset_job = False, None
        self.page, self.scroll, self.hits, self.drag = "home", {}, [], None
        self.photos, self.dirty, self.th = {}, True, 300
        self.tint = S["notch_color"]
        self.toasts, self.toast, self.last_song, self.last_inside = collections.deque(), None, None, time.time()
        self.todo_cache, self.todo_t = [], 0.0
        self.mode_var = tk.StringVar(value=S["mode"])
        self.c.bind("<Button-1>", self.click)
        self.c.bind("<B1-Motion>", self.motion)
        self.c.bind("<ButtonRelease-1>", lambda e: setattr(self, "drag", None))
        self.c.bind("<Button-3>", self.right_click)
        for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.c.bind(ev, self.wheel)
        r.after(33, self.tick)

    # ------------------------------------------------------------------ helpers
    def fit(self, text, font, maxw):
        text = str(text)
        if font.measure(text) <= maxw:
            return text
        while text and font.measure(text + "…") > maxw:
            text = text[:-1]
        return text + "…"

    def round_rect(self, x0, y0, x1, y1, r, **kw):
        pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
               x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
        return self.c.create_polygon(pts, smooth=True, **kw)

    def line(self, *pts, width=4, **kw):
        return self.c.create_line(*pts, width=width * self.K, capstyle="round", **kw)

    def txt(self, x, y, text, font=None, fill="white", anchor="w", **kw):
        return self.c.create_text(x, y, text=text, font=font or self.font, fill=fill, anchor=anchor, **kw)

    def hit(self, x0, y0, x1, y1, fn, drag=False):
        self.hits.append((x0, y0, x1, y1, fn, drag))

    def photo(self, key, img, w, h, radius=8):
        k = (key, w, h)
        if k not in self.photos:
            if len(self.photos) > 90:
                self.photos.clear()
            im = ImageOps.fit(img.convert("RGBA"), (int(w * self.K), int(h * self.K)), Image.LANCZOS)
            mask = Image.new("L", im.size, 0)
            ImageDraw.Draw(mask).rounded_rectangle([0, 0, im.size[0] - 1, im.size[1] - 1],
                                                   radius=int(radius * self.K), fill=255)
            im.putalpha(mask)
            self.photos[k] = ImageTk.PhotoImage(im)
        return self.photos[k]

    # ------------------------------------------------------------------ state
    def set(self, state, text):
        if state in ("listening", "thinking"):
            self.collapse()
        self.state, self.msg, self.dirty = state, text, True
        if self.reset_job:
            self.root.after_cancel(self.reset_job)
            self.reset_job = None
        if state in ("done", "error"):
            self.reset_job = self.root.after(4000, lambda: self.set("idle", ""))

    def collapse(self):
        self.expanded = False
        self.page = "home"
        if self.entry_shown:
            self.entry.place_forget()
            self.entry_shown = False
        self.set_placeholder()
        self.dirty = True

    def set_page(self, name):
        self.expanded, self.page, self.dirty = True, name, True
        self.scroll[name] = 0
        if name == "control":
            system.bg(system.refresh_controls)
        if name == "widgets" and S.get("show_weather"):
            system.WEATHER["on"] = True
            system.bg(system.refresh_weather)

    def set_placeholder(self):
        self.entry.delete(0, "end")
        self.entry.insert(0, PLACEHOLDER)
        self.entry.config(fg=DIM)
        self.ph = True

    def focus_entry(self, e=None):
        self.root.focus_force()
        self.entry.focus_set()
        if self.ph:
            self.entry.delete(0, "end")
            self.entry.config(fg="white")
            self.ph = False

    def submit(self, e=None):
        text = self.entry.get().strip()
        if self.ph or not text:
            return
        mode = "command" if S["mode"] == "command" else "ask"
        self.set_placeholder()
        self.root.focus_set()
        threading.Thread(target=self.app.handle_text, args=(mode, text), daemon=True).start()

    # ------------------------------------------------------------------ toasts
    def add_toast(self, kind, title, text):
        if not S.get("notifications", True):
            return
        if kind == "copy":
            self.toasts = collections.deque(t for t in self.toasts if t[0] != "copy")
        self.toasts.append((kind, title, text))
        self.dirty = True

    # ------------------------------------------------------------------ input
    def click(self, e):
        K = self.K
        x, y = e.x / K, e.y / K
        self.drag = None
        if self.expanded:
            for x0, y0, x1, y1, fn, drag in reversed(self.hits):
                if x0 <= x <= x1 and y0 <= y <= y1:
                    if drag:
                        self.drag = fn
                    fn(x, y)
                    self.dirty = True
                    return
            return
        if self.toast:
            self.toast = None
        elif self.state in ("done", "error", "alert"):
            self.set("idle", "")
        else:
            self.set_page("home")

    def motion(self, e):
        if self.drag:
            self.drag(e.x / self.K, e.y / self.K)
            self.dirty = True

    def wheel(self, e):
        step = -1 if (getattr(e, "delta", 0) > 0 or e.num == 4) else 1
        self.scroll[self.page] = max(0, self.scroll.get(self.page, 0) + step)
        self.dirty = True

    def right_click(self, e):
        K = self.K
        x, y = e.x / K, e.y / K
        if self.expanded and self.page == "apps":
            for x0, y0, x1, y1, fn, _ in reversed(self.hits):
                if x0 <= x <= x1 and y0 <= y <= y1 and getattr(fn, "app_index", None) is not None:
                    m = tk.Menu(self.root, tearoff=0)
                    m.add_command(label="Remove", command=lambda i=fn.app_index: system.app_remove(i))
                    m.tk_popup(e.x_root, e.y_root)
                    return
        m = tk.Menu(self.root, tearoff=0)
        self.mode_var.set(S["mode"])
        for k in self.app.MODES:
            m.add_radiobutton(label=f"{self.app.MODE_NAMES[k]} mode", variable=self.mode_var, value=k,
                              command=lambda k=k: self.app.set_mode(k))
        m.add_separator()
        m.add_command(label="Customize...", command=self.open_customize)
        m.add_command(label="Settings...", command=self.open_settings)
        m.add_command(label="Quit Bravis", command=self.quit)
        m.tk_popup(e.x_root, e.y_root)

    # ------------------------------------------------------------------ animation loop
    def page_height(self):
        p, playing = self.page, bool(NOW["title"])
        if p == "home":
            return 226 if playing else 300
        if p == "apps":
            rows = max(1, (len(system.apps_list()) + 1 + 5) // 6)
            return 70 + rows * 100 + 14
        return {"widgets": 340, "control": 310, "clipboard": 372, "chat": 300, "menu": 392}.get(p, 300)

    def tick(self):
        K, app_ = self.K, self.app
        while not app_.ui_queue.empty():
            item = app_.ui_queue.get()
            self.dirty = True
            if item[0] == "open_customize":
                self.open_customize()
            elif item[0] == "page":
                self.set_page(item[1])
            elif item[0] == "toast":
                self.add_toast(*item[1:4])
            else:
                self.set(*item[:2])
        self.t += 1
        if self.t % 6 == 0:
            try:
                app_.context.remember_foreground()
            except Exception:
                pass
        self.level += (app_.LEVEL - self.level) * 0.35
        sw = self.root.winfo_screenwidth()
        amount = float(S.get("look_amount", 1.0))
        if S.get("wander") and self.state in ("idle", "done"):
            target_look = 0.9 * math.sin(self.t * 0.021) * max(amount, 0.5)
        else:
            target_look = max(-1.0, min(1.0, (self.root.winfo_pointerx() - sw / 2) / (sw / 3))) * amount
        self.look += (target_look - self.look) * 0.15
        self.op = self.blinker.openness(time.monotonic(), S.get("blink_every", 4.0), S.get("blink_ms", 160))
        audio = music_visualizer.snapshot()
        if NOW["playing"] and audio["available"]:
            self.music_bands = audio["bands"]
            self.music_beat = audio["beat"]
            self.music_energy = audio["energy"]
        else:
            self.music_beat *= 0.78
            self.music_energy *= 0.90

        # announce a new song
        key = NOW["key"]
        if key and NOW["playing"] and key != self.last_song and NOW["title"]:
            if self.last_song is not None:
                self.add_toast("song", NOW["title"], NOW["artist"])
            self.last_song = key

        state, msg = self.state, self.msg
        if self.toast is None and self.toasts and state in ("idle", "done", "music") and not self.expanded:
            kind, title, text = self.toasts.popleft()
            self.toast = {"kind": kind, "title": title, "text": text,
                          "until": time.time() + (5.0 if kind == "low" else 3.4)}
        if self.toast and (time.time() > self.toast["until"] or self.expanded):
            self.toast, self.dirty = None, True
        if state in ("idle", "done") and voice.speaker.busy():
            state = "talking"
        if state == "idle" and NOW["title"] and NOW["playing"]:
            state = "music"
            i = line_index(now_pos()) if S["show_lyrics"] else -1
            line = NOW["lyrics"][i][1] if i >= 0 else ""
            msg = line or " · ".join(x for x in (NOW["title"], NOW["artist"]) if x)
        if state == "thinking" and app_.BUSY.get("since"):
            msg = f"{msg}  ·  Esc to cancel" if msg else ""
        msg = self.fit(msg, self.font, 400 * K)
        show_text = bool(msg) and state in ("loading", "done", "error", "alert", "music", "talking")
        ch = SIZES.get(S["size"], 38)
        s = ch / 38
        if self.expanded:
            tw, th = self.PW, self.page_height()
        elif self.toast:
            t = self.toast
            tw = 56 * s + self.chip.measure(t["title"]) / K + (self.small.measure(t["text"]) / K + 12 if t["text"] else 0) + 22
            tw, th = min(tw, 520), ch
        elif show_text:
            tw, th = 70 * s + self.font.measure(msg) / K + 22, ch
        else:
            tw, th = (150 if state in ("listening", "thinking") else 110) * s, ch
        self.th = th
        animating = abs(tw - self.width) > 0.6 or abs(th - self.height) > 0.6
        if not self.expanded and NOW["playing"] and music_visualizer.snapshot()["available"]:
            pulse = self.music_beat * 0.24 + self.music_energy * 0.04
            tw += pulse * 56
            th += pulse * 22
        self.width += (tw - self.width) * 0.28
        self.height += (th - self.height) * 0.28

        # tint the panel with the album's color
        want = S["notch_color"]
        if self.expanded and self.page == "home" and NOW["title"] and NOW["art_color"]:
            want = mix(S["notch_color"], NOW["art_color"], 0.32)
        if want != self.tint:
            self.tint = mix(self.tint, want, 0.12)
            if sum(abs(int(a, 16) - int(b, 16)) for a, b in zip((self.tint[1:3], self.tint[3:5], self.tint[5:7]),
                                                                   (want[1:3], want[3:5], want[5:7]))) < 6:
                self.tint = want

        if (not self.expanded) or animating or self.dirty or self.t % 2 == 0:
            self.draw(state, msg, show_text, ch)
            self.dirty = False

        full = self.expanded and self.height > th - 10
        want_entry = full and ((self.page == "chat") or (self.page == "home" and not NOW["title"]))
        if want_entry:
            x0 = self.W / 2 - self.width / 2
            self.entry.place(x=(x0 + 46) * K, y=(th - 55) * K, width=(self.width - 140) * K, height=28 * K)
            self.entry_shown = True
        elif self.entry_shown:
            self.entry.place_forget()
            self.entry_shown = False

        # close by itself a while after the mouse leaves (unless pinned)
        if self.expanded:
            px = self.root.winfo_pointerx() - self.root.winfo_rootx()
            py = self.root.winfo_pointery() - self.root.winfo_rooty()
            cx = self.W * K / 2
            inside = abs(px - cx) < self.width * K / 2 + 20 * K and -5 < py < self.height * K + 20 * K
            if inside or S.get("pin_panel") or self.root.focus_get() is self.entry and not self.ph:
                self.last_inside = time.time()
            elif time.time() - self.last_inside > 12:
                self.collapse()
        self.root.after(33, self.tick)

    # ------------------------------------------------------------------ drawing
    def draw(self, state, msg, show_text, ch):
        c = self.c
        c.delete("all")
        self.hits = []
        cx, w, h = self.W / 2, self.width, self.height
        x0, x1 = cx - w / 2, cx + w / 2
        r1, r2 = 10, min(34, 15 + (h - ch) * 0.09)
        pts = []

        def arc(ax, ay, rad, a0, a1, n=10):
            for i in range(n + 1):
                a = a0 + (a1 - a0) * i / n
                pts.extend((ax + rad * math.cos(a), ay + rad * math.sin(a)))

        arc(x0 - r1, r1, r1, -math.pi / 2, 0)
        arc(x0 + r2, h - r2, r2, math.pi, math.pi / 2)
        arc(x1 - r2, h - r2, r2, math.pi / 2, 0)
        arc(x1 + r1, r1, r1, math.pi, 1.5 * math.pi)
        c.create_polygon(pts, fill=self.tint if self.expanded else S["notch_color"], outline="")

        # Live spectrum is drawn inside the notch and follows captured system output audio.
        if not self.expanded and NOW["playing"] and music_visualizer.snapshot()["available"] and not self.toast:
            count = len(self.music_bands)
            span = min(w - 24, 92)
            for i, value in enumerate(self.music_bands):
                xx = cx - span / 2 + span * i / max(1, count - 1)
                amp = 2.0 + float(value) * (7.0 + self.music_beat * 11.0)
                col = "#39d9ff" if i < count / 3 else ("#9b7bff" if i < count * 2 / 3 else "#ff5fc8")
                c.create_line(xx, h / 2 - amp, xx, h / 2 + amp, fill=col,
                              width=1.8 * self.K, capstyle="round")
            if self.music_beat > 0.18:
                c.create_oval(x0 + 3, 3, x1 - 3, h - 3, outline="#a78bfa",
                              width=(0.6 + self.music_beat) * self.K)

        if self.expanded:
            if h > self.th - 14:
                self.draw_page(x0, x1)
        elif h < ch + 20:
            s = ch / 38
            mid = h / 2 + 1
            if self.toast:
                self.draw_toast(x0, mid, s)
            elif state == "music" and NOW["playing"] and music_visualizer.snapshot()["available"]:
                # Leave the center clear so the live spectrum is the visual focus.
                pass
            else:
                fx = x0 + 36 * s if show_text else cx
                if S["eyes"] == "bars":
                    eyes.bars(c, self.K, fx, mid, s, state, S, self.t, self.level)
                else:
                    eyes.draw(c, self.K, fx, mid, s, state, S, self.t, self.look, self.op, self.level)
                if show_text:
                    greeting = settings.user_greeting() if state == "talking" else ""
                    self.txt(fx + 30 * s, mid, greeting or msg)
        c.scale("all", 0, 0, self.K, self.K)

    # ----- icons (simple line drawings)
    def draw_icon(self, name, x, y, col):
        c, k = self.c, 1.4 * self.K
        if name == "pointer":
            c.create_polygon([x - 5, y - 8, x - 5, y + 6, x - 1.5, y + 2.5, x + 1, y + 8, x + 3.5, y + 7, x + 1, y + 1.5,
                              x + 6, y + 1.5], outline=col, fill="", width=k)
        elif name == "mic":
            self.round_rect(x - 3.2, y - 8, x + 3.2, y + 2, 3, outline=col, fill="", width=k)
            c.create_arc(x - 6.5, y - 5, x + 6.5, y + 7, start=180, extent=180, style="arc", outline=col, width=k)
            c.create_line(x, y + 7, x, y + 10, fill=col, width=k)
        elif name == "pencil":
            c.create_polygon([x - 7, y + 7, x - 5.5, y + 2, x + 3, y - 6.5, x + 6.5, y - 3, x - 2, y + 5.5],
                             outline=col, fill="", width=k)
            c.create_line(x + 1, y - 4.5, x + 4.5, y - 1, fill=col, width=k)
        elif name == "widgets":
            c.create_rectangle(x - 8, y - 8, x - 1, y + 8, outline=col, width=k)
            c.create_rectangle(x + 2, y - 8, x + 8, y - 1.5, outline=col, width=k)
            c.create_rectangle(x + 2, y + 2, x + 8, y + 8, outline=col, width=k)
        elif name == "control":
            for yy, kx in ((y - 4, x + 2.5), (y + 4, x - 2.5)):
                c.create_line(x - 8, yy, x + 8, yy, fill=col, width=k)
                c.create_oval(kx - 2.6, yy - 2.6, kx + 2.6, yy + 2.6, fill=col, outline="")
        elif name == "apps":
            for i in (-1, 0, 1):
                for j in (-1, 0, 1):
                    c.create_oval(x + i * 5.5 - 1.5, y + j * 5.5 - 1.5, x + i * 5.5 + 1.5, y + j * 5.5 + 1.5,
                                  fill=col, outline="")
        elif name == "clipboard":
            c.create_polygon([x - 8, y + 1, x - 5, y - 7, x + 5, y - 7, x + 8, y + 1, x + 8, y + 7, x - 8, y + 7],
                             outline=col, fill="", width=k)
            c.create_line(x - 8, y + 1, x - 3, y + 1, x - 2, y + 4, x + 2, y + 4, x + 3, y + 1, x + 8, y + 1,
                          fill=col, width=k)
        elif name == "chat":
            c.create_oval(x - 8, y - 8, x + 8, y + 8, outline=col, width=k)
            c.create_line(x, y - 4.5, x, y, x + 3.5, y + 2.5, fill=col, width=k)
        elif name == "menu":
            for i in (-1, 1):
                for j in (-1, 1):
                    c.create_rectangle(x + i * 4.5 - 3, y + j * 4.5 - 3, x + i * 4.5 + 3, y + j * 4.5 + 3,
                                       fill=col, outline="")

    def draw_toast_icon(self, kind, x, y):
        c = self.c
        if kind in ("plug", "unplug", "low", "full"):
            col = {"plug": "#4ade80", "unplug": "#e5e7eb", "low": "#f87171", "full": "#4ade80"}[kind]
            level = {"plug": 0.7, "unplug": 0.7, "low": 0.18, "full": 1.0}[kind]
            c.create_rectangle(x - 9, y - 5.5, x + 7, y + 5.5, outline=col, width=1.5 * self.K)
            c.create_rectangle(x + 7, y - 2, x + 9, y + 2, fill=col, outline="")
            c.create_rectangle(x - 7.5, y - 4, x - 7.5 + 13 * level, y + 4, fill=col, outline="")
            if kind == "plug":
                c.create_polygon([x + 0.5, y - 7, x - 4, y + 1, x - 0.5, y + 1, x - 1.5, y + 7, x + 4, y - 2,
                                  x + 0.5, y - 2], fill="#facc15", outline="#0b0b0b")
        elif kind == "copy":
            c.create_rectangle(x - 6, y - 7, x + 6, y + 8, outline=BLUE, width=1.5 * self.K)
            c.create_rectangle(x - 3, y - 9, x + 3, y - 5, fill=BLUE, outline="")
            c.create_line(x - 3, y, x + 3, y, x - 3, y + 3.5, x + 1, y + 3.5, fill=BLUE, width=1.2 * self.K)
        elif kind in ("timer", "alert"):
            c.create_arc(x - 7, y - 8, x + 7, y + 5, start=0, extent=180, fill="#facc15", outline="")
            c.create_rectangle(x - 7, y - 1.5, x + 7, y + 5, fill="#facc15", outline="")
            c.create_oval(x - 2, y + 5, x + 2, y + 9, fill="#facc15", outline="")
        elif kind == "song":
            c.create_oval(x - 6, y + 1, x, y + 7, fill=S["accent"], outline="")
            c.create_line(x, y + 4, x, y - 8, x + 6, y - 5, fill=S["accent"], width=2 * self.K)
        elif kind == "shot":
            c.create_rectangle(x - 8, y - 6, x + 8, y + 6, outline="#e5e7eb", width=1.5 * self.K)
            c.create_polygon([x - 6, y + 4, x - 2, y - 1, x + 1, y + 2, x + 3, y, x + 6, y + 4], fill="#e5e7eb",
                             outline="")
        else:
            c.create_oval(x - 8, y - 8, x + 8, y + 8, outline="#e5e7eb", width=1.5 * self.K)
            c.create_text(x, y, text="i", fill="#e5e7eb", font=self.chip)

    def draw_toast(self, x0, mid, s):
        t = self.toast
        self.draw_toast_icon(t["kind"], x0 + 26 * s, mid)
        self.txt(x0 + 46 * s, mid, t["title"], self.chip)
        if t["text"]:
            tx = x0 + 46 * s + self.chip.measure(t["title"]) / self.K + 10
            self.txt(tx, mid, self.fit(t["text"], self.small, 260 * self.K), self.small, GRAY)

    # ----- page frame
    def draw_page(self, x0, x1):
        c, p = self.c, self.page
        self.hit(self.W / 2 - 40, 0, self.W / 2 + 40, 14, lambda x, y: self.collapse())
        c.create_line(self.W / 2 - 14, 7, self.W / 2 + 14, 7, fill="#2c2c34", width=2 * self.K, capstyle="round")
        if p == "menu":
            return self.draw_menu(x0, x1)
        self.draw_top(x0, x1)
        if p == "home":
            (self.draw_music if NOW["title"] else self.draw_chat)(x0, x1)
        else:
            getattr(self, "draw_" + p)(x0, x1)

    def draw_top(self, x0, x1):
        c, y = self.c, 34
        for i, (m, ic) in enumerate((("command", "pointer"), ("dictate", "mic"), ("ask", "pencil"))):
            x = x0 + 38 + i * 44
            sel = S["mode"] == m
            c.create_oval(x - 17, y - 17, x + 17, y + 17, outline=S["accent"] if sel else "#34343c",
                          fill="#1a1a20" if sel else "", width=self.K)
            self.draw_icon(ic, x, y, "white" if sel else "#d1d5db")
            self.hit(x - 17, y - 17, x + 17, y + 17, lambda a, b, m=m: self.app.set_mode(m))
        icons = ("widgets", "control", "apps", "clipboard", "chat", "menu")
        for i, name in enumerate(icons):
            x = x1 - 34 - (len(icons) - 1 - i) * 39
            on = self.page == name or (name == "chat" and self.page == "home" and False)
            self.draw_icon(name, x, y, "white" if on else GRAY)
            self.hit(x - 17, y - 17, x + 17, y + 17,
                     lambda a, b, n=name: self.set_page("home" if self.page == n else n))
        now = datetime.now()
        xr = x1 - 34 - 5 * 39 - 28
        self.txt(xr, y, now.strftime("%H:%M"), self.small, "#d1d5db", "e")
        self.txt(xr - self.small.measure(now.strftime("%H:%M")) / self.K - 8, y, now.strftime("%a %d %b"),
                 self.small, DIM, "e")

    # ----- music
    def media_cmd(self, cmd):
        actions.media(cmd)
        if cmd == "playpause":
            NOW["playing"] = not NOW["playing"]

    def draw_music(self, x0, x1):
        c, K = self.c, self.K
        left, top = x0 + 30, 70
        art_w, art_h = (112, 63) if NOW["art_wide"] else (66, 66)
        if NOW["art"] is not None and Image is not None:
            ph = self.photo(("art", NOW["art_id"]), NOW["art"], art_w, art_h, 10)
            c.create_image(left, top + 4, image=ph, anchor="nw")
        else:
            self.round_rect(left, top + 4, left + art_w, top + 4 + art_h, 10, fill=mix(self.tint, S["accent"], 0.4))
            self.draw_toast_icon("song", left + art_w / 2, top + 4 + art_h / 2)
        tx = left + art_w + 16
        self.txt(tx, top + 24, self.fit(NOW["title"], self.bold, (290 - art_w - 10) * K), self.bold)
        self.txt(tx, top + 48, self.fit(NOW["artist"], self.font, (290 - art_w - 10) * K), self.font, GRAY)
        pos, dur = now_pos(), NOW["dur"]
        by, bx0, bx1 = top + 98, left + 38, left + 252
        self.txt(left, by, fmt(pos), self.small, "#d1d5db")
        self.txt(bx1 + 10, by, "-" + fmt(max(0, dur - pos)), self.small, "#d1d5db")
        frac = pos / dur if dur else 0
        end = bx0 + (bx1 - bx0) * frac
        self.line(end, by, bx1, by, fill="#3f3f46", width=3)
        pts = []
        xx = bx0
        while xx < end:
            amp = 3.2 if NOW["playing"] else 0
            pts += [xx, by + amp * math.sin(xx * 0.32 - self.t * 0.32)]
            xx += 3
        pts += [end, by]
        if len(pts) >= 4:
            c.create_line(*pts, fill=S["accent"] if NOW["art"] is None else "#7cc4ff", width=3.2 * self.K,
                          smooth=True, capstyle="round", joinstyle="round")
        c.create_rectangle(end - 2, by - 8, end + 2, by + 8, fill="white", outline="")
        self.hit(bx0 - 4, by - 12, bx1 + 4, by + 12, lambda x, y: None)
        ccx, cy = (left + 290) / 2 + 6, by + 40
        col = "#9ca3af"
        for dx in (-5, 5):  # previous
            c.create_polygon([ccx - 62 + dx, cy, ccx - 54 + dx, cy - 6, ccx - 54 + dx, cy + 6], fill=col, outline="")
            c.create_polygon([ccx + 62 - dx, cy, ccx + 54 - dx, cy - 6, ccx + 54 - dx, cy + 6], fill=col, outline="")
        if NOW["playing"]:
            c.create_rectangle(ccx - 6, cy - 9, ccx - 2, cy + 9, fill="white", outline="")
            c.create_rectangle(ccx + 2, cy - 9, ccx + 6, cy + 9, fill="white", outline="")
        else:
            c.create_polygon([ccx - 6, cy - 10, ccx - 6, cy + 10, ccx + 10, cy], fill="white", outline="")
        self.hit(ccx - 78, cy - 16, ccx - 38, cy + 16, lambda x, y: self.media_cmd("previous"))
        self.hit(ccx - 20, cy - 18, ccx + 20, cy + 18, lambda x, y: self.media_cmd("playpause"))
        self.hit(ccx + 38, cy - 16, ccx + 78, cy + 16, lambda x, y: self.media_cmd("next"))

        mid = left + 310
        c.create_line(mid, top + 10, mid, self.th - 28, fill="#2a2a30")
        lx, lw = mid + 22, (x1 - 90 - (mid + 22)) * K
        lyr = NOW["lyrics"]
        cyy = top + 74
        if not S["show_lyrics"]:
            self.txt(lx, cyy, "Lyrics are off", self.font, DIM)
        elif not lyr:
            self.txt(lx, cyy, NOW["lyrics_status"] or "Looking for lyrics...", self.font, DIM)
        else:
            idx = line_index(pos)
            lines = [(idx - 1, "sw", cyy - 26, self.font, "#5b6070"), (idx, "w", cyy, self.lyric, "white"),
                     (idx + 1, "nw", cyy + 26, self.font, "#5b6070")]
            for j, anch, yy, f, col in lines:
                if 0 <= j < len(lyr):
                    c.create_text(lx, yy, text=lyr[j][1] or "♪", font=f, fill=col, anchor=anch, width=int(lw))
        # pin + lyrics buttons
        bx = x1 - 44
        for i, (name, on, fn) in enumerate((("pin", S.get("pin_panel"), self.toggle_pin),
                                            ("eq", S["show_lyrics"], self.toggle_lyrics))):
            yy = top + 30 + i * 52
            c.create_oval(bx - 16, yy - 16, bx + 16, yy + 16, fill="#34343c" if on else "#26262c", outline="")
            if name == "pin":
                c.create_polygon([bx - 4, yy - 8, bx + 4, yy - 8, bx + 3, yy - 1, bx + 7, yy + 2, bx - 7, yy + 2,
                                  bx - 3, yy - 1], fill="white", outline="")
                c.create_line(bx, yy + 2, bx, yy + 9, fill="white", width=1.6 * self.K)
            else:
                for dy in (-3.5, 3.5):
                    c.create_line(bx - 6, yy + dy, bx + 6, yy + dy, fill="white", width=2 * self.K, capstyle="round")
            self.hit(bx - 18, yy - 18, bx + 18, yy + 18, lambda a, b, fn=fn: fn())

    def toggle_pin(self):
        S["pin_panel"] = not S.get("pin_panel")
        settings.save(S)

    def toggle_lyrics(self):
        S["show_lyrics"] = not S["show_lyrics"]
        settings.save(S)

    # ----- chat / history
    def draw_chat(self, x0, x1):
        c, K, th = self.c, self.K, self.th
        # soft glow at the bottom
        for i in range(8):
            rx, ry = 250 - i * 26, 110 - i * 12
            c.create_arc(self.W / 2 - rx, th - ry, self.W / 2 + rx, th + ry, start=0, extent=180,
                         fill=mix(self.tint, "#4338ca", 0.04 + i * 0.035), outline="")
        items = system.history_list()
        pill_mid = 70 + (th - 70 - 90) / 2
        self.round_rect(x0 + 34, pill_mid - 22, x0 + 140, pill_mid + 22, 22, fill=S["notch_color"], outline="#34343c",
                        width=K)
        if S["eyes"] == "bars":
            eyes.bars(c, K, x0 + 87, pill_mid, 0.9, "idle", S, self.t, 0)
        else:
            eyes.draw(c, K, x0 + 87, pill_mid, 0.78, "idle", S, self.t, self.look, self.op, 0)
        if not items:
            self.txt(x0 + 170, pill_mid, "No conversations yet.", self.small, "#7c8799")
        off = min(self.scroll.get("chat", 0), max(0, len(items) - 4))
        for i, it in enumerate(items[off:off + 4]):
            y = 92 + i * 40
            self.txt(x0 + 170, y, self.fit(it["title"] or it["question"], self.chip, 300 * K), self.chip)
            age = system.clip_age(it["t"])
            self.txt(x1 - 34, y, age, self.small, ("#7c8bd1", "#a78bfa", "#4ade80", GRAY)[i % 4], "e")
            self.hit(x0 + 160, y - 16, x1 - 20, y + 16, lambda a, b, it=it: self.open_page(it))
        # input bar
        self.round_rect(x0 + 30, th - 62, x1 - 30, th - 22, 20, fill="#15151a", outline="#202027", width=K)
        c.create_oval(x1 - 66, th - 56, x1 - 38, th - 28, fill="white", outline="")
        c.create_line(x1 - 52, th - 33, x1 - 52, th - 51, fill="#0b0b0b", width=2 * K, capstyle="round")
        c.create_line(x1 - 58, th - 45, x1 - 52, th - 51, x1 - 46, th - 45, fill="#0b0b0b", width=2 * K,
                      capstyle="round", joinstyle="round")
        self.hit(x1 - 68, th - 58, x1 - 36, th - 26, lambda a, b: self.submit())

    def open_page(self, item):
        if item.get("page") and os.path.exists(item["page"]):
            subprocess.Popen([sys.executable, os.path.join(HERE, "answer_window.py"), item["page"]])

    # ----- widgets
    def draw_widgets(self, x0, x1):
        c, K = self.c, self.K
        now, left, mid = datetime.now(), x0 + 38, x0 + 345
        self.txt(left, 106, now.strftime("%I:%M").lstrip("0"), self.big, "white")
        self.txt(left, 148, now.strftime("%A %d %B"), self.small, "#d1d5db")
        for i, zone in enumerate(S.get("world_clocks", [])[:3]):
            t = system.world_time(zone)
            if t is None:
                continue
            xr = x1 - 40 - (2 - i) * 82
            self.txt(xr, 94, zone.split("/")[-1].replace("_", " "), self.small, "#c7ccd6", "e")
            self.txt(xr, 118, t.strftime("%H:%M").lstrip("0") or "0:00", self.mid, "white", "e")
        c.create_line(left, 170, x1 - 38, 170, fill=LINE)
        # to-do
        self.txt(left, 192, "TO-DO", self.tiny, DIM)
        self.txt(mid - 52, 192, "+ Add", self.small, BLUE, "e")
        self.hit(mid - 100, 180, mid - 40, 204, lambda a, b: self.add_todo())
        if time.time() - self.todo_t > 1.0:
            self.todo_cache, self.todo_t = system.todo_list(), time.time()
        todo = self.todo_cache
        if not todo:
            self.txt(left, 226, "Nothing on your list", self.font, "#c7ccd6")
        for i, it in enumerate(todo[:4]):
            y = 224 + i * 28
            c.create_oval(left, y - 7, left + 14, y + 7, outline=GRAY, width=K,
                          fill=S["accent"] if it["done"] else "")
            self.txt(left + 24, y, self.fit(it["text"], self.font, 250 * K), self.font,
                     DIM if it["done"] else "white")
            self.txt(mid - 22, y, "×", self.mid, DIM, "e")
            self.hit(left, y - 12, mid - 60, y + 12, lambda a, b, i=i: self.toggle_todo(i))
            self.hit(mid - 50, y - 12, mid - 14, y + 12, lambda a, b, i=i: self.remove_todo(i))
        # weather + battery
        rx = mid + 18
        self.txt(rx, 192, "WEATHER", self.tiny, DIM)
        on = bool(S.get("show_weather"))
        self.draw_switch(x1 - 40, 224, on, self.toggle_weather)
        self.txt(rx, 224, "Show the weather", self.font, "white")
        data = system.WEATHER["data"]
        if on and data:
            line = f"{data['temp']}°  {data['desc']}" if data["temp"] is not None else data["desc"]
            self.txt(rx, 252, line, self.mid, "white")
            if data.get("city"):
                self.txt(x1 - 40, 252, data["city"], self.small, GRAY, "e")
        elif on:
            self.txt(rx, 252, "Getting the weather...", self.small, GRAY)
        else:
            c.create_text(rx, 242, text="Uses the internet: your rough location, and the weather there.",
                          font=self.tiny.copy() if False else self.small, fill=DIM, anchor="nw", width=int(270 * K))
        c.create_line(rx, 276, x1 - 38, 276, fill=LINE)
        self.txt(rx, 294, "BATTERY", self.tiny, DIM)
        self.txt(rx, 318, system.battery_text(), self.font, "white")

    def draw_switch(self, x, y, on, fn):
        c = self.c
        self.round_rect(x - 44, y - 12, x, y + 12, 12, fill=S["accent"] if on else "#e5e7eb", outline="")
        kx = x - 12 if on else x - 32
        c.create_oval(kx - 9, y - 9, kx + 9, y + 9, fill="white" if on else "#ffffff", outline="#9ca3af" if not on else "")
        self.hit(x - 46, y - 14, x + 2, y + 14, lambda a, b: fn())

    def toggle_weather(self):
        S["show_weather"] = not S.get("show_weather")
        settings.save(S)
        if S["show_weather"]:
            system.bg(system.refresh_weather)

    def add_todo(self):
        from tkinter import simpledialog
        self.root.attributes("-topmost", False)
        text = simpledialog.askstring("To-do", "What do you need to do?", parent=self.root)
        self.root.attributes("-topmost", True)
        if text and text.strip():
            system.todo_add(text)
            self.todo_t = 0

    def toggle_todo(self, i):
        system.todo_toggle(i)
        self.todo_t = 0

    def remove_todo(self, i):
        system.todo_remove(i)
        self.todo_t = 0

    # ----- control center
    def slider(self, x0, x1, y, frac, fn, enabled=True):
        c = self.c
        self.line(x0, y, x1, y, fill="#3a3a42", width=3)
        if frac > 0:
            self.line(x0, y, x0 + (x1 - x0) * frac, y, fill="white" if enabled else "#6b7280", width=3)
        kx = x0 + (x1 - x0) * frac
        c.create_oval(kx - 8, y - 8, kx + 8, y + 8, fill="white" if frac > 0.02 else "#6b7280", outline="")
        if enabled:
            self.hit(x0 - 10, y - 14, x1 + 10, y + 14,
                     lambda x, yy, a=x0, b=x1: fn(max(0.0, min(1.0, (x - a) / (b - a)))), drag=True)

    def draw_control(self, x0, x1):
        c, K = self.c, self.K
        A = system.AUDIO
        left, lend = x0 + 36, x0 + 318
        rx, rend = x0 + 345, x1 - 38
        rows = (94, 135, 176, 217)
        labels = ("Volume", "Brightness", "Sound off", "Microphone off")
        for y, lab in zip(rows, labels):
            self.txt(left, y, lab, self.font, "white")
            c.create_line(left, y + 20, lend, y + 20, fill=LINE)
        if A["ok"] is False:
            self.txt(left + 100, rows[0], "Needs the pycaw package", self.small, DIM)
        else:
            self.slider(left + 108, lend, rows[0], A["vol"], lambda f: (system.bg(system.set_volume, f)))
        if A["bright"] is None:
            self.txt(left + 108, rows[1], "Not available on this screen", self.small, DIM)
        else:
            self.slider(left + 108, lend, rows[1], A["bright"] / 100, lambda f: system.bg(system.set_brightness, int(f * 100)))
        self.draw_switch(lend, rows[2], A["mute"], lambda: system.bg(system.set_mute, not A["mute"]))
        self.draw_switch(lend, rows[3], A["mic_mute"], lambda: system.bg(system.set_mic_mute, not A["mic_mute"]))
        for y, (lab, page) in zip(rows[:3], (("Wi-Fi", "wifi"), ("Bluetooth", "bluetooth"), ("Night light", "nightlight"))):
            self.txt(rx, y, lab, self.font, "white")
            self.txt(rend, y, "›", self.mid, DIM, "e")
            c.create_line(rx, y + 20, rend, y + 20, fill=LINE)
            self.hit(rx, y - 16, rend, y + 18, lambda a, b, p=page: system.open_settings_page(p))
        self.txt(rx, 212, "POWER MODE", self.tiny, DIM)
        x = rx + 4
        for name in ("Battery", "Balanced", "Performance"):
            wdt = self.small.measure(name) / K
            sel = A["power"] == name
            self.txt(x, 238, name, self.small, "white" if sel else GRAY)
            if sel:
                c.create_line(x, 250, x + wdt, 250, fill=BLUE, width=2 * K)
            self.hit(x - 4, 226, x + wdt + 4, 254, lambda a, b, n=name: system.bg(system.set_power, n))
            x += wdt + 26
        c.create_line(left, 262, rend, 262, fill=LINE)
        x = left
        for lab, fn in (("Take a screenshot", self.take_screenshot), ("Snip", system.snip),
                        ("Lock this PC", system.lock_pc)):
            self.txt(x, 286, lab, self.small, BLUE)
            wdt = self.small.measure(lab) / K
            self.hit(x - 4, 272, x + wdt + 4, 300, lambda a, b, fn=fn: fn())
            x += wdt + 30
        if self.t % 60 == 0 and self.page == "control":
            system.bg(system.refresh_controls)

    def take_screenshot(self):
        def work():
            try:
                path = system.screenshot()
                self.app.ui_queue.put(("toast", "shot", "Screenshot saved", os.path.basename(path)))
            except Exception:
                self.app.ui("error", "Couldn't take a screenshot")
        system.bg(work)

    # ----- apps
    def draw_apps(self, x0, x1):
        c, K = self.c, self.K
        apps = system.apps_list()
        tiles = [(a, i) for i, a in enumerate(apps)] + [(None, -1)]
        for n, (a, idx) in enumerate(tiles):
            row, col = divmod(n, 6)
            x = x0 + 66 + col * 105
            y = 100 + row * 100
            if a is None:
                c.create_oval(x - 22, y - 22, x + 22, y + 22, outline="#3a3a44", width=K)
                c.create_line(x - 7, y, x + 7, y, fill=BLUE, width=2 * K, capstyle="round")
                c.create_line(x, y - 7, x, y + 7, fill=BLUE, width=2 * K, capstyle="round")
                self.txt(x, y + 40, "Add an app", self.small, GRAY, "center")
                self.hit(x - 30, y - 30, x + 30, y + 52, lambda p, q: self.add_app())
                continue
            c.create_oval(x - 22, y - 22, x + 22, y + 22, fill="#1b1b21", outline="")
            icon = a.get("icon")
            if icon and os.path.exists(icon) and Image is not None:
                try:
                    ph = self.photo(("app", icon), Image.open(icon), 30, 30, 6)
                    c.create_image(x - 15, y - 15, image=ph, anchor="nw")
                except Exception:
                    self.txt(x, y, a["name"][:1].upper(), self.bold, "white", "center")
            else:
                self.txt(x, y, a["name"][:1].upper(), self.bold, "white", "center")
            self.txt(x, y + 40, self.fit(a["name"], self.small, 92 * K), self.small, "#d1d5db", "center")

            def launch(p, q, a=a):
                system.app_launch(a)
            launch.app_index = idx
            self.hit(x - 30, y - 30, x + 30, y + 52, launch)

    def add_app(self):
        from tkinter import filedialog
        self.root.attributes("-topmost", False)
        path = filedialog.askopenfilename(parent=self.root, title="Pick a program or shortcut",
                                          filetypes=[("Programs", "*.exe *.lnk"), ("All files", "*.*")])
        self.root.attributes("-topmost", True)
        if path:
            system.bg(system.app_add, path)

    # ----- clipboard history
    def draw_clipboard(self, x0, x1):
        c, K = self.c, self.K
        with system.LOCK:
            items = list(system.CLIP["items"])
        self.txt(x1 - 38, 82, "Clear", self.font, BLUE, "e")
        self.hit(x1 - 90, 68, x1 - 30, 96, lambda a, b: system.clip_clear())
        if not S.get("clipboard_history", True):
            self.txt((x0 + x1) / 2, 200, "Clipboard history is off (Settings > General)", self.font, DIM, "center")
            return
        if not items:
            self.txt((x0 + x1) / 2, 200, "Copy something and it will show up here", self.font, DIM, "center")
            return
        off = min(self.scroll.get("clipboard", 0), max(0, len(items) - 6))
        for i, it in enumerate(items[off:off + 6]):
            y = 118 + i * 41
            c.create_line(x0 + 36, y + 20, x1 - 36, y + 20, fill=LINE)
            if it["thumb"] is not None and Image is not None:
                ph = self.photo(("clip", it["id"]), it["thumb"], 48, 32, 4)
                c.create_image(x0 + 38, y - 16, image=ph, anchor="nw")
            else:
                self.txt(x0 + 46, y, "¶", self.mid, "#a78bfa", "center")
            label = it["text"].replace("\n", " ").strip() or "(empty)"
            self.txt(x0 + 104, y, self.fit(label, self.font, 270 * K), self.font, "white")
            kind = "Picture" if it["kind"] == "image" else "Text"
            self.txt(x1 - 138, y, f"{kind} · {system.clip_age(it['t'])}", self.small, GRAY, "e")
            self.txt(x1 - 104, y, "Pin", self.small, "white" if it["pinned"] else DIM, "center")
            self.txt(x1 - 52, y, "×", self.mid, DIM, "center")
            self.hit(x0 + 30, y - 18, x1 - 190, y + 18, lambda a, b, it=it: self.copy_back(it))
            self.hit(x1 - 122, y - 16, x1 - 86, y + 16, lambda a, b, it=it: system.clip_pin(it))
            self.hit(x1 - 68, y - 16, x1 - 36, y + 16, lambda a, b, it=it: system.clip_remove(it))

    def copy_back(self, it):
        system.clip_copy_back(it)
        self.add_toast("copy", "Copied again", it["text"].replace("\n", " ")[:40])
        self.collapse()

    # ----- menu
    def draw_menu(self, x0, x1):
        c, K = self.c, self.K
        pill = (self.W / 2 - 52, 22, self.W / 2 + 52, 62)
        self.round_rect(*pill, 20, fill=S["notch_color"], outline="#2c2c34", width=K)
        if S["eyes"] == "bars":
            eyes.bars(c, K, self.W / 2, 42, 0.8, "idle", S, self.t, 0)
        else:
            eyes.draw(c, K, self.W / 2, 43, 0.62, "idle", S, self.t, self.look, self.op, 0)
        self.txt(x0 + 36, 86, "Menu", self.bold, "white")
        self.txt(x1 - 36, 86, "Done", self.font, BLUE, "e")
        self.hit(x1 - 90, 72, x1 - 28, 100, lambda a, b: self.set_page("home"))
        a = self.app
        voice_on = S.get("speak_answers", True) or S.get("voice_replies", True)
        items = [("↺", "History", lambda: self.set_page("chat")),
                 ("✎", "New chat", self.new_chat),
                 ("♪" if not voice_on else "🔇", "Unmute voice" if not voice_on else "Mute voice", self.toggle_voice),
                 ("✦", "What Bravis\ncan do", lambda: system.bg(self.show_help)),
                 ("◎", "Your sites", lambda: self.open_manager("sites")),
                 ("⊞", "App names", lambda: self.open_manager("apps")),
                 ("⚑", "Guide", lambda: system.bg(self.show_guide)),
                 ("✓", "System check", lambda: system.bg(self.system_check)),
                 ("⚿", "Privacy", lambda: system.bg(self.show_privacy)),
                 ("⚙", "Settings", self.open_settings),
                 ("◐", "Look", self.open_customize),
                 ("⏻", "Quit", self.quit)]
        colw = (x1 - x0 - 40) / 4
        for i, (glyph, label, fn) in enumerate(items):
            row, col = divmod(i, 4)
            x = x0 + 20 + colw * (col + 0.5)
            y = 148 + row * 82
            red = label == "Quit"
            self.txt(x, y, glyph, self.icon, "#ef4444" if red else "white", "center")
            self.txt(x, y + 32, label, self.small, "#ef4444" if red else "white", "center", justify="center")
            self.hit(x - colw / 2 + 6, y - 24, x + colw / 2 - 6, y + 50, lambda p, q, fn=fn: fn())

    def new_chat(self):
        ai.new_chat()
        self.set_page("home")
        self.add_toast("info", "New chat", "Bravis forgot the conversation")

    def toggle_voice(self):
        on = not (S.get("speak_answers", True) or S.get("voice_replies", True))
        S["speak_answers"] = S["voice_replies"] = on
        if not on:
            voice.speaker.hush()
        settings.save(S)

    # ----- info pages (opened in the answer window)
    def _info(self, title, body_html):
        page = {"title": title, "summary": "", "sections": []}
        path = answer_window.save(page, title, {"raw": body_html})
        subprocess.Popen([sys.executable, os.path.join(HERE, "answer_window.py"), path])

    def show_help(self):
        try:
            text = open(os.path.join(HERE, "installer.txt"), encoding="utf-8").read()
            part = text.split("THINGS TO SAY IN COMMAND MODE")[1].split("TIPS")[0]
        except Exception:
            part = "Hold Right Alt and talk."
        self._info("What Bravis can do", f"<pre>{answer_window.html.escape(part.strip())}</pre>")

    def show_guide(self):
        try:
            text = open(os.path.join(HERE, "installer.txt"), encoding="utf-8").read()
        except Exception:
            text = "installer.txt not found"
        self._info("Guide", f"<pre>{answer_window.html.escape(text)}</pre>")

    def show_privacy(self):
        body = ("<div class='card'><h2>What stays on your PC</h2><p>Speech recognition, the local AI, your voice, "
                "clipboard history (in memory only), to-do list, apps and sites all stay on this PC.</p></div>"
                "<div class='card'><h2>What uses the internet</h2><p>Lyrics (LRCLIB), facts and pictures "
                "(Wikipedia), weather if you turn it on (your rough location from your IP address), and Claude only "
                "if you add an API key in Settings.</p></div>"
                "<div class='card'><h2>What is saved</h2><p>Settings, to-do items, your apps and sites, pinned "
                "clipboard text and your question history are saved in the Bravis folder (data). "
                "Delete that folder to erase them.</p></div>")
        self._info("Privacy", body)

    def system_check(self):
        rows = []

        def check(name, fn):
            try:
                res = fn()
                rows.append((True, name, res if isinstance(res, str) else ""))
            except Exception as e:
                rows.append((False, name, str(e)[:90]))

        def mic():
            import sounddevice as sd
            return sd.query_devices(kind="input")["name"]

        def speech():
            if self.app.model is None:
                raise RuntimeError("still loading or failed")
            return S["whisper_model"]

        def brain():
            problem = ai.availability_error()
            if problem:
                raise RuntimeError(problem)
            return "Claude" if ai.using_claude() else "Ollama · " + S["model"]

        def voices():
            if not voice.speaker.names:
                raise RuntimeError("no voices found")
            return ", ".join(voice.speaker.names[:3])

        def ocr():
            from winrt.windows.media.ocr import OcrEngine
            OcrEngine.try_create_from_user_profile_languages()

        def uia():
            import uiautomation  # noqa: F401

        def vol():
            if system.AUDIO["ok"] is False:
                raise RuntimeError("volume control unavailable (pycaw)")

        def net():
            import urllib.request
            urllib.request.urlopen("https://en.wikipedia.org", timeout=4)

        for name, fn in (("Microphone", mic), ("Speech recognition", speech), ("AI brain", brain),
                         ("Voice", voices), ("Screen reading (OCR)", ocr), ("Page controls (UI Automation)", uia),
                         ("Volume control", vol), ("Internet", net)):
            check(name, fn)
        body = "".join(f"<div class='card'><h2>{'✓' if ok else '✗'} {answer_window.html.escape(n)}</h2>"
                       f"<p>{answer_window.html.escape(d)}</p></div>" for ok, n, d in rows)
        self._info("System check", body)

    def quit(self):
        try:
            import keyboard
            keyboard.unhook_all()
        except Exception:
            pass
        self.root.destroy()
        os._exit(0)
