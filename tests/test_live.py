"""Live smoke test. Runs only if PYEOS7_HOST is set, e.g. PYEOS7_HOST=10.10.1.24."""

import os
import unittest

from pyeos7 import EOS7_NODE, Gecan, read_sensors

HOST = os.environ.get("PYEOS7_HOST")


@unittest.skipUnless(HOST, "PYEOS7_HOST not set")
class LiveTests(unittest.TestCase):
    def test_login_and_sensors(self):
        with Gecan(HOST) as dev:  # type: ignore[arg-type]
            self.assertTrue(dev.version.startswith("libgecan-1"))
            self.assertGreaterEqual(dev.level, 1)
            self.assertIn(EOS7_NODE, dev.online_nodes())
            self.assertEqual(dev.node_system_type(EOS7_NODE), 20)
            readings = read_sensors(dev)
        self.assertEqual(len(readings), 10)
        bat = readings["battery_voltage"].value
        self.assertIsNotNone(bat)
        self.assertTrue(0 < bat < 10, bat)


if __name__ == "__main__":
    unittest.main()
