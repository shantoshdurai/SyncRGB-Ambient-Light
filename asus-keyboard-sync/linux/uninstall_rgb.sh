#!/usr/bin/env bash
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROOT_DIR="$(cd "$DIR/.." && pwd)"

echo "This will remove the 'rgb' command and delete:"
echo "  $ROOT_DIR"
echo ""
read -r -p "Are you sure you want to uninstall SyncRGB? [y/N]: " CONFIRM
case "$CONFIRM" in
    [yY]|[yY][eE][sS]) ;;
    *)
        echo "Cancelled."
        exit 0
        ;;
esac

rm -f "$HOME/.local/bin/rgb"
rm -rf "$DIR/.venv" "$DIR/__pycache__"

RULE_FILE="/etc/udev/rules.d/99-asus-tuf-rgb.rules"
if [ -f "$RULE_FILE" ]; then
    sudo rm -f "$RULE_FILE" && sudo udevadm control --reload-rules || true
fi

cd /tmp
rm -rf "$ROOT_DIR"
echo "Uninstalled SyncRGB."
