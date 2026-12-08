# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [2.1.0] - 2026-12-07

First public release.

### Added
- NUT network client (`nut_client.py`, standard library only) and `NUTMonitor`, a background thread that polls
  `upsd` and reconnects by itself.
- UniFi-style screens for a 0.96" SSD1306 128x64 I2C OLED: UPS, BATTERY, INPUT/OUTPUT, LOAD, DEVICE,
  RASPBERRY PI, ALERT, BATTERY LOW and the failure screens NO NUT / NO DATA / NO UPS.
- 5-second carousel with a slide transition, immediate jump to ALERT when the UPS goes on battery, and a
  locked full-screen warning on low battery.
- Variables the driver does not publish are shown as `--`; fallbacks from nominal ratings for W and VA.
- `OLEDLink`: a missing or unplugged display is a normal state (one log line, quiet retries, automatic
  recovery); a single failed write is recovered silently.
- Installer (`install.sh`) and uninstaller: `/opt/nut_oled`, private virtualenv, unprivileged `nutoled` user,
  hardened `nut-oled.service` enabled at boot, I2C setup, configuration kept across updates, `--dry-run`.
- `nut-oled-dump` helper, `--demo` scenarios, `--preview` PNG export and `--version`.
- Unit tests (NUT client against a fake `upsd`, every screen in every scenario, OLED reconnection) and an
  installer test; GitHub Actions workflow.

### Development history (before the first public release)
- 2.0.0: rewritten as a NUT client; the serial protocol, model table and battery formulas were dropped because
  the NUT driver already provides them.
- 1.0.0: first version, reading the UPS directly through the serial port (based on the standalone monitor
  [nhs-usb-serial-nodrive](https://github.com/ezaul/nhs-usb-serial-nodrive)).

[2.1.0]: https://github.com/ezaul/nut-oled/releases/tag/v2.1.0
