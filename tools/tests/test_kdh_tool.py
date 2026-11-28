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


class FakeRadio:
    """A radio that speaks the protocol, for testing kdh_tool.Radio without hardware."""

    def __init__(self, bad_crc_once=False, error=None):
        self.rx, self.tx, self.flash, self.cmds = b"", b"", b"", []
        self.state = "idle"
        self.bad_crc_once, self.error = bad_crc_once, error

    def write(self, data):
        self.rx += data
        while self.rx:
            if self.state == "idle":
                if not self.rx.startswith(b"PROGRAM"):
                    raise AssertionError("expected PROGRAM")
                if len(self.rx) < 16:
                    return
                assert self.rx[7:15] == b"BFCOLORS"
                self.rx, self.state, self.tx = self.rx[16:], "program", self.tx + bytes([k.ACK])
            elif self.state == "program":
                if len(self.rx) < 6:
                    return
                assert self.rx[:6] == b"UPDATE"
                self.rx, self.state, self.tx = self.rx[6:], "boot", self.tx + bytes([k.ACK])
            else:
                if len(self.rx) < 8:
                    return
                n = struct.unpack(">H", self.rx[3:5])[0]
                if len(self.rx) < 8 + n:
                    return
                cmd, _, data = k.parse_frame(self.rx[:8 + n])
                self.rx = self.rx[8 + n:]
                if self.bad_crc_once:
                    self.bad_crc_once = False
                    self.tx += k.frame(0xE2, 0)
                    continue
                if self.error and cmd == k.CMD_DATA:
                    self.tx += k.frame(self.error, 0)
                    continue
                self.cmds.append(cmd)
                if cmd == k.CMD_DATA:
                    self.flash += data
                self.tx += k.frame(cmd, k.ACK)

    def read(self, n):
        out, self.tx = self.tx[:n], self.tx[n:]
        return out


class Send(unittest.TestCase):
    def test_flashes_every_block(self):
        img = app(2500)
        r = FakeRadio()
        k.Radio(r, log=lambda *a, **kw: None).update(k.container(k.crypt(img)))
        self.assertEqual(r.cmds, [k.CMD_ENTER_BOOT, k.CMD_HANDSHAKE, k.CMD_COUNT1,
                                  k.CMD_DATA, k.CMD_DATA, k.CMD_DATA, k.CMD_END])
        self.assertEqual(r.flash[:2500], k.crypt(img))
        self.assertEqual(r.flash[2500:], b"\xff" * (3 * 1024 - 2500))

    def test_retries_on_checksum_complaint(self):
        r = FakeRadio(bad_crc_once=True)
        k.Radio(r, log=lambda *a, **kw: None).update(k.container(k.crypt(app(1024))))
        self.assertIn(k.CMD_END, r.cmds)

    def test_stops_on_flash_error(self):
        r = FakeRadio(error=0xE4)
        with self.assertRaises(IOError) as e:
            k.Radio(r, log=lambda *a, **kw: None).update(k.container(k.crypt(app(1024))))
        self.assertIn("flash write", str(e.exception))

    def test_send_needs_confirmation(self):
        import io
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
            f.write(k.crypt(app(1024)))
        old, sys.stdin = sys.stdin, io.StringIO("no\n")
        try:
            self.assertEqual(k.main(["send", f.name, "COM9"]), 1)  # no port is opened
        finally:
            sys.stdin = old


class Probe(unittest.TestCase):
    def test_probe_sends_only_the_first_step(self):
        r = FakeRadio()
        self.assertIs(k.Radio(r).probe(), True)
        self.assertEqual(r.state, "program")  # never got UPDATE
        self.assertEqual(r.cmds, [])

    def test_probe_silent_radio(self):
        class Silent:
            def write(self, d): pass
            def read(self, n): return b""
        self.assertIs(k.Radio(Silent()).probe(b"COLORPRO"), False)


class Loopback(unittest.TestCase):
    def test_bridged_cable_echoes(self):
        class Wire:
            buf = b""
            def write(self, d): self.buf += d
            def read(self, n): out, self.buf = self.buf[:n], self.buf[n:]; return out
        self.assertEqual(k.loopback(Wire(), log=lambda m: None), 0)

    def test_dead_cable(self):
        class Dead:
            def write(self, d): pass
            def read(self, n): return b""
        self.assertEqual(k.loopback(Dead(), log=lambda m: None), 1)


class BlePick(unittest.TestCase):
    def test_picks_vendor_service_with_write_and_notify(self):
        import ble_probe
        from types import SimpleNamespace as N
        ch = lambda u, *p: N(uuid=u, properties=list(p))
        svcs = [N(uuid="00001800-0000-1000-8000-00805f9b34fb", characteristics=[ch("2a00", "read", "write")]),
                N(uuid="0000ff00-0000-1000-8000-00805f9b34fb", characteristics=[ch("ff02", "notify")]),
                N(uuid="0000ffe0-0000-1000-8000-00805f9b34fb",
                  characteristics=[ch("ffe1", "notify"), ch("ffe2", "write-without-response")])]
        self.assertEqual(ble_probe.pick(svcs), ("ffe2", "ffe1"))


class BleBackup(unittest.TestCase):
    def test_reads_every_range_through_a_fake_radio(self):
        import asyncio
        import ble_probe as b
        mem = {a: bytes((a * 7 + i) & 0xFF for i in range(0x40)) for s, n in b.RANGES for a in range(s, s + n, 0x40)}

        class FakeClient:
            def __init__(self):
                self.cb, self.inbuf, self.writes = None, b"", []

            async def start_notify(self, n, cb):
                self.cb = cb

            async def write_gatt_char(self, w, data, response=False):
                self.writes.append(data)
                self.inbuf += data
                for msg, reply in ((b"PROGRAMCOLORPROU", b"\x06"), (b"F", bytes.fromhex("01360174040005200220026003500400")),
                                   (b"M", b"UV36PRO"), (b.SEND, b"\x06"), (b"E", b"")):
                    if self.inbuf == msg:
                        self.inbuf = b""
                        for i in range(0, len(reply), 20):
                            self.cb(None, reply[i:i + 20])
                if len(self.inbuf) == 4 and self.inbuf[0] == 0x52:
                    a = self.inbuf[1] << 8 | self.inbuf[2]
                    r = self.inbuf + b.uncrypt(mem[a])
                    self.inbuf = b""
                    for i in range(0, len(r), 20):
                        self.cb(None, r[i:i + 20])

        cl = FakeClient()

        async def go():
            link = b.Link(cl, "w", "n")
            await link.start()
            return await b.read_settings(link, log=lambda *_: None)

        f, m, img = asyncio.run(go())
        self.assertEqual(m, b"UV36PRO")
        self.assertEqual(img, b"".join(mem[a] for a in sorted(mem)))
        self.assertEqual(len(img), 0x8380)
        self.assertFalse(any(w[:1] == b"W" for w in cl.writes))
