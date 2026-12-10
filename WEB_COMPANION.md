# Bravis Web Companion (PWA)

This adds an installable responsive web companion for phones, tablets, Linux desktops, macOS, Windows and modern browsers. The existing native Windows notch app is preserved.

## What works in this build
- Responsive assistant/chat UI and installable PWA shell.
- Browser speech-to-text and spoken answers where supported by the browser.\n- Browser-tab audio visualizer (user must explicitly share a tab and its audio).\n- Optional install prompt and browser-local profile settings.
- Local profile settings for assistant name, user name and greeting title.
- Offline caching of the app shell (the AI endpoint still needs the Bravis server; local Ollama can answer without internet if the server and device remain reachable).
- FastAPI backend with local Ollama chat.
- Google OAuth integration for read-only Gmail, Google Calendar and Drive.
- Microsoft OAuth integration for read-only Outlook, Calendar and OneDrive.
- Account disconnect, encrypted server-side token storage, no provider passwords or access tokens in browser storage.
- Search/preview/open email, calendar events and cloud files.

## Run locally
1. Install Python 3.12+.
2. Run `python -m venv .venv` and activate it.
3. Run `pip install -r requirements.txt`.
4. Install Ollama and pull a model: `ollama pull llama3.2`.
5. Copy `.env.example` to `.env`.
6. Generate a session secret and encryption key:
   - `python -c "import secrets; print(secrets.token_urlsafe(48))"`
   - `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
7. Put those values in `.env`. Optionally set `BRAVIS_ANTHROPIC_API_KEY` for online AI. If the network/provider is unavailable, the backend falls back to local Ollama.
8. Start the API/PWA: `uvicorn web_server:app --host 127.0.0.1 --port 8765`.
9. Open `http://127.0.0.1:8765` and install the PWA from your browser's install option.

## Google account setup
Create an OAuth 2.0 Web application in Google Cloud Console. Enable Gmail API, Google Calendar API and Google Drive API. Add this redirect URI:
`http://127.0.0.1:8765/api/callback/google`
Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `.env`.

## Microsoft account setup
Register an application in Microsoft Entra ID. Add a Web redirect URI:
`http://127.0.0.1:8765/api/callback/microsoft`
Grant delegated permissions: `User.Read`, `Mail.Read`, `Calendars.Read`, `Files.Read.All`, `offline_access`, `openid`, `profile`, `email`. Set the client ID and secret in `.env`.

## Deploying for multiple devices
- Deploy the server on a host reachable from each device and set `BRAVIS_PUBLIC_URL` to its HTTPS URL.
- Update both provider redirect URIs to use that HTTPS hostname.
- Use a reverse proxy with TLS and authentication before exposing this server to the public internet. The current web server is a single-user personal instance, not a multi-tenant hosted SaaS.
- Never commit `.env`, the SQLite token database, or encryption keys.
- Use a persistent private disk for the SQLite database. Back up the encryption key separately.

## Honest platform limits
- The PWA UI runs in modern browsers on Windows, macOS, Linux, Android, iPhone and iPad. PWA installation, background behavior, speech recognition and notifications vary by browser/OS.
- Browsers cannot provide unrestricted desktop control, global Alt+Shift hotkeys, login autostart, or silent system-output audio capture. Those need native platform adapters.
- The native desktop notch remains Windows-only. This PWA does not yet turn the existing Tkinter/Windows automation into Linux or macOS desktop control.
- Offline mode caches the UI shell only. AI answers require the host API and its Ollama model to be reachable.
- OAuth provider credentials must be configured by the app owner. No real provider account can be connected until those credentials and consent screens are set up.
