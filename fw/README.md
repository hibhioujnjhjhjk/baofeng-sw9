<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 deerhunter062109 -->
# SW-9 P25 receive firmware (work in progress)

P25 Phase 1 conventional receive for the Baofeng SW-9, built on RadioFoundry's MIT/ISC P25 stack
(`third_party/radiofoundry`, see its README). Receive only: no transmit code path is wired.

| Part | State |
|---|---|
| `src/p25rx.[ch]` | receive chain: discriminator samples -> soft C4FM modem -> P25 framer/call layer -> IMBE decoder -> 8 kHz speech. Host tested |
| `host/p25gen.c` | test signal generator: speech -> IMBE -> P25 call -> C4FM discriminator WAV (noise, offset, clock error) |
| `host/p25rx_sim.c` | runs the receive chain on any discriminator WAV (e.g. an SDR's FM-demodulated, de-emphasis off recording) |
| `../tools/kdh_tool.py` | KDH package and dry-run update stream (`pack`, `unpack`, `dry-run`); never opens a serial port |
| `arm/` | Cortex-M4 link at the assumed SW-9 memory map: 29 KB flash, 10.7 KB RAM (incl. 4 KB stack). Not flashable: board drivers (ADC tap, FD6818, display, keys, audio) are not written, pins unknown |

```
make test                 # host end-to-end tests
make arm                  # needs arm-none-eabi-gcc
build/p25rx_sim rec.wav out.wav [--nac 0x293] [--tg 100] [--cpk N]
```

Unverified on the radio: MCU (assumed AT32F415-class, 128 KB / 32 KB, app at 0x08001000), whether the FD6818's
audio output reaches an MCU ADC pin, and whether it can be set flat (no de-emphasis, no 300 Hz high-pass).
