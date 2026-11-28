<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 deerhunter062109 -->
# Tools

| | |
|---|---|
| `kdh_tool.py` | firmware packages: `pack`, `unpack`, `dry-run` (offline), `send` (writes to the radio) |
| `recv_dump.py` | receives the flash dumper's output and writes one `.bin` per memory region |

`python3 -m unittest discover -s tools/tests` covers the scrambling (checked against a factory package), the
frames and CRC, and a flashing run against a simulated radio, including retries and error replies.

## On Windows

```
py -m pip install pyserial
py tools\kdh_tool.py loopback COM3             # cable check, radio unplugged, plug tips bridged
py tools\kdh_tool.py probe COM3                # read-only: does the radio know the updater?
py tools\kdh_tool.py pack dumper\dumper.bin dumper.kdhx
py tools\kdh_tool.py send dumper.kdhx COM3        # asks you to type FLASH first
py tools\recv_dump.py --port COM3 --out sw9-dump  # then power the radio on
```

Device Manager > Ports shows which COM number the cable is. Nothing else may have the port open (close the CPS).

**`send` overwrites the radio's firmware.** The radio's own bootloader survives, so you can flash again, but there
is no way back to the stock firmware unless you saved it first.

## Bluetooth (radio in "Bluetooth Data" mode)

```text
py -m pip install bleak
py tools\ble_probe.py scan
py tools\ble_probe.py services <address>
py tools\ble_probe.py probe <address>
py tools\ble_probe.py backup <address> sw9-settings.bin
```

Read-only: hello and read requests only, never a write or an update.
