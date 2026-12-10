"""Draws clean diagrams (flow, cycle, mind map, timeline, stack, compare, chart) as SVG from the
simple structure the AI fills in, so a small AI model can't produce a broken picture."""
import html
import math

COLORS = ["#6366f1", "#0ea5e9", "#10b981", "#f59e0b", "#ef4444", "#8b5cf6", "#ec4899", "#14b8a6"]
INK, MUTED, BG = "#0f172a", "#64748b", "#f8fafc"


def wrap(text, width):
    words, lines, cur = str(text).split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    return lines or [""]


def txt(x, y, text, size=13, weight=400, fill=INK, anchor="middle", width=None):
    lines = wrap(text, width) if width else [str(text)]
    out = []
    for i, ln in enumerate(lines[:3]):
        out.append(f'<text x="{x:.0f}" y="{y + i * (size + 3):.0f}" font-size="{size}" font-weight="{weight}" '
                   f'fill="{fill}" text-anchor="{anchor}" font-family="Segoe UI, Arial, sans-serif">'
                   f'{html.escape(ln)}</text>')
    return "".join(out)


def box(x, y, w, h, color, label, detail="", n=None):
    s = [f'<rect x="{x:.0f}" y="{y:.0f}" width="{w}" height="{h}" rx="14" fill="#fff" stroke="{color}" stroke-width="2.5"/>']
    if n is not None:
        s.append(f'<circle cx="{x + 16:.0f}" cy="{y + 16:.0f}" r="11" fill="{color}"/>'
                 f'{txt(x + 16, y + 20, n, 12, 700, "#fff")}')
    s.append(txt(x + w / 2, y + (30 if detail else h / 2 + 5), label, 14, 700, INK, width=18))
    if detail:
        s.append(txt(x + w / 2, y + 50, detail, 11, 400, MUTED, width=24))
    return "".join(s)


def arrow(x0, y0, x1, y1, color=MUTED):
    ang = math.atan2(y1 - y0, x1 - x0)
    a, b = ang + 2.6, ang - 2.6
    head = f"{x1:.0f},{y1:.0f} {x1 + 9 * math.cos(a):.0f},{y1 + 9 * math.sin(a):.0f} " \
           f"{x1 + 9 * math.cos(b):.0f},{y1 + 9 * math.sin(b):.0f}"
    return (f'<line x1="{x0:.0f}" y1="{y0:.0f}" x2="{x1:.0f}" y2="{y1:.0f}" stroke="{color}" stroke-width="2.5"/>'
            f'<polygon points="{head}" fill="{color}"/>')


def svg(h, body, title=""):
    head = txt(320, 26, title, 15, 700, INK) if title else ""
    return (f'<svg viewBox="0 0 640 {h:.0f}" xmlns="http://www.w3.org/2000/svg">'
            f'<rect width="640" height="{h:.0f}" rx="12" fill="{BG}"/>{head}{body}</svg>')


def flow(nodes, title):
    per, w, h, gx, gy = 3, 170, 74, 40, 46
    top, parts = 50 if title else 20, []
    rows = (len(nodes) + per - 1) // per
    for i, nd in enumerate(nodes):
        r, c = divmod(i, per)
        n_in_row = min(per, len(nodes) - r * per)
        x0 = (640 - (n_in_row * w + (n_in_row - 1) * gx)) / 2
        x, y = x0 + c * (w + gx), top + r * (h + gy)
        parts.append(box(x, y, w, h, COLORS[i % len(COLORS)], nd["label"], nd.get("detail", ""), i + 1))
        if c < n_in_row - 1:
            parts.append(arrow(x + w + 4, y + h / 2, x + w + gx - 4, y + h / 2))
        elif i < len(nodes) - 1:
            nx0 = (640 - (min(per, len(nodes) - (r + 1) * per) * w + (min(per, len(nodes) - (r + 1) * per) - 1) * gx)) / 2
            parts.append(f'<path d="M{x + w / 2:.0f},{y + h + 4:.0f} V{y + h + gy / 2:.0f} H{nx0 + w / 2:.0f} '
                         f'V{y + h + gy - 4:.0f}" fill="none" stroke="{MUTED}" stroke-width="2.5"/>'
                         f'<polygon points="{nx0 + w / 2:.0f},{y + h + gy - 2:.0f} {nx0 + w / 2 - 6:.0f},{y + h + gy - 11:.0f} '
                         f'{nx0 + w / 2 + 6:.0f},{y + h + gy - 11:.0f}" fill="{MUTED}"/>')
    return svg(top + rows * (h + gy) - gy + 24, "".join(parts), title)


def cycle(nodes, title):
    cx, cy, rad = 320, 190, 125
    parts, n = [], len(nodes)
    pts = [(cx + rad * math.cos(-math.pi / 2 + 2 * math.pi * i / n),
            cy + rad * math.sin(-math.pi / 2 + 2 * math.pi * i / n)) for i in range(n)]
    for i in range(n):
        (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % n]
        dx, dy = x1 - x0, y1 - y0
        t = min(76 / abs(dx) if dx else 9, 40 / abs(dy) if dy else 9)  # leave the box edge
        parts.append(arrow(x0 + dx * t, y0 + dy * t, x1 - dx * t, y1 - dy * t))
    for i, (x, y) in enumerate(pts):
        parts.append(box(x - 70, y - 33, 140, 66, COLORS[i % len(COLORS)], nodes[i]["label"],
                         nodes[i].get("detail", "")[:40]))
    parts.append(txt(cx, cy + 5, title or "Cycle", 15, 700, MUTED))
    return svg(376, "".join(parts))


def mindmap(nodes, title):
    cx, cy, n = 320, 190, len(nodes)
    parts = []
    for i, nd in enumerate(nodes):
        ang = -math.pi / 2 + 2 * math.pi * i / n
        x, y = cx + 215 * math.cos(ang), cy + 125 * math.sin(ang)
        parts.append(f'<line x1="{cx}" y1="{cy}" x2="{x:.0f}" y2="{y:.0f}" stroke="{COLORS[i % 8]}" stroke-width="3"/>')
    parts.append(f'<ellipse cx="{cx}" cy="{cy}" rx="78" ry="38" fill="{INK}"/>'
                 + txt(cx, cy + 5, title or "Topic", 14, 700, "#fff", width=14))
    for i, nd in enumerate(nodes):
        ang = -math.pi / 2 + 2 * math.pi * i / n
        x, y = cx + 215 * math.cos(ang), cy + 125 * math.sin(ang)
        parts.append(box(x - 75, y - 32, 150, 64, COLORS[i % 8], nd["label"], nd.get("detail", "")[:36]))
    return svg(376, "".join(parts))


def timeline(nodes, title):
    n, top = len(nodes), 60 if title else 30
    y, parts = top + 120, []
    parts.append(f'<line x1="30" y1="{y}" x2="610" y2="{y}" stroke="{MUTED}" stroke-width="3"/>')
    for i, nd in enumerate(nodes):
        x = 60 + (520 * i / max(1, n - 1))
        up = i % 2 == 0
        c = COLORS[i % 8]
        parts.append(f'<line x1="{x:.0f}" y1="{y}" x2="{x:.0f}" y2="{y + (-30 if up else 30)}" stroke="{c}" stroke-width="2"/>'
                     f'<circle cx="{x:.0f}" cy="{y}" r="8" fill="{c}"/>')
        yy = y - 64 if up else y + 52
        parts.append(txt(x, yy, nd["label"], 13, 700, INK, width=16) +
                     txt(x, yy + 18, nd.get("detail", "")[:40], 11, 400, MUTED, width=20))
    return svg(2 * 120 + top - 20, "".join(parts), title)


def stack(nodes, title):
    top, h, parts = 50 if title else 16, 52, []
    for i, nd in enumerate(nodes):
        w = 560 - i * (60 if len(nodes) < 6 else 40)
        x, y, c = (640 - w) / 2, top + i * (h + 8), COLORS[i % 8]
        parts.append(f'<rect x="{x:.0f}" y="{y}" width="{w}" height="{h}" rx="12" fill="{c}"/>'
                     + txt(320, y + 23, nd["label"], 14, 700, "#fff") +
                     txt(320, y + 41, nd.get("detail", "")[:60], 11, 400, "#ffffffdd"))
    return svg(top + len(nodes) * (h + 8) + 10, "".join(parts), title)


def compare(nodes, title):
    n, top, parts = min(3, len(nodes)), 50 if title else 16, []
    w = (600 - (n - 1) * 16) / n
    rows = max(len(nd.get("items") or [nd.get("detail", "")]) for nd in nodes[:n])
    h = 60 + rows * 28
    for i, nd in enumerate(nodes[:n]):
        x, c = 20 + i * (w + 16), COLORS[i % 8]
        parts.append(f'<rect x="{x:.0f}" y="{top}" width="{w:.0f}" height="{h}" rx="14" fill="#fff" stroke="{c}" stroke-width="2.5"/>'
                     f'<rect x="{x:.0f}" y="{top}" width="{w:.0f}" height="38" rx="14" fill="{c}"/>'
                     + txt(x + w / 2, top + 25, nd["label"], 14, 700, "#fff"))
        for j, it in enumerate((nd.get("items") or [nd.get("detail", "")])[:6]):
            parts.append(txt(x + 14, top + 62 + j * 28, "• " + str(it), 12, 400, INK, anchor="start", width=int(w / 6.5)))
    return svg(top + h + 16, "".join(parts), title)


def chart(nodes, title):
    vals = []
    for nd in nodes:
        try:
            vals.append(float(nd.get("value", 0)))
        except Exception:
            vals.append(0.0)
    mx, top, parts = max(vals + [1e-9]), 60 if title else 24, []
    n, bw = len(nodes), min(70, 520 / len(nodes) - 14)
    for i, (nd, v) in enumerate(zip(nodes, vals)):
        x = 60 + i * (520 / n) + (520 / n - bw) / 2
        bh = 190 * v / mx
        c = COLORS[i % 8]
        parts.append(f'<rect x="{x:.0f}" y="{top + 200 - bh:.0f}" width="{bw:.0f}" height="{bh:.0f}" rx="6" fill="{c}"/>'
                     + txt(x + bw / 2, top + 194 - bh, f"{v:g}", 12, 700, INK)
                     + txt(x + bw / 2, top + 222, nd["label"], 12, 600, INK, width=10))
    parts.append(f'<line x1="40" y1="{top + 200}" x2="610" y2="{top + 200}" stroke="{MUTED}" stroke-width="2"/>')
    return svg(top + 260, "".join(parts), title)


KINDS = {"flow": flow, "cycle": cycle, "mindmap": mindmap, "timeline": timeline, "stack": stack,
         "compare": compare, "chart": chart}


def diagram_svg(d):
    """d = {"type", "title", "nodes": [{"label", "detail", "items", "value"}]}. Returns SVG or ''."""
    try:
        nodes = [n for n in (d.get("nodes") or []) if isinstance(n, dict) and n.get("label")][:8]
        if len(nodes) < 2:
            return ""
        for n in nodes:
            n["label"] = str(n["label"])[:40]
        kind = str(d.get("type", "flow")).lower()
        return KINDS.get(kind, flow)(nodes, str(d.get("title") or "")[:60])
    except Exception:
        return ""
