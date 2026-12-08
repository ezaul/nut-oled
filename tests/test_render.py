"""Screens: every page renders for every scenario, including degenerate data."""
import re
import unittest
from datetime import datetime
from types import SimpleNamespace

import _paths  # noqa: F401
import nut_client
import nut_oled_unifi as u

SCENARIOS = u.DEMO_SCENARIOS


def make_ctx(ups, pi=None, page_t=0.0, blink=True):
    return SimpleNamespace(ups=ups, pi=pi or u.demo_pi(), now=datetime(2026, 12, 7, 14, 32),
                           blink=blink, page_t=page_t, t=0.0)


def ups_from(vars_):
    return {"data": nut_client.normalize(vars_, "x"), "reason": None, "detail": "",
            "ups_name": "x", "host": "127.0.0.1:3493", "vars": vars_, "age": 0.0}


class RenderTests(unittest.TestCase):
    def check_frame(self, img, label):
        self.assertEqual(img.size, (u.W, u.H), label)
        self.assertEqual(img.mode, "1", label)
        self.assertTrue(img.getbbox(), f"{label}: blank frame")

    def test_all_pages_all_scenarios(self):
        for sc in SCENARIOS:
            ups = u.demo_ups(sc)
            keys = u.build_pages(ups, show_system=True)
            self.assertTrue(keys, sc)
            ctx = make_ctx(ups)
            for k in keys:
                for blink in (True, False):
                    ctx.blink = blink
                    self.check_frame(u.render_page(k, ctx, keys), f"{sc}/{k}")

    def test_page_selection(self):
        self.assertEqual(u.build_pages(u.demo_ups("normal"), True),
                         ["overview", "battery", "io", "load", "device", "system"])
        self.assertEqual(u.build_pages(u.demo_ups("battery"), True)[0], "alert")
        self.assertEqual(u.build_pages(u.demo_ups("lowbat"), True), ["lowbat"])   # carousel locked
        for sc in ("stale", "nutdown", "noups"):
            self.assertEqual(u.build_pages(u.demo_ups(sc), True), ["waiting", "system"])
        self.assertEqual(u.build_pages(u.demo_ups("normal"), False)[-1], "device")

    def test_header_state(self):
        self.assertEqual(u.header_state(u.demo_ups("normal")), "ok")
        self.assertEqual(u.header_state(u.demo_ups("battery")), "alert")
        self.assertEqual(u.header_state(u.demo_ups("stale")), "off")

    def test_driver_publishing_nothing_still_renders(self):
        """Every value None -> '--', never an exception."""
        ups = ups_from({})
        keys = u.build_pages(ups, True)
        ctx = make_ctx(ups)
        for k in keys:
            self.check_frame(u.render_page(k, ctx, keys), f"empty/{k}")

    def test_extreme_values(self):
        v = {"ups.status": "OB DISCHRG", "battery.charge": "0", "ups.load": "125",
             "battery.runtime": "0", "input.voltage": "999.9", "output.voltage": "0",
             "ups.model": "A VERY LONG MODEL NAME " * 4, "ups.serial": "S" * 60}
        ups = ups_from(v)
        keys = u.build_pages(ups, True)
        ctx = make_ctx(ups, page_t=30.0)             # deep into the marquee scroll
        for k in keys:
            self.check_frame(u.render_page(k, ctx, keys), f"extreme/{k}")

    def test_system_page_degraded(self):
        pi = {"board": "X", "temp": None, "ram": None,
              "eth": {"online": False, "ip": "-", "speed": "-", "iface": "eth0"}, "current_ma": 0}
        ups = u.demo_ups("normal")
        ctx = make_ctx(ups, pi=pi)
        self.check_frame(u.render_page("system", ctx, ["system"]), "system/degraded")

    def test_slide_transition(self):
        ups = u.demo_ups("normal")
        keys = u.build_pages(ups, True)
        frames = list(u.slide_frames("overview", "battery", make_ctx(ups), keys))
        self.assertEqual(len(frames), 6)
        for f in frames:
            self.check_frame(f, "slide")
        self.assertNotEqual(frames[0].tobytes(), frames[-1].tobytes())

    def test_fonts_never_below_9px(self):
        self.assertGreaterEqual(u.font(8).size, 9)
        self.assertGreaterEqual(u.font(1, bold=True).size, 9)

    def test_demo_data_has_no_real_serial(self):
        self.assertEqual(u.demo_ups("normal")["data"]["serial"], "NHS0000000000001")


class VersionTests(unittest.TestCase):
    def test_docstring_matches___version__(self):
        m = re.search(r"^Version:\s*(\S+)", u.__doc__, re.M)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), u.__version__)


if __name__ == "__main__":
    unittest.main()
