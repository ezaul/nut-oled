#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
File:        nut_client.py
Version:     1.0.0
Project:     https://github.com/ezaul/nut-oled
Description:
    Minimal, dependency-free client for the NUT (Network UPS Tools) network
    protocol, plus NUTMonitor: a background thread that polls a local `upsd`
    and exposes the latest reading as a normalized dict through snapshot().

    It replaces the direct serial access of nhs_hotplug_usb_nodrive.py: the NUT
    driver (nhs_ser) owns the serial port, and this program is just one more
    client of `upsd`, exactly like `upsc`.

    Only read commands are used (LIST UPS, LIST VAR), so no user/password and
    no changes to upsd.users are needed.

    Run it directly to inspect what your upsd publishes:
        python3 nut_client.py                      # first UPS on 127.0.0.1:3493
        python3 nut_client.py nobreak@localhost    # upsc-style target

Protocol reference: https://networkupstools.org/docs/developer-guide.chunked/net-protocol.html
MIT License - Ezaul Zillmer
================================================================================
"""

import socket
import sys
import threading
import time

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 3493


class NUTError(Exception):
    """upsd answered with 'ERR <CODE> ...' (e.g. DATA-STALE, UNKNOWN-UPS)."""

    def __init__(self, code, line=""):
        super().__init__(line or code)
        self.code = code


def parse_target(target):
    """'name[@host[:port]]' (upsc style) -> (name | None, host, port)."""
    name, host, port = None, DEFAULT_HOST, DEFAULT_PORT
    if not target:
        return name, host, port
    name, _, hostpart = target.partition("@")
    name = name or None
    if hostpart:
        h, _, p = hostpart.partition(":")
        host = h or DEFAULT_HOST
        if p:
            port = int(p)
    return name, host, port


def _unquote(s):
    """'"value with \\"escapes\\""' -> value."""
    s = s.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        s = s[1:-1]
    out, i = [], 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s):
            out.append(s[i + 1])
            i += 2
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


class NUTClient:
    """One TCP connection to upsd (default 127.0.0.1:3493)."""

    def __init__(self, host=DEFAULT_HOST, port=DEFAULT_PORT, timeout=3.0):
        self.host, self.port, self.timeout = host, port, timeout
        self._sock = None
        self._f = None

    # -- connection ----------------------------------------------------------
    def connect(self):
        self.close()
        self._sock = socket.create_connection((self.host, self.port), self.timeout)
        self._sock.settimeout(self.timeout)
        self._f = self._sock.makefile("r", encoding="utf-8", errors="replace", newline="\n")

    def close(self):
        for obj in (self._f, self._sock):
            try:
                if obj:
                    obj.close()
            except Exception:
                pass
        self._f = self._sock = None

    # -- low level -----------------------------------------------------------
    def _send(self, line):
        self._sock.sendall((line + "\n").encode("utf-8"))

    def _readline(self):
        line = self._f.readline()
        if not line:
            raise ConnectionError("upsd closed the connection")
        return line.rstrip("\r\n")

    @staticmethod
    def _check_err(line):
        if line.startswith("ERR"):
            parts = line.split()
            raise NUTError(parts[1] if len(parts) > 1 else "UNKNOWN", line)

    def _list(self, what):
        """Runs 'LIST <what>' and returns the raw rows between BEGIN and END."""
        self._send(f"LIST {what}")
        first = self._readline()
        self._check_err(first)
        if first != f"BEGIN LIST {what}":
            raise NUTError("PROTOCOL", f"unexpected reply: {first!r}")
        rows = []
        while True:
            line = self._readline()
            if line == f"END LIST {what}":
                return rows
            self._check_err(line)
            rows.append(line)

    # -- commands ------------------------------------------------------------
    def list_ups(self):
        """-> {ups_name: description}"""
        out = {}
        for row in self._list("UPS"):
            parts = row.split(" ", 2)             # UPS <name> "<desc>"
            if len(parts) >= 2 and parts[0] == "UPS":
                out[parts[1]] = _unquote(parts[2]) if len(parts) > 2 else ""
        return out

    def list_vars(self, ups):
        """-> {variable: value} (all values are strings)"""
        out = {}
        for row in self._list(f"VAR {ups}"):
            parts = row.split(" ", 3)             # VAR <ups> <name> "<value>"
            if len(parts) == 4 and parts[0] == "VAR":
                out[parts[2]] = _unquote(parts[3])
        return out


# ------------------------------------------------------------------------------
# Normalization: NUT variables -> the flat dict the display uses
# ------------------------------------------------------------------------------
def _num(v, key):
    try:
        return float(v[key])
    except (KeyError, ValueError, TypeError):
        return None


def _first(v, *keys):
    for k in keys:
        if v.get(k):
            return v[k]
    return None


def normalize(v, ups_name=""):
    """Maps NUT variables to a flat dict. Anything the driver does not publish
    is None, and the UI shows '--' for it."""
    status = v.get("ups.status", "").split()
    st = set(status)

    load = _num(v, "ups.load")
    w = _first_num(v, "ups.realpower", "output.realpower")
    va = _first_num(v, "ups.power", "output.power")
    # Fallbacks from the nominal rating, when the driver gives only the load %
    if load is not None:
        if w is None and _num(v, "ups.realpower.nominal"):
            w = _num(v, "ups.realpower.nominal") * load / 100.0
        if va is None and _num(v, "ups.power.nominal"):
            va = _num(v, "ups.power.nominal") * load / 100.0
    pf = (w / va) if (w is not None and va) else None

    return {
        'ups_name': ups_name,
        'status_raw': " ".join(status),
        'ol': 'OL' in st, 'ob': 'OB' in st, 'lb': 'LB' in st, 'hb': 'HB' in st,
        'rb': 'RB' in st,
        # nhs_ser reports charging in battery.charger.status ("resting" / "charging")
        'chrg': 'CHRG' in st or v.get('battery.charger.status', '').lower() == 'charging',
        'dischrg': 'DISCHRG' in st,
        'bypass': 'BYPASS' in st, 'cal': 'CAL' in st, 'off': 'OFF' in st,
        'alarm': 'ALARM' in st, 'over': 'OVER' in st,
        'trim': 'TRIM' in st, 'boost': 'BOOST' in st, 'fsd': 'FSD' in st,

        'bat_pct':   _num(v, 'battery.charge'),
        'vbat':      _num(v, 'battery.voltage'),
        'vbat_nom':  _num(v, 'battery.voltage.nominal'),
        'ibat':      _first_num(v, 'battery.current', 'battery.current.total'),
        'ah':        _num(v, 'battery.capacity'),
        'packs':     _num(v, 'battery.packs'),
        'charger':   v.get('battery.charger.status'),
        'runtime_s': _num(v, 'battery.runtime'),

        'vin':       _num(v, 'input.voltage'),
        'vin_min':   _num(v, 'input.voltage.minimum'),
        'vin_max':   _num(v, 'input.voltage.maximum'),
        'vin_nom':   _num(v, 'input.voltage.nominal'),
        'vout':      _num(v, 'output.voltage'),
        'vout_nom':  _num(v, 'output.voltage.nominal'),

        'load': load, 'w': w, 'va': va, 'pf': pf,
        'efficiency': _num(v, 'ups.efficiency'),
        'temp':      _first_num(v, 'ups.temperature', 'battery.temperature'),

        'mfr':       _first(v, 'ups.mfr', 'device.mfr'),
        'model':     _first(v, 'ups.model', 'device.model') or "UPS",
        'serial':    _first(v, 'ups.serial', 'device.serial'),
        'firmware':  v.get('ups.firmware') or None,
        'firmware_aux': v.get('ups.firmware.aux') or None,   # nhs_ser: hardware revision
        'driver':    v.get('driver.name'),
    }


def _first_num(v, *keys):
    for k in keys:
        n = _num(v, k)
        if n is not None:
            return n
    return None


# ------------------------------------------------------------------------------
# Background monitor
# ------------------------------------------------------------------------------
class NUTMonitor(threading.Thread):
    """Polls upsd and keeps the latest reading for the UI thread.

    snapshot() returns a dict:
        data     : normalize() result, or None when there is nothing to show
        reason   : None | 'nut_down' (upsd unreachable) | 'no_ups' (UPS name not
                   known to upsd) | 'stale' (upsd up, driver has no fresh data)
        detail   : short text with the exact error, for the screen / logs
        ups_name : UPS being read
        host     : 'host:port'
        vars     : raw NUT variables of the last good poll
        age      : seconds since the last good poll (None if never)
    """

    def __init__(self, target=None, interval=1.0, timeout=3.0):
        super().__init__(daemon=True, name="nut-monitor")
        name, self.host, self.port = parse_target(target)
        self.ups_name = name                  # None = first UPS listed by upsd
        self.interval = interval
        self.timeout = timeout
        self._stop_evt = threading.Event()
        self._lock = threading.Lock()
        self._state = {
            'data': None, 'reason': 'nut_down', 'detail': 'starting',
            'ups_name': name or '', 'host': f"{self.host}:{self.port}",
            'vars': {}, 'last_ok': 0.0,
        }

    def snapshot(self):
        with self._lock:
            s = dict(self._state)
        s['age'] = (time.time() - s['last_ok']) if s['last_ok'] else None
        return s

    def stop(self):
        self._stop_evt.set()
        self.join(timeout=self.timeout + 1.0)

    def _set(self, **kw):
        with self._lock:
            self._state.update(kw)

    def run(self):
        client = None
        resolved = self.ups_name
        while not self._stop_evt.is_set():
            wait = self.interval
            try:
                if client is None:
                    client = NUTClient(self.host, self.port, self.timeout)
                    client.connect()
                if resolved is None:
                    names = client.list_ups()
                    if not names:
                        raise NUTError("UNKNOWN-UPS", "upsd lists no UPS")
                    resolved = next(iter(names))
                v = client.list_vars(resolved)
                self._set(data=normalize(v, resolved), reason=None, detail='',
                          ups_name=resolved, vars=v, last_ok=time.time())
            except NUTError as e:
                if e.code in ("DATA-STALE", "DRIVER-NOT-CONNECTED"):
                    reason = 'stale'
                elif e.code == "UNKNOWN-UPS":
                    reason = 'no_ups'
                    if self.ups_name is None:
                        resolved = None       # re-discover on the next poll
                else:
                    reason = 'nut_down'
                self._set(data=None, reason=reason, detail=e.code,
                          ups_name=resolved or self.ups_name or '')
            except (OSError, ConnectionError, ValueError) as e:
                # includes socket.timeout, connection refused/reset
                if client is not None:
                    client.close()
                client = None
                self._set(data=None, reason='nut_down',
                          detail=type(e).__name__)
                wait = max(self.interval, 2.0)       # back off while upsd is away
            self._stop_evt.wait(wait)
        if client is not None:
            client.close()


# ------------------------------------------------------------------------------
# CLI: dump what upsd publishes and what the display will use
# ------------------------------------------------------------------------------
def _dump(target):
    name, host, port = parse_target(target)
    c = NUTClient(host, port)
    try:
        c.connect()
        names = c.list_ups()
        print(f"upsd {host}:{port} - UPS list: {names or 'EMPTY'}")
        if name is None:
            if not names:
                return 1
            name = next(iter(names))
        v = c.list_vars(name)
    except NUTError as e:
        print(f"upsd answered: {e}")
        return 1
    except OSError as e:
        print(f"Cannot reach upsd at {host}:{port}: {e}")
        return 1
    finally:
        c.close()
    print(f"\n=== raw variables of '{name}' ({len(v)}) ===")
    for k in sorted(v):
        print(f"{k}: {v[k]}")
    print("\n=== normalized for the display (None = not published -> shows '--') ===")
    for k, val in normalize(v, name).items():
        print(f"{k:12s} {val!r}")
    return 0


if __name__ == "__main__":
    sys.exit(_dump(sys.argv[1] if len(sys.argv) > 1 else None))
