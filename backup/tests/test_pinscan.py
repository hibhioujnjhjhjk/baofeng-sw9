# SPDX-License-Identifier: MIT
# Copyright (c) 2026 deerhunter062109
import os, struct, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pinscan as ps


class FakePads(bytearray):
    """GPIO block where each pad is GND, 3V3 or floating (follows the Pi's pull)."""

    def __init__(self, kinds):
        super().__init__(4096)
        self.kinds = kinds

    def __getitem__(self, k):
        if isinstance(k, slice) and k.start == ps.GPLEV0:
            v = 0
            for pad, (gp, _) in ps.PADS.items():
                kind = self.kinds[pad]
                pull = struct.unpack_from("<I", self, ps.PUPDN0 + 4 * (gp // 16))[0] >> 2 * (gp % 16) & 3
                v |= (kind == "3v3" or (kind == "float" and pull == 1)) << gp
            return struct.pack("<I", v)
        return bytearray.__getitem__(self, k)


def lev(mem):
    return struct.unpack(b"<I", mem[ps.GPLEV0:ps.GPLEV0 + 4])[0]


class Gpio(ps.Gpio):
    def _rd(self, off):
        return lev(self.m) if off == ps.GPLEV0 else struct.unpack_from("<I", self.m, off)[0]


class Levels(unittest.TestCase):
    def test_classify_pads(self):
        g = Gpio(FakePads({1: "3v3", 2: "gnd", 3: "float", 4: "3v3"}))
        out = ps.levels(g, log=lambda m: None, settle=0)
        self.assertTrue(out[1].startswith("HIGH"))
        self.assertTrue(out[2].startswith("LOW"))
        self.assertTrue(out[3].startswith("floats"))

    def test_only_inputs_and_pulls_touched(self):
        mem = FakePads({p: "float" for p in ps.PADS})
        mem[0:24] = b"\xff" * 24
        g = Gpio(mem)
        ps.levels(g, log=lambda m: None, settle=0)
        for gp, _ in ps.PADS.values():
            fsel = struct.unpack_from("<I", mem, 4 * (gp // 10))[0] >> 3 * (gp % 10) & 7
            self.assertEqual(fsel, 0)
            pull = struct.unpack_from("<I", mem, ps.PUPDN0 + 4 * (gp // 16))[0] >> 2 * (gp % 16) & 3
            self.assertEqual(pull, 0)


class Header(unittest.TestCase):
    def _gpio(self, wired):
        mem = bytearray(4096)
        state = {"out": 0}
        class G(ps.Gpio):
            def _wr(self, off, v):
                if off == ps.GPSET0: state["out"] = 1
                elif off == ps.GPCLR0: state["out"] = 0
                else: struct.pack_into("<I", self.m, off, v)
            def read(self, gp):
                pull = struct.unpack_from("<I", self.m, ps.PUPDN0 + 4 * (gp // 16))[0] >> 2 * (gp % 16) & 3
                return state["out"] if wired else int(pull == 1)
        return G(mem)

    def test_jumper_on_11_13(self):
        self.assertTrue(ps.header(self._gpio(True), log=lambda m: None, settle=0))

    def test_jumper_elsewhere(self):
        self.assertFalse(ps.header(self._gpio(False), log=lambda m: None, settle=0))


class Watch(unittest.TestCase):
    def test_counts_toggles(self):
        tx = ps.PADS[3][0]
        seq = iter([0, 1 << tx, 0, 1 << tx, 1 << tx])
        g = ps.Gpio(bytearray(4096))
        g.levels = lambda: next(seq, 1 << tx)
        t = iter(range(100))
        edges = ps.watch(g, seconds=5, log=lambda m: None, clock=lambda: next(t))
        self.assertEqual(edges[3], 3)
        self.assertEqual(edges[1], 0)

    def test_pulls_pads_while_watching_then_releases(self):
        g = ps.Gpio(bytearray(4096))
        pulls = []
        g.input = lambda gp, pull="none": pulls.append(pull)
        g.levels = lambda: 0
        t = iter(range(100))
        ps.watch(g, seconds=3, log=lambda m: None, clock=lambda: next(t), pull="up")
        self.assertEqual(pulls, ["up"] * 4 + ["none"] * 4)


class Reset(unittest.TestCase):
    def test_reset_pad_low_only_during_each_try(self):
        g = Gpio(FakePads({1: "float", 2: "float", 3: "3v3", 4: "3v3"}))
        gp = ps.PADS[3][0]
        seen = []
        class R:
            stdout, stderr = "Error: no target\n", ""
        def run(cmd, **kw):
            seen.append((g._rd(4 * (gp // 10)) >> 3 * (gp % 10) & 7, g._rd(0x28)))
            return R()
        ps.swd(g, run=run, log=lambda m: None, settle=0, pairs=[(2, 1), (1, 2), (2, 3)], reset_pad=3)
        self.assertEqual(len(seen), 2)
        self.assertTrue(all(fsel == 1 and clr >> gp & 1 for fsel, clr in seen))
        self.assertEqual(g._rd(4 * (gp // 10)) >> 3 * (gp % 10) & 7, 0)

    def test_ptt_pad_is_never_pulled_low(self):
        g = Gpio(FakePads({1: "float", 2: "float", 3: "3v3", 4: "3v3"}))
        with self.assertRaises(ValueError):
            ps.pulse(g, 4, log=lambda m: None, sleep=lambda s: None)
        self.assertEqual(ps.swd(g, run=None, log=lambda m: None, settle=0, pairs=[(2, 1)], reset_pad=4), [])


class Allow(unittest.TestCase):
    def test_allow_unblocks_pad_3_but_never_ptt(self):
        with self.assertRaises(SystemExit):
            ps.main(["swd", "--allow", "4"])
        calls = []
        orig = ps.swd, ps.Gpio
        ps.swd = lambda g, **kw: calls.append(kw["no_drive"]) or []
        ps.Gpio = lambda: None
        try:
            ps.main(["swd", "--allow", "3", "--pair", "1,3"])
        finally:
            ps.swd, ps.Gpio = orig
        self.assertEqual(sorted(calls[0]), [4])


class Swd(unittest.TestCase):
    def test_never_drives_the_ptt_pads(self):
        cfgs = []
        class R:
            stdout, stderr = "Error: no target\n", ""
        def run(cmd, **kw):
            cfgs.append(open(cmd[3]).read())
            return R()
        g = Gpio(FakePads({1: "3v3", 2: "float", 3: "3v3", 4: "3v3"}))
        ps.swd(g, run=run, log=lambda m: None, settle=0, pairs=[(2, 3), (4, 2), (2, 1)])
        self.assertEqual(len(cfgs), 1)
        self.assertIn("swdio %d " % ps.PADS[1][0], cfgs[0])

    def test_finds_the_pair(self):
        class R:
            def __init__(self, out): self.stdout, self.stderr = out, ""
        calls = []
        def run(cmd, **kw):
            cfg = open(cmd[3]).read()
            calls.append(cfg)
            hit = "swclk %d " % ps.PADS[2][0] in cfg and "swdio %d " % ps.PADS[4][0] in cfg
            return R("Info : SWD DPIDR 0x2ba01477\n" if hit else "Error: no target\n")
        g = Gpio(FakePads({1: "gnd", 2: "float", 3: "3v3", 4: "3v3"}))
        self.assertEqual(ps.swd(g, run=run, log=lambda m: None, settle=0, no_drive={}), [(2, 4, "0x2ba01477")])
        self.assertEqual(len(calls), 3)  # middle pads 2/3 first, stops at the hit
        gnd = ps.PADS[1][0]
        self.assertFalse(any(" %d -chip" % gnd in c for c in calls))
        for c in calls:
            self.assertNotIn("flash", c)

    def test_middle_pads_first_far_end_last(self):
        self.assertEqual(ps.pair_order([1]), [(2, 3), (3, 2), (2, 4), (3, 4), (4, 2), (4, 3)])
        self.assertEqual(ps.pair_order([4])[:2], [(2, 3), (3, 2)])

    def test_swclk_pulldown_reading_low_is_not_ground(self):
        lv = {1: "HIGH", 2: "HIGH", 3: "LOW", 4: "LOW"}
        self.assertEqual(ps.pick_ground(lv), [4])
        self.assertEqual(ps.pick_ground({1: "LOW", 2: "HIGH", 3: "HIGH", 4: "LOW"}), [1, 4])

    def test_given_pairs_only_and_never_a_low_pad(self):
        cfgs = []
        class R:
            stdout, stderr = "Error: no target\n", ""
        def run(cmd, **kw):
            cfgs.append(open(cmd[3]).read())
            return R()
        g = Gpio(FakePads({1: "3v3", 2: "float", 3: "3v3", 4: "gnd"}))
        ps.swd(g, run=run, log=lambda m: None, settle=0, pairs=[(2, 1), (2, 4), (2, 3)], no_drive={})
        self.assertEqual(len(cfgs), 2)
        self.assertIn("swclk %d " % ps.PADS[2][0], cfgs[0])
        self.assertIn("swdio %d " % ps.PADS[1][0], cfgs[0])
        self.assertIn("swdio %d " % ps.PADS[3][0], cfgs[1])

    def test_no_clear_ground_drives_nothing(self):
        calls = []
        g = Gpio(FakePads({p: "float" for p in ps.PADS}))
        self.assertEqual(ps.swd(g, run=lambda *a, **k: calls.append(a), log=lambda m: None, settle=0), [])
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
