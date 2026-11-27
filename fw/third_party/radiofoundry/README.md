<!-- SPDX-License-Identifier: MIT -->
# Vendored RadioFoundry modules

From https://github.com/RadioFoundry/RadioFoundry at commit `3ebdbe5`, unmodified except `core/config.h`, which is
ours (feature switches for P25 receive only).

| Path | What |
|---|---|
| `core/air` | soft C4FM modem, framer, air interface session |
| `core/p25` | P25 Phase 1 units, call layer, engine, voice path |
| `core/mbe` | full-rate (IMBE) decoder and encoder; `imbe_dec.c`/`imbe_tab.c` contain ISC code from mbelib (`core/mbe/THIRD_PARTY`) |
| `core/fec`, `core/dsp` | FEC and fixed-point helpers |
| `hal` | the interface headers the modules use |

License: MIT (`LICENSE`, `AUTHORS`, `CONTRIBUTORS`), ISC for the mbelib parts (`LICENSES/ISC.txt`). Keep every SPDX
and copyright line when updating.
