# NUT OLED

**A UniFi-style status display for your UPS: a 0.96" SSD1306 OLED on a Raspberry Pi that shows what your
[NUT](https://networkupstools.org/) server knows about the battery, load, input and output of your UPS.**

[![CI](https://github.com/ezaul/nut-oled/actions/workflows/ci.yml/badge.svg)](https://github.com/ezaul/nut-oled/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](#requirements)
[![Platform: Raspberry Pi](https://img.shields.io/badge/platform-Raspberry%20Pi-c51a4a.svg)](#requirements)

<p align="center">
  <img src="docs/images/carousel.gif" alt="Animated carousel of the OLED screens" width="512">
</p>

<p align="center"><sub>
  The images in this repository are rendered by the same code that drives the display
  (<code>tools/make_docs_images.py</code>).
</sub></p>

A carousel changes screen every 5 seconds with a slide transition, jumps to a blinking **ALERT** screen the
moment the UPS goes on battery, and locks on a full-screen **BATTERY LOW** warning when the battery is about to
run out. It is a plain NUT *client* (like `upsc`), so it runs next to your existing NUT setup, Home Assistant,
Grafana exporters or anything else that already talks to `upsd`.

---

## Contents

- [Features](#features)
- [The screens](#the-screens)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Wiring](#wiring)
- [Installation](#installation)
- [Configuration](#configuration)
- [Everyday use](#everyday-use)
- [What the display does when something goes wrong](#what-the-display-does-when-something-goes-wrong)
- [Compatibility](#compatibility)
- [Development](#development)
- [Security notes](#security-notes)
- [Uninstall](#uninstall)
- [Related projects](#related-projects) · [Contributing](#contributing) · [License](#license) · [Acknowledgments](#acknowledgments)

## Features

- **Talks to NUT, not to the UPS.** Uses the NUT network protocol (`LIST UPS` / `LIST VAR`), so the serial or
  USB port stays owned by the NUT driver. Reads only: no user, no password, no change to `upsd.users`.
- **UniFi-inspired look** on a 128x64 monochrome panel: status LED and title header, dotted key/value rows,
  page dots, semicircle load gauge, slide transition. Fonts are never smaller than 9 px, which is the smallest
  size that stays legible on a 1-bit panel.
- **Six information screens**, an alert screen and a dedicated screen for every failure mode (see below).
- **Alert logic.** On battery, the display jumps straight to the ALERT screen; on battery with the low-battery
  flag, it locks on a full-screen blinking warning.
- **Honest about missing data.** Anything your driver does not publish is shown as `--`, never as a wrong zero.
- **Resilient.** `upsd` stopped or restarted, driver stale, UPS unplugged, or even the OLED itself unplugged:
  each case has its own screen or a quiet retry, and recovery is automatic. No crash loops, no log flooding.
- **Runs as a proper service.** One installer puts it in `/opt/nut_oled`, creates an unprivileged user, enables
  `nut-oled.service` at boot and keeps your configuration across updates.
- **Light on the hardware.** Frames identical to the previous one are never sent over I2C, and long texts
  scroll instead of being cut.
- **Tested.** Unit tests for the NUT client (against a fake `upsd`), every screen in every scenario, the OLED
  reconnection logic and the installer.

## The screens

| Screen | What it shows |
|---|---|
| **UPS** | Model, battery icon and %, status chip (`ONLINE`, `CHARGING`, `BATTERY`, `BYPASS`), runtime |
| **BATTERY** | Charge bar, voltage, current (`Discharge` on battery), bank (V / Ah) |
| **INPUT/OUTPUT** | Input and output VAC, input range or nominal, output source (`MAINS`, `INVERTER`, `BYPASS`...) |
| **LOAD** | Semicircle gauge, watts, VA, power factor |
| **DEVICE** | Serial number, firmware (SW / HW), UPS temperature, NUT target |
| **RASPBERRY PI** | Board model, LAN IP (or `OFFLINE`), SoC temperature, RAM |
| **ALERT** | Only when on battery / low battery / replace battery: blinking warning, runtime, charge |
| **BATTERY LOW** | Full-screen blinking warning (`OB` + `LB`); the carousel stays locked on it |
| **NO NUT** · **NO DATA** · **NO UPS** | `upsd` unreachable · driver has no fresh data · unknown UPS name |

The header LED is solid when everything is fine, blinks on an alert and is a hollow ring when there is no data.
Details and per-screen images: [docs/screens.md](docs/screens.md).

<table>
  <tr>
    <td align="center"><b>Mains power</b><br><img src="docs/images/screens-normal.png" width="400"></td>
    <td align="center"><b>Power failure</b><br><img src="docs/images/screens-battery.png" width="400"></td>
  </tr>
  <tr>
    <td colspan="2" align="center"><b>Failure screens</b> (the Raspberry Pi screen stays in the carousel)<br>
      <img src="docs/images/screens-errors.png" width="820"></td>
  </tr>
</table>

## How it works

```
 UPS ──USB/serial──▶ NUT driver ──▶ upsd (tcp/3493) ──▶ NUTMonitor (thread) ──▶ screens ──▶ OLEDLink ──I2C──▶ SSD1306
                     (e.g. nhs_ser)                     nut_client.py          nut_oled_unifi.py
```

1. The NUT driver owns the UPS and publishes variables (`battery.charge`, `ups.load`, `ups.status`...).
2. A background thread (`nut_client.NUTMonitor`) lists them once per second over a persistent TCP connection
   and normalizes them into one flat record. It reconnects by itself.
3. The UI thread picks the screens that make sense for that record, draws a 128x64 1-bit frame and slides
   between screens every 5 s.
4. `OLEDLink` owns the display. A missing or unplugged OLED is a normal state, not an error.

The program is three plain Python files with no framework: [`nut_client.py`](src/nut_client.py) (standard library
only), [`pi_info.py`](src/pi_info.py) and [`nut_oled_unifi.py`](src/nut_oled_unifi.py).
More in [docs/architecture.md](docs/architecture.md).

## Requirements

**Hardware**

- A Raspberry Pi with the 40-pin header. The Raspberry Pi screen reads board model, LAN, temperature and RAM
  from the usual `/proc` and `/sys` files.
- A **0.96" SSD1306 I2C OLED, 128x64**, a common and inexpensive module with four pins: `GND VCC SCL SDA`.
- A UPS supported by NUT, with `upsd` reachable from the Pi (it does not have to run on the same machine).

**Software**

- Raspberry Pi OS (Debian based) with systemd. The installer takes care of everything below.
- Python 3.9 or newer, [Pillow](https://python-pillow.org/), [luma.oled](https://luma-oled.readthedocs.io/)
  and the DejaVu fonts. The NUT client itself uses only the Python standard library.

## Wiring

<p align="center"><img src="docs/images/wiring.png" alt="Wiring diagram" width="700"></p>

| OLED | Raspberry Pi |
|---|---|
| `VCC` | Pin 1, 3.3 V |
| `GND` | Pin 9, GND |
| `SDA` | Pin 3, GPIO 2 (SDA1) |
| `SCL` | Pin 5, GPIO 3 (SCL1) |

Power the Pi off before wiring. The order of the four pins differs between module brands, so go by the labels
printed on yours. After wiring, `i2cdetect -y 1` should list `3c` (some modules use `3d`).

## Installation

```bash
sudo apt install -y git
git clone https://github.com/ezaul/nut-oled.git
cd nut-oled
sudo bash install.sh --ups nhs@localhost    # the UPS name from /etc/nut/ups.conf
sudo reboot                                # only once, to apply the faster I2C bus
```

Without `--ups`, the installer uses the first UPS listed by `upsc -l`. Check yours first with
`upsc -l` and `upsc <name>@localhost`.

What the installer does (all of it is idempotent: run it again to update):

| Item | Where |
|---|---|
| Program and its private Python virtualenv (`luma.oled`) | `/opt/nut_oled/` (owned by root) |
| Your options | `/etc/default/nut-oled` (never overwritten on updates) |
| Service, enabled at boot, restarts on failure | `nut-oled.service` |
| Service user, no login, group `i2c` | `nutoled` |
| `i2c-dev` module at boot and `/dev/i2c-*` permissions | `/etc/modules-load.d/`, `/etc/udev/rules.d/` |
| I2C enabled and bus set to 400 kHz (backup kept as `config.txt.bak-nut_oled`) | `raspi-config`, `config.txt` |
| Helper that prints what `upsd` publishes | `/usr/local/bin/nut-oled-dump` |
| Debian packages | `python3-venv python3-pip python3-pil i2c-tools fonts-dejavu-core` |

Options: `--no-boot-config` (do not touch `config.txt`), `--no-start`, `--dry-run` (print what it would do).
The installer needs internet access for `apt` and `pip`.

> **Tip.** Run `bash install.sh --dry-run` first if you want to see every step before anything is changed.

## Configuration

Everything lives in one line of `/etc/default/nut-oled`:

```bash
NUT_OLED_ARGS="--ups nhs@localhost"
```

Apply changes with `sudo systemctl restart nut-oled`.

| Option | Default | Description |
|---|---|---|
| `--ups NAME[@HOST[:PORT]]` | first UPS of `127.0.0.1:3493` | NUT target, `upsc` style. It can point to another machine. |
| `--interval SECONDS` | `5` | Time per screen |
| `--address 0x3C` | `0x3C` | I2C address (`0x3D` on some modules) |
| `--port N` | `1` | I2C bus number |
| `--rotate 2` | `0` | Rotate the picture 180 degrees |
| `--contrast N` | `170` | 0-255. Lower it to extend the life of the panel |
| `--retry SECONDS` | `5` | Time between attempts while the OLED is missing |
| `--no-system` | off | Hide the Raspberry Pi screen |
| `--demo SCENARIO` | | Fake data: `normal` `battery` `lowbat` `stale` `nutdown` `noups` |
| `--preview DIR` | | Write a PNG of every screen and exit (no hardware needed) |
| `--version` | | Print the version |

## Everyday use

```bash
systemctl status nut-oled            # is it running?
journalctl -u nut-oled -f            # live log
sudo systemctl restart nut-oled      # after editing /etc/default/nut-oled
nut-oled-dump                        # every variable of your UPS + what the display makes of it
```

Try the screens without touching the UPS (stop the service so the two do not fight over the OLED):

```bash
sudo systemctl stop nut-oled
sudo -u nutoled -g i2c /opt/nut_oled/venv/bin/python /opt/nut_oled/nut_oled_unifi.py --demo battery
sudo systemctl start nut-oled
```

## What the display does when something goes wrong

| Situation | What you see | Recovery |
|---|---|---|
| UPS on battery | Jumps to **ALERT**, LED blinks | Automatic when mains returns |
| On battery and `LB` flag | Full-screen blinking **BATTERY LOW**, carousel locked | Automatic |
| `upsd` stopped, restarting or unreachable | **NO NUT** (+ Raspberry Pi screen) | Automatic |
| Driver stale / UPS unplugged (`DATA-STALE`) | **NO DATA** | Automatic |
| UPS name not known to `upsd` | **NO UPS** | Fix `--ups` |
| OLED not connected or unplugged | Nothing to show; one log line, then quiet retries every 5 s | Automatic, with a splash on return |
| One failed I2C write | Nothing; the controller is re-initialized silently | Automatic |
| `luma.oled` missing (exit 78) or invalid option (exit 2) | Service stops and says why in `journalctl` | Re-run `install.sh` / fix the option |

A variable the driver does not publish is shown as `--`.

## Compatibility

| | |
|---|---|
| **Tested with** | NHS *LASER SENOIDAL 2600VA GII* through the NUT `nhs_ser` driver (NUT 2.8.5), SSD1306 0.96" I2C display |
| **Should work with** | Any UPS supported by NUT. The program only uses standard NUT variable names and tolerates missing ones. |
| **Other displays** | Other SSD1306 128x64 modules work; the code is built on [luma.oled](https://luma-oled.readthedocs.io/), which also supports other controllers (SH1106, SSD1309...), but that has not been tried |

The mapping from NUT variables to screens (and the fallbacks used when a driver does not publish a value) is in
[docs/nut-variables.md](docs/nut-variables.md). If your UPS shows many `--`, please open an issue with the
output of `nut-oled-dump`: adding another fallback is usually a one-line change.

## Development

No build step. The tests use only the standard library and Pillow.

```bash
git clone https://github.com/ezaul/nut-oled.git && cd nut-oled
python3 -m pip install pillow
python3 -m unittest discover -s tests -v     # NUT client, screens, OLED reconnection
bash tests/test_install_staged.sh            # installer into a temporary DESTDIR
python3 src/nut_oled_unifi.py --preview out  # PNGs of every screen, no hardware
python3 tools/make_docs_images.py            # regenerate docs/images
```

Repository layout:

```
src/        nut_oled_unifi.py  nut_client.py  pi_info.py
systemd/    nut-oled.service   nut-oled.default
tests/      unit tests, a fake upsd and a real `upsc` fixture
tools/      make_docs_images.py
docs/       architecture, screens, NUT variables, troubleshooting, images
install.sh  uninstall.sh
```

## Security notes

- The service runs as the unprivileged `nutoled` user with a hardened systemd unit (read-only file system,
  no new privileges, no capabilities, restricted address families).
- It only sends read commands to `upsd` and uses no credentials.
- The NUT protocol is plain text. Pointing `--ups` to another machine sends the (read-only) queries over your
  network unencrypted, so do it only on a network you trust.

## Uninstall

```bash
sudo /opt/nut_oled/uninstall.sh            # keeps /etc/default/nut-oled and the user
sudo /opt/nut_oled/uninstall.sh --purge    # removes those too
```

The I2C settings are left as they are, since other devices may use them.

## Related projects

- [**nhs-usb-serial-nodrive**](https://github.com/ezaul/nhs-usb-serial-nodrive): a standalone, driverless
  terminal monitor for NHS UPS units that talks to the UPS directly, without NUT. NUT OLED is the companion to
  use when NUT already owns the UPS.

## Contributing

Issues and pull requests are welcome, especially reports from other UPS models and drivers. Read
[CONTRIBUTING.md](CONTRIBUTING.md) first; a good bug report includes the output of `nut-oled-dump` (remove the
serial number) and `journalctl -u nut-oled -n 50`.

## License

[MIT](LICENSE) © Ezaul Zillmer

## Acknowledgments

- The [Network UPS Tools](https://networkupstools.org/) project and the authors of the `nhs_ser` driver,
  Lucas Willian Bocchi and Jim Klimov.
- [luma.oled](https://github.com/rm-hull/luma.oled) by Richard Hull and contributors, for the SSD1306 driver.
- [Pillow](https://python-pillow.org/) for drawing and the
  [DejaVu fonts](https://dejavu-fonts.github.io/) for the text.

## Disclaimer

UniFi and Ubiquiti are trademarks of Ubiquiti Inc. NHS is a trademark of its owner. This is an independent,
community project: the screens are only *inspired by* the look of UniFi device displays, and the project is not
affiliated with, authorized by or endorsed by Ubiquiti, NHS or the NUT project.
