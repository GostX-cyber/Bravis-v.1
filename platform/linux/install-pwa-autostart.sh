#!/usr/bin/env bash
set -euo pipefail
# Install a Chromium-based Bravis PWA launcher and optional login autostart.
BRAVIS_URL="${BRAVIS_URL:-http://127.0.0.1:8765}"
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
AUTO_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
mkdir -p "$APP_DIR" "$AUTO_DIR"
BROWSER=""
for candidate in chromium chromium-browser google-chrome microsoft-edge; do
  if command -v "$candidate" >/dev/null 2>&1; then BROWSER="$(command -v "$candidate")"; break; fi
done
if [ -z "$BROWSER" ]; then
  echo "Install Chromium, Google Chrome, or Microsoft Edge first."
  exit 1
fi
cat > "$APP_DIR/bravis-web.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Bravis
Comment=Open your Bravis personal AI
Exec=$BROWSER --app=$BRAVIS_URL
Terminal=false
Categories=Utility;
EOF
cp "$APP_DIR/bravis-web.desktop" "$AUTO_DIR/bravis-web.desktop"
chmod 644 "$APP_DIR/bravis-web.desktop" "$AUTO_DIR/bravis-web.desktop"
echo "Bravis launcher installed. It will open at login: $BRAVIS_URL"
echo "Remove $AUTO_DIR/bravis-web.desktop to disable automatic launch."
