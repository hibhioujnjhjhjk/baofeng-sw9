# SPDX-License-Identifier: MIT
# Copyright (c) 2026 deerhunter062109
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import kdh_tool as k  # noqa: E402

RESEARCH = os.path.join(os.path.dirname(__file__), "..", "..", "research", "fw")


def app(n):
    return struct.pack("<LL", 0x20008000, 0x08001101) + bytes((i * 7 + 3) & 0xFF for i in range(n - 8))


class Kdh(unittest.TestCase):
    def test_crc_xmodem(self):
        self.assertEqual(k.crc16(b"123456789"), 0x31C3)

    def test_frame_roundtrip(self):
        f = k.frame(k.CMD_HANDSHAKE, 0, b"BOOTLOADER")
        self.assertEqual(f[:5], bytes([0xAA, 1, 0, 0, 10]))
        self.assertEqual(f[-1], 0xEF)
        self.assertEqual(k.parse_frame(f), (1, 0, b"BOOTLOADER"))
        bad = bytearray(f); bad[6] ^= 1
        with self.assertRaises(ValueError):
            k.parse_frame(bytes(bad))

    def test_crypt_involution_and_plain_blocks(self):
        img = app(10 * 1024 + 300)
        c = k.crypt(img)
        self.assertEqual(len(c), len(img))
        self.assertEqual(k.crypt(c), img)
        self.assertEqual(c[:2048], img[:2048])
        self.assertEqual(c[9 * 1024:], img[9 * 1024:])  # the last two blocks
        self.assertNotEqual(c[4096:5120], img[4096:5120])  # block 4: 4 % 3 == 1

    def test_matches_factory_package(self):
        pkg = os.path.join(RESEARCH, "UV17PRO_6818_V1.18_230115", "UV17PRO_6818_V1.18_230115.kdhx")
        ref = os.path.join(RESEARCH, "uv17pro_v118.bin")
        if not (os.path.exists(pkg) and os.path.exists(ref)):
            self.skipTest("factory package not present (research/ is not tracked)")
        self.assertEqual(k.crypt(open(pkg, "rb").read()), open(ref, "rb").read())

    def test_stream(self):
        img = app(3000)
        steps = k.update_stream(k.container(k.crypt(img)))
        names = [n for n, _ in steps]
        self.assertEqual(names[:5], ["handshake", "update", "enter boot", "bootloader", "region 1 count"])
        self.assertEqual(steps[0][1], b"PROGRAMBFCOLORS\x55")
        self.assertEqual(k.parse_frame(steps[4][1]), (k.CMD_COUNT1, 0, b"\x03"))
        data = [k.parse_frame(b) for n, b in steps if "block" in n]
        self.assertEqual([a for _, a, _ in data], [0, 1, 2])
        self.assertEqual(b"".join(d for _, _, d in data)[:3000], k.crypt(img))
        self.assertEqual(names[-1], "end")
        self.assertNotIn("region 2 count", names)

    def test_check_image(self):
        self.assertEqual(k.check_image(app(4096), 128), [])
        self.assertTrue(k.check_image(b"\0" * 8, 128))
        self.assertTrue(k.check_image(app(125 * 1024), 128))


if __name__ == "__main__":
    unittest.main()
