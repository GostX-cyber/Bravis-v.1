"""Low-latency system-audio visualizer for the notch (Windows WASAPI loopback)."""
import threading

try:
    import numpy as np
    import sounddevice as sd
except Exception:
    np = sd = None

LOCK = threading.Lock()
STATE = {"bands": [0.08] * 24, "energy": 0.0, "beat": 0.0, "available": False}
_THREAD = None
_STOP = threading.Event()


def snapshot():
    with LOCK:
        return {"bands": list(STATE["bands"]), "energy": STATE["energy"],
                "beat": STATE["beat"], "available": STATE["available"]}


def _run():
    if np is None or sd is None or not hasattr(sd, "WasapiSettings"):
        return
    try:
        device = sd.default.device[1]
        info = sd.query_devices(device)
        rate = int(info.get("default_samplerate") or 48000)
        channels = max(1, min(2, int(info.get("max_output_channels") or 2)))
        stream = sd.InputStream(device=device, samplerate=rate, channels=channels,
                                dtype="float32", blocksize=2048,
                                extra_settings=sd.WasapiSettings(loopback=True))
        stream.start()
    except Exception as exc:
        print("System audio visualizer unavailable:", exc)
        return
    average = 0.015
    smooth = np.zeros(24, dtype=np.float32)
    edges = np.geomspace(45, min(14000, rate / 2), 25)
    try:
        while not _STOP.is_set():
            data, _ = stream.read(2048)
            if data is None or not len(data):
                continue
            mono = np.asarray(data, dtype=np.float32).mean(axis=1)
            rms = float(np.sqrt(np.mean(mono * mono)))
            spectrum = np.abs(np.fft.rfft(mono * np.hanning(len(mono))))
            hz = np.fft.rfftfreq(len(mono), 1.0 / rate)
            raw = []
            for lo, hi in zip(edges[:-1], edges[1:]):
                part = spectrum[(hz >= lo) & (hz < hi)]
                raw.append(float(np.mean(part)) if len(part) else 0.0)
            peak = max(raw) if raw else 1.0
            normalized = np.clip(np.asarray(raw) / max(peak, 1e-6), 0.04, 1.0)
            smooth = smooth * 0.48 + normalized * 0.52
            beat = max(0.0, min(1.0, (rms - average * 1.42) * 7.0))
            average = average * 0.94 + rms * 0.06
            with LOCK:
                STATE.update(bands=smooth.tolist(), energy=min(1.0, rms * 7.0),
                             beat=beat, available=True)
    except Exception as exc:
        print("System audio visualizer stopped:", exc)
    finally:
        try:
            stream.stop()
            stream.close()
        except Exception:
            pass
        with LOCK:
            STATE.update(available=False, beat=0.0)


def start():
    global _THREAD
    if _THREAD and _THREAD.is_alive():
        return
    _STOP.clear()
    _THREAD = threading.Thread(target=_run, name="BravisAudioVisualizer", daemon=True)
    _THREAD.start()


def stop():
    _STOP.set()
