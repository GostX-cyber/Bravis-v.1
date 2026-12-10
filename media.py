"""Now playing: reads the current song from Windows and finds synced lyrics."""
import re
import json
import time
import asyncio
import threading
import urllib.parse
import urllib.request
from datetime import datetime, timezone

NOW = {"title": "", "artist": "", "playing": False, "pos": 0.0, "dur": 0.0,
       "stamp": 0.0, "lyrics": [], "key": None, "lyrics_status": "",
       "art": None, "art_color": None, "art_wide": False, "art_id": 0}
JUNK = re.compile(r"\s*[\(\[][^\)\]]*(official|video|audio|lyric|visuali[sz]er|live|hd|4k|explicit)[^\)\]]*[\)\]]", re.I)


def clean_track(title, artist):
    title = JUNK.sub("", title).strip()
    artist = re.sub(r"(VEVO| - Topic)$", "", artist).strip()
    if " - " in title:  # YouTube style "Artist - Song"
        artist, title = [p.strip() for p in title.split(" - ", 1)]
    return artist, title


def parse_lrc(text):
    out = []
    for raw in text.splitlines():
        line = re.sub(r"\[[^\]]*\]", "", raw).strip()
        for m, s in re.findall(r"\[(\d+):(\d+(?:\.\d+)?)\]", raw):
            out.append((int(m) * 60 + float(s), line))
    return sorted(out)


def fetch_lyrics(key, artist, title, dur):
    """Looks up time-synced lyrics on LRCLIB, a free public lyrics database."""
    NOW["lyrics_status"] = "Finding lyrics..."
    lines = []

    def get(url):
        req = urllib.request.Request(url, headers={"User-Agent": "Bravis/0.2"})
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read().decode())

    try:
        data = None
        if dur:
            try:
                data = get("https://lrclib.net/api/get?" + urllib.parse.urlencode(
                    {"artist_name": artist, "track_name": title, "duration": int(dur)}))
            except Exception:
                data = None
        if not data or not data.get("syncedLyrics"):
            res = [r for r in get("https://lrclib.net/api/search?" + urllib.parse.urlencode(
                {"q": f"{artist} {title}"})) if r.get("syncedLyrics")]
            if dur:
                res.sort(key=lambda r: abs((r.get("duration") or 0) - dur))
            data = res[0] if res else None
        if data:
            lines = parse_lrc(data["syncedLyrics"])
    except Exception:
        pass
    if NOW["key"] == key:
        NOW["lyrics"] = lines
        NOW["lyrics_status"] = "" if lines else "No lyrics found for this song"


async def read_art(props):
    """The cover art / video thumbnail Windows has for the current song or video, as bytes."""
    ref = props.thumbnail
    if ref is None:
        return None
    from winrt.windows.storage.streams import DataReader, Buffer, InputStreamOptions
    stream = await ref.open_read_async()
    size = int(stream.size)
    if size <= 0 or size > 6_000_000:
        return None
    buf = Buffer(size)
    await stream.read_async(buf, size, InputStreamOptions.READ_AHEAD)
    try:
        data = bytearray(buf.length)
        DataReader.from_buffer(buf).read_bytes(data)
        return bytes(data)
    except Exception:
        return bytes(memoryview(buf))


def set_art(data):
    """Decodes the art once and works out a tint for the panel."""
    try:
        import io
        from PIL import Image, ImageStat
        img = Image.open(io.BytesIO(data)).convert("RGB")
        w, h = img.size
        wide = w > h * 1.4
        if wide:  # video thumbnails often have black bars; crop them
            img = img.crop((0, int(h * 0.12), w, int(h * 0.88))) if h > 200 else img
        img.thumbnail((240, 240))
        r, g, b = [int(v) for v in ImageStat.Stat(img).mean]
        NOW.update(art=img, art_wide=wide, art_id=NOW["art_id"] + 1,
                   art_color="#%02x%02x%02x" % (r, g, b))
    except Exception:
        NOW.update(art=None, art_color=None)


async def media_watch(MediaManager, Status):
    mgr = await MediaManager.request_async()
    while True:
        try:
            s = mgr.get_current_session()
            if s is None:
                NOW.update(title="", artist="", playing=False)
            else:
                props = await s.try_get_media_properties_async()
                tl = s.get_timeline_properties()
                playing = s.get_playback_info().playback_status == Status.PLAYING
                pos, dur = tl.position.total_seconds(), tl.end_time.total_seconds()
                try:
                    lag = (datetime.now(timezone.utc) - tl.last_updated_time).total_seconds()
                    if playing and 0 < lag < 3600:
                        pos += lag
                except Exception:
                    pass
                artist, title = clean_track(props.title or "", props.artist or "")
                NOW.update(title=title, artist=artist, playing=playing, pos=pos,
                           dur=dur, stamp=time.time())
                key = (artist.lower(), title.lower())
                if title and key != NOW["key"]:
                    NOW.update(key=key, lyrics=[], lyrics_status="", art=None, art_color=None)
                    try:
                        data = await read_art(props)
                        if data:
                            set_art(data)
                    except Exception:
                        pass
                    threading.Thread(target=fetch_lyrics, args=(key, artist, title, dur),
                                     daemon=True).start()
        except Exception:
            pass
        await asyncio.sleep(1)


def media_thread():
    try:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as MediaManager,
            GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status)
    except Exception as e:
        print("Now playing is unavailable:", e)
        return
    asyncio.run(media_watch(MediaManager, Status))


def now_pos():
    p = NOW["pos"] + (time.time() - NOW["stamp"] if NOW["playing"] else 0)
    return min(p, NOW["dur"]) if NOW["dur"] else p


def line_index(pos):
    idx = -1
    for i, (t, _) in enumerate(NOW["lyrics"]):
        if t > pos + 0.25:
            break
        idx = i
    return idx


def fmt(s):
    s = int(max(0, s))
    return f"{s // 60}:{s % 60:02d}"


