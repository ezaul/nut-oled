"""NUT protocol client, normalization and NUTMonitor, against a fake upsd."""
import time
import unittest

import _paths  # noqa: F401
import nut_client as N
from fake_upsd import FakeUpsd, load_fixture


def wait_for(cond, timeout=8.0, step=0.05):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(step)
    return False


class ParseTests(unittest.TestCase):
    def test_parse_target(self):
        self.assertEqual(N.parse_target(None), (None, "127.0.0.1", 3493))
        self.assertEqual(N.parse_target("nhs"), ("nhs", "127.0.0.1", 3493))
        self.assertEqual(N.parse_target("nhs@localhost"), ("nhs", "localhost", 3493))
        self.assertEqual(N.parse_target("nhs@10.0.0.5:3494"), ("nhs", "10.0.0.5", 3494))
        self.assertEqual(N.parse_target("@pi:3500"), (None, "pi", 3500))

    def test_unquote(self):
        self.assertEqual(N._unquote('"plain"'), "plain")
        self.assertEqual(N._unquote('"say \\"hi\\" \\\\ ok"'), 'say "hi" \\ ok')


class NormalizeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vars = load_fixture()

    def test_real_nhs_ser_values(self):
        d = N.normalize(self.vars, "nhs")
        self.assertEqual(d["model"], "LASER SENOIDAL 2600VA GII")
        self.assertEqual(d["status_raw"], "OL")
        self.assertTrue(d["ol"])
        self.assertFalse(d["ob"] or d["lb"] or d["chrg"])
        self.assertEqual(d["bat_pct"], 100.0)
        self.assertEqual(d["vbat_nom"], 24.0)
        self.assertEqual(d["ah"], 105.0)
        self.assertEqual(d["runtime_s"], 16178.0)
        self.assertEqual((d["load"], d["w"], d["va"]), (20.0, 312.0, 520.0))
        self.assertAlmostEqual(d["pf"], 0.6)
        self.assertEqual((d["firmware"], d["firmware_aux"]), ("11", "13"))
        self.assertEqual(d["driver"], "nhs_ser")

    def test_status_flags(self):
        v = dict(self.vars, **{"ups.status": "OB DISCHRG LB RB"})
        d = N.normalize(v)
        self.assertTrue(d["ob"] and d["dischrg"] and d["lb"] and d["rb"])
        self.assertFalse(d["ol"])

    def test_charging_from_charger_status(self):
        v = dict(self.vars, **{"battery.charger.status": "charging"})
        self.assertTrue(N.normalize(v)["chrg"])

    def test_power_fallback_from_nominal(self):
        v = {"ups.load": "50", "ups.realpower.nominal": "1000", "ups.power.nominal": "1600"}
        d = N.normalize(v)
        self.assertEqual((d["w"], d["va"]), (500.0, 800.0))
        self.assertAlmostEqual(d["pf"], 0.625)

    def test_missing_variables_are_none(self):
        d = N.normalize({})
        for key in ("bat_pct", "vbat", "vin", "vout", "load", "w", "va", "pf",
                    "temp", "runtime_s", "serial", "firmware"):
            self.assertIsNone(d[key], key)
        self.assertEqual(d["model"], "UPS")
        self.assertFalse(d["ob"] or d["ol"])

    def test_garbage_numbers_do_not_raise(self):
        d = N.normalize({"battery.charge": "n/a", "ups.load": ""})
        self.assertIsNone(d["bat_pct"])
        self.assertIsNone(d["load"])


class ClientTests(unittest.TestCase):
    def test_list_ups_and_vars_with_quotes(self):
        vars_ = dict(load_fixture(), **{"ups.model": 'MODEL "2200VA" \\ X'})
        srv = FakeUpsd(variables=vars_)
        self.addCleanup(srv.kill)
        c = N.NUTClient("127.0.0.1", srv.port, timeout=2)
        c.connect()
        self.addCleanup(c.close)
        self.assertEqual(list(c.list_ups()), ["nhs"])
        v = c.list_vars("nhs")
        self.assertEqual(v["ups.model"], 'MODEL "2200VA" \\ X')
        self.assertEqual(v["battery.charge"], "100")

    def test_errors_become_nuterror(self):
        srv = FakeUpsd()
        self.addCleanup(srv.kill)
        c = N.NUTClient("127.0.0.1", srv.port, timeout=2)
        c.connect()
        self.addCleanup(c.close)
        with self.assertRaises(N.NUTError) as cm:
            c.list_vars("nope")
        self.assertEqual(cm.exception.code, "UNKNOWN-UPS")
        srv.stale = True
        with self.assertRaises(N.NUTError) as cm:
            c.list_vars("nhs")
        self.assertEqual(cm.exception.code, "DATA-STALE")


class MonitorTests(unittest.TestCase):
    def start(self, srv, target=None):
        m = N.NUTMonitor(target or f"@127.0.0.1:{srv.port}", interval=0.1, timeout=1.0)
        m.start()
        self.addCleanup(m.stop)
        return m

    def test_ok_stale_and_battery(self):
        srv = FakeUpsd()
        self.addCleanup(srv.kill)
        m = self.start(srv)
        self.assertTrue(wait_for(lambda: m.snapshot()["reason"] is None))
        s = m.snapshot()
        self.assertEqual(s["ups_name"], "nhs")           # auto-discovered
        self.assertEqual(s["data"]["model"], "LASER SENOIDAL 2600VA GII")

        srv.stale = True                                   # driver lost the UPS
        self.assertTrue(wait_for(lambda: m.snapshot()["reason"] == "stale"))
        self.assertIsNone(m.snapshot()["data"])

        srv.stale = False
        srv.vars.update({"ups.status": "OB DISCHRG LB", "battery.charge": "9"})
        self.assertTrue(wait_for(lambda: (m.snapshot()["data"] or {}).get("lb")))
        d = m.snapshot()["data"]
        self.assertTrue(d["ob"] and d["lb"])
        self.assertEqual(d["bat_pct"], 9.0)

    def test_unknown_ups_name(self):
        srv = FakeUpsd()
        self.addCleanup(srv.kill)
        m = self.start(srv, f"ghost@127.0.0.1:{srv.port}")
        self.assertTrue(wait_for(lambda: m.snapshot()["reason"] == "no_ups"))

    def test_upsd_down_and_back(self):
        srv = FakeUpsd()
        port = srv.port
        m = self.start(srv)
        self.assertTrue(wait_for(lambda: m.snapshot()["reason"] is None))
        srv.kill()
        self.assertTrue(wait_for(lambda: m.snapshot()["reason"] == "nut_down"))
        self.assertIsNone(m.snapshot()["data"])
        srv2 = FakeUpsd(port=port)                          # upsd restarted
        self.addCleanup(srv2.kill)
        self.assertTrue(wait_for(lambda: m.snapshot()["reason"] is None, timeout=10))
        self.assertIsNotNone(m.snapshot()["data"])


if __name__ == "__main__":
    unittest.main()
