#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 deerhunter062109
"""Talk to the SW-9 over Bluetooth LE in its "Bluetooth Data" mode. Read-only: it sends the CPS hello and read requests, never a write or an update.

  py tools\\ble_probe.py scan                      list nearby BLE devices
  py tools\\ble_probe.py services <address>        list the radio's services and characteristics
  py tools\\ble_probe.py probe <address>           send "PROGRAM" + tag + 0x55, print what comes back
  py tools\\ble_probe.py backup <address> out.bin  read the settings memory like the CPS's Read (never writes)

Needs: py -m pip install bleak
"""
import argparse
import asyncio
import sys

STANDARD = ("00001800", "00001801", "0000180a", "0000180f")  # GAP, GATT, device info, battery


def pick(services):
    """(write, notify) characteristic UUIDs of the likely serial bridge, preferring one service with both."""
    best = None
    for svc in services:
        if svc.uuid.lower().startswith(STANDARD):
            continue
        w = [c for c in svc.characteristics if {"write", "write-without-response"} & set(c.properties)]
        n = [c for c in svc.characteristics if {"notify", "indicate"} & set(c.properties)]
        if w and n:
            return w[0].uuid, n[0].uuid
        if best is None and (w or n):
            best = (w[0].uuid if w else None, n[0].uuid if n else None)
    return best or (None, None)


# The CPS's Read (Communication.cs): hello -> 06, 'F' -> 16 bytes of band limits, 'M' -> model name,
# "SEND" + 21 bytes picking XOR key "CO 7" -> 06, then 'R' addrH addrL 0x40 -> 'R' addrH addrL 0x40 + 64 bytes,
# over the same ranges CHIRP's UV-17 Pro driver reads, then 'E'.
SEND = bytes.fromhex("53454e4421050d010101041108050d0d01110f091209100400")
KEY = b"CO 7"
RANGES = ((0x0000, 0x8040), (0x9000, 0x0040), (0xA000, 0x02C0), (0xD000, 0x0040))


def uncrypt(data, key=KEY):
    out = bytearray(data)
    for i, b in enumerate(out):
        k = key[i % 4]
        if k != 0x20 and b not in (0, 0xFF, k, k ^ 0xFF):
            out[i] = b ^ k
    return bytes(out)


class Link:
    """Byte pipe over a write characteristic and a notify characteristic."""

    def __init__(self, client, w, n, chunk=20):
        self.cl, self.w, self.n, self.chunk = client, w, n, chunk
        self.buf = bytearray()
        self.ev = asyncio.Event()

    def _rx(self, _, data):
        self.buf.extend(data)
        self.ev.set()

    async def start(self):
        await self.cl.start_notify(self.n, self._rx)

    async def write(self, data):
        for i in range(0, len(data), self.chunk):
            await self.cl.write_gatt_char(self.w, data[i:i + self.chunk], response=False)

    async def read(self, n, timeout=3.0):
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while len(self.buf) < n:
            left = end - loop.time()
            if left <= 0:
                raise TimeoutError("expected %d bytes, got %d: %s" % (n, len(self.buf), bytes(self.buf).hex(" ")))
            self.ev.clear()
            try:
                await asyncio.wait_for(self.ev.wait(), left)
            except asyncio.TimeoutError:
                pass
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out


def bcd_mhz(b):
    return b[0] * 100 + (b[1] >> 4) * 10 + (b[1] & 15)


async def read_settings(link, model=b"COLORPRO", log=print):
    await link.write(b"PROGRAM" + model + b"\x55")
    if await link.read(1) != b"\x06":
        raise IOError("no ACK to the hello")
    await link.write(b"F")
    f = await link.read(16)
    log("bands (MHz): " + ", ".join("%d-%d" % (bcd_mhz(f[i:i + 2]), bcd_mhz(f[i + 2:i + 4])) for i in range(0, 16, 4)))
    await link.write(b"M")
    await asyncio.sleep(0.3)
    m = bytes(link.buf); link.buf.clear()
    log("model: %r" % m)
    await link.write(SEND)
    if await link.read(1) != b"\x06":
        raise IOError("no ACK to the key exchange")
    img = bytearray()
    for start, size in RANGES:
        for addr in range(start, start + size, 0x40):
            req = bytes((0x52, addr >> 8, addr & 0xFF, 0x40))
            await link.write(req)
            r = await link.read(68)
            if r[:4] != req:
                raise IOError("bad reply header at 0x%04X: %s" % (addr, r[:4].hex(" ")))
            img += uncrypt(r[4:])
        log("read 0x%04X-0x%04X" % (start, start + size - 1))
    await link.write(b"E")
    return f, m, bytes(img)


async def backup(a):
    from bleak import BleakClient
    async with BleakClient(a.address) as cl:
        w, n = pick(cl.services)
        link = Link(cl, a.write or w, a.notify or n)
        await link.start()
        f, m, img = await read_settings(link, a.model.encode())
    with open(a.out, "wb") as fh:
        fh.write(img)
    with open(a.out + ".info.txt", "w") as fh:
        fh.write("bands %s\nmodel %r\nranges %s\n" % (f.hex(" "), m, RANGES))
    print("saved %d bytes to %s. Turn the radio off and on." % (len(img), a.out))


async def scan(a):
    from bleak import BleakScanner
    found = await BleakScanner.discover(timeout=a.time, return_adv=True)
    for addr, (dev, adv) in sorted(found.items(), key=lambda kv: -kv[1][1].rssi):
        print("%s  rssi %4d  %s" % (addr, adv.rssi, dev.name or adv.local_name or "?"))


async def services(a):
    from bleak import BleakClient
    async with BleakClient(a.address) as cl:
        for svc in cl.services:
            print("service", svc.uuid, svc.description)
            for c in svc.characteristics:
                print("   ", c.uuid, ",".join(c.properties), c.description)
        print("guess: write %s, notify %s" % pick(cl.services))


async def probe(a):
    from bleak import BleakClient
    got = bytearray()
    async with BleakClient(a.address) as cl:
        w, n = pick(cl.services)
        w, n = a.write or w, a.notify or n
        if not (w and n):
            sys.exit("no write/notify pair found; run `services` and pass --write/--notify")
        print("write %s, notify %s" % (w, n))
        await cl.start_notify(n, lambda _, d: got.extend(d))
        msg = b"PROGRAM" + a.model.encode() + b"\x55"
        await cl.write_gatt_char(w, msg, response=False)
        await asyncio.sleep(a.time)
        await cl.stop_notify(n)
    print("sent    ", msg.hex(" "))
    print("received", got.hex(" ") if got else "nothing")
    if got[:1] == b"\x06":
        print("ACK: the radio answered %s. Turn it off and on again before anything else." % a.model)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("scan"); p.add_argument("--time", type=float, default=8)
    p = sub.add_parser("services"); p.add_argument("address")
    p = sub.add_parser("probe"); p.add_argument("address"); p.add_argument("--model", default="COLORPRO")
    p.add_argument("--write"); p.add_argument("--notify"); p.add_argument("--time", type=float, default=3)
    p = sub.add_parser("backup"); p.add_argument("address"); p.add_argument("out")
    p.add_argument("--model", default="COLORPRO"); p.add_argument("--write"); p.add_argument("--notify")
    a = ap.parse_args(argv)
    asyncio.run({"scan": scan, "services": services, "probe": probe, "backup": backup}[a.cmd](a))


if __name__ == "__main__":
    main()
