# Bravis integrations

Bravis integrations must use provider OAuth, not stored email passwords.

## Connection contract
1. The user chooses a provider (Google, Microsoft, or another supported service).
2. The provider's official OAuth consent screen opens.
3. Bravis requests only scopes needed for the selected feature.
4. Tokens are stored in the operating system credential vault (Windows Credential Manager, Secret Service on Linux, Keychain on macOS), never in source files or browser local storage.
5. The user can disconnect a provider and revoke access.
6. Read-only access is the default. Sending, deleting, forwarding, or changing records requires separate confirmation.

## Planned integrations
- Gmail and Outlook: search, list, preview and open messages.
- Google Calendar and Microsoft Calendar: find and preview events.
- Drive and OneDrive: search file names and open selected files.
- Slack, Discord and Telegram: search and preview messages after explicit connection and scope approval.

## Current status
This is the integration contract and roadmap, not a claim that OAuth providers are connected. The current desktop application has no authenticated connector service, OAuth callback server, or cross-platform credential vault. Those components must be implemented and tested before showing a provider as connected.
