#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pi_info.py - Raspberry Pi system information (board, SoC temperature, RAM, CPU load,
wired LAN). Reads /proc and /sys only, no external commands.

Extracted from nhs_hotplug_usb_nodrive.py v1.2.0. MIT License - Ezaul Zillmer
"""

import os
import socket

ETH_IFACE = 'eth0'

# Raspberry Pi 3 B+ typical supply current (mA): idle and 4 cores at 100% load.
# The Pi has no current sensor, so the power reading is an estimate from CPU load.
PI_IDLE_MA = 459
PI_FULL_MA = 1130

BOARD_FALLBACK = "RASPBERRY PI 3 MODEL B+"

def read_file(path, default=None):
    try:
        with open(path, "r") as f:
            return f.read().strip()
    except Exception:
        return default


def get_board_model():
    """Detects the running board: device tree (ARM), then DMI (x86), then fallback."""
    for path in ("/proc/device-tree/model", "/sys/firmware/devicetree/base/model"):
        raw = read_file(path)
        if raw:
            raw = raw.replace("\x00", "").strip()
            if raw:
                return raw.upper()
    vendor = read_file("/sys/class/dmi/id/sys_vendor", "")
    product = read_file("/sys/class/dmi/id/product_name", "")
    dmi = f"{vendor} {product}".strip()
    if dmi:
        return dmi.upper()
    return BOARD_FALLBACK

def get_cpu_temp():
    """SoC temperature in Celsius (None if unavailable)."""
    raw = read_file("/sys/class/thermal/thermal_zone0/temp")
    try:
        return int(raw) / 1000.0
    except (TypeError, ValueError):
        return None

def get_ram_info():
    """Returns (used_mb, total_mb, used_pct) or None."""
    try:
        info = {}
        with open("/proc/meminfo") as f:
            for line in f:
                key, val = line.split(":", 1)
                info[key] = int(val.split()[0])
        total = info["MemTotal"] / 1024.0
        avail = info.get("MemAvailable", info.get("MemFree", 0)) / 1024.0
        used = total - avail
        return used, total, (used * 100.0 / total) if total > 0 else 0.0
    except Exception:
        return None

_cpu_prev = None

def get_cpu_load():
    """Overall CPU load (%) since the previous call (0.0 on the first call)."""
    global _cpu_prev
    try:
        with open("/proc/stat") as f:
            parts = [int(x) for x in f.readline().split()[1:]]
        idle = parts[3] + (parts[4] if len(parts) > 4 else 0)
        total = sum(parts[:8])
    except Exception:
        return 0.0
    prev, _cpu_prev = _cpu_prev, (idle, total)
    if prev is None:
        return 0.0
    d_total = total - prev[1]
    d_idle = idle - prev[0]
    if d_total <= 0:
        return 0.0
    return max(0.0, min(100.0, (d_total - d_idle) * 100.0 / d_total))

def estimate_pi_current_ma(cpu_load):
    """Estimated Pi supply current (mA), linear between idle and full CPU load."""
    return PI_IDLE_MA + (PI_FULL_MA - PI_IDLE_MA) * cpu_load / 100.0

def get_iface_ip(iface):
    """IPv4 address of an interface without external commands (Linux SIOCGIFADDR)."""
    try:
        import fcntl
        import struct
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            packed = fcntl.ioctl(s.fileno(), 0x8915,
                                 struct.pack("256s", iface[:15].encode()))
            return socket.inet_ntoa(packed[20:24])
        finally:
            s.close()
    except Exception:
        return None

def find_eth_iface():
    """First wired interface (eth*/en*), preferring one with link; falls back to ETH_IFACE."""
    try:
        names = sorted(n for n in os.listdir("/sys/class/net")
                       if n.startswith(("eth", "en")) and os.path.isdir(f"/sys/class/net/{n}/device"))
    except Exception:
        names = []
    for n in names:
        if read_file(f"/sys/class/net/{n}/carrier", "0") == "1":
            return n
    return names[0] if names else ETH_IFACE

def get_eth_info(iface=None):
    iface = iface or find_eth_iface()
    info = {"online": False, "ip": "--", "speed": "-- Mbps", "iface": iface}
    base = f"/sys/class/net/{iface}"
    if not os.path.isdir(base):
        return info
    state = read_file(f"{base}/operstate", "down")
    carrier = read_file(f"{base}/carrier", "0")
    info["online"] = (carrier == "1" and state in ("up", "unknown"))
    ip = get_iface_ip(iface)
    if ip:
        info["ip"] = ip
    if info["online"]:
        try:
            spd = int(read_file(f"{base}/speed", "-1"))
        except ValueError:
            spd = -1
        if spd >= 1000:
            info["speed"] = f"{spd / 1000:g} Gbps"
        elif spd > 0:
            info["speed"] = f"{spd} Mbps"
    return info


def collect_pi_info():
    """One-shot reading of everything the SYSTEM page needs."""
    return {
        'board': get_board_model(),
        'temp': get_cpu_temp(),
        'ram': get_ram_info(),
        'eth': get_eth_info(),
        'current_ma': estimate_pi_current_ma(get_cpu_load()),
    }
