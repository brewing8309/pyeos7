import unittest
from datetime import datetime, timezone

from pyeos7 import Gecan, protocol as p, read_sensors
from pyeos7.exceptions import AuthError, ChecksumError
from pyeos7.sensors import SENSORS_BY_KEY

from fake_server import FakeGecan


class ClientTests(unittest.TestCase):
    def test_handshake_and_read(self):
        srv = FakeGecan({(23, 3, 0, 0): 880, (23, 3, 0, 2): 13500, (23, 3, 0, 16): 31})
        try:
            with Gecan("127.0.0.1", srv.port, timeout=2) as dev:
                self.assertEqual(dev.version, "libgecan-1.3")
                self.assertEqual(dev.level, 1)
                self.assertEqual(dev.online_nodes(), [23])
                self.assertEqual(dev.node_system_type(23), 20)
                r = read_sensors(dev)
            self.assertEqual(r["combustion_chamber"].value, 88.0)
            self.assertIsNone(r["chimney"].value)
            self.assertEqual(r["battery_voltage"].value, 3.1)
            login = [pl for rpc, pl in srv.received if rpc == p.RPC_LOGIN][0]
            self.assertEqual(len(login), 41)
            self.assertEqual(login[-1], 0)
        finally:
            srv.close()

    def test_login_uses_given_hour(self):
        srv = FakeGecan()
        try:
            dev = Gecan("127.0.0.1", srv.port, timeout=2)
            dev.connect()
            when = datetime(2026, 12, 5, 14, 5, tzinfo=timezone.utc)
            dev.login(when)
            dev.close()
            self.assertEqual(srv.received[-1][1], p.login_payload(p.make_key(when=when)))
        finally:
            srv.close()

    def test_bad_version_rejected(self):
        srv = FakeGecan(version=b"other-2\x00")
        try:
            with self.assertRaises(AuthError):
                with Gecan("127.0.0.1", srv.port, timeout=2):
                    pass
        finally:
            srv.close()

    def test_login_level_zero_rejected(self):
        srv = FakeGecan(level=0)
        try:
            with self.assertRaises(AuthError):
                with Gecan("127.0.0.1", srv.port, timeout=2):
                    pass
        finally:
            srv.close()

    def test_corrupt_response(self):
        srv = FakeGecan(corrupt=True)
        try:
            dev = Gecan("127.0.0.1", srv.port, timeout=2)
            dev.connect()
            with self.assertRaises(ChecksumError):
                dev.get_version()
            dev.close()
        finally:
            srv.close()


class PhaseProbeTests(unittest.TestCase):
    def test_phase_and_probes(self):
        from pyeos7 import read_phase, read_probe_functions
        srv = FakeGecan({(23, 5, 0, 20): 2, (23, 5, 0, 14): 1, (23, 5, 0, 15): 3,
                         (23, 5, 0, 16): 0})
        try:
            with Gecan("127.0.0.1", srv.port, timeout=2) as dev:
                self.assertEqual(read_phase(dev), "stage_1_heating_up")
                self.assertEqual(read_probe_functions(dev),
                                 {"t4": "buffer_bottom", "t6": "buffer_middle", "t7": "unused"})
        finally:
            srv.close()

    def test_unknown_values(self):
        from pyeos7 import phase_from_raw, probe_function_from_raw
        self.assertIsNone(phase_from_raw(99))
        self.assertIsNone(probe_function_from_raw("t4", 3))
        self.assertEqual(probe_function_from_raw("t7", 1), "outdoor")


class StatusTests(unittest.TestCase):
    def test_read_status(self):
        from pyeos7 import read_status
        srv = FakeGecan({(23, 5, 0, 20): 3, (23, 1, 0, 9): 2, (23, 6, 0, 13): 2,
                         (23, 6, 0, 21): 1, (23, 4, 0, 4): 40, (23, 4, 0, 5): 100,
                         (23, 5, 0, 27): 0b101, (23, 5, 0, 22): 1 << 13})
        try:
            with Gecan("127.0.0.1", srv.port, timeout=2) as dev:
                st = read_status(dev)
        finally:
            srv.close()
        self.assertEqual((st.phase, st.system_status, st.wood_type, st.season),
                         ("stage_2_burning", "emergency_program", "hardwood", "summer"))
        self.assertEqual((st.air_flap_k1_setpoint, st.air_flap_k2_setpoint), (40, 100))
        self.assertEqual(st.faults, {"5.0.27": [0, 2]})
        self.assertEqual(st.notices, {"5.0.22": [13]})
        self.assertTrue(st.fault_active and st.notice_active)

    def test_helpers(self):
        from pyeos7 import active_bits, enum_from_raw
        from pyeos7.sensors import SYSTEM_STATUS
        self.assertEqual(active_bits(0x80000001), [0, 31])
        self.assertEqual(enum_from_raw(SYSTEM_STATUS, 3), "sensor_fault")
        self.assertIsNone(enum_from_raw(SYSTEM_STATUS, 6))


class SensorTests(unittest.TestCase):
    def test_negative_temperature(self):
        self.assertEqual(SENSORS_BY_KEY["boiler"].convert(0xFFFFFF9C), -10.0)

    def test_sentinel(self):
        self.assertIsNone(SENSORS_BY_KEY["room"].convert(13500))
        self.assertEqual(SENSORS_BY_KEY["room"].convert(0), 0.0)

    def test_percent(self):
        self.assertEqual(SENSORS_BY_KEY["prozk2"].convert(42), 42.0)


if __name__ == "__main__":
    unittest.main()
