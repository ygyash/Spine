#!/usr/bin/env bash
# Spine server on your Mac: one command, safe to run again (it updates and restarts, keeping books and token).
#   curl -fsSL https://raw.githubusercontent.com/ygyash/Spine/main/deploy/mac/setup.sh | bash
# Needs Homebrew (https://brew.sh). Installs Python 3.12, ffmpeg and git with it if missing.
# Options (environment): SPINE_DIR (default ~/spine), SPINE_PORT (default 8750),
#   SPINE_ARGS (extra server options, e.g. "--voice am_michael"), SPINE_NO_SERVICE=1 (don't start at login).
set -euo pipefail

# Everything sits inside main() so bash reads the whole script before running any of it.
# Without this, `curl ... | bash` can stop partway when brew reads the rest of the script as input.
main() {

DIR="${SPINE_DIR:-$HOME/spine}"
PORT="${SPINE_PORT:-8750}"
REPO="${SPINE_REPO:-https://github.com/ygyash/Spine.git}"
LABEL="io.github.ygyash.spine"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

if [ "$(uname)" != "Darwin" ]; then
  echo "This script is for macOS. On Linux use deploy/oracle/setup.sh or Docker." >&2
  exit 1
fi
if ! command -v brew >/dev/null 2>&1; then
  for b in /opt/homebrew/bin/brew /usr/local/bin/brew; do [ -x "$b" ] && eval "$("$b" shellenv)"; done
fi
if ! command -v brew >/dev/null 2>&1; then
  echo "Homebrew isn't installed. Install it from https://brew.sh, then run this again." >&2
  exit 1
fi

echo "==> Installing Python 3.12, ffmpeg and git (skipped if present)"
brew list python@3.12 >/dev/null 2>&1 || brew install python@3.12 </dev/null
brew list ffmpeg >/dev/null 2>&1 || brew install ffmpeg </dev/null
command -v git >/dev/null 2>&1 || brew install git </dev/null
PY="$(brew --prefix python@3.12)/bin/python3.12"

echo "==> Getting the Spine code into $DIR"
if [ -d "$DIR/.git" ]; then
  [ "${SPINE_SKIP_PULL:-0}" = "1" ] || git -C "$DIR" pull --ff-only
else
  git clone "$REPO" "$DIR"
fi
cd "$DIR"

echo "==> Installing the server (a few minutes the first time)"
[ -x .venv/bin/python ] || "$PY" -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -e ".[kokoro,server]"
.venv/bin/epub-audiobook fetch-models

echo "==> Settings"
ENV_FILE="$DIR/.env"
touch "$ENV_FILE"
grep -q '^AUDIOBOOK_TOKEN=' "$ENV_FILE" || echo "AUDIOBOOK_TOKEN=$(openssl rand -hex 24)" >> "$ENV_FILE"
chmod 600 "$ENV_FILE"
TOKEN="$(grep '^AUDIOBOOK_TOKEN=' "$ENV_FILE" | cut -d= -f2)"
mkdir -p "$DIR/library" "$DIR/logs"

if [ "${SPINE_NO_SERVICE:-0}" != "1" ]; then
  echo "==> Starting the server now and at every login"
  mkdir -p "$HOME/Library/LaunchAgents"
  cat > "$PLIST" <<PLISTEOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$DIR/.venv/bin/epub-audiobook</string>
    <string>serve</string>
    <string>--data</string><string>$DIR/library</string>
    <string>--port</string><string>$PORT</string>
$(for a in ${SPINE_ARGS:-}; do echo "    <string>$a</string>"; done)
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>AUDIOBOOK_TOKEN</key><string>$TOKEN</string>
    <key>PATH</key><string>$(brew --prefix)/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
  </dict>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$DIR/logs/server.log</string>
  <key>StandardErrorPath</key><string>$DIR/logs/server.log</string>
</dict>
</plist>
PLISTEOF
  chmod 600 "$PLIST"
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$PLIST"

  echo -n "Waiting for the server"
  for _ in $(seq 1 30); do
    if curl -fsS "http://127.0.0.1:$PORT/healthz" >/dev/null 2>&1; then break; fi
    echo -n "."; sleep 1
  done
  echo
fi

LAN_IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo "<your-mac-ip>")"
echo
echo "Spine is set up."
echo "  At home (same Wi-Fi): http://$LAN_IP:$PORT"
if command -v tailscale >/dev/null 2>&1; then
  TS="$(tailscale status --json 2>/dev/null | "$PY" -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || true)"
  [ -n "$TS" ] && echo "  Anywhere (Tailscale):  http://$TS:$PORT"
fi
echo "  Token:                $TOKEN"
echo "Enter the address and token in the app under Settings."
echo "If macOS asks whether to accept incoming connections for Python, choose Allow."
echo "Logs: $DIR/logs/server.log   Stop: launchctl bootout gui/\$(id -u)/$LABEL"
}

main "$@" </dev/null
