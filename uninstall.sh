#!/bin/bash
# uninstall.sh — stop and remove the wsd-scan service footprint.
#
# Removes (system-wide and/or user-level, whichever exists):
#   - systemd unit  (/etc/systemd/system/wsd-scan.service
#                    and/or ~/.config/systemd/user/wsd-scan.service)
#   - env file      (/etc/wsd-scan.env and/or ~/.config/wsd-scan.env)
#   - pip package   (from the project venv)
#
# Leaves intact: repo, .venv directory, scans, profiles.
# Full manual cleanup instructions are in README.md ("Uninstall").

set -uo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE="wsd-scan"
SYSTEM_UNIT="/etc/systemd/system/$SERVICE.service"
USER_UNIT="$HOME/.config/systemd/user/$SERVICE.service"
SYSTEM_ENV="/etc/$SERVICE.env"
USER_ENV="$HOME/.config/$SERVICE.env"

echo "=== wsd-scan uninstaller ==="
removed=()

# User-level service
if systemctl --user list-unit-files 2>/dev/null | grep -q "$SERVICE"; then
    echo "[1/3] Stopping + disabling user service..."
    systemctl --user stop "$SERVICE" 2>/dev/null || true
    systemctl --user disable "$SERVICE" 2>/dev/null || true
    removed+=("user service (stopped + disabled)")
fi
for f in "$USER_UNIT" "$USER_ENV"; do
    if [[ -f "$f" ]]; then
        rm -f "$f"
        systemctl --user daemon-reload 2>/dev/null || true
        removed+=("removed $f")
    fi
done

# System-level service (needs sudo)
if systemctl list-unit-files 2>/dev/null | grep -q "$SERVICE"; then
    echo "[2/3] Stopping + disabling system service..."
    sudo systemctl stop "$SERVICE" 2>/dev/null || true
    sudo systemctl disable "$SERVICE" 2>/dev/null || true
    removed+=("system service (stopped + disabled)")
fi
for f in "$SYSTEM_UNIT" "$SYSTEM_ENV"; do
    if [[ -f "$f" ]]; then
        sudo rm -f "$f"
        sudo systemctl daemon-reload 2>/dev/null || true
        removed+=("removed $f")
    fi
done
sudo systemctl reset-failed "$SERVICE" 2>/dev/null || true

# pip package
if [[ -d "$REPO_DIR/.venv" ]] && "$REPO_DIR/.venv/bin/pip" show "$SERVICE" >/dev/null 2>&1; then
    echo "[3/3] Uninstalling pip package..."
    "$REPO_DIR/.venv/bin/pip" uninstall -y "$SERVICE" -q
    removed+=("pip package (from .venv)")
else
    echo "[3/3] No pip package in venv."
fi

echo
if [[ ${#removed[@]} -eq 0 ]]; then
    echo "=== Nothing to remove — already clean. ==="
else
    echo "=== Removed ==="
    for r in "${removed[@]}"; do
        echo "  - $r"
    done
fi
echo
echo "=== Left intact ==="
echo "  - repo:     $REPO_DIR"
echo "  - venv dir: $REPO_DIR/.venv  (rm -rf to purge)"
echo "  - profiles: $REPO_DIR/wsd_scan/profiles/"
