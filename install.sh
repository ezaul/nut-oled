#!/usr/bin/env bash
# ==============================================================================
# install.sh - installs the NUT UPS OLED display as a systemd service
#
#   /opt/nut_oled/            program + private Python venv (owned by root)
#   /etc/default/nut-oled     options (kept on updates)
#   nut-oled.service          starts at boot, restarts on failure
#
# Usage:   sudo bash install.sh [--ups NAME[@HOST[:PORT]]] [--no-boot-config]
#                            [--no-start] [--dry-run]
#
# Safe to run again: it updates the program and keeps /etc/default/nut-oled.
# DESTDIR=/some/dir only stages the files there (no apt, user, venv, systemd).
# Project: https://github.com/ezaul/nut-oled
# MIT License - Ezaul Zillmer
# ==============================================================================
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
D="${DESTDIR:-}"
OPT="$D/opt/nut_oled"
DEFAULTS="$D/etc/default/nut-oled"
UNIT="$D/etc/systemd/system/nut-oled.service"
UDEV="$D/etc/udev/rules.d/60-nut-oled-i2c.rules"
MODLOAD="$D/etc/modules-load.d/nut-oled.conf"
WRAPPER="$D/usr/local/bin/nut-oled-dump"
SVC_USER=nutoled
I2C_BAUD=400000

UPS_TARGET=""
BOOT_CONFIG=1
START=1
DRY=0
REBOOT_NEEDED=0

say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[!]\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[x]\033[0m %s\n' "$*" >&2; exit 1; }
run()  { if [ "$DRY" = 1 ]; then echo "    + $*"; else "$@"; fi; }
staged() { [ -n "$D" ]; }

while [ $# -gt 0 ]; do
    case "$1" in
        --ups)              [ $# -ge 2 ] || die "--ups needs a value"; UPS_TARGET="$2"; shift 2 ;;
        --no-boot-config)   BOOT_CONFIG=0; shift ;;
        --no-start)         START=0; shift ;;
        --dry-run)          DRY=1; shift ;;
        -h|--help)          sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *)                  die "unknown option: $1 (try --help)" ;;
    esac
done

for f in src/nut_oled_unifi.py src/nut_client.py src/pi_info.py uninstall.sh \
         systemd/nut-oled.service systemd/nut-oled.default; do
    [ -f "$SRC/$f" ] || die "missing $f (run install.sh from the repository folder)"
done
VERSION="$(sed -n 's/^Version: *//p' "$SRC/src/nut_oled_unifi.py" | head -1)"
VERSION="${VERSION:-unknown}"

if ! staged && [ "$DRY" = 0 ] && [ "$(id -u)" -ne 0 ]; then
    die "run as root:  sudo $0 $*"
fi
say "NUT OLED display $VERSION -> /opt/nut_oled$([ "$DRY" = 1 ] && echo ' (dry run)')"

# ---- 1. system packages ------------------------------------------------------
if ! staged; then
    say "Installing packages (python3-venv, python3-pil, i2c-tools, fonts-dejavu-core)"
    run apt-get update -qq
    run apt-get install -y -qq python3 python3-venv python3-pip python3-pil \
        i2c-tools fonts-dejavu-core
fi

# ---- 2. I2C ------------------------------------------------------------------
if ! staged && [ "$BOOT_CONFIG" = 1 ]; then
    say "Enabling I2C"
    if command -v raspi-config >/dev/null 2>&1; then
        run raspi-config nonint do_i2c 0
    else
        warn "raspi-config not found: enable I2C by hand (dtparam=i2c_arm=on)"
    fi
    CONFIG_TXT=/boot/firmware/config.txt
    [ -f "$CONFIG_TXT" ] || CONFIG_TXT=/boot/config.txt
    if [ -f "$CONFIG_TXT" ]; then
        if grep -q '^[[:space:]]*dtparam=i2c_arm_baudrate=' "$CONFIG_TXT"; then
            say "I2C speed already set in $CONFIG_TXT (left as is)"
        else
            say "Setting I2C bus to ${I2C_BAUD} Hz in $CONFIG_TXT (backup: .bak-nut_oled)"
            [ -f "$CONFIG_TXT.bak-nut_oled" ] || run cp -p "$CONFIG_TXT" "$CONFIG_TXT.bak-nut_oled"
            if [ "$DRY" = 1 ]; then
                echo "    + append [all] dtparam=i2c_arm_baudrate=${I2C_BAUD}"
            else
                printf '\n[all]\n# nut_oled: faster I2C for smooth page transitions\ndtparam=i2c_arm_baudrate=%s\n' \
                    "$I2C_BAUD" >> "$CONFIG_TXT"
            fi
            REBOOT_NEEDED=1
        fi
    else
        warn "config.txt not found: set dtparam=i2c_arm_baudrate=${I2C_BAUD} by hand (optional)"
    fi
fi
# i2c-dev must be loaded at boot to get /dev/i2c-1
run install -D -m 644 /dev/stdin "$MODLOAD" <<'EOF'
i2c-dev
EOF
run install -D -m 644 /dev/stdin "$UDEV" <<'EOF'
# /dev/i2c-* readable by group i2c (used by nut-oled.service)
SUBSYSTEM=="i2c-dev", GROUP="i2c", MODE="0660"
EOF

# ---- 3. service user ---------------------------------------------------------
if ! staged; then
    getent group i2c >/dev/null || run groupadd --system i2c
    if id "$SVC_USER" >/dev/null 2>&1; then
        say "User $SVC_USER already exists"
    else
        say "Creating system user $SVC_USER"
        run useradd --system --user-group --no-create-home --shell /usr/sbin/nologin "$SVC_USER"
    fi
fi

# ---- 4. program files --------------------------------------------------------
say "Copying program to /opt/nut_oled"
run install -d -m 755 "$OPT"
for f in nut_oled_unifi.py nut_client.py pi_info.py; do
    run install -m 644 "$SRC/src/$f" "$OPT/$f"
done
for f in README.md LICENSE; do
    [ -f "$SRC/$f" ] && run install -m 644 "$SRC/$f" "$OPT/$f"
done
run install -m 755 "$SRC/uninstall.sh" "$OPT/uninstall.sh"
if [ "$DRY" = 0 ]; then printf '%s\n' "$VERSION" > "$OPT/VERSION"; chmod 644 "$OPT/VERSION"; fi

# ---- 5. private Python environment ------------------------------------------
if ! staged; then
    # --system-site-packages: reuse python3-pil from apt (no compiling on the Pi)
    if [ ! -x "$OPT/venv/bin/python" ]; then
        say "Creating Python venv"
        run python3 -m venv --system-site-packages "$OPT/venv"
    fi
    say "Installing luma.oled in the venv"
    run "$OPT/venv/bin/pip" install --quiet --disable-pip-version-check luma.oled
fi

# ---- 6. configuration (never overwritten) -----------------------------------
if [ -f "$DEFAULTS" ]; then
    say "Keeping existing $DEFAULTS"
else
    if [ -z "$UPS_TARGET" ] && command -v upsc >/dev/null 2>&1 && ! staged; then
        UPS_TARGET="$(upsc -l 2>/dev/null | head -1 || true)"
        [ -n "$UPS_TARGET" ] && say "UPS found in upsd: $UPS_TARGET"
    fi
    if [ -z "$UPS_TARGET" ]; then
        UPS_ARGS=""
        warn "No UPS name given: the display will use the first UPS of upsd (edit $DEFAULTS)"
    else
        case "$UPS_TARGET" in *@*) ;; *) UPS_TARGET="$UPS_TARGET@localhost" ;; esac
        UPS_ARGS="--ups $UPS_TARGET"
    fi
    say "Writing $DEFAULTS"
    if [ "$DRY" = 1 ]; then
        echo "    + NUT_OLED_ARGS=\"$UPS_ARGS\""
    else
        install -D -m 644 /dev/null "$DEFAULTS"
        sed "s|@UPS_ARGS@|$UPS_ARGS|" "$SRC/systemd/nut-oled.default" > "$DEFAULTS"
    fi
fi

# ---- 7. helper command + service unit ---------------------------------------
if [ "$DRY" = 0 ]; then
    install -D -m 755 /dev/null "$WRAPPER"
    cat > "$WRAPPER" <<'EOF'
#!/usr/bin/env bash
# Prints what upsd publishes for the configured UPS (and what the display uses)
[ -r /etc/default/nut-oled ] && . /etc/default/nut-oled
T="${1:-}"
if [ -z "$T" ] && [[ "${NUT_OLED_ARGS:-}" =~ --ups[[:space:]]+([^[:space:]]+) ]]; then
    T="${BASH_REMATCH[1]}"
fi
exec /opt/nut_oled/venv/bin/python /opt/nut_oled/nut_client.py $T
EOF
else
    echo "    + install $WRAPPER"
fi
run install -D -m 644 "$SRC/systemd/nut-oled.service" "$UNIT"

# ---- 8. activate -------------------------------------------------------------
if ! staged; then
    run udevadm control --reload-rules
    run udevadm trigger --subsystem-match=i2c-dev || true
    run modprobe i2c-dev || warn "could not load i2c-dev now (a reboot will)"
    run systemctl daemon-reload
    run systemctl enable nut-oled.service
    if [ "$START" = 1 ]; then
        say "Starting nut-oled.service"
        run systemctl restart nut-oled.service
    fi
fi

# ---- summary -----------------------------------------------------------------
echo
say "Done."
if staged; then
    echo "    Files staged under $D (nothing was activated)."
else
    echo "    Program : /opt/nut_oled"
    echo "    Config  : /etc/default/nut-oled   (then: sudo systemctl restart nut-oled)"
    echo "    Status  : systemctl status nut-oled"
    echo "    Logs    : journalctl -u nut-oled -f"
    echo "    NUT data: nut-oled-dump"
    if [ "$REBOOT_NEEDED" = 1 ]; then
        warn "Reboot once to apply the 400 kHz I2C speed:  sudo reboot"
    fi
fi
