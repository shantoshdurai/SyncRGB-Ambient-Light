#!/usr/bin/env bash
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROOT_DIR="$(cd "$DIR/.." && pwd)"

echo "Updating SyncRGB to the latest version..."

if [ -d "$ROOT_DIR/.git" ] && command -v git &>/dev/null; then
    git -C "$ROOT_DIR" fetch origin main
    git -C "$ROOT_DIR" reset --hard origin/main
else
    TAR_URL="https://github.com/shantoshdurai/SyncRGB-Ambient-Light/archive/refs/heads/main.tar.gz"
    TMP_TAR="$(mktemp /tmp/syncrgb_XXXXXX.tar.gz)"
    if command -v curl &>/dev/null; then
        curl -fsSL "$TAR_URL" -o "$TMP_TAR"
    elif command -v wget &>/dev/null; then
        wget -qO "$TMP_TAR" "$TAR_URL"
    else
        rm -f "$TMP_TAR"
        echo "Error: git, curl, or wget is required to update." >&2
        exit 1
    fi
    tar -xzf "$TMP_TAR" -C "$ROOT_DIR" --strip-components=1
    rm -f "$TMP_TAR"
fi

chmod +x "$DIR/linux/"*.sh
exec "$DIR/linux/install_rgb.sh"
