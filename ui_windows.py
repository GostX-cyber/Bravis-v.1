"""Bravis's own windows: Customize (eyes, mouth, accessories), Settings, and the lists of
your sites and app names. These are mixed into the notch (see ui.py)."""
import math
import os
import time
import tkinter as tk
from tkinter import colorchooser, filedialog, simpledialog

import ai
import eyes
import settings
import system
import voice
from settings import S

NOTCH_COLORS = {"Black": "#0b0b0b", "Graphite": "#26262b", "Midnight": "#0e1733", "Plum": "#261030"}
SIZES = {"small": 32, "medium": 38, "large": 46}
BG, FG, FIELD = "#111114", "#e5e7eb", "#1c1c21"


class Windows:
    # ---------------------------------------------------------------- shared widgets
    def _toplevel(self, title):
        w = tk.Toplevel(self.root)
        w.title(title)
        w.configure(bg=BG, padx=22, pady=18)
        w.attributes("-topmost", True)
        w.resizable(False, False)
        return w

    def _label(self, parent, text, row, col=0, **kw):
        lab = tk.Label(parent, text=text, fg=kw.pop("fg", FG), bg=BG, font=kw.pop("font", self.font), **kw)
        lab.grid(row=row, column=col, sticky="w", pady=5)
        return lab

    def _menu(self, parent, var, choices, width=16):
        om = tk.OptionMenu(parent, var, *choices)
        om.config(bg=FIELD, fg=FG, activebackground="#2a2a30", activeforeground=FG, relief="flat",
                  highlightthickness=0, font=self.font, width=width)
        om["menu"].config(bg=FIELD, fg=FG, font=self.font)
        return om

    def _scale(self, parent, lo, hi, step, value, length=200):
        sc = tk.Scale(parent, from_=lo, to=hi, resolution=step, orient="horizontal",
                      length=int(length * self.K), bg=BG, fg=FG, troughcolor=FIELD, highlightthickness=0,
                      activebackground="#2a2a30", font=self.small, relief="flat")
        sc.set(value)
        return sc

    def _check(self, parent, var):
        return tk.Checkbutton(parent, variable=var, bg=BG, activebackground=BG, selectcolor=FIELD, fg=FG,
                              relief="flat", highlightthickness=0)

    def _button(self, parent, text, cmd, primary=False):
        return tk.Button(parent, text=text, command=cmd, relief="flat", font=self.chip if primary else self.font,
                         bg=S["accent"] if primary else FIELD, fg="#0b0b0b" if primary else FG,
                         padx=16, pady=4)

    # ---------------------------------------------------------------- customize: eyes, mouth, accessory
    def open_customize(self):
        if self.cwin is not None and self.cwin.winfo_exists():
            self.cwin.lift()
            return
        K = self.K
        w = self.cwin = self._toplevel("Bravis look")
        v = {"eyes": tk.StringVar(value=S["eyes"]), "mouth": tk.StringVar(value=S.get("mouth", "none")),
             "acc": tk.StringVar(value=S.get("accessory", "none")), "state": tk.StringVar(value="idle"),
             "wander": tk.BooleanVar(value=bool(S.get("wander"))),
             "react": tk.BooleanVar(value=bool(S.get("react_voice", True)))}
        color = {"value": S.get("eye_color", "auto") or "auto"}
        tk.Label(w, text="Customize Bravis", fg="white", bg=BG, font=self.bold).grid(
            row=0, column=0, columnspan=2, sticky="w")
        pw, ph = int(300 * K), int(76 * K)
        pv = tk.Canvas(w, width=pw, height=ph, bg="#26262b", highlightthickness=0)
        pv.grid(row=1, column=0, columnspan=2, pady=(10, 12))

        def row(i, label, widget):
            self._label(w, label, i)
            widget.grid(row=i, column=1, sticky="ew", pady=5, padx=(18, 0))

        row(2, "Eyes", self._menu(w, v["eyes"], eyes.STYLES))
        row(3, "Mouth", self._menu(w, v["mouth"], eyes.MOUTHS))
        row(4, "Accessory", self._menu(w, v["acc"], eyes.ACCESSORIES))
        cf = tk.Frame(w, bg=BG)
        cbtn = tk.Button(cf, text="Pick color", relief="flat", font=self.font, fg="#0b0b0b")
        cauto = tk.Button(cf, text="Auto", relief="flat", font=self.font, bg=FIELD, fg=FG)

        def paint_btn():
            c0 = color["value"]
            shown = c0 if c0.startswith("#") else eyes.color_for({"eyes": v["eyes"].get(), "accent": S["accent"]})
            cbtn.config(bg=shown, activebackground=shown)

        def pick():
            got = colorchooser.askcolor(color=color["value"] if color["value"].startswith("#") else "#ffffff",
                                        parent=w)[1]
            if got:
                color["value"] = got

        def auto():
            color["value"] = "auto"

        cbtn.config(command=pick)
        cauto.config(command=auto)
        cbtn.pack(side="left")
        cauto.pack(side="left", padx=(8, 0))
        row(5, "Color", cf)
        blink_every = self._scale(w, 1, 12, 0.5, float(S.get("blink_every", 4.0)))
        row(6, "Blink every (seconds)", blink_every)
        blink_ms = self._scale(w, 60, 500, 20, int(S.get("blink_ms", 160)))
        row(7, "Blink length (ms)", blink_ms)
        look_amt = self._scale(w, 0, 2, 0.1, float(S.get("look_amount", 1.0)))
        row(8, "Eye movement", look_amt)
        row(9, "Drift around when idle", self._check(w, v["wander"]))
        row(10, "Widen with my voice", self._check(w, v["react"]))
        row(11, "Preview", self._menu(w, v["state"], ("idle", "listening", "thinking", "talking", "done", "error")))

        def cfg_now():
            return {"eyes": v["eyes"].get(), "mouth": v["mouth"].get(), "accessory": v["acc"].get(),
                    "eye_color": color["value"], "accent": S["accent"], "notch_color": S["notch_color"],
                    "blink_every": float(blink_every.get()), "blink_ms": float(blink_ms.get()),
                    "look_amount": float(look_amt.get()), "wander": v["wander"].get(),
                    "react_voice": v["react"].get()}

        blinker, st = eyes.Blinker(), {"t": 0, "look": 0.0}

        def preview():
            if not w.winfo_exists():
                return
            cfg = cfg_now()
            paint_btn()
            st["t"] += 1
            if cfg["wander"]:
                target = 0.9 * math.sin(st["t"] * 0.021) * max(cfg["look_amount"], 0.5)
            else:
                dx = w.winfo_pointerx() - (pv.winfo_rootx() + pw / 2)
                target = max(-1.0, min(1.0, dx / (500 * K))) * cfg["look_amount"]
            st["look"] += (target - st["look"]) * 0.15
            op = blinker.openness(time.monotonic(), cfg["blink_every"], cfg["blink_ms"])
            state = v["state"].get()
            level = 0.5 + 0.5 * math.sin(st["t"] * 0.15) if state == "listening" else 0.0
            pv.delete("all")
            x0, x1, y0, y1, r = 60, 240, -30, 70, 24
            pv.create_polygon([x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
                               x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0], smooth=True,
                              fill=cfg["notch_color"], outline="")
            if cfg["eyes"] == "bars":
                eyes.bars(pv, K, 150, 36, 1.3, state, cfg, st["t"], level)
            else:
                eyes.draw(pv, K, 150, 36, 1.3, state, cfg, st["t"], st["look"], op, level)
            pv.scale("all", 0, 0, K, K)
            w.after(33, preview)

        def save():
            c = cfg_now()
            S.update(eyes=c["eyes"], mouth=c["mouth"], accessory=c["accessory"], eye_color=c["eye_color"],
                     blink_every=c["blink_every"], blink_ms=int(c["blink_ms"]), look_amount=c["look_amount"],
                     wander=c["wander"], react_voice=c["react_voice"])
            settings.save(S)
            w.destroy()
            self.app.ui("done", "Look saved")

        def reset():
            v["eyes"].set("round")
            v["mouth"].set("none")
            v["acc"].set("none")
            color["value"] = "auto"
            blink_every.set(4.0)
            blink_ms.set(160)
            look_amt.set(1.0)
            v["wander"].set(False)
            v["react"].set(True)

        bf = tk.Frame(w, bg=BG)
        bf.grid(row=12, column=0, columnspan=2, sticky="e", pady=(10, 0))
        self._button(bf, "Reset", reset).pack(side="left", padx=(0, 8))
        self._button(bf, "Cancel", w.destroy).pack(side="left", padx=(0, 8))
        self._button(bf, "Save", save, True).pack(side="left")
        preview()

    # ---------------------------------------------------------------- settings
    def open_settings(self):
        if self.win is not None and self.win.winfo_exists():
            self.win.lift()
            return
        assistant_name = str(S.get("assistant_name", "Bravis")).strip() or "Assistant"
        w = self.win = self._toplevel(f"{assistant_name} settings")
        vars_ = {}

        def sv(key, default=""):
            vars_[key] = tk.StringVar(value=str(S.get(key, default)))
            return vars_[key]

        def bv(key):
            vars_[key] = tk.BooleanVar(value=bool(S.get(key)))
            return vars_[key]

        tabs = tk.Frame(w, bg=BG)
        tabs.grid(row=0, column=0, sticky="w", pady=(0, 10))
        body = tk.Frame(w, bg=BG)
        body.grid(row=1, column=0)
        pages = {n: tk.Frame(body, bg=BG) for n in ("General", "AI", "Voice")}

        def show(name):
            for n, f in pages.items():
                f.grid_forget()
                buttons[n].config(bg=S["accent"] if n == name else FIELD, fg="#0b0b0b" if n == name else FG)
            pages[name].grid(row=0, column=0)

        buttons = {}
        for n in pages:
            buttons[n] = tk.Button(tabs, text=n, command=lambda n=n: show(n), relief="flat", font=self.font,
                                   padx=16, pady=3)
            buttons[n].pack(side="left", padx=(0, 6))

        def add(page, i, label, widget):
            self._label(pages[page], label, i)
            widget.grid(row=i, column=1, sticky="ew", pady=5, padx=(18, 0))

        g = pages["General"]
        name_entry = tk.Entry(g, textvariable=sv("assistant_name", "Bravis"), bg=FIELD, fg=FG,
                              insertbackground="white", relief="flat", font=self.font, width=22)
        add("General", 0, "Assistant name", name_entry)
        add("General", 1, "Your name", tk.Entry(g, textvariable=sv("user_name"), bg=FIELD, fg=FG,
                                                 insertbackground="white", relief="flat", font=self.font, width=22))
        add("General", 2, "Greeting title", self._menu(g, sv("greeting_title", "Sir"),
            ("Sir", "Madam", "Mx.", "No title")))
        add("General", 3, "Say your name in replies", self._check(g, bv("personal_greeting")))
        add("General", 4, "What Right Alt does", self._menu(g, sv("mode"), ("command", "dictate", "ask")))
        color_names = list(NOTCH_COLORS) + ["Custom"]
        cur = next((n for n, c in NOTCH_COLORS.items() if c == S["notch_color"]), "Custom")
        vars_["_color"] = tk.StringVar(value=cur)
        add("General", 5, "Notch color", self._menu(g, vars_["_color"], color_names))
        add("General", 6, "Size", self._menu(g, sv("size"), tuple(SIZES)))
        add("General", 7, "Show lyrics", self._check(g, bv("show_lyrics")))
        add("General", 8, "Alerts in the notch", self._check(g, bv("notifications")))
        add("General", 9, "Remember what I copy", self._check(g, bv("clipboard_history")))
        add("General", 10, "Show weather (uses internet)", self._check(g, bv("show_weather")))
        add("General", 11, "Speech recognition", self._menu(g, sv("whisper_model"), ("tiny.en", "base.en", "small.en")))
        self._label(g, "Speech recognition changes apply the next time Bravis starts.", 9, fg="#6b7280",
                    font=self.small).grid(columnspan=2)

        a = pages["AI"]
        add("AI", 0, "AI brain", self._menu(a, sv("brain"), ("local", "claude")))
        model = tk.Entry(a, textvariable=sv("model"), bg=FIELD, fg=FG, insertbackground="white", relief="flat",
                         font=self.font, width=22)
        add("AI", 1, "Local model (Ollama)", model)
        key = tk.Entry(a, textvariable=sv("anthropic_key"), bg=FIELD, fg=FG, insertbackground="white",
                       relief="flat", font=self.font, width=22, show="•")
        add("AI", 2, "Claude API key", key)
        cm = tk.Entry(a, textvariable=sv("claude_model"), bg=FIELD, fg=FG, insertbackground="white",
                      relief="flat", font=self.font, width=22)
        add("AI", 3, "Claude model", cm)
        status = ("Using Claude" if ai.using_claude() else
                  "Local AI is running" if ai.available() else "Local AI is not running (see installer.txt)")
        self._label(a, status, 4, fg="#9ca3af", font=self.small).grid(columnspan=2)
        self._label(a, "Local is free and private. Claude answers much better but uses your own API key.",
                    5, fg="#6b7280", font=self.small).grid(columnspan=2)

        vo = pages["Voice"]
        add("Voice", 0, "Speak answers", self._check(vo, bv("speak_answers")))
        add("Voice", 1, "Speak command replies", self._check(vo, bv("voice_replies")))
        add("Voice", 2, "Bravis's voice",
            self._menu(vo, sv("voice"), ["auto-male", "auto-female"] + list(voice.speaker.names)))
        rate = self._scale(vo, -5, 5, 1, int(S.get("voice_rate", 0)))
        add("Voice", 3, "Voice speed", rate)
        add("Voice", 4, "Interrupt by talking over it", self._check(vo, bv("voice_interrupt")))
        add("Voice", 5, "Interrupt sensitivity", self._menu(vo, sv("interrupt_sensitivity"), ("low", "medium", "high")))

        def test_voice():
            voice.speaker.configure(vars_["voice"].get(), int(rate.get()))
            voice.say(f"Hello, I'm {S.get('assistant_name', 'Bravis')}. This is how I sound.")

        self._button(vo, "Test voice", test_voice).grid(row=6, column=1, sticky="w", pady=8, padx=(18, 0))

        def save():
            for k, var in vars_.items():
                if not k.startswith("_"):
                    S[k] = var.get()
            S["voice_rate"] = int(rate.get())
            col = vars_["_color"].get()
            if col in NOTCH_COLORS:
                S["notch_color"] = NOTCH_COLORS[col]
            elif col == "Custom":
                got = colorchooser.askcolor(color=S["notch_color"], parent=w)[1]
                if got:
                    S["notch_color"] = got
            S["model"] = S["model"].strip() or "llama3.2"
            voice.speaker.configure(S["voice"], S["voice_rate"])
            settings.save(S)
            w.destroy()
            self.app.ui("done", "Settings saved")

        bf = tk.Frame(w, bg=BG)
        bf.grid(row=2, column=0, sticky="e", pady=(12, 0))
        self._button(bf, "Cancel", w.destroy).pack(side="left", padx=(0, 8))
        self._button(bf, "Save", save, True).pack(side="left")
        show("General")

    # ---------------------------------------------------------------- your sites / app names
    def open_manager(self, kind):
        """kind: 'sites' (spoken name -> web address) or 'apps' (spoken name -> program)."""
        w = self._toplevel("Your sites" if kind == "sites" else "App names")
        tk.Label(w, text="Say 'open <name>' and Bravis opens it.", fg="#9ca3af", bg=BG,
                 font=self.small).grid(row=0, column=0, columnspan=2, sticky="w")
        lb = tk.Listbox(w, bg=FIELD, fg=FG, relief="flat", font=self.font, width=42, height=9,
                        highlightthickness=0, selectbackground=S["accent"], selectforeground="#0b0b0b")
        lb.grid(row=1, column=0, columnspan=2, pady=10)

        def entries():
            if kind == "sites":
                return sorted(system.load_json("sites.json", {}).items())
            return [(a["name"], a["path"]) for a in system.apps_list()]

        def refresh():
            lb.delete(0, "end")
            for n, t in entries():
                lb.insert("end", f"{n}   →   {os.path.basename(t) if kind == 'apps' else t}")

        def add():
            name = simpledialog.askstring("Name", "What will you say? (for example: my school)", parent=w)
            if not name:
                return
            if kind == "sites":
                url = simpledialog.askstring("Address", "Web address (for example: portal.myschool.edu)", parent=w)
                if url:
                    sites = system.load_json("sites.json", {})
                    sites[name.lower().strip()] = url if url.startswith("http") else "https://" + url
                    system.save_json("sites.json", sites)
            else:
                path = filedialog.askopenfilename(parent=w, title="Pick the program",
                                                  filetypes=[("Programs", "*.exe *.lnk"), ("All files", "*.*")])
                if path:
                    entry = system.app_add(path)
                    apps = system.apps_list()
                    apps[-1]["name"] = name.strip()
                    system.save_json("apps.json", apps)
            refresh()

        def remove():
            sel = lb.curselection()
            if not sel:
                return
            name = entries()[sel[0]][0]
            if kind == "sites":
                sites = system.load_json("sites.json", {})
                sites.pop(name, None)
                system.save_json("sites.json", sites)
            else:
                system.app_remove(sel[0])
            refresh()

        bf = tk.Frame(w, bg=BG)
        bf.grid(row=2, column=0, columnspan=2, sticky="e")
        self._button(bf, "Remove", remove).pack(side="left", padx=(0, 8))
        self._button(bf, "Add", add, True).pack(side="left")
        refresh()
