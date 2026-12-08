"""OLEDLink: the display may be missing at start, unplugged later, or glitch."""
import unittest
from unittest import mock

from PIL import Image

import _paths  # noqa: F401
import nut_oled_unifi as u


class FakeOLED:
    """Stands in for the luma driver. Class attributes steer its behaviour."""
    present = True          # False: constructing it fails (display not on the bus)
    write_errors = 0        # number of display() calls that fail once
    constructed = 0
    frames = 0

    def __init__(self, port, address, rotate, contrast):
        if not FakeOLED.present:
            raise OSError(121, "I2C device not found on address: 0x3C")
        FakeOLED.constructed += 1

    def connect(self):
        if not FakeOLED.present:
            raise OSError(121, "I2C device not found")

    def show(self, img):
        if not FakeOLED.present:
            raise OSError(121, "I2C device not found")
        if FakeOLED.write_errors:
            FakeOLED.write_errors -= 1
            raise OSError(5, "transient glitch")
        FakeOLED.frames += 1

    def close(self):
        pass


class LinkTests(unittest.TestCase):
    def setUp(self):
        FakeOLED.present, FakeOLED.write_errors = True, 0
        FakeOLED.constructed = FakeOLED.frames = 0
        p = mock.patch.object(u, "OLED", FakeOLED)
        p.start()
        self.addCleanup(p.stop)
        self.logs = []
        p2 = mock.patch.object(u, "log", self.logs.append)
        p2.start()
        self.addCleanup(p2.stop)
        self.img = Image.new("1", (u.W, u.H), 1)

    def link(self):
        return u.OLEDLink(1, 0x3C, 0, 170, retry=5.0)

    def test_missing_at_start_logs_once_and_recovers(self):
        FakeOLED.present = False
        link = self.link()
        for t in range(0, 60, 1):                 # 60 s of polling, retry every 5 s
            self.assertFalse(link.ensure(float(t)))
        self.assertEqual(len(self.logs), 1)       # ONE line, not 12
        self.assertIn("not available", self.logs[0])
        FakeOLED.present = True
        self.assertTrue(link.ensure(70.0))
        self.assertTrue(link.fresh)               # caller must redraw everything
        self.assertEqual(len(self.logs), 2)
        self.assertIn("connected", self.logs[-1])

    def test_retry_interval_is_respected(self):
        FakeOLED.present = False
        link = self.link()
        link.ensure(0.0)
        FakeOLED.present = True
        self.assertFalse(link.ensure(2.0))        # too early
        self.assertTrue(link.ensure(5.0))

    def test_single_write_glitch_is_silent(self):
        link = self.link()
        self.assertTrue(link.ensure(0.0))
        self.logs.clear()
        FakeOLED.write_errors = 1
        self.assertTrue(link.show(self.img, 1.0))     # re-init + retry worked
        self.assertEqual(self.logs, [])
        self.assertTrue(link.up)
        self.assertEqual(FakeOLED.constructed, 1)     # connect() re-init, not a new object

    def test_unplugged_while_running(self):
        link = self.link()
        self.assertTrue(link.ensure(0.0))
        self.logs.clear()
        FakeOLED.present = False
        self.assertFalse(link.show(self.img, 1.0))
        self.assertFalse(link.up)
        for t in range(2, 40):                        # keeps trying, quietly
            link.ensure(float(t))
            link.show(self.img, float(t))
        self.assertEqual(len(self.logs), 1)
        self.assertIn("lost", self.logs[0])
        FakeOLED.present = True
        self.assertTrue(link.ensure(50.0))
        self.assertEqual(len(self.logs), 2)
        self.assertIn("connected", self.logs[1])
        self.assertTrue(link.show(self.img, 51.0))

    def test_import_error_propagates(self):
        class NoLuma:
            def __init__(self, *a):
                raise ImportError("No module named 'luma'")
        with mock.patch.object(u, "OLED", NoLuma):
            with self.assertRaises(ImportError):
                self.link().ensure(0.0)


if __name__ == "__main__":
    unittest.main()
