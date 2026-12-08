# Screens

All images are 128x64 renders (shown at 4x) of the real code with demo data
(`python3 src/nut_oled_unifi.py --demo <scenario>`). The header has a status LED, the screen title and the
clock; the footer has one dot per screen in the carousel.

## Normal operation

| | |
|---|---|
| ![UPS](images/screens/normal_overview.png) **UPS**: model (scrolls if long), battery icon and charge, status chip, runtime. | ![BATTERY](images/screens/normal_battery.png) **BATTERY**: charge bar, bank voltage, current, bank (V / Ah). |
| ![INPUT/OUTPUT](images/screens/normal_io.png) **INPUT/OUTPUT**: input and output VAC, input range or nominal, output source. | ![LOAD](images/screens/normal_load.png) **LOAD**: gauge with the load %, real power, apparent power and power factor. |
| ![DEVICE](images/screens/normal_device.png) **DEVICE**: serial number, firmware, UPS temperature and the NUT target. | ![RASPBERRY PI](images/screens/normal_system.png) **RASPBERRY PI**: board, LAN IP, SoC temperature and RAM. |

## Power failure

| | |
|---|---|
| ![ALERT](images/screens/battery_alert.png) **ALERT**: appears first in the carousel as soon as the UPS is on battery. The triangle and the header LED blink. | ![BATTERY LOW](images/screens/lowbat_lowbat.png) **BATTERY LOW**: full screen, blinking, shown when the UPS is on battery *and* reports low battery. The carousel stays locked on it. |

While on battery the UPS screen shows the `BATTERY` chip, INPUT/OUTPUT shows `INVERTER` as the output source and
BATTERY shows `Discharge` instead of `Current`.

## Failure screens

| | | |
|---|---|---|
| ![NO NUT](images/screens/nutdown_waiting.png) **NO NUT**: `upsd` is not reachable (stopped, restarting, wrong host or port). | ![NO DATA](images/screens/stale_waiting.png) **NO DATA**: `upsd` answers but the driver has no fresh data (UPS unplugged, driver stale). | ![NO UPS](images/screens/noups_waiting.png) **NO UPS**: `upsd` does not know the UPS name given to `--ups`. |

The Raspberry Pi screen stays in the carousel in all three cases, so the display is still useful.

## Behaviour of the carousel

- One screen every `--interval` seconds (default 5) with a slide transition of about 0.2 s.
- The screen list changes with the situation: ALERT is inserted on battery, BATTERY LOW locks the carousel,
  the failure screens replace the UPS screens.
- When the UPS goes on battery the display jumps to ALERT immediately instead of waiting for its turn.
- Long texts (model, serial, NUT target, board name) scroll horizontally after a short pause.
