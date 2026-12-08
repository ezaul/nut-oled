#!/usr/bin/env bash
# Installs into a temporary DESTDIR (no root, no apt, no systemd) and checks the
# result: file layout, permissions, generated config, idempotency, uninstall.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "ok   - $*"; }

export DESTDIR="$STAGE"
bash "$ROOT/install.sh" --ups nhs >/dev/null

for f in nut_oled_unifi.py nut_client.py pi_info.py uninstall.sh VERSION README.md LICENSE; do
    [ -f "$STAGE/opt/nut_oled/$f" ] || fail "missing /opt/nut_oled/$f"
done
ok "program files in /opt/nut_oled"

[ -x "$STAGE/opt/nut_oled/uninstall.sh" ] || fail "uninstall.sh not executable"
[ -x "$STAGE/usr/local/bin/nut-oled-dump" ] || fail "nut-oled-dump not executable"
ok "executable bits"

[ -f "$STAGE/etc/systemd/system/nut-oled.service" ] || fail "service unit missing"
grep -q '^ExecStart=/opt/nut_oled/venv/bin/python /opt/nut_oled/nut_oled_unifi.py \$NUT_OLED_ARGS' \
    "$STAGE/etc/systemd/system/nut-oled.service" || fail "unexpected ExecStart"
grep -q '^RestartPreventExitStatus=2 78' "$STAGE/etc/systemd/system/nut-oled.service" \
    || fail "RestartPreventExitStatus missing"
ok "systemd unit"

grep -qx 'NUT_OLED_ARGS="--ups nhs@localhost"' "$STAGE/etc/default/nut-oled" \
    || fail "config not generated as expected"
ok "config generated (name without host gets @localhost)"

[ "$(cat "$STAGE/opt/nut_oled/VERSION")" = \
  "$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/src/nut_oled_unifi.py")" ] \
    || fail "VERSION differs from __version__"
ok "VERSION matches __version__"

# re-running must keep the user's configuration
echo 'NUT_OLED_ARGS="--ups other@10.0.0.5:3493 --rotate 2"' > "$STAGE/etc/default/nut-oled"
bash "$ROOT/install.sh" --ups nhs >/dev/null
grep -qx 'NUT_OLED_ARGS="--ups other@10.0.0.5:3493 --rotate 2"' "$STAGE/etc/default/nut-oled" \
    || fail "re-install overwrote the config"
ok "re-install keeps /etc/default/nut-oled"

# the helper must pick the UPS from the config
sed -e "s|/etc/default/nut-oled|$STAGE/etc/default/nut-oled|g" \
    -e 's|exec /opt/nut_oled/venv/bin/python /opt/nut_oled/nut_client.py|exec echo ARG:|' \
    "$STAGE/usr/local/bin/nut-oled-dump" > "$STAGE/dump.sh"
[ "$(bash "$STAGE/dump.sh")" = "ARG: other@10.0.0.5:3493" ] || fail "nut-oled-dump target"
ok "nut-oled-dump reads the target from the config"

# uninstall --purge leaves nothing behind
bash "$STAGE/opt/nut_oled/uninstall.sh" --purge >/dev/null
left="$(find "$STAGE" -type f ! -name dump.sh | wc -l)"
[ "$left" = 0 ] || { find "$STAGE" -type f; fail "uninstall left $left file(s)"; }
ok "uninstall --purge removes everything"
echo "All installer checks passed."
