# Troubleshooting

Start with the two commands that answer most questions:

```bash
systemctl status nut-oled
journalctl -u nut-oled -n 30 --no-pager
```

## The OLED stays blank

The log says `OLED not available on I2C bus 1, address 0x3C (...)`. The service is fine and keeps trying every
5 s; the display is not answering.

| Check | Command | Expected |
|---|---|---|
| I2C bus exists | `ls -l /dev/i2c-1` | a `crw-rw----` device with group `i2c`. If missing: `sudo raspi-config nonint do_i2c 0`, then reboot |
| Display is seen | `i2cdetect -y 1` | `3c` (or `3d`) in the table |
| Wiring | see the [wiring diagram](../README.md#wiring) | pins 1, 3, 5, 9; the order of the four pins on the module varies |
| Address | `i2cdetect` shows `3d` | add `--address 0x3D` to `/etc/default/nut-oled` and restart the service |
| Not powered | | the module needs 3.3 V on VCC |

After the very first installation, reboot once (the I2C bus speed is set in `config.txt`).

## The display shows NO NUT

`upsd` cannot be reached at the host and port in `--ups` (default `127.0.0.1:3493`).

```bash
systemctl status nut-server           # is upsd running?
ss -ltn | grep 3493                   # is it listening where you expect?
upsc -l                               # does NUT know the UPS?
```

If `upsd` runs on another machine, check its `LISTEN` line in `upsd.conf` and the firewall.

## The display shows NO DATA

`upsd` is fine, but the driver has no fresh data (`upsc` says `Data stale`).

```bash
systemctl status nut-driver@<ups-name>     # the unit name is your UPS name from ups.conf
sudo journalctl -u nut-driver@<ups-name> -n 30
```

Typical causes: the USB cable is out, the serial port changed, or the NUT driver crashed. For NHS UPS units
on a Raspberry Pi also check `dtoverlay=dwc2,dr_mode=host` in `config.txt` and the udev rule that gives the
port a stable name.

## The display shows NO UPS

The name does not match a `[section]` of `/etc/nut/ups.conf`. `upsc -l` lists the valid names. Fix `--ups`.

## Many values show `--`

The driver does not publish those variables. Run `nut-oled-dump`: the first block is what the driver
publishes, the second is what the display makes of it. See [nut-variables.md](nut-variables.md); if a variable
under another name carries the value, a fallback is a one-line change in `normalize()`. Please open an issue
with the output (remove the serial number).

## The service stopped and does not restart

Only configuration errors stop it:

| Log | Cause | Fix |
|---|---|---|
| `Missing Python module: No module named 'luma'` (exit 78) | `luma.oled` missing in the virtualenv | `sudo bash install.sh` again |
| `unrecognized arguments` / `invalid choice` (exit 2) | Bad option in `/etc/default/nut-oled` | Fix it, `sudo systemctl restart nut-oled` |

## The service fails right after starting

The unit uses systemd hardening (`ProtectSystem=strict`, `CapabilityBoundingSet=` empty, ...). To test without
it, comment those lines in `/etc/systemd/system/nut-oled.service`, run `sudo systemctl daemon-reload` and
restart; if that fixes it, please open an issue with the log.

## Reporting a problem

Please include:

```bash
nut-oled-dump                          # remove the serial number
journalctl -u nut-oled -n 50 --no-pager
i2cdetect -y 1
cat /etc/default/nut-oled
cat /proc/device-tree/model; echo      # Raspberry Pi model
```
