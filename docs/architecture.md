# Architecture

## Data flow

```
 UPS ──▶ NUT driver ──▶ upsd :3493 ──▶ NUTMonitor ──▶ normalize() ──▶ pages ──▶ compose ──▶ OLEDLink ──▶ SSD1306
                                       (thread)      flat dict       128x64     header,      I2C
                                                                     1-bit      dots,
                                                                     images     slide
```

| File | Role |
|---|---|
| `src/nut_client.py` | NUT protocol client, `normalize()` (NUT variables to a flat dict) and `NUTMonitor` (background thread). Standard library only; also a small CLI that dumps what `upsd` publishes. |
| `src/pi_info.py` | Board model, SoC temperature, RAM, CPU load, wired LAN. Reads `/proc` and `/sys` only. |
| `src/nut_oled_unifi.py` | Drawing primitives, one function per screen, header/footer composition, slide transition, `OLEDLink`, demo data and the main loop. |

## Threads

- **Monitor thread.** Opens one TCP connection to `upsd`, runs `LIST VAR` every second and stores the latest
  result under a lock. Any socket error closes the connection and backs off for 2 s before reconnecting.
  `ERR DATA-STALE` and `ERR DRIVER-NOT-CONNECTED` become the `stale` reason, `ERR UNKNOWN-UPS` becomes `no_ups`,
  anything else about the connection becomes `nut_down`.
- **UI thread (main).** Ticks every 0.25 s, takes a snapshot, decides which screen to show, draws and pushes the
  frame. Reading the UPS never blocks the animation.

## Why these choices

- **A NUT client instead of reading the serial port.** The port can be opened by only one process. With NUT
  already owning it, every other consumer must go through `upsd`. It also moves all the UPS-specific maths
  (battery %, runtime, power) to the driver, where it is maintained.
- **No dependency for the protocol.** `nut_client.py` is about 350 lines of standard library, easy to audit.
- **9 px minimum font.** DejaVu below 9 px is distorted by hinting on a 1-bit panel (an `Y` can look like a
  `J`); 9 px is the smallest legible size.
- **Frames are deduplicated** before being sent. A static screen costs no I2C traffic and the blinking
  elements only send when they change.
- **The OLED is optional at run time.** `OLEDLink` treats a missing display as a state: one log line when it
  disappears, silent retries, one line when it returns and a full redraw. A failed write first triggers a
  silent re-initialization of the controller.
- **Exit codes.** `78` (module missing) and `2` (invalid option) are configuration errors: the unit has
  `RestartPreventExitStatus=2 78` so systemd does not loop on them.

## Screen selection

`build_pages()` returns the carousel for the current snapshot:

| Snapshot | Pages |
|---|---|
| No data (`stale`, `nut_down`, `no_ups`) | `waiting`, `system` |
| `OB` and `LB` | `lowbat` (locked) |
| `OB`, or `LB`, or `RB` | `alert`, `overview`, `battery`, `io`, `load`, `device`, `system` |
| Otherwise | `overview`, `battery`, `io`, `load`, `device`, `system` |

## Adding a screen

1. Write `page_xxx(ctx)` returning a 128x44 1-bit image (`new_content()`); use `fmt()` for values that can be
   missing and `kv()` for label/value rows.
2. Register it in `PAGES` and decide in `build_pages()` when it appears.
3. Add it to `tests/test_render.py` (all pages are already rendered for every scenario, so usually you only add
   an assertion about when it is selected) and run `python3 tools/make_docs_images.py`.

## Installed layout

```
/opt/nut_oled/                 program, venv/, VERSION, uninstall.sh   (root:root)
/etc/default/nut-oled          NUT_OLED_ARGS                           (kept on updates)
/etc/systemd/system/nut-oled.service
/etc/modules-load.d/nut-oled.conf      i2c-dev at boot
/etc/udev/rules.d/60-nut-oled-i2c.rules   /dev/i2c-* group i2c, mode 0660
/usr/local/bin/nut-oled-dump
```
