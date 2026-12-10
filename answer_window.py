"""Shows Bravis's answers in a floating window: explainer boxes, drawings and code."""
import html
import os
import re
import sys
import tempfile
import time
import webbrowser
from pathlib import Path

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Bravis</title>
<style>
body{margin:0;background:#0b0b0e;color:#e5e7eb;font:15px/1.6 "Segoe UI",system-ui,sans-serif}
main{padding:22px 24px 32px;max-width:720px;margin:auto}
.q{color:#9ca3af;font-size:13px;margin-bottom:6px}
h1{font-size:22px;font-weight:600;margin:0 0 14px;color:#fff}
.summary{background:#17171c;border:1px solid #2a2a33;border-left:4px solid #a78bfa;border-radius:12px;padding:14px 16px;font-size:16px;color:#fff}
.figure{background:#f8fafc;border-radius:14px;padding:12px;margin:16px 0;overflow:auto}
.figure svg{width:100%;height:auto;display:block}
.card{background:#141418;border:1px solid #24242c;border-radius:12px;padding:12px 16px;margin:12px 0}
.card h2{font-size:15px;margin:0 0 4px;color:#c4b5fd}
.card p{margin:0}
code{background:#24242c;border-radius:5px;padding:1px 5px;font-family:Consolas,monospace}
.photo{margin:16px 0;border-radius:14px;overflow:hidden;background:#141418;border:1px solid #24242c}
.photo img{display:block;width:100%;max-height:300px;object-fit:cover}
.photo .cap{padding:8px 14px;font-size:12px;color:#9ca3af;display:flex;justify-content:space-between}
.photo a,.link a{color:#a78bfa;text-decoration:none}
.link{background:#141418;border:1px solid #24242c;border-radius:12px;padding:12px 16px;margin:12px 0;display:flex;justify-content:space-between;align-items:center}
.link b{color:#fff}.link span{color:#9ca3af;font-size:13px}
.code{background:#0f0f14;border:1px solid #24242c;border-radius:12px;margin:16px 0;overflow:hidden}
.code .bar{display:flex;justify-content:space-between;align-items:center;padding:8px 12px;background:#17171c;color:#9ca3af;font-size:12px}
.code button{background:#a78bfa;color:#0b0b0e;border:0;border-radius:8px;padding:4px 12px;font-weight:600;cursor:pointer}
pre{margin:0;padding:14px;overflow:auto;font:13px/1.5 Consolas,monospace;color:#e5e7eb}
main>pre{white-space:pre-wrap;background:#141418;border:1px solid #24242c;border-radius:12px}
</style></head><body><main>%BODY%</main>
<script>
function copyCode(){var t=document.getElementById('code').innerText;var a=document.createElement('textarea');
a.value=t;document.body.appendChild(a);a.select();document.execCommand('copy');a.remove();
document.getElementById('cb').textContent='Copied';}
</script></body></html>"""


def safe_svg(svg):
    if not isinstance(svg, str):
        return ""
    m = re.search(r"<svg[\s\S]*?</svg>", svg, re.I)
    if not m:
        return ""
    s = re.sub(r"<script[\s\S]*?</script>|<foreignObject[\s\S]*?</foreignObject>", "", m.group(0), flags=re.I)
    s = re.sub(r"\son\w+\s*=\s*(\"[^\"]*\"|'[^']*')", "", s, flags=re.I)
    return re.sub(r"(href\s*=\s*[\"'])\s*javascript:[^\"']*", r"\1#", s, flags=re.I)


def fmt(t):
    t = html.escape(str(t))
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", t)
    return t.replace("\n", "<br>")


def render(data, question, extras=None):
    extras = extras or {}
    parts = [] if extras.get("raw") else [f'<div class="q">You asked: {html.escape(question)}</div>']
    parts.append(f'<h1>{html.escape(str(data.get("title") or "Here you go"))}</h1>')
    if data.get("summary"):
        parts.append(f'<div class="summary">{fmt(data["summary"])}</div>')
    if extras.get("image"):
        cap = html.escape(str(extras.get("image_title") or ""))
        link = (f'<a href="{html.escape(extras["image_link"])}">Wikipedia</a>' if extras.get("image_link") else "")
        parts.append(f'<div class="photo"><img src="{extras["image"]}" alt="{cap}">'
                     f'<div class="cap"><span>{cap}</span>{link}</div></div>')
    if extras.get("diagram"):
        parts.append(f'<div class="figure">{extras["diagram"]}</div>')
    else:
        svg = safe_svg(data.get("svg"))
        if svg:
            parts.append(f'<div class="figure">{svg}</div>')
    for s in data.get("sections") or []:
        if isinstance(s, dict) and (s.get("heading") or s.get("text")):
            parts.append(f'<div class="card"><h2>{html.escape(str(s.get("heading", "")))}</h2>'
                         f'<p>{fmt(s.get("text", ""))}</p></div>')
    code = data.get("code")
    if isinstance(code, dict) and code.get("content"):
        parts.append(f'<div class="code"><div class="bar"><span>{html.escape(str(code.get("language") or "code"))}'
                     f'</span><button id="cb" onclick="copyCode()">Copy</button></div>'
                     f'<pre id="code">{html.escape(str(code["content"]))}</pre></div>')
    if extras.get("raw"):
        parts.append(str(extras["raw"]))  # pages Bravis builds itself (Guide, Privacy, System check)
    for label, url in (extras.get("links") or []):
        parts.append(f'<div class="link"><div><b>{html.escape(label)}</b><br><span>{html.escape(url)}</span></div>'
                     f'<a href="{html.escape(url)}">Open</a></div>')
    return PAGE.replace("%BODY%", "\n".join(parts))


def save(data, question, extras=None):
    folder = os.path.join(tempfile.gettempdir(), "bravis")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"answer_{int(time.time() * 1000)}.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(render(data, question, extras))
    return path


def show(path):
    uri = path if str(path).startswith("http") else Path(path).as_uri()
    try:
        import webview
        try:
            import ctypes
            sw = ctypes.windll.user32.GetSystemMetrics(0)
        except Exception:
            sw = 1400
        webview.create_window("Bravis", url=uri, width=560, height=700,
                              x=max(0, sw - 600), y=70, on_top=True)
        webview.start()
    except Exception:
        webbrowser.open(uri)


if __name__ == "__main__":
    show(sys.argv[1])
