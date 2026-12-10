# Platform launch helpers

## Linux
Set `BRAVIS_URL` if the server is not on this computer, then run:
`bash platform/linux/install-pwa-autostart.sh`
This creates a desktop launcher and a login autostart entry using Chromium, Chrome or Edge.

## Windows
Run PowerShell:
`powershell -ExecutionPolicy Bypass -File platform/windows/install-pwa-autostart.ps1 -BravisUrl http://127.0.0.1:8765`
This creates a desktop shortcut and a Windows sign-in startup shortcut for the web companion. The existing native Bravis app can still be used separately.

## Platform constraints
Autostart is controlled by each operating system and user. Android/iOS browsers do not permit websites to force-launch on device boot. Browser global hotkeys are also restricted; Alt+Shift remains a native desktop shortcut and is not a universal website shortcut.
