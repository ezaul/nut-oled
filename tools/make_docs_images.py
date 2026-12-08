#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generates the images used by the documentation (docs/images/*):

    carousel.gif           animated tour of the screens, with the slide transition
    screens-normal.png     contact sheet: mains power
    screens-battery.png    contact sheet: power failure
    screens-errors.png     contact sheet: NO DATA / NO NUT / NO UPS
    screens/*.png          one PNG per screen (4x)
    wiring.png             SSD1306 <-> Raspberry Pi connection diagram

They are rendered by the very same code that drives the OLED (demo data, fixed
clock), so they never drift from the real screens. Run from the repository root:

    python3 tools/make_docs_images.py [all|screens|gif|wiring]

MIT License - Ezaul Zillmer
"""

import os
import sys
from datetime import datetime
from types import SimpleNamespace

from PIL import Image, ImageDraw

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
import nut_oled_unifi as u  # noqa: E402

OUT = os.path.join(ROOT, "docs", "images")
FIXED_CLOCK = datetime(2026, 12, 7, 14, 32)


def ctx_for(ups, blink=True, page_t=0.0):
    return SimpleNamespace(ups=ups, pi=u.demo_pi(), now=FIXED_CLOCK, blink=blink,
                           page_t=page_t, t=0.0)


def frames_for(scenario, blink=True):
    ups = u.demo_ups(scenario)
    keys = u.build_pages(ups, True)
    ctx = ctx_for(ups, blink)
    return keys, {k: u.render_page(k, ctx, keys) for k in keys}


def sheet(frames, scale=3, cols=2, pad=10, bg=(34, 36, 42)):
    rows = (len(frames) + cols - 1) // cols
    w, h = u.W * scale, u.H * scale
    img = Image.new("RGB", (cols * (w + pad) + pad, rows * (h + pad) + pad), bg)
    for i, fr in enumerate(frames):
        img.paste(u.to_png(fr, scale), (pad + (i % cols) * (w + pad), pad + (i // cols) * (h + pad)))
    return img


def make_screens():
    os.makedirs(os.path.join(OUT, "screens"), exist_ok=True)
    groups = {"normal": ["normal"], "battery": ["battery"], "errors": ["stale", "nutdown", "noups"]}
    for name, scenarios in groups.items():
        frames = []
        for sc in scenarios:
            keys, imgs = frames_for(sc)
            for k in keys:
                if sc in ("stale", "nutdown", "noups") and k == "system":
                    continue
                frames.append(imgs[k])
                u.to_png(imgs[k], 4).save(os.path.join(OUT, "screens", f"{sc}_{k}.png"))
        cols = 3 if name == "errors" else 2
        sheet(frames, cols=cols).save(os.path.join(OUT, f"screens-{name}.png"), optimize=True)
    keys, imgs = frames_for("lowbat")
    u.to_png(imgs["lowbat"], 4).save(os.path.join(OUT, "screens", "lowbat_lowbat.png"))
    print("[+] screens")


def make_gif():
    scale, frames, durations = 4, [], []

    def add(img, ms):
        frames.append(u.to_png(img, scale).convert("P", palette=Image.ADAPTIVE, colors=8))
        durations.append(ms)

    ups = u.demo_ups("normal")
    keys = u.build_pages(ups, True)
    ctx = ctx_for(ups)
    order = keys + [keys[0]]
    for i, k in enumerate(order):
        add(u.render_page(k, ctx, keys), 1500)
        if i + 1 < len(order):
            for fr in u.slide_frames(k, order[i + 1], ctx, keys):
                add(fr, 45)

    ups = u.demo_ups("battery")
    keys = u.build_pages(ups, True)
    for blink in (True, False, True, False):
        add(u.render_page("alert", ctx_for(ups, blink), keys), 600)

    ups = u.demo_ups("lowbat")
    keys = u.build_pages(ups, True)
    for blink in (True, False, True, False):
        add(u.render_page("lowbat", ctx_for(ups, blink), keys), 500)

    path = os.path.join(OUT, "carousel.gif")
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=durations,
                   loop=0, optimize=True, disposal=1)
    print(f"[+] carousel.gif ({os.path.getsize(path) // 1024} KB, {len(frames)} frames)")


# ------------------------------------------------------------------------------
# Wiring diagram
# ------------------------------------------------------------------------------
def bezier(p0, p1, p2, p3, n=40):
    pts = []
    for i in range(n + 1):
        t = i / n
        a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t ** 2, t ** 3
        pts.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
                    a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return pts


def make_wiring():
    S = 2                                   # draw at 2x, then downsample (anti-aliasing)
    W_, H_ = 1000, 560
    img = Image.new("RGB", (W_ * S, H_ * S), "white")
    d = ImageDraw.Draw(img)

    def F(size, bold=False):
        return u.font(size * S, bold=bold)

    def T(x, y, s, size=15, bold=False, fill=(40, 40, 40), anchor="la"):
        d.text((x * S, y * S), s, font=F(size, bold), fill=fill, anchor=anchor)

    T(W_ // 2, 22, "SSD1306 0.96\" I2C OLED  \u2192  Raspberry Pi", 22, True, anchor="ma")

    # --- OLED module (left) ---------------------------------------------------
    d.rounded_rectangle((60 * S, 110 * S, 330 * S, 440 * S), radius=14 * S, fill=(30, 60, 120),
                        outline=(15, 30, 70), width=3 * S)
    d.rectangle((90 * S, 130 * S, 300 * S, 250 * S), fill=(8, 8, 12), outline=(160, 160, 170), width=2 * S)
    T(195, 190, "128 x 64", 18, True, (200, 225, 255), "mm")
    T(195, 215, "SSD1306", 13, False, (150, 175, 210), "mm")
    oled_pins = [("GND", 300, (45, 45, 45)), ("VCC", 340, (214, 39, 40)),
                 ("SCL", 380, (230, 160, 0)), ("SDA", 420, (30, 150, 70))]
    pin_xy = {}
    for name, y, col in oled_pins:
        T(75, y, name, 16, True, (255, 255, 255), "lm")
        d.ellipse(((330 - 9) * S, (y - 9) * S, (330 + 9) * S, (y + 9) * S), fill=(212, 175, 55),
                  outline=(120, 95, 20), width=2 * S)
        pin_xy[name] = (330, y, col)

    # --- Raspberry Pi header (right) -----------------------------------------
    d.rounded_rectangle((590 * S, 110 * S, 940 * S, 520 * S), radius=14 * S, fill=(214, 235, 214),
                        outline=(90, 130, 90), width=3 * S)
    T(765, 128, "GPIO header  (pins 1\u201310)", 16, True, (30, 70, 30), "ma")
    pi_pins = [  # (pin number, label, colour or None)
        (1, "3V3", (214, 39, 40)), (2, "5V", None),
        (3, "GPIO2  SDA", (30, 150, 70)), (4, "5V", None),
        (5, "GPIO3  SCL", (230, 160, 0)), (6, "GND", None),
        (7, "GPIO4", None), (8, "TXD", None),
        (9, "GND", (45, 45, 45)), (10, "RXD", None),
    ]
    left_x, right_x, y0, dy = 660, 860, 190, 66
    pi_xy = {}
    for num, label, col in pi_pins:
        x = left_x if num % 2 else right_x
        y = y0 + ((num - 1) // 2) * dy
        used = col is not None
        r = 17
        d.ellipse(((x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S),
                  fill=col if used else (225, 225, 225),
                  outline=(60, 60, 60) if used else (150, 150, 150), width=2 * S)
        T(x, y, str(num), 14, True, (255, 255, 255) if used else (110, 110, 110), "mm")
        # labels go to the right of each pin: the wires arrive from the left
        T(x + r + 8, y, label, 14, used, (30, 30, 30) if used else (120, 120, 120), "lm")
        pi_xy[num] = (x - r, y)

    # --- wires ----------------------------------------------------------------
    wires = [("GND", 9), ("VCC", 1), ("SCL", 5), ("SDA", 3)]
    for name, pin in wires:
        x0, y0_, col = pin_xy[name]
        x1, y1 = pi_xy[pin]
        mid = (x0 + x1) / 2
        pts = bezier((x0 + 9, y0_), (mid, y0_), (mid, y1), (x1, y1))
        pts = [(px * S, py * S) for px, py in pts]
        d.line(pts, fill=col, width=7 * S, joint="curve")
        for px, py in (pts[0], pts[-1]):
            d.ellipse((px - 3.5 * S, py - 3.5 * S, px + 3.5 * S, py + 3.5 * S), fill=col)

    T(W_ // 2, 535, "Pin order differs between OLED modules: follow the labels printed on yours.",
      14, False, (90, 90, 90), "ma")
    img = img.resize((W_, H_), Image.LANCZOS)
    path = os.path.join(OUT, "wiring.png")
    img.save(path, optimize=True)
    print(f"[+] wiring.png ({os.path.getsize(path) // 1024} KB)")


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    os.makedirs(OUT, exist_ok=True)
    if what in ("all", "screens"):
        make_screens()
    if what in ("all", "gif"):
        make_gif()
    if what in ("all", "wiring"):
        make_wiring()
