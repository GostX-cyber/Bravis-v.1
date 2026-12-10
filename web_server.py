"""Bravis cross-platform web companion API.

Run with: uvicorn web_server:app --host 127.0.0.1 --port 8765
OAuth tokens are encrypted at rest and never returned to the browser.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import sqlite3
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware
from authlib.integrations.starlette_client import OAuth
from cryptography.fernet import Fernet, InvalidToken

load_dotenv()
ROOT = Path(__file__).resolve().parent
WEB = ROOT / "webapp"
DB_PATH = Path(os.getenv("BRAVIS_WEB_DB", str(ROOT / "bravis_web.sqlite3")))
SESSION_SECRET = os.getenv("BRAVIS_SESSION_SECRET", "")
TOKEN_KEY = os.getenv("BRAVIS_TOKEN_ENCRYPTION_KEY", "")
PUBLIC_BASE_URL = os.getenv("BRAVIS_PUBLIC_URL", "http://127.0.0.1:8765").rstrip("/")
OLLAMA_URL = os.getenv("BRAVIS_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("BRAVIS_OLLAMA_MODEL", "llama3.2")
ASSISTANT_NAME = os.getenv("BRAVIS_ASSISTANT_NAME", "Bravis")
USER_NAME = os.getenv("BRAVIS_USER_NAME", "")
GREETING_TITLE = os.getenv("BRAVIS_GREETING_TITLE", "Sir")
FERNET = Fernet(TOKEN_KEY.encode()) if TOKEN_KEY else None

app = FastAPI(title="Bravis Companion API", version="0.1.0")
app.add_middleware(SessionMiddleware, secret_key=SESSION_SECRET or secrets.token_urlsafe(48),
                   same_site="lax", https_only=PUBLIC_BASE_URL.startswith("https://"))

oauth = OAuth()
if os.getenv("GOOGLE_CLIENT_ID") and os.getenv("GOOGLE_CLIENT_SECRET"):
    oauth.register(
        name="google",
        client_id=os.getenv("GOOGLE_CLIENT_ID"),
        client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/calendar.readonly https://www.googleapis.com/auth/drive.readonly"},
    )
if os.getenv("MICROSOFT_CLIENT_ID") and os.getenv("MICROSOFT_CLIENT_SECRET"):
    oauth.register(
        name="microsoft",
        client_id=os.getenv("MICROSOFT_CLIENT_ID"),
        client_secret=os.getenv("MICROSOFT_CLIENT_SECRET"),
        authorize_url="https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        access_token_url="https://login.microsoftonline.com/common/oauth2/v2.0/token",
        client_kwargs={"scope": "openid profile email offline_access User.Read Mail.Read Calendars.Read Files.Read.All"},
    )


def _db():
    con = sqlite3.connect(DB_PATH)
    con.execute("""CREATE TABLE IF NOT EXISTS tokens (
        provider TEXT PRIMARY KEY, token_blob BLOB NOT NULL, updated_at INTEGER NOT NULL
    )""")
    return con


def _store_token(provider: str, token: dict[str, Any]):
    if FERNET is None:
        raise HTTPException(503, "Set BRAVIS_TOKEN_ENCRYPTION_KEY before connecting accounts.")
    blob = FERNET.encrypt(json.dumps(token).encode())
    with _db() as con:
        con.execute("INSERT OR REPLACE INTO tokens(provider,token_blob,updated_at) VALUES(?,?,?)",
                    (provider, blob, int(time.time())))


def _get_token(provider: str):
    if FERNET is None:
        return None
    with _db() as con:
        row = con.execute("SELECT token_blob FROM tokens WHERE provider=?", (provider,)).fetchone()
    if not row:
        return None
    try:
        token = json.loads(FERNET.decrypt(row[0]).decode())
    except (InvalidToken, ValueError):
        raise HTTPException(500, "Saved account token could not be decrypted. Check your encryption key.")
    if token.get("expires_at") and float(token["expires_at"]) < time.time() + 90 and token.get("refresh_token"):
        prefix = "GOOGLE" if provider == "google" else "MICROSOFT"
        endpoint = ("https://oauth2.googleapis.com/token" if provider == "google" else
                    "https://login.microsoftonline.com/common/oauth2/v2.0/token")
        form = {"client_id": os.getenv(prefix + "_CLIENT_ID", ""),
                "client_secret": os.getenv(prefix + "_CLIENT_SECRET", ""),
                "refresh_token": token["refresh_token"], "grant_type": "refresh_token"}
        if provider == "microsoft":
            form["scope"] = "openid profile email offline_access User.Read Mail.Read Calendars.Read Files.Read.All"
        req = urllib.request.Request(endpoint, data=urllib.parse.urlencode(form).encode(),
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urllib.request.urlopen(req, timeout=12) as response:
                fresh = json.loads(response.read().decode())
            fresh["expires_at"] = time.time() + int(fresh.get("expires_in", 3600))
            fresh.setdefault("refresh_token", token["refresh_token"])
            _store_token(provider, fresh)
            token = fresh
        except Exception:
            raise HTTPException(401, f"{provider.title()} session expired. Reconnect the account.") from None
    return token


def _delete_token(provider: str):
    with _db() as con:
        con.execute("DELETE FROM tokens WHERE provider=?", (provider,))


def _configured(provider: str) -> bool:
    prefix = "GOOGLE" if provider == "google" else "MICROSOFT"
    return bool(os.getenv(prefix + "_CLIENT_ID") and os.getenv(prefix + "_CLIENT_SECRET"))


def _providers():
    return {
        "google": {"configured": _configured("google"), "connected": bool(_get_token("google")),
                   "features": ["Gmail", "Google Calendar", "Google Drive"]},
        "microsoft": {"configured": _configured("microsoft"), "connected": bool(_get_token("microsoft")),
                      "features": ["Outlook", "Microsoft Calendar", "OneDrive"]},
    }


def _api_json(url: str, token: dict, method="GET", body=None):
    access = token.get("access_token")
    if not access:
        raise HTTPException(401, "The connected account has no access token. Reconnect it.")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": "Bearer " + access, "Accept": "application/json",
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=12) as response:
            raw = response.read()
            return json.loads(raw.decode()) if raw else {}
    except Exception as exc:
        raise HTTPException(502, f"Provider request failed: {exc}") from None


def _need(provider: str):
    token = _get_token(provider)
    if not token:
        raise HTTPException(401, f"Connect {provider.title()} in Integrations first.")
    return token


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    history: list[dict[str, str]] = Field(default_factory=list, max_length=12)
    assistant_name: str = Field(default="Bravis", max_length=32)
    user_name: str = Field(default="", max_length=48)


@app.get("/api/health")
def health():
    local_ai = False
    try:
        with urllib.request.urlopen(OLLAMA_URL + "/api/tags", timeout=1.0) as r:
            models = json.loads(r.read().decode()).get("models", [])
            local_ai = any((m.get("name") or "").startswith(OLLAMA_MODEL) for m in models)
    except Exception:
        pass
    return {"ok": True, "assistant": ASSISTANT_NAME, "local_ai": local_ai,
            "online": True, "integrations": _providers()}


@app.post("/api/chat")
def chat(payload: ChatRequest):
    messages = [{"role": "system", "content":
                 f"You are {payload.assistant_name.strip() or ASSISTANT_NAME}, a concise, helpful personal assistant. "
                 + (f"Address the user as {payload.user_name.strip()} when natural. " if payload.user_name.strip() else "")
                 + "Be honest about limitations. Never claim to have performed an action unless a tool confirms it."}]
    for item in payload.history[-10:]:
        if item.get("role") in {"user", "assistant"} and item.get("content"):
            messages.append({"role": item["role"], "content": item["content"][:4000]})
    messages.append({"role": "user", "content": payload.message})
    body = json.dumps({"model": OLLAMA_MODEL, "messages": messages,
                       "stream": False, "keep_alive": "30m",
                       "options": {"temperature": 0.4}}).encode()
    req = urllib.request.Request(OLLAMA_URL + "/api/chat", data=body,
                                 headers={"Content-Type": "application/json"})
    cloud_key = os.getenv("BRAVIS_ANTHROPIC_API_KEY", "").strip()
    if cloud_key:
        cloud_body = {"model": os.getenv("BRAVIS_ANTHROPIC_MODEL", "claude-3-5-haiku-latest"),
                      "max_tokens": 1400, "system": messages[0]["content"],
                      "messages": [m for m in messages if m["role"] != "system"]}
        cloud_req = urllib.request.Request("https://api.anthropic.com/v1/messages",
            data=json.dumps(cloud_body).encode(), headers={"Content-Type": "application/json",
            "x-api-key": cloud_key, "anthropic-version": "2023-06-01"})
        try:
            with urllib.request.urlopen(cloud_req, timeout=35) as r:
                data = json.loads(r.read().decode())
            answer = "".join(x.get("text", "") for x in data.get("content", [])
                             if x.get("type") == "text")
            return {"answer": answer, "source": "online"}
        except Exception:
            pass
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            answer = json.loads(r.read().decode()).get("message", {}).get("content", "")
        return {"answer": answer, "source": "local"}
    except Exception as exc:
        raise HTTPException(503, "No AI route is available. The online provider is unavailable "
                            "and this Bravis host cannot reach its local Ollama model. "
                            f"Details: {exc}") from None


@app.get("/api/integrations")
def integrations():
    return _providers()


@app.get("/api/connect/{provider}")
async def connect(provider: str, request: Request):
    if provider not in {"google", "microsoft"} or not _configured(provider):
        raise HTTPException(503, f"{provider.title()} OAuth is not configured. Add its client ID and secret to .env.")
    if not SESSION_SECRET or not TOKEN_KEY:
        raise HTTPException(503, "Set BRAVIS_SESSION_SECRET and BRAVIS_TOKEN_ENCRYPTION_KEY in .env first.")
    redirect_uri = PUBLIC_BASE_URL + f"/api/callback/{provider}"
    client = oauth.create_client(provider)
    if provider == "google":
        return await client.authorize_redirect(request, redirect_uri, access_type="offline", prompt="consent")
    return await client.authorize_redirect(request, redirect_uri)


@app.get("/api/callback/{provider}")
async def callback(provider: str, request: Request):
    if provider not in {"google", "microsoft"} or not _configured(provider):
        raise HTTPException(404, "Unknown or unconfigured provider")
    try:
        token = await oauth.create_client(provider).authorize_access_token(request)
        token["expires_at"] = float(token.get("expires_at") or (time.time() + int(token.get("expires_in", 3600))))
        _store_token(provider, token)
    except Exception as exc:
        raise HTTPException(400, f"Account authorization failed: {exc}") from None
    return RedirectResponse("/?connected=" + urllib.parse.quote(provider))


@app.post("/api/disconnect/{provider}")
def disconnect(provider: str):
    if provider not in {"google", "microsoft"}:
        raise HTTPException(404, "Unknown provider")
    _delete_token(provider)
    return {"ok": True}


@app.get("/api/mail")
def mail(provider: str = "google", q: str = "", limit: int = 10):
    limit = max(1, min(25, limit))
    if provider == "google":
        token = _need("google")
        params = urllib.parse.urlencode({"q": q, "maxResults": limit})
        listing = _api_json("https://gmail.googleapis.com/gmail/v1/users/me/messages?" + params, token)
        rows = []
        for item in listing.get("messages", [])[:limit]:
            msg = _api_json("https://gmail.googleapis.com/gmail/v1/users/me/messages/" +
                            item["id"] + "?format=metadata&metadataHeaders=From&metadataHeaders=Subject&metadataHeaders=Date", token)
            headers = {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}
            rows.append({"id": item["id"], "from": headers.get("from", ""),
                         "subject": headers.get("subject", "(no subject)"),
                         "date": headers.get("date", ""), "snippet": msg.get("snippet", "")})
        return {"provider": provider, "messages": rows}
    if provider == "microsoft":
        token = _need("microsoft")
        params_data = {"$top": limit, "$select": "id,subject,from,receivedDateTime,bodyPreview,webLink",
                       "$orderby": "receivedDateTime desc"}
        if q.strip():
            params_data["$filter"] = "contains(subject,'" + q.replace("'", "''") + "')"
        params = urllib.parse.urlencode(params_data)
        data = _api_json("https://graph.microsoft.com/v1.0/me/messages?" + params, token)
        return {"provider": provider, "messages": [
            {"id": m["id"], "from": m.get("from", {}).get("emailAddress", {}).get("address", ""),
             "subject": m.get("subject", "(no subject)"),
             "date": m.get("receivedDateTime", ""), "snippet": m.get("bodyPreview", ""),
             "web_url": m.get("webLink", "")}
            for m in data.get("value", [])]}
    raise HTTPException(400, "provider must be google or microsoft")


@app.get("/api/mail/{message_id}")
def mail_detail(message_id: str, provider: str = "google"):
    safe_id = urllib.parse.quote(message_id, safe="")
    if provider == "google":
        token = _need("google")
        msg = _api_json(f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{safe_id}?format=full", token)
        headers = {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}
        return {"subject": headers.get("subject", ""), "from": headers.get("from", ""),
                "date": headers.get("date", ""), "snippet": msg.get("snippet", ""),
                "web_url": "https://mail.google.com/mail/u/0/#all/" + safe_id}
    if provider == "microsoft":
        token = _need("microsoft")
        msg = _api_json(f"https://graph.microsoft.com/v1.0/me/messages/{safe_id}?"
                        + urllib.parse.urlencode({"$select": "subject,from,receivedDateTime,bodyPreview,webLink"}), token)
        return {"subject": msg.get("subject", ""),
                "from": msg.get("from", {}).get("emailAddress", {}).get("address", ""),
                "date": msg.get("receivedDateTime", ""), "snippet": msg.get("bodyPreview", ""),
                "web_url": msg.get("webLink", "")}
    raise HTTPException(400, "provider must be google or microsoft")


@app.get("/api/calendar")
def calendar(provider: str = "google", limit: int = 10):
    limit = max(1, min(25, limit))
    if provider == "google":
        token = _need("google")
        params = urllib.parse.urlencode({"maxResults": limit, "orderBy": "startTime",
            "singleEvents": "true", "timeMin": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
        data = _api_json("https://www.googleapis.com/calendar/v3/calendars/primary/events?" + params, token)
        return {"events": [{"id": e.get("id"), "title": e.get("summary", "(untitled)"),
            "start": e.get("start", {}).get("dateTime", e.get("start", {}).get("date", "")),
            "end": e.get("end", {}).get("dateTime", e.get("end", {}).get("date", ""))}
            for e in data.get("items", [])]}
    if provider == "microsoft":
        token = _need("microsoft")
        data = _api_json("https://graph.microsoft.com/v1.0/me/events?" +
            urllib.parse.urlencode({"$top": limit, "$select": "id,subject,start,end",
                                    "$orderby": "start/dateTime"}), token)
        return {"events": [{"id": e.get("id"), "title": e.get("subject", "(untitled)"),
            "start": e.get("start", {}).get("dateTime", ""), "end": e.get("end", {}).get("dateTime", "")}
            for e in data.get("value", [])]}
    raise HTTPException(400, "provider must be google or microsoft")


@app.get("/api/drive")
def drive(provider: str = "google", q: str = "", limit: int = 10):
    limit = max(1, min(25, limit))
    if provider == "google":
        token = _need("google")
        params = urllib.parse.urlencode({"q": "trashed=false and name contains '" + q.replace("'", "") + "'",
                                         "pageSize": limit, "fields": "files(id,name,mimeType,webViewLink,modifiedTime)"})
        data = _api_json("https://www.googleapis.com/drive/v3/files?" + params, token)
        return {"files": data.get("files", [])}
    if provider == "microsoft":
        token = _need("microsoft")
        data = _api_json("https://graph.microsoft.com/v1.0/me/drive/root/search(q='" +
                         urllib.parse.quote(q, safe="") + "')?" +
                         urllib.parse.urlencode({"$top": limit, "$select": "id,name,webUrl,lastModifiedDateTime"}), token)
        return {"files": [{"id": x.get("id"), "name": x.get("name"),
                           "webViewLink": x.get("webUrl"),
                           "modifiedTime": x.get("lastModifiedDateTime")} for x in data.get("value", [])]}
    raise HTTPException(400, "provider must be google or microsoft")


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
