"""Bravis's voice. Speaks replies out loud, sentence by sentence, so it can be stopped the
instant you interrupt and pick up again where it left off.

  Speaker        the voice itself (Windows' built-in text-to-speech, free and offline)
  BargeDetector  decides when you have started talking over it
  Monitor        listens to the mic while Bravis is speaking and fires on a talk-over
"""
import collections
import os
import re
import subprocess
import threading
import time


# ------------------------------------------------------------------ engines
class SapiEngine:
    """Windows' own speech (SAPI) through COM. Instant to start and instant to stop."""

    def __init__(self, pref, rate):
        import comtypes.client
        self.v = comtypes.client.CreateObject("SAPI.SpVoice")
        self.items = []
        voices = self.v.GetVoices()
        for i in range(voices.Count):
            item = voices.Item(i)
            try:
                gender = str(item.GetAttribute("Gender")).lower()
            except Exception:
                gender = ""
            self.items.append((item.GetDescription(), gender, item))
        self.configure(pref, rate)

    def names(self):
        return [n for n, _, _ in self.items]

    def configure(self, pref, rate):
        p = str(pref or "auto-male").lower()
        if p.startswith("auto"):
            want = "female" if p.endswith("female") else "male"
            pick = next((it for _, g, it in self.items if g == want), None)
        else:
            pick = next((it for n, _, it in self.items if p in n.lower()), None)
        if pick is not None:
            try:
                self.v.Voice = pick
            except Exception as e:
                print("Couldn't pick that voice:", e)
        self.v.Rate = max(-10, min(10, int(rate)))

    def start(self, text):
        self.v.Speak(text, 17)  # asynchronous, and don't treat the text as XML

    def done(self, ms):
        return bool(self.v.WaitUntilDone(ms))

    def cancel(self):
        self.v.Speak("", 19)  # purge whatever is being said


class PowerShellEngine:
    """Backup if COM speech isn't available: one PowerShell per sentence, stopped by ending it."""

    def __init__(self, pref, rate):
        self.pref, self.rate, self.proc = pref, rate, None

    def names(self):
        return []

    def configure(self, pref, rate):
        self.pref, self.rate = pref, rate

    def start(self, text):
        gender = "Female" if str(self.pref).lower().endswith("female") else "Male"
        t = text.replace("'", "''")
        ps = ("Add-Type -AssemblyName System.Speech; "
              "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              f"try {{ $s.SelectVoiceByHints('{gender}') }} catch {{}}; "
              f"$s.Rate = {max(-10, min(10, int(self.rate)))}; $s.Speak('{t}')")
        self.proc = subprocess.Popen(["powershell", "-NoProfile", "-Command", ps],
                                     creationflags=0x08000000)

    def done(self, ms):
        try:
            self.proc.wait(ms / 1000)
            return True
        except subprocess.TimeoutExpired:
            return False

    def cancel(self):
        self.proc.terminate()


def make_engine(pref, rate):
    try:
        return SapiEngine(pref, rate)
    except Exception as e:
        print("Windows speech (SAPI) unavailable, using the backup voice:", e)
        if os.name != "nt":
            raise
        return PowerShellEngine(pref, rate)


# ------------------------------------------------------------------ helpers
def split_sentences(text):
    t = re.sub(r"[`*_#<>|]", "", str(text))
    t = re.sub(r"\s+", " ", t).strip()
    out = []
    for part in re.split(r"(?<=[.!?])\s+", t):
        part = part.strip()
        while len(part) > 300:
            cut = part.rfind(", ", 0, 300)
            cut = cut + 1 if cut > 80 else 300
            out.append(part[:cut].strip())
            part = part[cut:].strip()
        if part:
            out.append(part)
    return out[:25]


# ------------------------------------------------------------------ speaker
class Speaker:
    def __init__(self):
        self.lock = threading.RLock()
        self.todo = collections.deque()   # sentences waiting to be said
        self.paused = []                  # sentences you interrupted, waiting to continue
        self.current, self.speaking, self.held = None, False, False
        self.cancel = threading.Event()
        self.wake = threading.Event()
        self.cfg = ("auto-male", 0)
        self.names = []
        self.thread = None
        self.make_engine = make_engine

    def start(self):
        with self.lock:
            if self.thread is None:
                self.thread = threading.Thread(target=self._run, daemon=True)
                self.thread.start()

    def configure(self, voice, rate):
        self.cfg = (voice or "auto-male", int(rate or 0))

    def say(self, text):
        sentences = split_sentences(text)
        if not sentences:
            return
        self.start()
        with self.lock:
            self.todo.extend(sentences)
            self.wake.set()

    # --- state
    def busy(self):
        with self.lock:
            return self.speaking or bool(self.todo)

    def paused_count(self):
        with self.lock:
            return len(self.paused)

    def talking(self):
        with self.lock:
            return self.speaking or bool(self.todo) or bool(self.paused)

    # --- control
    def interrupt(self):
        """Stops speaking right now but remembers what was left. True if it was speaking."""
        with self.lock:
            if self.cancel.is_set():
                return False
            rest = ([self.current] if self.current and self.speaking else []) + list(self.todo)
            if not rest:
                return False
            self.todo.clear()
            self.paused += rest
            self.cancel.set()
            return True

    def resume(self, announce=True):
        """Carries on with what was interrupted (after anything already queued)."""
        with self.lock:
            if not self.paused:
                return False
            items, self.paused, self.held = self.paused, [], False
            self.todo.extend((["Continuing."] if announce else []) + items)
        self.start()
        self.wake.set()
        return True

    def hush(self):
        """Stops for good and forgets the rest."""
        with self.lock:
            self.todo.clear()
            self.paused = []
            self.held = False
            if self.speaking:
                self.cancel.set()

    # --- the speaking thread (all engine calls happen here)
    def _run(self):
        engine, applied = None, None
        try:
            engine = self.make_engine(*self.cfg)
            applied = self.cfg
            self.names = engine.names()
        except Exception as e:
            print("Voice unavailable:", e)
        while True:
            self.wake.wait()
            with self.lock:
                if not self.todo:
                    self.wake.clear()
                    continue
                sentence = self.todo.popleft()
                self.current, self.speaking = sentence, True
                self.cancel.clear()
            if engine is not None:
                try:
                    if self.cfg != applied:
                        engine.configure(*self.cfg)
                        applied = self.cfg
                    engine.start(sentence)
                    while not engine.done(40):
                        if self.cancel.is_set():
                            engine.cancel()
                            break
                except Exception as e:
                    print("Speech error:", e)
            with self.lock:
                self.current, self.speaking = None, False


speaker = Speaker()


def say(text):
    speaker.say(text)


# ----------------------------------------------------------- talk-over detection
class BargeDetector:
    """Decides when you've started talking over Bravis. It learns how loud its own voice
    sounds in your mic during the first half second, then needs you to be clearly louder."""
    RATIO = {"low": 3.2, "medium": 2.4, "high": 1.8}

    def __init__(self, sensitivity="medium"):
        self.ratio = self.RATIO.get(sensitivity, 2.4)
        self.n, self.ema, self.hits, self.peak = 0, 0.0, 0, 0.0

    def feed(self, rms):
        self.n += 1
        if self.n <= 5:
            self.ema = rms if self.n == 1 else self.ema * 0.6 + rms * 0.4
            return False
        if rms > max(0.02, self.ema * self.ratio):
            self.hits += 1
            self.peak = max(self.peak, rms)
            return self.hits >= 3  # about 0.3 seconds of you talking
        self.hits, self.peak = 0, 0.0
        self.ema = self.ema * 0.92 + rms * 0.08
        return False


class Monitor(threading.Thread):
    """While Bravis speaks, listens to the mic. If you start talking, calls
    on_trigger(recent_audio_frames, loudness) so the app can listen to you."""

    def __init__(self, get_settings, on_trigger):
        super().__init__(daemon=True)
        self.get, self.on_trigger = get_settings, on_trigger

    def run(self):
        try:
            import numpy as np
            import sounddevice as sd
        except Exception as e:
            print("Talk-over detection unavailable:", e)
            return
        stream, st = None, None

        def close():
            nonlocal stream
            if stream is not None:
                try:
                    stream.stop()
                    stream.close()
                except Exception:
                    pass
                stream = None

        while True:
            time.sleep(0.1)
            want = bool(self.get().get("voice_interrupt", True)) and speaker.busy()
            if want and stream is None:
                st = {"det": BargeDetector(self.get().get("interrupt_sensitivity", "medium")),
                      "ring": collections.deque(maxlen=8), "fire": False, "level": 0.0}

                def cb(indata, frames, t, status, st=st):
                    st["ring"].append(indata.copy())
                    if st["det"].feed(float(np.sqrt(np.mean(indata ** 2)))):
                        st["fire"], st["level"] = True, st["det"].peak

                try:
                    stream = sd.InputStream(samplerate=16000, channels=1, dtype="float32",
                                            blocksize=1600, callback=cb)
                    stream.start()
                except Exception as e:
                    print("Mic busy or missing:", e)
                    stream = None
                    time.sleep(2)
            elif not want and stream is not None:
                close()
            if stream is not None and st["fire"]:
                frames, level = list(st["ring"]), st["level"]
                close()
                try:
                    self.on_trigger(frames, level)
                except Exception as e:
                    print("Talk-over error:", e)
