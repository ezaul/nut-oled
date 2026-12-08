# NUT variables used by the display

The program reads every variable of one UPS with `LIST VAR <ups>` and keeps only the ones below. Anything missing
becomes `None` and is drawn as `--`. Run `nut-oled-dump` on the Pi to see, for your UPS, the raw variables and the
normalized values side by side.

The names are the standard ones from the "NUT command and variable naming scheme" chapter of the
[NUT Developer Guide](https://networkupstools.org/docs/developer-guide.chunked/), so other drivers publish
most of them too. `nhs_ser`-specific details are noted.

## Status flags (`ups.status`)

| Flag | Meaning | Used for |
|---|---|---|
| `OL` | On line | Normal operation |
| `OB` | On battery | ALERT screen, `BATTERY` chip, `INVERTER` output source, `Discharge` label |
| `LB` | Low battery | With `OB`: full-screen **BATTERY LOW**. Without `OB`: ALERT screen |
| `RB` | Replace battery | ALERT screen ("REPLACE BATT") |
| `CHRG` | Charging | `CHARGING` chip |
| `BYPASS` | Bypass | `BYPASS` chip and output source |
| `BOOST` / `TRIM` | AVR boosting / trimming | Output source |
| `OFF` | Output off | `OFF` chip |
| `ALARM` | Alarm | Header LED blinks |

`nhs_ser` reports charging in `battery.charger.status` (`resting` / `charging`) rather than `CHRG`, so the
display treats `battery.charger.status = charging` as `CHRG` too.

## Values

| NUT variable(s) | Shown on | Notes |
|---|---|---|
| `battery.charge` | UPS, BATTERY, ALERT | Percent |
| `battery.voltage` | BATTERY | Volts |
| `battery.voltage.nominal`, `battery.capacity` | BATTERY (`Bank`) | e.g. `24V 105Ah`. If both are missing the row shows the runtime instead |
| `battery.current`, else `battery.current.total` | BATTERY | Amps. `Discharge` while on battery |
| `battery.runtime` | UPS, ALERT, BATTERY LOW | Seconds, drawn as `HH:MM:SS` |
| `input.voltage` | INPUT/OUTPUT | |
| `input.voltage.minimum` / `.maximum`, else `input.voltage.nominal` | INPUT/OUTPUT | Drawn as a range (`198-241 V`) only if both are non-zero. `nhs_ser` reports a minimum of `0.00` until it has seen one, so the display shows `nom 120 V` instead |
| `output.voltage` | INPUT/OUTPUT | |
| `ups.load` | LOAD | Percent; the gauge is capped at 100 and the box blinks above it |
| `ups.realpower`, else `output.realpower` | LOAD | Watts. If missing: `ups.realpower.nominal` x load % |
| `ups.power`, else `output.power` | LOAD | VA. If missing: `ups.power.nominal` x load % |
| W / VA | LOAD (`PF`) | Power factor, computed |
| `ups.temperature`, else `battery.temperature` | DEVICE | Celsius |
| `ups.model`, else `device.model` | UPS | Scrolls when long |
| `ups.serial`, else `device.serial` | DEVICE | |
| `ups.firmware`, `ups.firmware.aux` | DEVICE | `SW <firmware>  HW <aux>`. For `nhs_ser`, `aux` is the hardware revision |

Parsed but not shown (available for future screens): `ups.mfr`, `driver.name`, `ups.efficiency`,
`battery.packs`, `battery.charger.status`, `output.voltage.nominal`.

## Adding or changing a mapping

All of it lives in `normalize()` in [`src/nut_client.py`](../src/nut_client.py), which returns one flat dictionary.
To use a new variable: read it there (`_num(v, "name")` for numbers), draw it in a page function in
[`src/nut_oled_unifi.py`](../src/nut_oled_unifi.py) with `fmt()` so a missing value prints `--`, and add a case to
`tests/test_nut_client.py`.
