#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 deerhunter062109
"""Receive the flash dumper's output (dumper/dumper.c) and write one .bin per memory region.

  python3 recv_dump.py --port /dev/ttyUSB0 --out sw9-dump     # live, needs pyserial; only listens
  python3 recv_dump.py --from-file capture.bin --out sw9-dump  # a raw capture
"""
import argparse
import os
import struct
import sys

from kdh_tool import crc16

REGIONS = ((0x08000000, "flash"), (0x1FFFAC00, "sysmem"), (0x1FFFF7E0, "info"),
           (0x1FFFF800, "usd"))


def parse(stream):
    """Records as {addr: bytes}, and a list of problems."""
    start = stream.find(b"SW9DUMP1")
    if start < 0:
        return {}, ["no SW9DUMP1 start marker"]
    i, recs, problems = start + 8, {}, []
    while i < len(stream):
        if stream.startswith(b"SW9DONE.", i):
            return recs, problems
        if stream[i] != ord("R") or i + 9 > len(stream):
            problems.append("lost sync at byte %d" % i)
            return recs, problems
        addr, n = struct.unpack("<LH", stream[i + 1:i + 7])
        body = stream[i + 1:i + 7 + n]
        c = stream[i + 7 + n:i + 9 + n]
        if len(c) < 2:
            break
        if struct.unpack(">H", c)[0] != crc16(body):
            problems.append("bad CRC at 0x%08X" % addr)
        else:
            recs[addr] = body[6:]
        i += 9 + n
    problems.append("no SW9DONE. end marker: capture cut short")
    return recs, problems


def regions(recs):
    """Contiguous runs of records, named after the region they start in."""
    out, run, base = {}, b"", None
    for a in sorted(recs) + [None]:
        if a is not None and base is not None and a == base + len(run) and a not in dict(REGIONS):
            run += recs[a]
            continue
        if base is not None:
            name = next((n for b, n in REGIONS if b == base), "mem")
            out["%s_%08x.bin" % (name, base)] = run
        if a is not None:
            base, run = a, recs[a]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--port")
    src.add_argument("--from-file")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.from_file:
        stream = open(a.from_file, "rb").read()
    else:
        import serial  # pyserial
        s = serial.Serial(a.port, a.baud, timeout=5)
        stream = b""
        print("listening; power the radio on with the dumper flashed")
        while b"SW9DONE." not in stream:
            chunk = s.read(4096)
            if not chunk and stream:
                break
            stream += chunk
            print("\r%d bytes" % len(stream), end="", flush=True)
        print()
    os.makedirs(a.out, exist_ok=True)
    open(os.path.join(a.out, "raw_capture.bin"), "wb").write(stream)
    recs, problems = parse(stream)
    for p in problems:
        print("warning:", p, file=sys.stderr)
    for name, data in regions(recs).items():
        open(os.path.join(a.out, name), "wb").write(data)
        print("%-24s %7d bytes" % (name, len(data)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
