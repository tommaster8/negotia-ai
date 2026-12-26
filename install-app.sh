#!/bin/bash
# Installs Negotia.app (in /Applications, or ~/Applications if that is not writable).
# Opening the app starts the API (port 8000) and the web UI (port 3000) if they are not already
# running, then opens the UI in its own Chrome window. Logs go to ~/Library/Logs/Negotia.
# Run again after moving the project folder. Remove with: rm -rf /Applications/Negotia.app
set -e
cd "$(dirname "$0")"
PROJECT="$(pwd)"

DEST=/Applications
[ -w "$DEST" ] || DEST="$HOME/Applications"
mkdir -p "$DEST"
APP="$DEST/Negotia.app"

# The app is a native AppleScript applet that runs Resources/launch.sh. A bare shell script as the
# bundle executable does not launch on Apple Silicon Macs without Rosetta.
rm -rf "$APP"
osacompile -o "$APP" -e 'do shell script quoted form of POSIX path of (path to resource "launch.sh")'

PLIST="$APP/Contents/Info.plist"
plutil -replace CFBundleName -string Negotia "$PLIST"
plutil -replace CFBundleIdentifier -string il.ac.biu.negotia "$PLIST"
plutil -replace CFBundleShortVersionString -string 1.0 "$PLIST"
plutil -replace NSDesktopFolderUsageDescription -string "Negotia runs from the project folder on your Desktop." "$PLIST"
plutil -replace NSDocumentsFolderUsageDescription -string "Negotia runs from the project folder in your Documents." "$PLIST"

# The launcher. Apps start with a bare PATH, so Homebrew's node/npm are added explicitly.
LAUNCH="$APP/Contents/Resources/launch.sh"
{
  echo '#!/bin/bash'
  printf 'PROJECT=%q\n' "$PROJECT"
  cat <<'LAUNCHER'
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
LOGS="$HOME/Library/Logs/Negotia"
mkdir -p "$LOGS"
URL=http://localhost:3000

fail() {
  osascript -e "display alert \"Negotia\" message \"$1\" as critical" >/dev/null
  exit 1
}
up() { lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }

cd "$PROJECT" 2>/dev/null || fail "The project folder was not found: $PROJECT. Run install-app.sh again from its new location."
[ -x .venv/bin/uvicorn ] || fail "Python environment missing. See the setup steps in README.md."
[ -d web/node_modules ] || fail "Web dependencies missing. Run: cd web && npm install"

# The applet waits until every copy of its pipes is closed. The servers must not inherit them
# (including the extra descriptors do shell script passes), or the applet would never quit.
for fd in {3..20}; do eval "exec $fd>&-"; done
if ! up 8000; then
  nohup .venv/bin/uvicorn api.server:app --host 127.0.0.1 --port 8000 >>"$LOGS/api.log" 2>&1 </dev/null &
fi
if ! up 3000; then
  (cd web && exec nohup npm run dev -- --port 3000 >>"$LOGS/web.log" 2>&1 </dev/null) &
fi

for _ in $(seq 1 120); do
  up 3000 && up 8000 && break
  sleep 0.5
done
up 3000 || fail "The web UI did not start. Details: $LOGS/web.log"
up 8000 || fail "The API did not start. Details: $LOGS/api.log"

if [ -d "/Applications/Google Chrome.app" ]; then
  open -na "Google Chrome" --args --app="$URL"
else
  open "$URL"
fi
LAUNCHER
} > "$LAUNCH"
chmod +x "$LAUNCH"

# Icon: assets/app-icon.png (1024px) -> .icns, replacing the applet's default icon
ICONSET="$(mktemp -d)/Negotia.iconset"
mkdir -p "$ICONSET"
for s in 16 32 128 256 512; do
  sips -z $s $s assets/app-icon.png --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  sips -z $((s * 2)) $((s * 2)) assets/app-icon.png --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
ICON_FILE="$(plutil -extract CFBundleIconFile raw "$PLIST")"
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/${ICON_FILE%.icns}.icns"
rm -rf "$(dirname "$ICONSET")" "$APP/Contents/Resources/Assets.car"
plutil -remove CFBundleIconName "$PLIST" 2>/dev/null || true

# Editing the applet breaks its signature, so sign it again (ad hoc).
codesign --force --deep --sign - "$APP"
touch "$APP"
echo "Installed $APP"
