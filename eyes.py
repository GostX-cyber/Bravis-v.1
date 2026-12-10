"""Bravis's face: every eye style, mouths and accessories, the blink timer, and how they react
to your voice.
Used by the notch and by the Customize window's live preview."""
import math
import random
import re

STYLES = ("round", "pixel", "happy", "visor", "bars", "demonic", "godly", "cross",
          "heart", "star", "diamond", "cat")
ALIASES = {
    "demon": "demonic", "devil": "demonic", "evil": "demonic", "satanic": "demonic",
    "hell": "demonic", "scary": "demonic", "angry": "demonic",
    "god": "godly", "angel": "godly", "angelic": "godly", "holy": "godly",
    "heavenly": "godly", "divine": "godly",
    "crucifix": "cross", "plus": "cross",
    "hearts": "heart", "love": "heart", "lovely": "heart",
    "stars": "star", "gem": "diamond", "kitty": "cat", "feline": "cat", "slit": "cat",
    "normal": "round", "default": "round", "classic": "round", "regular": "round",
    "pixels": "pixel", "robot": "pixel", "retro": "pixel",
    "smile": "happy", "smiley": "happy", "cute": "happy",
    "cyclops": "visor", "scanner": "visor", "waves": "bars", "waveform": "bars",
}
MOUTHS = ("none", "smile", "grin", "flat", "open", "fangs")
ACCESSORIES = ("none", "horns", "halo", "crown", "glasses", "blush")
DEFAULT_COLORS = {"round": "#ffffff", "happy": "#ffffff", "cross": "#ffffff",
                  "demonic": "#ef4444", "godly": "#fde047", "heart": "#f472b6",
                  "star": "#facc15", "cat": "#a3e635"}  # others use your accent color


def style_from(text):
    """Turns a word like 'demon' or 'angel' into one of STYLES, or None."""
    t = str(text).lower()
    if t in STYLES:
        return t
    for w in re.findall(r"[a-z]+", t):
        if w in STYLES:
            return w
        if w in ALIASES:
            return ALIASES[w]
    return None


def color_for(cfg):
    c = str(cfg.get("eye_color") or "auto")
    if c.startswith("#") and len(c) in (4, 7):
        return c
    return DEFAULT_COLORS.get(cfg.get("eyes")) or cfg.get("accent", "#a78bfa")


class Blinker:
    """Decides how open the eyes are (1 = open, 0.08 = shut)."""

    def __init__(self):
        self.next, self.start = None, None

    def openness(self, now, every=4.0, ms=160):
        every, dur = max(0.5, float(every)), max(0.05, float(ms) / 1000)
        if self.next is None:
            self.next = now + every
        if self.start is None:
            if now < self.next:
                return 1.0
            self.start = now
        p = (now - self.start) / dur
        if p >= 1:
            self.start = None
            self.next = now + every * random.uniform(0.7, 1.3)
            return 1.0
        return max(0.08, abs(1 - 2 * p))


def line(c, K, *pts, width=4, **kw):
    return c.create_line(*pts, width=width * K, capstyle="round", **kw)


# ------------------------------------------------------------------ bars
def bars(c, K, cx, mid, s, state, cfg, t, level=0.0):
    custom = str(cfg.get("eye_color") or "auto").startswith("#")
    color = {"listening": "#ffffff", "thinking": "#facc15", "music": cfg.get("accent", "#a78bfa"),
             "error": "#f87171", "done": "#4ade80"}.get(state, color_for(cfg) if custom else "#e5e7eb")
    for i in range(5):
        if state == "listening":
            amp = 3 + level * 11 * (0.5 + 0.5 * math.sin(t * 0.5 + i * 1.3) ** 2)
        elif state == "thinking":
            amp = 3 + 6 * max(0.0, math.sin(t * 0.25 - i * 0.7))
        elif state == "music":
            amp = 2 + 4 * abs(math.sin(t * 0.15 + i * 0.9))
        elif state == "talking":
            amp = 2 + 6 * abs(math.sin(t * 0.4 + i * 0.8))
        else:
            amp = 1.5 + 0.8 * math.sin(t * 0.08 + i * 0.6)
        x = cx + (i - 2) * 8 * s
        line(c, K, x, mid - amp * s, x, mid + amp * s, fill=color, width=4 * s)


# ------------------------------------------------------- one eye per style
def _round(c, K, ex, ey, s, side, col, dark, look, op, t):
    r = 6 * s
    c.create_oval(ex - r, ey - r * op, ex + r, ey + r * op, fill=col, outline="")
    if op > 0.5:
        pr = 3 * s
        px = ex + max(-r + pr, min(r - pr, look * 2.5 * s))
        c.create_oval(px - pr, ey - pr * op, px + pr, ey + pr * op, fill=dark, outline="")


def _pixel(c, K, ex, ey, s, side, col, dark, look, op, t):
    r = 4.5 * s
    c.create_rectangle(ex - r, ey - r * op, ex + r, ey + r * op, fill=col, outline="")


def _demonic(c, K, ex, ey, s, side, col, dark, look, op, t):
    inner, outer = ex - side * 7.5 * s, ex + side * 7.5 * s
    pts = [inner, ey + 3 * s * op, ex - side * 1.5 * s, ey - 1.5 * s * op, outer, ey - 5 * s * op,
           ex + side * 2.5 * s, ey + 4.5 * s * op]
    c.create_polygon(pts, fill=col, outline="", smooth=True)
    if op > 0.5:
        px = ex + look * 1.5 * s
        line(c, K, px, ey - 3.2 * s * op, px, ey + 3.2 * s * op, fill=dark, width=1.2 * s)
    line(c, K, inner - side * 0.5 * s, ey - 3.5 * s, outer + side * 1.5 * s, ey - 8.5 * s,
         fill=col, width=1.5 * s)


def _godly(c, K, ex, ey, s, side, col, dark, look, op, t):
    r = 5.5 * s
    c.create_oval(ex - r, ey - r * op, ex + r, ey + r * op, fill=col, outline="")
    c.create_oval(ex - r * 0.45, ey - r * 0.45 * op, ex + r * 0.45, ey + r * 0.45 * op,
                  fill="#ffffff", outline="")
    glow = 8 * s + math.sin(t * 0.12) * 0.8 * s
    c.create_oval(ex - glow, ey - glow * op, ex + glow, ey + glow * op, outline=col, width=1 * K)


def _cross(c, K, ex, ey, s, side, col, dark, look, op, t):
    c.create_rectangle(ex - 1.7 * s, ey - 7 * s * op, ex + 1.7 * s, ey + 7.5 * s * op, fill=col, outline="")
    c.create_rectangle(ex - 5 * s, ey - 3 * s * op, ex + 5 * s, ey - 0.2 * s * op, fill=col, outline="")


def _heart(c, K, ex, ey, s, side, col, dark, look, op, t):
    k = 0.4 * s * (1 + 0.06 * math.sin(t * 0.25))
    pts = []
    for i in range(28):
        a = 2 * math.pi * i / 28
        x = 16 * math.sin(a) ** 3
        y = 13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)
        pts += [ex + k * x, ey - k * (y + 2.5) * op]
    c.create_polygon(pts, fill=col, outline="")


def _star(c, K, ex, ey, s, side, col, dark, look, op, t):
    pts = []
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5
        r = (7.5 if i % 2 == 0 else 3.2) * s
        pts += [ex + r * math.cos(a), ey + r * math.sin(a) * op]
    c.create_polygon(pts, fill=col, outline="")


def _diamond(c, K, ex, ey, s, side, col, dark, look, op, t):
    c.create_polygon([ex, ey - 7.5 * s * op, ex + 5.5 * s, ey, ex, ey + 7.5 * s * op, ex - 5.5 * s, ey],
                     fill=col, outline="")


def _cat(c, K, ex, ey, s, side, col, dark, look, op, t):
    c.create_oval(ex - 5.5 * s, ey - 7.5 * s * op, ex + 5.5 * s, ey + 7.5 * s * op, fill=col, outline="")
    if op > 0.5:
        px = ex + look * 1.8 * s
        c.create_oval(px - 1.2 * s, ey - 6.5 * s * op, px + 1.2 * s, ey + 6.5 * s * op, fill=dark, outline="")


DRAWERS = {"round": _round, "pixel": _pixel, "demonic": _demonic, "godly": _godly,
           "cross": _cross, "heart": _heart, "star": _star, "diamond": _diamond, "cat": _cat}


def mouth(c, K, cx, y, s, state, cfg, t, col):
    """A small mouth under the eyes. It moves while Bravis talks."""
    kind = cfg.get("mouth", "none")
    if kind == "none":
        return
    w = 6 * s
    if state == "talking":
        h = 0.6 * s + 2.6 * s * abs(math.sin(t * 0.45))
        c.create_oval(cx - w * 0.7, y - h, cx + w * 0.7, y + h, fill=col, outline="")
    elif kind == "smile":
        c.create_arc(cx - w, y - 6 * s, cx + w, y + 2 * s, start=200, extent=140, style="arc",
                     outline=col, width=2 * s * K)
    elif kind == "grin":
        c.create_arc(cx - w, y - 5 * s, cx + w, y + 3 * s, start=180, extent=180, style="chord", fill=col, outline="")
    elif kind == "flat":
        line(c, K, cx - w * 0.8, y, cx + w * 0.8, y, fill=col, width=2 * s)
    elif kind == "open":
        c.create_oval(cx - 2.6 * s, y - 2.6 * s, cx + 2.6 * s, y + 2.6 * s, fill=col, outline="")
    elif kind == "fangs":
        line(c, K, cx - w, y - 1 * s, cx + w, y - 1 * s, fill=col, width=1.6 * s)
        for side in (-1, 1):
            fx = cx + side * 3.5 * s
            c.create_polygon([fx - 1.6 * s, y - 1 * s, fx + 1.6 * s, y - 1 * s, fx, y + 3.2 * s],
                             fill=col, outline="")


def accessory(c, K, cx, mid, s, cfg, col, look):
    kind = cfg.get("accessory", "none")
    if kind == "none":
        return
    ox = look * 1.5 * s
    if kind == "horns":
        for side in (-1, 1):
            bx = cx + side * 11 * s + ox
            c.create_polygon([bx - side * 3 * s, mid - 9 * s, bx + side * 4 * s, mid - 9 * s,
                              bx + side * 6 * s, mid - 16 * s], fill="#ef4444", outline="")
    elif kind == "halo" and cfg.get("eyes") != "godly":
        hx, hy = cx + ox, mid - 13.5 * s
        c.create_oval(hx - 12 * s, hy - 2.6 * s, hx + 12 * s, hy + 2.6 * s, outline="#fde047", width=2 * s * K)
    elif kind == "crown":
        x0, x1, base = cx - 9 * s + ox, cx + 9 * s + ox, mid - 9.5 * s
        c.create_polygon([x0, base, x0, base - 6 * s, x0 + 4.5 * s, base - 3 * s, cx + ox, base - 7 * s,
                          x1 - 4.5 * s, base - 3 * s, x1, base - 6 * s, x1, base], fill="#facc15", outline="")
    elif kind == "glasses":
        for side in (-1, 1):
            ex = cx + side * 11 * s + ox
            c.create_oval(ex - 8 * s, mid - 8 * s, ex + 8 * s, mid + 8 * s, outline="#d1d5db", width=1.5 * s * K)
        line(c, K, cx - 3 * s + ox, mid - 1 * s, cx + 3 * s + ox, mid - 1 * s, fill="#d1d5db", width=1.5 * s)
    elif kind == "blush":
        for side in (-1, 1):
            bx = cx + side * 17 * s + ox
            c.create_oval(bx - 3.5 * s, mid + 4 * s, bx + 3.5 * s, mid + 7 * s, fill="#f472b6", outline="")


def draw(c, K, cx, mid, s, state, cfg, t, look=0.0, op=1.0, level=0.0):
    """Draws the face centred on (cx, mid): eyes, then mouth and accessory if chosen.
    look: -1..1 left-right, op: 1 open .. 0.08 shut,
    level: how loud you're speaking (the eyes widen with your voice while listening)."""
    col = color_for(cfg)
    if state == "error":
        col = "#f87171"
    elif state == "alert":
        col = "#60a5fa"
    has_mouth = cfg.get("mouth", "none") != "none"
    eye_mid = mid - 3 * s if has_mouth else mid  # make room for the mouth
    _draw_eyes(c, K, cx, eye_mid, s, state, cfg, t, look, op, level, col)
    if has_mouth:
        mouth(c, K, cx + look * 1.5 * s, mid + 8 * s, s, state, cfg, t, col)
    accessory(c, K, cx, eye_mid, s, cfg, col, look)


def _draw_eyes(c, K, cx, mid, s, state, cfg, t, look, op, level, col):
    style = cfg.get("eyes", "round")
    dark = cfg.get("notch_color", "#0b0b0b")
    if state == "listening" and cfg.get("react_voice", True):
        s *= 1 + level * 0.4
    if state == "thinking":
        look = math.sin(t * 0.22)
    if state == "talking":
        s *= 1 + 0.1 * abs(math.sin(t * 0.45))
    bob = math.sin(t * 0.3) * 1.5 * s if state == "music" else 0

    if style == "visor":
        half = 17 * s
        line(c, K, cx - half, mid, cx + half, mid, fill="#2a2a33", width=7 * s)
        p = cx + math.sin(t * 0.08) * (half - 4 * s)
        line(c, K, p - 5 * s, mid, p + 5 * s, mid, fill=col, width=7 * s)
        return
    happy = style == "happy" or (state == "done" and style in ("round", "pixel"))
    if style == "godly" and not happy:
        hx, hy = cx + look * 1.5 * s, mid - 13.5 * s
        c.create_oval(hx - 12 * s, hy - 2.6 * s, hx + 12 * s, hy + 2.6 * s, outline=col, width=2 * s * K)
    drawer = DRAWERS.get(style, _round)
    for side in (-1, 1):
        ex, ey = cx + side * 11 * s + look * 1.5 * s, mid + bob
        if happy:
            r = 5.5 * s
            if op < 0.4:
                line(c, K, ex - r, ey + 2 * s, ex + r, ey + 2 * s, fill=col, width=2 * s)
            else:
                c.create_arc(ex - r, ey - r + 2 * s, ex + r, ey + r + 2 * s, start=20, extent=140,
                             style="arc", outline=col, width=3 * s * K)
        else:
            drawer(c, K, ex, ey, s, side, col, dark, look, op, t)
