import unittest
from datetime import datetime, timedelta, timezone

from pyeos7 import protocol as p
from pyeos7.exceptions import ChecksumError, ProtocolError


class FrameTests(unittest.TestCase):
    def test_checksum_includes_rpc(self):
        # rpc 0x3B, len 5, payload 23,3,0,0,1 -> 0x3B+5+27 = 0x5B
        self.assertEqual(p.checksum(0x3B, bytes([23, 3, 0, 0, 1])), 0x5B)

    def test_checksum_wraps(self):
        self.assertEqual(p.checksum(0xFF, b"\xff\xff"), (0xFF + 2 + 0x1FE) & 0xFF)

    def test_encode_empty(self):
        self.assertEqual(p.encode_frame(0x00), b"\x00\x00\x00")
        self.assertEqual(p.encode_frame(0x0F), b"\x0f\x00\x0f")

    def test_encode_get_para(self):
        self.assertEqual(p.encode_frame(p.RPC_GET_PARA, p.get_para_payload(23, 3, 0, 0x0102)),
                         bytes([0x3B, 5, 23, 3, 0, 1, 2, (0x3B + 5 + 23 + 3 + 1 + 2) & 0xFF]))

    def test_roundtrip(self):
        payload = bytes(range(40))
        self.assertEqual(p.decode_frame(p.encode_frame(0x05, payload), 0x05), payload)

    def test_decode_bad_checksum(self):
        f = bytearray(p.encode_frame(0x05, b"abc"))
        f[-1] ^= 1
        with self.assertRaises(ChecksumError):
            p.decode_frame(bytes(f))

    def test_decode_rpc_mismatch(self):
        with self.assertRaises(ProtocolError):
            p.decode_frame(p.encode_frame(0x05, b"x"), expected_rpc=0x3B)

    def test_decode_length_mismatch(self):
        with self.assertRaises(ProtocolError):
            p.decode_frame(b"\x05\x02a\x00")

    def test_encode_limits(self):
        with self.assertRaises(ValueError):
            p.encode_frame(0x100)
        with self.assertRaises(ValueError):
            p.encode_frame(0x01, bytes(256))
        with self.assertRaises(ValueError):
            p.get_para_payload(23, 3, 0, 0x10000)


class KeyTests(unittest.TestCase):
    def test_known_key(self):
        # sha1("libgecan-1_66hFy68V_read_L2KjkB3y_2026_12_05_14")
        self.assertEqual(p.make_key(when=datetime(2026, 12, 5, 14, 30)),
                         "7523a868b30ecd88b5c0728039b15583fc544f6a")

    def test_aware_datetime_converted_to_utc(self):
        cet = timezone(timedelta(hours=1))
        self.assertEqual(p.make_key(when=datetime(2026, 12, 5, 15, 0, tzinfo=cet)),
                         p.make_key(when=datetime(2026, 12, 5, 14, 0)))

    def test_hour_changes_key(self):
        self.assertNotEqual(p.make_key(when=datetime(2026, 1, 1, 0)),
                            p.make_key(when=datetime(2026, 1, 1, 1)))

    def test_login_payload(self):
        k = p.make_key(when=datetime(2026, 1, 1))
        self.assertEqual(p.login_payload(k), k.encode() + b"\x00")
        self.assertEqual(len(p.login_payload(k)), 41)


class ValueTests(unittest.TestCase):
    def test_s16(self):
        self.assertEqual(p.s16(0), 0)
        self.assertEqual(p.s16(880), 880)
        self.assertEqual(p.s16(0xFFFF), -1)
        self.assertEqual(p.s16(0xFFFFFF9C), -100)

    def test_u32(self):
        self.assertEqual(p.u32(b"\x00\x00\x34\xbc"), 13500)
        with self.assertRaises(ProtocolError):
            p.u32(b"\x00")


if __name__ == "__main__":
    unittest.main()
