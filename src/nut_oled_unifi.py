#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
File:        nut_oled_unifi.py
Version:     2.1.0
Project:     https://github.com/ezaul/nut-oled
Description:
    Shows the status of a UPS served by a local NUT `upsd` on a 0.96" SSD1306
    128x64 I2C OLED, in the clean "UniFi device screen" style: status LED + title
    header, key/value rows with dotted separators, page dots at the bottom and a
    slide transition. A carousel changes page every 5 seconds.

    The program is only a NUT *client* (like `upsc`): it never touches the serial
    port, so it coexists with the NUT driver (nhs_ser) and with any other client.

    Pages (carousel):
        ALERT    only when on battery / low battery / replace battery (first page)
        UPS      model, battery icon + %, status chip, runtime
        BATTERY  charge bar, voltage, current, bank / runtime
        I/O      input and output voltage, input min-max, output source
        LOAD     semicircle gauge, W / VA / power factor
        DEVICE   serial number, firmware, UPS temperature, NUT target
        SYSTEM   Raspberry Pi: board, LAN IP, SoC temperature, RAM
    Special screens:
        NO NUT   upsd not reachable          (SYSTEM page stays available)
        NO DATA  upsd up, driver has no data (UPS unplugged / driver stale)
        NO UPS   the UPS name is unknown to upsd
        LOW BATT full-screen blinking warning, carousel locked

    Variables the driver does not publish are shown as "--".

    The OLED itself may be missing at start-up or be unplugged later: that is a
    normal state, not an error. It is logged once, retried quietly every few
    seconds and logged again only when the display comes back. Exit codes:
    78 = luma.oled not installed, 2 = bad command line (the service does not
    restart on those two).

Wiring (I2C bus 1):
    VCC -> pin 1 (3.3V)   GND -> pin 9   SDA -> pin 3 (GPIO2)   SCL -> pin 5 (GPIO3)

Usage:
    python3 nut_oled_unifi.py                       # first UPS of 127.0.0.1:3493
    python3 nut_oled_unifi.py --ups nobreak@localhost
    python3 nut_oled_unifi.py --demo battery        # normal|battery|lowbat|stale|nutdown|noups
    python3 nut_oled_unifi.py --preview out         # PNGs of every page, no hardware
    python3 nut_client.py                           # dump what upsd publishes

MIT License - Ezaul Zillmer
================================================================================
"""

import argparse
import functools
import math
import os
import signal
import sys
import time
from datetime import datetime
from types import SimpleNamespace

from PIL import Image, ImageDraw, ImageFont

import nut_client
import pi_info

__version__ = "2.1.0"

# ------------------------------------------------------------------------------
# Configuration
# ------------------------------------------------------------------------------
W, H = 128, 64
HEADER_H = 13            # header height (line drawn at y = 12)
FOOTER_H = 6             # page dots live here
CY = HEADER_H + 1        # content top
CH = H - CY - FOOTER_H   # content height (44)

PAGE_SECONDS = 5.0       # carousel interval
TICK = 0.25              # UI refresh period (s); frames identical to the last are not sent
I2C_PORT = 1
I2C_ADDR = 0x3C          # some modules use 0x3D - check with: i2cdetect -y 1
CONTRAST = 170           # 0-255. Lower it to extend OLED life.
ROTATE = 0               # 0 normal, 2 = 180 degrees
OLED_RETRY_S = 5.0       # seconds between attempts while the OLED is missing
SHOW_SYSTEM_PAGE = True  # Raspberry Pi page in the carousel

LM, RM = 4, 4            # left / right margins inside pages

FONT_DIRS = (
    "/usr/share/fonts/truetype/dejavu",
    "/usr/share/fonts/dejavu",
    "/usr/share/fonts/TTF",
)


# ------------------------------------------------------------------------------
# Fonts and text helpers
# ------------------------------------------------------------------------------
@functools.lru_cache(maxsize=None)
def font(size, bold=False, mono=False):
    # DejaVu below 9 px gets deformed by 1-bit hinting (e.g. 'Y' looks like 'J'),
    # so 9 px is the smallest size used on the 128x64 panel.
    size = max(9, size)
    name = "DejaVuSansMono" if mono else "DejaVuSans"
    name += "-Bold.ttf" if bold else ".ttf"
    for d in FONT_DIRS:
        p = os.path.join(d, name)
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def text_w(f, s):
    return f.getlength(s)


def ellipsize(f, s, maxw):
    if text_w(f, s) <= maxw:
        return s
    while s and text_w(f, s + "…") > maxw:
        s = s[:-1]
    return s + "…"


def marquee(img, x, y, maxw, text, f, page_t):
    """Static text if it fits, otherwise a slow horizontal scroll."""
    d = ImageDraw.Draw(img)
    tw = int(text_w(f, text))
    if tw <= maxw:
        d.text((x, y), text, font=f, fill=1)
        return
    gap = 24
    strip = Image.new("1", (tw * 2 + gap + maxw, f.size + 6), 0)
    sd = ImageDraw.Draw(strip)
    sd.text((0, 0), text, font=f, fill=1)
    sd.text((tw + gap, 0), text, font=f, fill=1)
    off = int(max(0.0, page_t - 1.2) * 18) % (tw + gap)
    img.paste(strip.crop((off, 0, off + maxw, strip.height)), (x, y))


# ------------------------------------------------------------------------------
# Drawing primitives (all "1"-bit: 1 = lit pixel)
# ------------------------------------------------------------------------------
def new_content():
    img = Image.new("1", (W, CH), 0)
    return img, ImageDraw.Draw(img)


def dotted_hline(d, y, x0=LM, x1=W - RM):
    for x in range(x0, x1, 3):
        d.point((x, y), fill=1)


def dotted_vline(d, x, y0, y1):
    for y in range(y0, y1, 3):
        d.point((x, y), fill=1)


def kv(d, y, label, value, vfont=None, sep=True, img=None, page_t=0.0):
    """UniFi-style row: small label on the left, bold value on the right.
    A value too wide for the row scrolls (needs img, the image behind d)."""
    vfont = vfont or font(9, bold=True)
    lf = font(9)
    d.text((LM, y), label, font=lf, fill=1)
    avail = W - LM - RM - int(text_w(lf, label)) - 6
    if img is not None and text_w(vfont, value) > avail:
        marquee(img, W - RM - avail, y, avail, value, vfont, page_t)
    else:
        d.text((W - RM, y), value, font=vfont, fill=1, anchor="ra")
    if sep:
        dotted_hline(d, y + 11)


def progress(d, x, y, w, h, pct):
    d.rounded_rectangle((x, y, x + w - 1, y + h - 1), radius=h // 2, outline=1)
    fw = int(round((w - 4) * max(0.0, min(100.0, pct)) / 100.0))
    if fw > 0:
        d.rounded_rectangle((x + 2, y + 2, x + 1 + fw, y + h - 3),
                            radius=max(0, h // 2 - 2), fill=1)


def battery_icon(d, x, y, w, h, pct):
    d.rounded_rectangle((x, y, x + w - 5, y + h - 1), radius=3, outline=1, width=2)
    d.rectangle((x + w - 4, y + h // 2 - 3, x + w - 1, y + h // 2 + 3), fill=1)
    inner = w - 5 - 6
    fw = int(round(inner * max(0.0, min(100.0, pct)) / 100.0))
    if fw > 0:
        d.rectangle((x + 3, y + 3, x + 2 + fw, y + h - 4), fill=1)


def bolt(d, x, y, s=1, fill=1):
    pts = [(4, 0), (0, 7), (3, 7), (2, 12), (7, 4), (4, 4), (6, 0)]
    d.polygon([(x + px * s, y + py * s) for px, py in pts], fill=fill)


def gauge(d, cx, cy, r, pct, thick=6):
    """Top semicircle, 180°..360° in PIL angles, filled up to pct."""
    pct = max(0.0, min(100.0, pct))
    outer = (cx - r, cy - r, cx + r, cy + r)
    ri = r - thick
    inner = (cx - ri, cy - ri, cx + ri, cy + ri)
    d.arc(outer, 180, 360, fill=1, width=1)
    d.arc(inner, 180, 360, fill=1, width=1)
    d.line((cx - r, cy, cx - ri, cy), fill=1)
    d.line((cx + ri, cy, cx + r, cy), fill=1)
    if pct > 0:
        d.arc(outer, 180, 180 + 1.8 * pct, fill=1, width=thick)
    # tick marks at 0/25/50/75/100 %
    for t in (0, 25, 50, 75, 100):
        a = math.radians(180 + 1.8 * t)
        x0, y0 = cx + (r + 1) * math.cos(a), cy + (r + 1) * math.sin(a)
        x1, y1 = cx + (r + 3) * math.cos(a), cy + (r + 3) * math.sin(a)
        d.line((x0, y0, x1, y1), fill=1)


def warning_triangle(d, x, y, size, filled):
    pts = [(x + size // 2, y), (x + size, y + size - 4), (x, y + size - 4)]
    if filled:
        d.polygon(pts, fill=1)
        ink = 0
    else:
        d.polygon(pts, outline=1)
        d.polygon([(x + size // 2, y + 2), (x + size - 2, y + size - 5),
                   (x + 2, y + size - 5)], outline=1)
        ink = 1
    cx = x + size // 2
    d.line((cx, y + 9, cx, y + size - 12), fill=ink, width=2)
    d.rectangle((cx - 1, y + size - 9, cx, y + size - 8), fill=ink)


def usb_plug(d, x, y):
    d.line((x, y + 12, x + 9, y + 12), fill=1, width=2)
    d.rounded_rectangle((x + 9, y + 4, x + 33, y + 20), radius=2, outline=1, width=2)
    d.rectangle((x + 16, y + 9, x + 19, y + 12), fill=1)
    d.rectangle((x + 24, y + 9, x + 27, y + 12), fill=1)


# ------------------------------------------------------------------------------
# Formatting helpers (None = variable not published by the driver -> "--")
# ------------------------------------------------------------------------------
def fmt(v, spec=".0f", unit=""):
    return "--" if v is None else f"{v:{spec}}{unit}"


def fmt_runtime(s):
    if s is None or s <= 0:
        return "--:--:--"
    s = int(s)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


# ------------------------------------------------------------------------------
# Pages: each returns a (W x CH) image
# ------------------------------------------------------------------------------
def status_text(d):
    if d['ob']:
        return "BATTERY"
    if d['off']:
        return "OFF"
    if d['bypass']:
        return "BYPASS"
    if d['chrg']:
        return "CHARGING"
    return "ONLINE"


def page_overview(ctx):
    img, d = new_content()
    u = ctx.ups['data']
    pct = u['bat_pct']
    marquee(img, LM, 0, W - LM - RM, u['model'], font(9), ctx.page_t)

    battery_icon(d, LM, 12, 44, 19, pct or 0)
    d.text((W - RM, 8), fmt(pct, ".0f", "%"), font=font(22, bold=True),
           fill=1, anchor="ra")

    chip = status_text(u)
    f = font(8, bold=True)
    cw = int(text_w(f, chip)) + 12
    d.rounded_rectangle((LM, 33, LM + cw, 43), radius=3, fill=1)
    d.text((LM + 6, 34), chip, font=f, fill=0)
    d.text((W - RM, 33), fmt_runtime(u['runtime_s']), font=font(10, bold=True, mono=True),
           fill=1, anchor="ra")
    return img


def page_battery(ctx):
    img, d = new_content()
    u = ctx.ups['data']
    d.text((LM, 0), "Charge", font=font(9), fill=1)
    progress(d, 50, 2, 44, 7, u['bat_pct'] or 0)
    d.text((W - RM, 0), fmt(u['bat_pct'], ".0f", "%"), font=font(9, bold=True),
           fill=1, anchor="ra")
    dotted_hline(d, 11)
    kv(d, 11, "Voltage", fmt(u['vbat'], ".2f", " V"), img=img, page_t=ctx.page_t)
    kv(d, 22, "Discharge" if u['ob'] else "Current", fmt(u['ibat'], ".2f", " A"),
       img=img, page_t=ctx.page_t)
    if u['vbat_nom'] or u['ah']:
        bank = " ".join(x for x in (fmt(u['vbat_nom'], ".0f", "V") if u['vbat_nom'] else "",
                                    fmt(u['ah'], ".0f", "Ah") if u['ah'] else "") if x)
        kv(d, 33, "Bank", bank, sep=False, img=img, page_t=ctx.page_t)
    else:
        kv(d, 33, "Runtime", fmt_runtime(u['runtime_s']), sep=False)
    return img


def page_io(ctx):
    img, d = new_content()
    u = ctx.ups['data']
    dotted_vline(d, W // 2, 0, CH - 1)
    big, small = font(18, bold=True), font(9)
    for x0, label, volt in ((LM, "INPUT", u['vin']), (W // 2 + LM, "OUTPUT", u['vout'])):
        d.text((x0, 0), label, font=small, fill=1)
        d.text((x0, 9), fmt(volt, ".1f"), font=big, fill=1)
    if u['vin_min'] and u['vin_max']:         # min 0.00 = "not seen yet"
        rng = f"{u['vin_min']:.0f}-{u['vin_max']:.0f} V"
    elif u['vin_nom']:
        rng = f"nom {u['vin_nom']:.0f} V"
    else:
        rng = "VAC"
    d.text((LM, 32), rng, font=small, fill=1)
    src = "INVERTER" if u['ob'] else ("BYPASS" if u['bypass'] else
                                      "BOOST" if u['boost'] else "TRIM" if u['trim'] else "MAINS")
    d.text((W // 2 + LM, 32), src, font=font(9, bold=True), fill=1)
    return img


def page_load(ctx):
    img, d = new_content()
    u = ctx.ups['data']
    load = u['load']
    cx, cy, r = 34, 31, 28
    gauge(d, cx, cy, r, min(load or 0.0, 100.0))
    d.text((cx, cy - 2), fmt(load, ".0f", "%"), font=font(13, bold=True), fill=1, anchor="ms")
    d.text((cx, CH - 1), "LOAD", font=font(9), fill=1, anchor="ms")

    x = 76
    d.text((x, 0), fmt(u['w'], ".0f"), font=font(17, bold=True), fill=1)
    d.text((W - RM, 8), "W", font=font(9, bold=True), fill=1, anchor="ra")
    dotted_hline(d, 22, x, W - RM)
    d.text((x, 24), fmt(u['va'], ".0f", " VA"), font=font(9), fill=1)
    d.text((x, 33), "PF " + fmt(u['pf'], ".2f"), font=font(9), fill=1)
    if load is not None and load > 100 and ctx.blink:
        d.rectangle((x - 3, 0, W - RM + 1, 21), outline=1)
    return img


def page_device(ctx):
    img, d = new_content()
    u, s = ctx.ups['data'], ctx.ups
    kv(d, 0, "S/N", u['serial'] or "--", img=img, page_t=ctx.page_t)
    fw = f"SW {u['firmware']}" if u['firmware'] else "--"
    if u['firmware'] and u['firmware_aux']:
        fw += f"  HW {u['firmware_aux']}"
    kv(d, 11, "Firmware", fw, img=img, page_t=ctx.page_t)
    kv(d, 22, "UPS temp", fmt(u['temp'], ".1f", " °C"), img=img, page_t=ctx.page_t)
    kv(d, 33, "NUT", f"{s['ups_name']}@{s['host']}", sep=False, img=img, page_t=ctx.page_t)
    return img


def short_board(name):
    return name.title().replace("Raspberry Pi", "Pi").replace(" Plus", "+")


def page_system(ctx):
    img, d = new_content()
    pi = ctx.pi
    marquee(img, LM, 0, W - LM - RM, short_board(pi['board']), font(9, bold=True), ctx.page_t)
    dotted_hline(d, 11)
    eth = pi['eth']
    kv(d, 11, "LAN", eth['ip'] if eth['online'] else "OFFLINE")
    t = pi['temp']
    kv(d, 22, "SoC temp", "--.-°C" if t is None else f"{t:.1f} °C")
    ram = pi['ram']
    pct = ram[2] if ram else 0.0
    d.text((LM, 33), "RAM", font=font(9), fill=1)
    progress(d, 38, 35, 56, 7, pct)
    d.text((W - RM, 33), f"{pct:.0f}%" if ram else "--%", font=font(9, bold=True),
           fill=1, anchor="ra")
    return img


def page_alert(ctx):
    img, d = new_content()
    u = ctx.ups['data']
    warning_triangle(d, 4, 2, 36, filled=ctx.blink)
    title = ("ON BATTERY" if u['ob'] else "LOW BATTERY" if u['lb'] else "REPLACE BATT")
    d.text((46, 1), title, font=font(11, bold=True), fill=1)
    d.text((46, 16), fmt_runtime(u['runtime_s']), font=font(14, bold=True, mono=True), fill=1)
    d.text((46, 34), fmt(u['bat_pct'], ".0f", "%"), font=font(8, bold=True), fill=1)
    progress(d, 76, 35, 48, 7, u['bat_pct'] or 0)
    return img


# reason -> (big text, line 1, line 2 builder)
WAIT_TEXT = {
    'nut_down': ("NO NUT",  "upsd offline", lambda s: s['host']),
    'stale':    ("NO DATA", "UPS not responding", lambda s: "check USB / driver"),
    'no_ups':   ("NO UPS",  "unknown to upsd", lambda s: s['ups_name'] or "-"),
}


def page_waiting(ctx):
    img, d = new_content()
    s = ctx.ups
    big, l1, l2 = WAIT_TEXT.get(s['reason'], WAIT_TEXT['stale'])
    usb_plug(d, 4, 8)
    d.text((46, 2), big, font=font(13, bold=True), fill=1)
    marquee(img, 46, 21, W - 46 - RM, l1, font(9), ctx.page_t)
    marquee(img, 46, 32, W - 46 - RM, l2(s), font(9), ctx.page_t)
    return img


def page_lowbat(ctx):
    """Full-screen (128x64) blinking warning; returns the whole frame."""
    u = ctx.ups['data']
    inv = ctx.blink
    img = Image.new("1", (W, H), 1 if inv else 0)
    d = ImageDraw.Draw(img)
    ink = 0 if inv else 1
    d.text((W // 2, 6), "BATTERY LOW", font=font(15, bold=True), fill=ink, anchor="ma")
    d.line((8, 27, W - 8, 27), fill=ink)
    d.text((W // 2, 32), "Shutdown imminent", font=font(9), fill=ink, anchor="ma")
    d.text((W // 2, 46), fmt_runtime(u['runtime_s']), font=font(13, bold=True, mono=True),
           fill=ink, anchor="ma")
    return img


# key -> (header title, renderer, fullscreen)
PAGES = {
    'alert':    ("ALERT",         page_alert,    False),
    'overview': ("UPS",           page_overview, False),
    'battery':  ("BATTERY",       page_battery,  False),
    'io':       ("INPUT/OUTPUT",  page_io,       False),
    'load':     ("LOAD",          page_load,     False),
    'device':   ("DEVICE",        page_device,   False),
    'system':   ("RASPBERRY PI",  page_system,   False),
    'waiting':  ("NUT UPS",       page_waiting,  False),
    'lowbat':   ("",              page_lowbat,   True),
}


def is_alert(u):
    return bool(u) and (u['ob'] or u['lb'] or u['rb'])


def build_pages(ups, show_system):
    u = ups['data']
    if u is None:
        keys = ['waiting']
    elif u['ob'] and u['lb']:
        return ['lowbat']                      # locked on the warning
    else:
        keys = ['alert'] if is_alert(u) else []
        keys += ['overview', 'battery', 'io', 'load', 'device']
    if show_system:
        keys.append('system')
    return keys


def header_state(ups):
    u = ups['data']
    if u is None:
        return 'off'
    return 'alert' if (is_alert(u) or u['alarm']) else 'ok'


# ------------------------------------------------------------------------------
# Frame composition (header + content + page dots) and slide transition
# ------------------------------------------------------------------------------
def compose(content, title, idx, count, state, ctx):
    img = Image.new("1", (W, H), 0)
    d = ImageDraw.Draw(img)

    # status LED: solid = ok, blinking = alert, ring = no UPS
    if state == 'ok' or (state == 'alert' and ctx.blink):
        d.ellipse((LM, 3, LM + 6, 9), fill=1)
    else:
        d.ellipse((LM, 3, LM + 6, 9), outline=1)
    d.text((LM + 11, 1), title, font=font(9, bold=True), fill=1)
    d.text((W - 3, 1), ctx.now.strftime("%H:%M"), font=font(9), fill=1, anchor="ra")
    d.line((0, HEADER_H - 1, W, HEADER_H - 1), fill=1)

    img.paste(content, (0, CY))

    # page dots
    if count > 1:
        step = 8
        x0 = (W - step * (count - 1)) // 2
        for i in range(count):
            x = x0 + i * step
            if i == idx:
                d.rounded_rectangle((x - 3, H - 4, x + 3, H - 2), radius=1, fill=1)
            else:
                d.rectangle((x, H - 3, x + 1, H - 2), fill=1)
    return img


def render_page(key, ctx, keys):
    title, fn, full = PAGES[key]
    out = fn(ctx)
    if full:
        return out
    return compose(out, title, keys.index(key), len(keys), header_state(ctx.ups), ctx)


def slide_frames(old_key, new_key, ctx, keys, steps=6):
    """Slide the content area left; header/dots swap at the midpoint."""
    old_c = PAGES[old_key][1](ctx)
    new_ctx = SimpleNamespace(**{**ctx.__dict__, 'page_t': 0.0})
    new_c = PAGES[new_key][1](new_ctx)
    for i in range(1, steps + 1):
        p = 1 - (1 - i / steps) ** 2          # ease-out
        off = int(W * p)
        c = Image.new("1", (W, CH), 0)
        c.paste(old_c, (-off, 0))
        c.paste(new_c, (W - off, 0))
        key = new_key if p >= 0.5 else old_key
        yield compose(c, PAGES[key][0], keys.index(key) if key in keys else 0,
                      len(keys), header_state(ctx.ups), ctx)


def splash():
    img = Image.new("1", (W, H), 0)
    d = ImageDraw.Draw(img)
    d.text((W // 2, 12), "NHS", font=font(26, bold=True), fill=1, anchor="ma")
    d.text((W // 2, 44), "UPS Monitor", font=font(10), fill=1, anchor="ma")
    return img


# ------------------------------------------------------------------------------
# Demo data (no UPS / no upsd needed)
# ------------------------------------------------------------------------------
DEMO_SCENARIOS = ["normal", "battery", "lowbat", "stale", "nutdown", "noups"]


def demo_ups(scenario):
    snap = {'data': None, 'reason': None, 'detail': '', 'ups_name': 'nhs',
            'host': '127.0.0.1:3493', 'vars': {}, 'age': 0.3}
    if scenario in ("stale", "nutdown", "noups"):
        snap['reason'] = {'stale': 'stale', 'nutdown': 'nut_down', 'noups': 'no_ups'}[scenario]
        return snap
    on_bat = scenario in ("battery", "lowbat")
    v = {
        "ups.mfr": "NHS Sistemas Eletronicos LTDA",
        "ups.model": "LASER SENOIDAL 2600VA GII",
        "ups.serial": "NHS0000000000001", "ups.firmware": "11", "ups.firmware.aux": "13",
        "battery.voltage.nominal": "24.00", "battery.capacity": "105", "battery.packs": "2",
        "driver.name": "nhs_ser",
        "ups.status": ("OB DISCHRG" + (" LB" if scenario == "lowbat" else "")) if on_bat else "OL",
        "battery.charge": {"normal": "100", "battery": "75", "lowbat": "9"}[scenario],
        "battery.voltage": "25.2" if on_bat else "27.2",
        "battery.runtime": {"normal": "16178", "battery": "7980", "lowbat": "484"}[scenario],
        "input.voltage": "0.0" if on_bat else "126.0",
        "input.voltage.minimum": "0.00", "input.voltage.maximum": "126.00",
        "input.voltage.nominal": "120", "output.voltage": "125.0", "ups.load": "20",
        "ups.realpower": "312", "ups.power": "520", "ups.temperature": "36.0",
    }
    if on_bat:
        v["battery.current"] = "13.1"
    else:
        v["battery.current"] = "0.00"
        v["battery.charger.status"] = "resting"
    snap['data'] = nut_client.normalize(v, 'nhs')
    snap['vars'] = v
    return snap


def demo_pi():
    return {'board': 'RASPBERRY PI 3 MODEL B PLUS REV 1.3', 'temp': 48.3,
            'ram': (312.0, 926.0, 33.7),
            'eth': {'online': True, 'ip': '192.168.1.20', 'speed': '100 Mbps', 'iface': 'eth0'},
            'current_ma': 560.0}


# ------------------------------------------------------------------------------
# OLED driver (luma.oled) and preview export
# ------------------------------------------------------------------------------
class OLED:
    def __init__(self, port, address, rotate, contrast):
        self.args = (port, address, rotate, contrast)
        self.dev = None
        self.connect()

    def connect(self):
        from luma.core.interface.serial import i2c
        from luma.oled.device import ssd1306
        port, address, rotate, contrast = self.args
        self.dev = ssd1306(i2c(port=port, address=address), width=W, height=H, rotate=rotate)
        self.dev.contrast(contrast)

    def show(self, img):
        self.dev.display(img)

    def close(self):
        try:
            self.dev.cleanup()
        except Exception:
            pass


def to_png(img, scale=4):
    """1-bit frame -> RGB image tinted like a white/blue OLED."""
    rgb = Image.new("RGB", img.size, (4, 6, 10))
    rgb.paste(Image.new("RGB", img.size, (205, 228, 255)), mask=img)
    return rgb.resize((img.width * scale, img.height * scale), Image.NEAREST)


def make_ctx(ups, pi, page_t=3.0, t=None):
    t = time.time() if t is None else t
    return SimpleNamespace(ups=ups, pi=pi, now=datetime.now(), blink=int(t * 2) % 2 == 0,
                           page_t=page_t, t=t)


def export_previews(outdir, scenarios, show_system):
    os.makedirs(outdir, exist_ok=True)
    pi = demo_pi()
    for sc in scenarios:
        ups = demo_ups(sc)
        ctx = make_ctx(ups, pi, page_t=0.0, t=0.0)   # blink = ON, text not scrolled
        keys = build_pages(ups, show_system)
        frames = [render_page(k, ctx, keys) for k in keys]
        for k, fr in zip(keys, frames):
            to_png(fr).save(os.path.join(outdir, f"{sc}_{k}.png"))
        # contact sheet: 2 columns
        s, pad = 3, 10
        cols = 2
        rows = (len(frames) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * (W * s + pad) + pad, rows * (H * s + pad) + pad), (28, 30, 36))
        for i, fr in enumerate(frames):
            sheet.paste(to_png(fr, s), (pad + (i % cols) * (W * s + pad),
                                        pad + (i // cols) * (H * s + pad)))
        sheet.save(os.path.join(outdir, f"sheet_{sc}.png"))
    print(f"[+] previews written to {outdir}/")


# ------------------------------------------------------------------------------
# OLED link: waits quietly for the display and reconnects if it disappears
# ------------------------------------------------------------------------------
def log(msg):
    print(f"[nut-oled] {msg}", file=sys.stderr, flush=True)


class OLEDLink:
    """Owns the OLED connection.

    A missing or unplugged display is a normal state: it is reported once,
    retried every `retry` seconds without logging, and reported again only when
    it comes back (or disappears again). A single failed write is handled by
    re-initialising the controller immediately, without any message.
    """

    def __init__(self, port, address, rotate, contrast, retry):
        self.cfg = (port, address, rotate, contrast)
        self.port, self.address, self.retry = port, address, max(0.5, retry)
        self.oled = None
        self.fresh = False            # True right after a (re)connection: redraw everything
        self._next_try = 0.0
        self._silent = False          # "down" already logged, stay quiet until it changes

    @property
    def up(self):
        return self.oled is not None

    def ensure(self, now):
        """True if the display is usable. Retries (quietly) at most every `retry` s."""
        if self.oled is not None:
            return True
        if now < self._next_try:
            return False
        try:
            self.oled = OLED(*self.cfg)
        except ImportError:
            raise
        except Exception as e:
            self._next_try = now + self.retry
            if not self._silent:
                self._silent = True
                log(f"OLED not available on I2C bus {self.port}, address 0x{self.address:02X} "
                    f"({e}). Waiting for it, retrying every {self.retry:g} s. "
                    f"Check the wiring and: i2cdetect -y {self.port}")
            return False
        self.fresh = True
        self._silent = False
        log(f"OLED connected (I2C bus {self.port}, address 0x{self.address:02X})")
        return True

    def show(self, img, now):
        """Sends a frame. False if the display is (now) unavailable."""
        if self.oled is None:
            return False
        try:
            self.oled.show(img)
            return True
        except Exception:
            try:                                  # transient glitch: re-init and retry once
                self.oled.connect()
                self.oled.show(img)
                return True
            except Exception as e:
                self._lost(e, now)
                return False

    def _lost(self, err, now):
        try:
            self.oled.close()
        except Exception:
            pass
        self.oled = None
        self._next_try = now + self.retry
        if not self._silent:
            self._silent = True
            log(f"OLED lost ({err}). Waiting for it to come back, retrying every {self.retry:g} s")

    def close(self):
        if self.oled is None:
            return
        try:
            self.oled.show(Image.new("1", (W, H), 0))      # leave the panel blank
        except Exception:
            pass
        self.oled.close()


# ------------------------------------------------------------------------------
# Main loop
# ------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="NUT UPS on SSD1306 OLED (UniFi style)")
    ap.add_argument("--ups", metavar="NAME[@HOST[:PORT]]",
                    help="NUT target, upsc style (default: first UPS of 127.0.0.1:3493)")
    ap.add_argument("--demo", choices=DEMO_SCENARIOS, help="fake data instead of upsd")
    ap.add_argument("--preview", metavar="DIR",
                    help="write PNGs of all pages for every demo scenario and exit")
    ap.add_argument("--interval", type=float, default=PAGE_SECONDS, help="seconds per page")
    ap.add_argument("--port", type=int, default=I2C_PORT, help="I2C bus number")
    ap.add_argument("--address", type=lambda x: int(x, 0), default=I2C_ADDR,
                    help="I2C address (0x3C or 0x3D)")
    ap.add_argument("--rotate", type=int, choices=[0, 2], default=ROTATE)
    ap.add_argument("--contrast", type=int, default=CONTRAST)
    ap.add_argument("--retry", type=float, default=OLED_RETRY_S,
                    help="seconds between attempts while the OLED is missing")
    ap.add_argument("--no-system", action="store_true", help="hide the Raspberry Pi page")
    ap.add_argument("--version", action="version", version=f"nut_oled_unifi {__version__}")
    args = ap.parse_args()
    show_system = SHOW_SYSTEM_PAGE and not args.no_system

    if args.preview:
        export_previews(args.preview, DEMO_SCENARIOS, show_system)
        return 0

    def _term(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, _term)

    link = OLEDLink(args.port, args.address, args.rotate, args.contrast, args.retry)
    monitor = None
    rc = 0
    last_bytes = None

    def push(img, now):
        """Sends the frame unless it is identical to the last one shown."""
        nonlocal last_bytes
        b = img.tobytes()
        if link.up and b == last_bytes:
            return                                  # nothing changed: skip I2C traffic
        last_bytes = b if link.show(img, now) else None

    try:
        if not args.demo:
            monitor = nut_client.NUTMonitor(args.ups)
            monitor.start()
        pi = demo_pi() if args.demo else pi_info.collect_pi_info()
        pi_t = time.time()

        cur_key, since, was_alert = None, time.time(), False
        while True:
            now_t = time.time()

            # No display (yet / any more): wait quietly, the monitor keeps running
            if not link.ensure(now_t):
                time.sleep(min(1.0, link.retry))
                continue
            if link.fresh:                          # just (re)connected: splash, then redraw
                link.fresh = False
                push(splash(), now_t)
                time.sleep(1.2)
                continue

            ups = demo_ups(args.demo) if args.demo else monitor.snapshot()
            if not args.demo and now_t - pi_t >= 2.0:
                pi, pi_t = pi_info.collect_pi_info(), now_t

            keys = build_pages(ups, show_system)
            alert_now = is_alert(ups['data'])
            ctx = make_ctx(ups, pi, page_t=now_t - since, t=now_t)

            nxt = cur_key
            if cur_key not in keys:
                nxt = keys[0]                       # page vanished / first run
            elif alert_now and not was_alert:
                nxt = 'alert' if 'alert' in keys else keys[0]
            elif now_t - since >= args.interval and len(keys) > 1:
                nxt = keys[(keys.index(cur_key) + 1) % len(keys)]
            was_alert = alert_now

            if nxt != cur_key:
                animate = (cur_key is not None and cur_key in keys
                           and not PAGES[cur_key][2] and not PAGES[nxt][2])
                if animate:
                    for fr in slide_frames(cur_key, nxt, ctx, keys):
                        push(fr, now_t)
                        if not link.up:
                            break
                        time.sleep(0.03)
                cur_key, since = nxt, time.time()
                ctx.page_t = 0.0

            push(render_page(cur_key, ctx, keys), now_t)
            time.sleep(TICK)

    except KeyboardInterrupt:
        pass
    except ImportError as e:
        log(f"Missing Python module: {e}. Reinstall with install.sh "
            f"(or: pip install luma.oled)")
        rc = 78                                     # EX_CONFIG: the service does not retry
    finally:
        if monitor:
            monitor.stop()
        link.close()
    return rc


if __name__ == "__main__":
    sys.exit(main())
