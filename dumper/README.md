<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 deerhunter062109 -->
# Flash dumper (for when the debugger is locked out)

A 516-byte firmware that reads the radio's own flash and sends it out the programming cable at 115200 baud. It runs
on the chip, so read protection doesn't block it, and it writes nothing. Use it only if the SWD backup
(`../backup/`) comes back read-protected: flashing it erases the first flash page of the stock firmware (about
1-2 KB), which is why the SWD route is tried first.

What it sends: the chip ID block (flash size, device type, UID), all of flash including the vendor bootloader, and
the system-memory area the updater's second region writes to.

## Not yet known, so not yet buildable for the SW-9

Which UART the programming cable reaches on the SW-9, and the chip itself. The defaults come from the dumper that
was run over the cable on a UV-18 Pro (same updater family): USART1 at 0x40013800, TX on PA9 (RX PA10), system
memory at 0x1FFFAC00 (18 KB), and a bare scrambled `.kdhx` image with no container header. The dumper switches the
chip back to its 8 MHz internal oscillator, so the baud rate doesn't depend on what the bootloader left running.
Override them:

```
make UART_BASE=0x40004400 UART_APB2=0 TX_PORT=A TX_PIN=2 UART_CLK_HZ=8000000
make test        # runs the dumper's code against a fake chip and decodes its output back, byte for byte
```

## Use

```
make
python3 ../tools/kdh_tool.py pack dumper.bin dumper.kdhx      # bare image, as the UV-18 Pro's updater takes
# flash dumper.kdhx with the vendor updater, then, with the radio off:
python3 ../tools/recv_dump.py --port /dev/ttyUSB0 --out sw9-dump
# power the radio on; it dumps once per boot
```

`recv_dump.py` checks a CRC on every 256-byte record and keeps the raw capture either way.
