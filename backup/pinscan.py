#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 deerhunter062109
"""Find which of the SW-9's 4 test pads is GND, power, SWD or UART, using only a Raspberry Pi 400.

Best: every pad goes to the Pi through its own 4.7k-22k resistor. Without them, a pad at battery voltage can\ndamage the Pi; the owner may accept that risk. Pi GND goes to the radio's antenna connector metal.
Never connect the Pi's 3.3 V or 5 V pins. Nothing here writes to the radio's memory.

  python3 pinscan.py header     # radio unplugged, jumper pin 11 to 13: checks the header orientation
  python3 pinscan.py levels     # radio on: which pads sit high, low or float
  python3 pinscan.py watch      # power-cycle the radio while it runs: which pads toggle (UART TX)
  python3 pinscan.py swd        # skips the GND pad, tries the other pads as SWCLK/SWDIO, reads only the chip's debug ID
"""
import argparse, mmap, os, re, struct, subprocess, sys, tempfile, time

# pad number -> (BCM GPIO, Pi 400 header pin)
PADS = {1: (11, 23), 2: (25, 22), 3: (18, 12), 4: (24, 18)}
GPSET0, GPCLR0, GPLEV0, PUPDN0 = 0x1C, 0x28, 0x34, 0xE4          # BCM2711 level register, pull-control registers (2 bits per pin)
PULL = {"none": 0, "up": 1, "down": 2}
NO_DRIVE = {3: "keyed the transmitter when driven (PTT line?)", 4: "reacts to the PTT key"}
NEVER_LOW = {4: "is the PTT key: pulling it low transmits"}


class Gpio:
    """BCM2711 GPIO through /dev/gpiomem. Only ever sets pins to input and changes pulls."""

    def __init__(self, mem=None):
        if mem is None:
            fd = os.open("/dev/gpiomem", os.O_RDWR | os.O_SYNC)
            mem = mmap.mmap(fd, 4096)
        self.m = mem

    def _rd(self, off):
        return struct.unpack_from("<I", self.m, off)[0]

    def _wr(self, off, v):
        struct.pack_into("<I", self.m, off, v)

    def input(self, gpio, pull="none"):
        off = 4 * (gpio // 10)                       # GPFSELn: 000 = input
        self._wr(off, self._rd(off) & ~(7 << 3 * (gpio % 10)))
        off, sh = PUPDN0 + 4 * (gpio // 16), 2 * (gpio % 16)
        self._wr(off, (self._rd(off) & ~(3 << sh)) | PULL[pull] << sh)

    def output(self, gpio, value):
        """Used by `header` (GPIO17, jumper only) and to pull a reset-candidate pad low (never driven high)."""
        off = 4 * (gpio // 10)
        self._wr(off, (self._rd(off) & ~(7 << 3 * (gpio % 10))) | 1 << 3 * (gpio % 10))
        self._wr(GPSET0 if value else GPCLR0, 1 << gpio)

    def levels(self):
        return self._rd(GPLEV0)

    def read(self, gpio):
        return self.levels() >> gpio & 1


def classify(up, down):
    if not up and not down:
        return "LOW  (GND, or driven low)"
    if up and down:
        return "HIGH (3.3 V, UART TX idle, or SWDIO)"
    if up and not down:
        return "floats (follows the Pi's pull: undriven or weak pull, e.g. SWCLK, UART RX)"
    return "odd (reads opposite to the pull, recheck the wiring)"


def levels(g, log=print, settle=0.02):
    out = {}
    for pad, (gp, pin) in PADS.items():
        g.input(gp, "up"); time.sleep(settle); up = g.read(gp)
        g.input(gp, "down"); time.sleep(settle); down = g.read(gp)
        g.input(gp, "none")
        out[pad] = classify(up, down)
        log("pad %d (Pi pin %2d): %s" % (pad, pin, out[pad]))
    return out


def watch(g, seconds=20, log=print, clock=time.monotonic, pull="down", trace=False, max_trace=300):
    """With pull "none" an undriven pad picks up noise; a pull keeps it quiet so only real signals toggle."""
    for gp, _ in PADS.values():
        g.input(gp, pull)
    mask = sum(1 << gp for gp, _ in PADS.values())
    edges = {pad: 0 for pad in PADS}
    span = {}
    last = g.levels() & mask
    log("watching %ds, pull %s: turn the radio off and on (normal start, then the UPDATE screen) now" % (seconds, pull))
    start = clock()
    end = start + seconds
    while True:
        t = clock()
        if t >= end:
            break
        now = g.levels() & mask
        ch = now ^ last
        if ch:
            for pad, (gp, _) in PADS.items():
                if ch >> gp & 1:
                    edges[pad] += 1
                    if trace and sum(edges.values()) <= max_trace:
                        log("%7.3fs pad %d -> %s" % (t - start, pad, "high" if now >> gp & 1 else "low"))
                    span[pad] = (span.get(pad, (t - start,))[0], t - start)
            last = now
    for gp, _ in PADS.values():
        g.input(gp, "none")
    for pad, (gp, pin) in PADS.items():
        when = " (first at %.1fs, last at %.1fs)" % span[pad] if pad in span else ""
        log("pad %d (Pi pin %2d): %6d changes, ends %s%s" % (pad, pin, edges[pad], "high" if last >> gp & 1 else "low", when))
    return edges


def header(g, log=print, settle=0.02):
    """Radio unplugged, one jumper from header pin 11 to pin 13. Wherever the rows really are, those two
    positions never land on a power pin, so this is safe even if the header is read the wrong way round."""
    out_gp, in_gp = 17, 27                     # pin 11, pin 13
    ok = True
    for val, pull in ((1, "down"), (0, "up")):
        g.input(in_gp, pull)
        g.output(out_gp, val)
        time.sleep(settle)
        ok &= g.read(in_gp) == val
    g.input(out_gp, "none"); g.input(in_gp, "none")
    log("OK: you counted the header right; wire the radio as in the table" if ok else
        "FAIL: the jumper isn't on pins 11 and 13; the header is the other way round from how you counted")
    return ok


OCD = """adapter driver bcm2835gpio
bcm2835gpio peripheral_base 0xFE000000
bcm2835gpio speed_coeffs 236181 60
adapter gpio swclk {clk} -chip 0
adapter gpio swdio {dio} -chip 0
transport select swd
adapter speed 50
swd newdap chip cpu -enable
dap create chip.dap -chain-position chip.cpu
"""


def pick_ground(lv):
    """The LOW pad. Two LOWs are accepted only as an end pad plus a middle one: SWCLK's internal pull-down
    can read LOW, and 4-pad SWD headers put GND at an end."""
    low = [p for p, c in lv.items() if c.startswith("LOW")]
    if len(low) == 2:
        ends = [p for p in low if p in (min(PADS), max(PADS))]
        if len(ends) == 1:
            return ends
    return low


def pair_order(gnd):
    """Most likely first: with GND at one end, the opposite end is usually VCC and the middle two are data.
    Trying fewer pairs means less time driving a pad that might be the radio's 3.3 V rail."""
    pads = [p for p in PADS if p not in gnd]
    pairs = [(c, d) for c in pads for d in pads if c != d]
    if len(gnd) == 1 and gnd[0] in (min(PADS), max(PADS)):
        far = max(PADS) if gnd[0] == min(PADS) else min(PADS)
        pairs.sort(key=lambda cd: far in cd)
    return pairs


def hold_low(g, pad):
    """Pull a pad low (reset candidate). Returns a release function that turns it back into an input."""
    if pad in NEVER_LOW:
        raise ValueError("pad %d %s" % (pad, NEVER_LOW[pad]))
    gp = PADS[pad][0]
    g.output(gp, 0)
    return lambda: g.input(gp, "none")


def pulse(g, pad, seconds=2.0, log=print, sleep=time.sleep):
    release = hold_low(g, pad)
    log("pad %d held low for %.1fs: watch the radio (screen off / restart = this pad is reset)" % (pad, seconds))
    try:
        sleep(seconds)
    finally:
        release()
    log("pad %d released" % pad)


def swd(g, run=subprocess.run, log=print, settle=0.02, force=False, pairs=None, verbose=False, no_drive=None,
        reset_pad=None):
    """Ground pads are never driven: that would short a Pi output to the radio's ground.
    `pairs` limits the scan to given (SWCLK, SWDIO) pads. Stops at the first pair that answers.
    `reset_pad` is held low during each try (connect under reset), only ever pulled low."""
    no_drive = NO_DRIVE if no_drive is None else no_drive
    if reset_pad in NEVER_LOW:
        log("pad %d %s, not using it as reset" % (reset_pad, NEVER_LOW[reset_pad]))
        return []
    lv = levels(g, log=log, settle=settle)
    gnd = pick_ground(lv)
    if pairs:
        low = [p for p, c in lv.items() if c.startswith("LOW")]
        skip = [cd for cd in pairs if set(cd) & set(low)]
        for cd in skip:
            log("SWCLK=pad %d SWDIO=pad %d: skipped, a pad reads LOW (maybe ground), not driving it" % cd)
        pairs = [cd for cd in pairs if cd not in skip]
    elif len(gnd) != 1 and not force:
        log("expected exactly one LOW (ground) pad, got %d: check the wiring, nothing driven" % len(gnd))
        return []
    else:
        pairs = pair_order(gnd)
    for cd in [cd for cd in pairs if set(cd) & set(no_drive)]:
        bad = min(set(cd) & set(no_drive))
        log("SWCLK=pad %d SWDIO=pad %d: skipped, pad %d %s" % (cd + (bad, no_drive[bad])))
    pairs = [cd for cd in pairs if not set(cd) & set(no_drive)]
    if reset_pad:
        pairs = [cd for cd in pairs if reset_pad not in cd]
    found = []
    for clk, dio in pairs:
        with tempfile.NamedTemporaryFile("w", suffix=".cfg", delete=False) as f:
            f.write(OCD.format(clk=PADS[clk][0], dio=PADS[dio][0]))
        release = hold_low(g, reset_pad) if reset_pad else None
        try:
            r = run(["sudo", "openocd", "-f", f.name, "-c", "init; shutdown"],
                    capture_output=True, text=True, timeout=20)
            text = (r.stdout or "") + (r.stderr or "")
        except subprocess.TimeoutExpired:
            text = ""
        finally:
            if release:
                release()
            os.unlink(f.name)
        m = re.search(r"DPIDR (0x[0-9a-fA-F]+)", text)
        log("SWCLK=pad %d SWDIO=pad %d: %s" % (clk, dio, "FOUND, debug ID " + m.group(1) if m else "nothing"))
        if verbose:
            for line in (text.strip().splitlines() or ["(openocd printed nothing or timed out)"])[-12:]:
                log("    openocd: " + line)
        if m:
            found.append((clk, dio, m.group(1)))
            break
    if not found:
        log("no pair answered: the pads may be UART, or the debug port is disabled")
    return found


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("header", help="radio unplugged: jumper pin 11 to pin 13, checks you counted the header right")
    sub.add_parser("levels")
    p = sub.add_parser("watch"); p.add_argument("--seconds", type=int, default=20)
    p.add_argument("--pull", choices=sorted(PULL), default="down")
    p.add_argument("--trace", action="store_true", help="print every change with its time")
    p = sub.add_parser("swd"); p.add_argument("--force", action="store_true", help="scan even without one clear GND pad")
    p.add_argument("--pair", action="append", type=lambda v: tuple(int(x) for x in v.split(",")),
                   help="CLK,DIO pad numbers to try, e.g. --pair 2,1 (repeatable); skips the GND check")
    p.add_argument("-v", "--verbose", action="store_true", help="show OpenOCD's output for each try")
    p.add_argument("--reset-pad", type=int, choices=sorted(PADS), help="hold this pad low while connecting")
    p.add_argument("--allow", action="append", type=int, default=[], choices=sorted(set(NO_DRIVE) - set(NEVER_LOW)),
                   help="let swd drive this normally-blocked pad (never the PTT pad)")
    p = sub.add_parser("pulse", help="pull one pad low briefly to see if it resets the radio")
    p.add_argument("pad", type=int, choices=sorted(PADS)); p.add_argument("--seconds", type=float, default=2.0)
    a = ap.parse_args(argv)
    g = Gpio()
    if a.cmd == "swd":
        return 0 if swd(g, force=a.force, pairs=a.pair, verbose=a.verbose, reset_pad=a.reset_pad,
                        no_drive={k: v for k, v in NO_DRIVE.items() if k not in a.allow}) else 1
    if a.cmd == "pulse":
        try:
            pulse(g, a.pad, a.seconds)
        except ValueError as e:
            print(e)
            return 1
        return 0
    if a.cmd == "header":
        return 0 if header(g) else 1
    if a.cmd == "levels":
        levels(g)
    else:
        watch(g, a.seconds, pull=a.pull, trace=a.trace)
    return 0


if __name__ == "__main__":
    sys.exit(main())
