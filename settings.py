"""Bravis settings, saved to settings.json next to this file."""
import json
import os

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")
DEFAULTS = {
    "assistant_name": "Bravis",      # users can give their assistant any name
    "user_name": "",
    "greeting_title": "Sir",
    "personal_greeting": True,
    "mode": "dictate",          # what Right Alt does: dictate, command or ask
    "eyes": "round",            # round, pixel, happy, visor, bars, demonic, godly, cross,
                                # heart, star, diamond or cat
    "mouth": "none",            # none, smile, grin, flat, open or fangs
    "accessory": "none",        # none, horns, halo, crown, glasses or blush
    "eye_color": "auto",        # auto uses each style's own color, or a hex like #ff0000
    "blink_every": 4.0,         # seconds between blinks
    "blink_ms": 160,            # how long one blink takes
    "look_amount": 1.0,         # how far the eyes move to follow your mouse (0 = still)
    "wander": False,            # eyes drift around on their own when idle
    "react_voice": True,        # eyes widen with your voice while you speak
    "accent": "#a78bfa",
    "notch_color": "#0b0b0b",
    "size": "medium",           # small, medium or large
    "show_lyrics": True,
    "speak_answers": True,
    "voice_replies": True,      # also say a short reply after commands ("Opening YouTube")
    "voice": "auto-male",       # auto-male, auto-female, or part of an installed voice's name
    "voice_rate": 0,            # speaking speed, -5 (slower) to 5 (faster)
    "voice_interrupt": True,    # start listening when you talk over Bravis (best with headphones)
    "interrupt_sensitivity": "medium",  # low, medium or high
    "brain": "local",           # local (Ollama, free) or claude (your own API key)
    "model": "llama3.2",        # any model installed in Ollama
    "anthropic_key": "",        # only needed when brain is claude
    "claude_model": "claude-haiku-5-5",
    "whisper_model": "base.en", # tiny.en, base.en or small.en
    "notifications": True,      # alerts in the notch: battery, copy, timers, new song
    "clipboard_history": True,  # remember what you copy (kept in memory; pins are saved)
    "show_weather": False,      # uses the internet: your rough location from your IP address
    "world_clocks": ["America/New_York", "Europe/London", "Asia/Tokyo"],
    "pin_panel": False,         # keep the panel open when the mouse leaves
}


def load():
    s = dict(DEFAULTS)
    try:
        with open(PATH, encoding="utf-8") as f:
            s.update(json.load(f))
    except Exception:
        pass
    return s


def save(s):
    try:
        with open(PATH, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=2)
    except Exception as e:
        print("Couldn't save settings:", e)


S = load()


def user_greeting():
    """Return the optional greeting configured by the user."""
    if not S.get("personal_greeting", True):
        return ""
    name = str(S.get("user_name") or "").strip()
    if not name:
        return ""
    title = str(S.get("greeting_title") or "").strip()
    if title.lower() == "no title":
        title = ""
    return " ".join(part for part in (title, name) if part)
