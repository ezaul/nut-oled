# Contributing

Thanks for your interest! Bug reports, UPS compatibility reports and pull requests are all welcome.

## Reporting a problem

Open an issue and fill in the form. The most useful details are:

```bash
nut-oled-dump                          # what your UPS publishes (remove the serial number)
journalctl -u nut-oled -n 50 --no-pager
i2cdetect -y 1
cat /proc/device-tree/model; echo
```

Reports from **other UPS models and NUT drivers** are especially valuable: they show which variables a driver
publishes and where a fallback is missing (see [docs/nut-variables.md](docs/nut-variables.md)).

## Development setup

There is nothing to build. You need Python 3.9+ and Pillow; the OLED is **not** needed to develop or test.

```bash
git clone https://github.com/ezaul/nut-oled.git && cd nut-oled
python3 -m pip install pillow          # and fonts-dejavu-core on Debian/Ubuntu

python3 -m unittest discover -s tests -v       # unit tests
bash tests/test_install_staged.sh              # installer, into a temporary DESTDIR
python3 src/nut_oled_unifi.py --preview out    # PNG of every screen for every scenario
python3 src/nut_oled_unifi.py --demo battery   # run against the OLED with fake data
```

Before opening a pull request:

1. Run the two test commands above, and `shellcheck --severity=warning install.sh uninstall.sh tests/*.sh`
   if you touched shell scripts.
2. If you changed a screen, regenerate the images with `python3 tools/make_docs_images.py` and look at them.
3. Add or update tests, and add a line to `CHANGELOG.md` under an `Unreleased` heading.

## Guidelines

- **Keep `nut_client.py` dependency-free** (standard library only). Pillow and luma.oled are only for drawing.
- **Missing data is `--`, not zero.** Read values in `normalize()` (they become `None`), and format them with
  `fmt()` in the screens. A new screen must render when every value is `None`; `tests/test_render.py` checks it.
- **Fonts are never smaller than 9 px** (`font()` enforces it). The panel is 1-bit and smaller text is deformed.
- **A missing OLED is not an error.** Do not make the program exit because the display is unavailable.
- **Do not log in a loop.** Log state changes, not every failed attempt.
- Shell scripts must stay POSIX-friendly Bash with `set -euo pipefail`, quote variables, and work with
  `DESTDIR` so they can be tested without root.
- Never commit real serial numbers, IP addresses or credentials (use the anonymized fixture in
  `tests/fixtures/`).

## Adding support for a new UPS or driver

1. Run `nut-oled-dump` (or `upsc <name>`) and save the output without the serial number as
   `tests/fixtures/upsc_<driver>.txt` (same format as the existing fixture).
2. Add the fallbacks to `normalize()` and a test that loads your fixture.
3. Mention the model in the *Compatibility* table of the README.

## Commit messages and releases

Short imperative subject (`Add ...`, `Fix ...`), with the reason in the body when it is not obvious. Releases
follow [Semantic Versioning](https://semver.org/): update `Version:` and `__version__` in
`src/nut_oled_unifi.py` (a test checks they match), `CHANGELOG.md`, then tag `vX.Y.Z`.
