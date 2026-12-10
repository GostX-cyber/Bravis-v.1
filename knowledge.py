"""Facts and pictures for answers: Wikipedia lookups (free), instant math, time and dates."""
import ast
import base64
import json
import operator
import re
import urllib.parse
import urllib.request
from datetime import datetime

UA = {"User-Agent": "Bravis/0.7 (personal desktop assistant)"}
LEAD = re.compile(r"^(?:please |hey bravis,? |bravis,? )?(?:can you |could you )?(?:tell me |explain |show me |"
                  r"describe |define |what(?:'s| is| are| was| were) |who(?:'s| is| was| were) |"
                  r"where(?:'s| is| are) |how (?:does|do|did) |why (?:is|are|do|does|did) |when (?:is|was|did) )"
                  r"(?:about |to |the |a |an |me )*", re.I)
FACTUAL = re.compile(r"^(what|who|whom|where|when|why|how|which|tell me|explain|define|describe|show me|"
                     r"give me|teach me|draw|diagram|picture of|image of|photo of)\b", re.I)
SMALL = {"the", "a", "an", "of", "in", "on", "to", "is", "are", "and", "for", "with", "me", "my", "it"}


def _get(url, timeout=6, raw=False):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
        return (body, r.headers.get("Content-Type", "")) if raw else json.loads(body.decode())


def _words(text):
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in SMALL and len(w) > 2}


def wiki(query):
    """Best matching Wikipedia article: title, extract, image url and page url (or None)."""
    url = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "format": "json", "generator": "search", "gsrsearch": query,
        "gsrlimit": 1, "prop": "extracts|pageimages|info", "exintro": 1, "explaintext": 1,
        "exchars": 1400, "piprop": "thumbnail", "pithumbsize": 700, "inprop": "url"})
    pages = _get(url).get("query", {}).get("pages", {})
    if not pages:
        return None
    p = next(iter(pages.values()))
    return {"title": p.get("title", ""), "extract": p.get("extract", ""),
            "image": (p.get("thumbnail") or {}).get("source"), "url": p.get("fullurl")}


def lookup(question):
    """Wikipedia reference for a factual question, only if it actually matches."""
    try:
        if not FACTUAL.search(question.strip()):
            return None
        q = LEAD.sub("", question.strip().rstrip("?!. ")) or question
        r = wiki(q)
        if r and _words(q) & _words(r["title"] + " " + r["extract"][:200]):
            return r
    except Exception:
        pass
    return None


def image_for(term):
    try:
        r = wiki(str(term))
        if r and r.get("image") and _words(str(term)) & _words(r["title"]):
            return r["image"], r["url"], r["title"]
    except Exception:
        pass
    return None


def fetch_image(url, limit=3_000_000):
    """Downloads a picture and returns it as a data: URI so the answer page works offline."""
    try:
        body, ctype = _get(url, timeout=8, raw=True)
        if len(body) > limit or not ctype.startswith("image/"):
            return None
        return f"data:{ctype.split(';')[0]};base64," + base64.b64encode(body).decode()
    except Exception:
        return None


# ------------------------------------------------------------------ instant answers
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
       ast.Pow: operator.pow, ast.Mod: operator.mod, ast.USub: operator.neg}
CITIES = {"tokyo": "Asia/Tokyo", "london": "Europe/London", "new york": "America/New_York",
          "lagos": "Africa/Lagos", "paris": "Europe/Paris", "dubai": "Asia/Dubai", "sydney": "Australia/Sydney",
          "los angeles": "America/Los_Angeles", "berlin": "Europe/Berlin", "beijing": "Asia/Shanghai",
          "delhi": "Asia/Kolkata", "cairo": "Africa/Cairo", "nairobi": "Africa/Nairobi",
          "accra": "Africa/Accra", "johannesburg": "Africa/Johannesburg", "toronto": "America/Toronto",
          "moscow": "Europe/Moscow", "singapore": "Asia/Singapore", "seoul": "Asia/Seoul"}
WORDS = [(r"\bto the power of\b", "**"), (r"\bsquared\b", "**2"), (r"\bcubed\b", "**3"),
         (r"\b(plus|add)\b", "+"), (r"\b(minus|subtract)\b", "-"), (r"\b(times|multiplied by|x)\b", "*"),
         (r"\b(divided by|over)\b", "/"), (r"\bmod\b", "%")]


def _calc(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        return OPS[type(node.op)](_calc(node.left), _calc(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in OPS:
        return OPS[type(node.op)](_calc(node.operand))
    raise ValueError


def quick_answer(q):
    """Exact answers that don't need an AI: maths, the time in a city, today's date."""
    t = q.lower().strip().rstrip("?!. ")
    m = re.search(r"\btime (?:is it )?in ([a-z ]+)$", t)
    if m:
        city = m.group(1).strip()
        if city in CITIES:
            try:
                from zoneinfo import ZoneInfo
                now = datetime.now(ZoneInfo(CITIES[city]))
                return f"It's {now.strftime('%I:%M %p').lstrip('0')} in {city.title()} ({now.strftime('%A')})."
            except Exception:
                return None
    if re.fullmatch(r"(what(?:'s| is) )?(the )?(date|day)( is it)?( today)?|what day is it( today)?", t):
        return "Today is " + datetime.now().strftime("%A, %d %B %Y") + "."
    if re.fullmatch(r"(what(?:'s| is) )?(the )?time( is it)?( now)?|what time is it( now)?", t):
        return "It's " + datetime.now().strftime("%I:%M %p").lstrip("0") + "."
    expr = re.sub(r"^(what(?:'s| is)|calculate|work out|how much is)\s+", "", t)
    for pat, rep in WORDS:
        expr = re.sub(pat, rep, expr)
    expr = expr.replace("^", "**").replace(",", "")
    if re.fullmatch(r"[\d\s.+\-*/%()]+", expr) and re.search(r"\d\s*[-+*/%]", expr):
        try:
            v = _calc(ast.parse(expr.strip(), mode="eval").body)
            return f"{q.strip().rstrip('?!. ')} = {v:,.10g}"
        except Exception:
            return None
    return None
