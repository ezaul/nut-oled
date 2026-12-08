#!/usr/bin/env bash
# ==============================================================================
# uninstall.sh - removes the NUT UPS OLED display
#
# Usage:   sudo /opt/nut_oled/uninstall.sh [--purge]
#   (default) removes the service, /opt/nut_oled and the helper command,
#             keeps /etc/default/nut-oled and the nutoled user
#   --purge   also removes /etc/default/nut-oled and the nutoled user
#
# The I2C settings (raspi-config / config.txt) are left as they are: other
# devices may use them. The config.txt backup is config.txt.bak-nut_oled.
# DESTDIR=/some/dir removes only the staged files there.
# Project: https://github.com/ezaul/nut-oled
# ==============================================================================
set -euo pipefail

D="${DESTDIR:-}"
PURGE=0
[ "${1:-}" = "--purge" ] && PURGE=1
say() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }

if [ -z "$D" ] && [ "$(id -u)" -ne 0 ]; then
    echo "run as root:  sudo $0 $*" >&2
    exit 1
fi

if [ -z "$D" ]; then
    say "Stopping and disabling nut-oled.service"
    systemctl disable --now nut-oled.service 2>/dev/null || true
fi

say "Removing files"
rm -f "$D/etc/systemd/system/nut-oled.service" \
      "$D/etc/udev/rules.d/60-nut-oled-i2c.rules" \
      "$D/etc/modules-load.d/nut-oled.conf" \
      "$D/usr/local/bin/nut-oled-dump"
# the script may be running from inside /opt/nut_oled: remove the folder last
rm -rf "$D/opt/nut_oled"

if [ "$PURGE" = 1 ]; then
    say "Purging configuration and user"
    rm -f "$D/etc/default/nut-oled"
    if [ -z "$D" ] && id nutoled >/dev/null 2>&1; then
        userdel nutoled 2>/dev/null || true
    fi
fi

if [ -z "$D" ]; then
    systemctl daemon-reload
    udevadm control --reload-rules 2>/dev/null || true
fi
say "Done."
[ "$PURGE" = 0 ] && [ -z "$D" ] && echo "    Kept /etc/default/nut-oled (use --purge to remove it)." || true
