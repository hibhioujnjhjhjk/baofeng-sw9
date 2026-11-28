#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 deerhunter062109
"""KDH bootloader firmware packages and update stream, DRY RUN ONLY.

Written from our notes on the related Baofeng UV-17/18 Pro updater and bootloader (not verified on an SW-9):
  * package: 1 KB blocks; blocks 0-1 and the last two plain, block i (2 <= i < n-2) XORed with "KDHT" if i % 3 == 1,
    "RBGI" if i % 3 == 2, plain otherwise; a byte equal to 0x00, 0xFF, the key byte or its inverse is left as is.
  * two-region container: 16-byte header (0x02, region 1 length, region 2 length big-endian, 7 x 0xFF), region 1
    (application, flashed at 0x08001000), region 2 (written to the MCU's system-memory config area: never generated
    here unless given explicitly).
  * serial: "PROGRAM" + model tag + 0x55 -> ACK 0x06, "UPDATE" -> 0x06, then frames
    AA cmd arg lenH lenL data crcH crcL EF (CRC-16/XMODEM over cmd..data), each answered by a frame with arg 0x06:
    0x42 enter boot, 0x01 "BOOTLOADER", 0x04 region 1 block count, 0x03 block (arg = sequence), 0x05 region 2
    block count, 0x45 end.
`send` writes to a serial port; everything else is offline.
"""
import argparse
import struct
import sys

BLOCK = 1024
KEYS = (b"KDHT", b"RBGI")
CMD_ENTER_BOOT, CMD_HANDSHAKE, CMD_DATA, CMD_COUNT1, CMD_COUNT2, CMD_END = 0x42, 0x01, 0x03, 0x04, 0x05, 0x45
ACK = 0x06
ERRORS = {0xE1: "handshake code", 0xE2: "checksum", 0xE3: "address", 0xE4: "flash write", 0xE5: "command"}


def crc16(data):
    c = 0
    for b in data:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) if c & 0x8000 else c << 1
            c &= 0xFFFF
    return c


def frame(cmd, arg=0, data=b""):
    body = bytes([cmd, arg]) + struct.pack(">H", len(data)) + data
    return b"\xaa" + body + struct.pack(">H", crc16(body)) + b"\xef"


def parse_frame(buf):
    if len(buf) < 8 or buf[0] != 0xAA:
        raise ValueError("not a frame")
    n = struct.unpack(">H", buf[3:5])[0]
    if len(buf) < 8 + n or buf[7 + n] != 0xEF:
        raise ValueError("bad length or end byte")
    if struct.unpack(">H", buf[5 + n:7 + n])[0] != crc16(buf[1:5 + n]):
        raise ValueError("bad CRC")
    return buf[1], buf[2], bytes(buf[5:5 + n])


def _xor(block, key):
    out = bytearray(block)
    for i, x in enumerate(out):
        k = key[i % 4]
        if x not in (0, 0xFF, k, k ^ 0xFF):
            out[i] = x ^ k
    return bytes(out)


def crypt(data):
    """Scramble or unscramble (the same operation)."""
    n = (len(data) + BLOCK - 1) // BLOCK
    out = bytearray()
    for i in range(n):
        b = data[i * BLOCK:(i + 1) * BLOCK]
        if 2 <= i < n - 2 and i % 3 in (1, 2):
            b = _xor(b, KEYS[i % 3 - 1])
        out += b
    return bytes(out)


def container(region1, region2=b""):
    return struct.pack(">BLL", 2, len(region1), len(region2)) + b"\xff" * 7 + region1 + region2


def blocks(data):
    for i in range(0, len(data), BLOCK):
        yield data[i:i + BLOCK].ljust(BLOCK, b"\xff")


def update_stream(pkg, model=b"BFCOLORS"):
    """Host-to-radio byte stream of one update, as (description, bytes), for a two-region container."""
    hdr = pkg[:16]
    if hdr[0] != 2:
        raise ValueError("not a two-region container")
    n1, n2 = struct.unpack(">LL", hdr[1:9])
    r1, r2 = pkg[16:16 + n1], pkg[16 + n1:16 + n1 + n2]
    out = [("handshake", b"PROGRAM" + model + b"\x55"), ("update", b"UPDATE"),
           ("enter boot", frame(CMD_ENTER_BOOT)), ("bootloader", frame(CMD_HANDSHAKE, 0, b"BOOTLOADER")),
           ("region 1 count", frame(CMD_COUNT1, 0, bytes([(n1 + BLOCK - 1) // BLOCK & 0xFF])))]
    for i, b in enumerate(blocks(r1)):
        out.append(("region 1 block %d" % i, frame(CMD_DATA, i & 0xFF, b)))
    if n2:
        out.append(("region 2 count", frame(CMD_COUNT2, 0, bytes([(n2 + BLOCK - 1) // BLOCK & 0xFF]))))
        for i, b in enumerate(blocks(r2)):
            out.append(("region 2 block %d" % i, frame(CMD_DATA, i & 0xFF, b)))
    out.append(("end", frame(CMD_END)))
    return out


def check_image(img, flash_kb):
    """A Cortex-M application at 0x08001000: plausible stack pointer and Thumb reset vector."""
    sp, reset = struct.unpack("<LL", img[:8])
    problems = []
    if not 0x20000000 < sp <= 0x20000000 + 128 * 1024:
        problems.append("stack pointer 0x%08X is not in SRAM" % sp)
    if not (reset & 1 and 0x08001000 <= reset < 0x08000000 + flash_kb * 1024):
        problems.append("reset vector 0x%08X is not Thumb code in the application area" % reset)
    if len(img) > (flash_kb - 4) * 1024:
        problems.append("%d bytes is more than the %d KB application area" % (len(img), flash_kb - 4))
    return problems


class Radio:
    """The updater side of the protocol over a serial port (pyserial), or any object with read/write/timeout."""

    def __init__(self, port, baud=115200, log=print):
        if hasattr(port, "read"):
            self.s = port
        else:
            import serial  # pyserial
            self.s = serial.Serial(port, baud, timeout=2)
        self.log = log

    def _read(self, n):
        buf = b""
        while len(buf) < n:
            c = self.s.read(n - len(buf))
            if not c:
                raise TimeoutError("no answer from the radio (read %d of %d bytes)" % (len(buf), n))
            buf += c
        return buf

    def handshake(self, model=b"BFCOLORS"):
        self.s.write(b"PROGRAM" + model + b"\x55")
        if self._read(1)[0] != ACK:
            raise IOError("the radio did not answer the handshake: wrong model tag?")
        self.s.write(b"UPDATE")
        if self._read(1)[0] != ACK:
            raise IOError("the radio refused UPDATE")

    def probe(self, model=b"BFCOLORS"):
        """Only the first handshake step, never UPDATE: does the radio answer this tag? True, False, or the byte."""
        self.s.write(b"PROGRAM" + model + b"\x55")
        try:
            b = self._read(1)[0]
        except TimeoutError:
            return False
        return True if b == ACK else b

    def command(self, cmd, arg=0, data=b"", tries=5):
        """Send one frame and wait for its answer. Retries on a checksum complaint."""
        f = frame(cmd, arg, data)
        for attempt in range(tries):
            self.s.write(f)
            head = self._read(5)
            n = struct.unpack(">H", head[3:5])[0]
            rcmd, rarg, _ = parse_frame(head + self._read(n + 3))
            if rarg == ACK:
                return
            if rcmd == 0xE2:  # checksum: the radio asks for the frame again
                self.log("  checksum complaint, resending (%d)" % (attempt + 1))
                continue
            raise IOError("the radio reported a %s error (0x%02X)" % (ERRORS.get(rcmd, "unknown"), rcmd))
        raise IOError("gave up after %d checksum errors" % tries)

    def update(self, pkg, model=b"BFCOLORS"):
        hdr = pkg[:16]
        if hdr[0] != 2:
            raise ValueError("not a two-region container")
        n1, n2 = struct.unpack(">LL", hdr[1:9])
        r1, r2 = pkg[16:16 + n1], pkg[16 + n1:16 + n1 + n2]
        self.log("handshake")
        self.handshake(model)
        self.command(CMD_ENTER_BOOT)
        self.command(CMD_HANDSHAKE, 0, b"BOOTLOADER")
        parts = [(CMD_COUNT1, r1)] + ([(CMD_COUNT2, r2)] if n2 else [])
        for count_cmd, data in parts:
            nblk = (len(data) + BLOCK - 1) // BLOCK
            self.command(count_cmd, 0, bytes([nblk & 0xFF]))
            for i, b in enumerate(blocks(data)):
                self.command(CMD_DATA, i & 0xFF, b)
                self.log("\r  block %d of %d" % (i + 1, nblk), end="", flush=True)
            self.log("")
        self.command(CMD_END)
        self.log("done; the radio restarts into the new firmware")


def loopback(s, log=print):
    """Send a test pattern and report what comes back. 0 if it echoed exactly."""
    msg = b"SW9 loopback 0123456789\x55\xaa"
    s.reset_input_buffer() if hasattr(s, "reset_input_buffer") else None
    s.write(msg)
    got = s.read(len(msg))
    log("sent     " + msg.hex(" "))
    log("received " + (got.hex(" ") if got else "nothing"))
    if got == msg:
        log("OK: the cable's USB chip, TX and RX lines all work")
        return 0
    log("FAIL: nothing came back, or it came back garbled")
    return 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pack", help="application .bin -> scrambled package")
    p.add_argument("bin"); p.add_argument("out")
    p.add_argument("--container", action="store_true", help="two-region container (region 1 only)")
    p.add_argument("--flash-kb", type=int, default=128)
    p = sub.add_parser("unpack", help="scrambled package -> .bin")
    p.add_argument("pkg"); p.add_argument("out")
    p = sub.add_parser("send", help="WRITES TO THE RADIO: flash a package over the programming cable")
    p.add_argument("pkg"); p.add_argument("port", help="COM3 on Windows, /dev/ttyUSB0 on Linux")
    p.add_argument("--model", default="BFCOLORS"); p.add_argument("--baud", type=int, default=115200)
    p.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    p = sub.add_parser("probe", help="ask the radio if it knows an updater tag; starts no update, writes nothing")
    p.add_argument("port"); p.add_argument("--model", default="BFCOLORS"); p.add_argument("--baud", type=int, default=115200)
    p = sub.add_parser("loopback", help="cable check, radio unplugged: bridge the two plug tips and see if bytes come back")
    p.add_argument("port"); p.add_argument("--baud", type=int, default=115200)
    p = sub.add_parser("dry-run", help="write the serial byte stream an update would send, and list it")
    p.add_argument("pkg"); p.add_argument("out"); p.add_argument("--model", default="BFCOLORS")
    a = ap.parse_args(argv)
    if a.cmd == "pack":
        img = open(a.bin, "rb").read()
        problems = check_image(img, a.flash_kb)
        for m in problems:
            print("error:", m, file=sys.stderr)
        if problems:
            return 1
        pkg = crypt(img)
        open(a.out, "wb").write(container(pkg) if a.container else pkg)
    elif a.cmd == "unpack":
        pkg = open(a.pkg, "rb").read()
        if pkg[0] == 2:
            n1 = struct.unpack(">L", pkg[1:5])[0]
            pkg = pkg[16:16 + n1]
        open(a.out, "wb").write(crypt(pkg))
    elif a.cmd == "probe":
        r = Radio(a.port, a.baud).probe(a.model.encode())
        if r is True:
            print("%s: the radio acknowledged (0x06). Turn it off and on again before anything else." % a.model)
        elif r is False:
            print("%s: no answer (wrong tag, baud or port, or the radio ignores it)" % a.model)
        else:
            print("%s: the radio answered 0x%02X, not 0x06" % (a.model, r))
        return 0
    elif a.cmd == "loopback":
        return loopback(Radio(a.port, a.baud).s)
    elif a.cmd == "send":
        pkg = open(a.pkg, "rb").read()
        if pkg[:1] != b"\x02":
            print("bare image, wrapping it as a single region")
            pkg = container(pkg)
        n1 = struct.unpack(">L", pkg[1:5])[0]
        print("about to overwrite the radio's firmware from 0x08001000 with %d bytes (%s) on %s."
              % (n1, a.pkg, a.port))
        print("Make sure the radio is on, fully charged and plugged in. Do not unplug it until this finishes.")
        if not a.yes and input("type FLASH to go ahead: ").strip() != "FLASH":
            print("nothing sent")
            return 1
        Radio(a.port, a.baud).update(pkg, a.model.encode())
    else:
        steps = update_stream(open(a.pkg, "rb").read(), a.model.encode())
        with open(a.out, "wb") as f:
            for name, b in steps:
                f.write(b)
                if "block" not in name or name.endswith(" 0"):
                    print("%-18s %5d bytes  %s" % (name, len(b), b[:12].hex(" ")))
        print("%d steps, %d bytes; nothing was sent" % (len(steps), sum(len(b) for _, b in steps)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
