#!/bin/sh
# Install GoodBot for the current user (no root, no pip packages).
#
#   ./install.sh              install or update
#   ./install.sh --uninstall  remove the program (your data is kept)
#
# Program:  ~/.local/share/goodbot/app/      Launcher: ~/.local/bin/goodbot
# Menu:     ~/.local/share/applications/goodbot.desktop
set -eu

DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
APP="$DATA/goodbot/app"
BIN="$HOME/.local/bin"
DESKTOP="$DATA/applications/goodbot.desktop"
SRC="$(cd "$(dirname "$0")" && pwd)"

if [ "${1:-}" = "--uninstall" ]; then
    rm -rf "$APP" "$BIN/goodbot" "$DESKTOP"
    echo "GoodBot removed. Your conversations, memories and settings are still in:"
    echo "  $DATA/goodbot  and  ${XDG_CONFIG_HOME:-$HOME/.config}/goodbot"
    echo "Your projects are untouched. Delete those folders yourself if you want them gone."
    exit 0
fi

PYTHON="$(command -v python3 || true)"
if [ -z "$PYTHON" ] || ! "$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
    echo "GoodBot needs Python 3.10 or newer (python3)." >&2
    exit 1
fi

missing=""
"$PYTHON" -c 'import tkinter' 2>/dev/null || missing="$missing python3-tk"
command -v bwrap >/dev/null 2>&1 || missing="$missing bubblewrap"
command -v git >/dev/null 2>&1 || missing="$missing git"

rm -rf "$APP"
mkdir -p "$APP" "$BIN" "$(dirname "$DESKTOP")"
cp -R "$SRC/goodbot" "$APP/goodbot"
find "$APP" -name '__pycache__' -type d -prune -exec rm -rf {} +

cat > "$BIN/goodbot" <<EOF
#!/bin/sh
PYTHONPATH="$APP" exec "$PYTHON" -m goodbot "\$@"
EOF
chmod +x "$BIN/goodbot"

cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=GoodBot
Comment=Local personal assistant for conversation and software projects
Exec=$BIN/goodbot
Icon=$APP/goodbot/icon.png
Terminal=false
Categories=Development;Utility;
EOF

echo "GoodBot installed. Start it from the applications menu or run: goodbot"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "Note: add $BIN to your PATH to use the 'goodbot' command.";; esac
if [ -n "$missing" ]; then
    echo
    echo "Recommended packages are missing:$missing"
    echo "Install them with: sudo apt install$missing"
    echo "(python3-tk: the window; bubblewrap: the command sandbox; git: project history)"
fi
command -v ollama >/dev/null 2>&1 || echo "Ollama was not found. Install it from https://ollama.com, then run: ollama pull qwen3:8b"
