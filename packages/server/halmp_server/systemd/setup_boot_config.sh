#!/usr/bin/env bash
# Adds the commented HiFiBerry overlay list to config.txt. The server uncomments the board chosen in the web UI.
# It goes before the HALMP managed block, which the server rewrites. Run once is enough:
# a config.txt that already has the list is left as is, keeping the user's choice.
set -euo pipefail

SYSTEMD_DIR="$(cd "$(dirname "$0")" && pwd)"
SECTION="$SYSTEMD_DIR/../resources/boot_configs/hifiberry.txt"
CONFIG=/boot/firmware/config.txt
MANAGED_BEGIN="# --- HALMP managed: begin"

if grep -qF -- "# --- HiFiBerry ---" "$CONFIG"; then
    echo "HiFiBerry overlay list already in $CONFIG"
    exit 0
fi

new_config="$(mktemp)"
trap 'rm -f "$new_config"' EXIT

if grep -qF -- "$MANAGED_BEGIN" "$CONFIG"; then
    # Insert the list and a blank line just before the managed block
    awk -v section="$SECTION" -v begin="$MANAGED_BEGIN" '
        !done && index($0, begin) == 1 {
            while ((getline line < section) > 0) print line
            print ""
            done = 1
        }
        { print }
    ' "$CONFIG" > "$new_config"
else
    # No managed block yet: append, separated by a blank line
    { cat "$CONFIG"; echo; cat "$SECTION"; } > "$new_config"
fi

sudo tee "$CONFIG" < "$new_config" > /dev/null
echo "Added the HiFiBerry overlay list to $CONFIG"
