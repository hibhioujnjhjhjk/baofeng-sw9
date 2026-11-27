#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 deerhunter062109
"""Talk to the SW-9 over Bluetooth LE in its "Bluetooth Data" mode. Read-only: it sends only the CPS hello.

  py tools\\ble_probe.py scan                      list nearby BLE devices
  py tools\\ble_probe.py services <address>        list the radio's services and characteristics
  py tools\\ble_probe.py probe <address>           send "PROGRAM" + tag + 0x55, print what comes back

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
    a = ap.parse_args(argv)
    asyncio.run({"scan": scan, "services": services, "probe": probe}[a.cmd](a))


if __name__ == "__main__":
    main()
