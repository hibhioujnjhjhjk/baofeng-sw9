<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 deerhunter062109 -->
# SW-9 stock firmware backup with a Raspberry Pi 400

Reads the radio's main chip over SWD and saves its flash. Nothing here writes to the radio: the OpenOCD target file
defines no flash bank, and the script only reads.

## 1. Before opening the radio

1. With the factory CPS (Windows, programming cable): **Read** from the radio, then **File > Save**. Keep that file.
2. Write down Menu > Radio Info (firmware and hardware version).

## 2. Open it and take photos (no wires yet)

Battery off. Take sharp, well-lit photos, straight on, of both sides of every board, plus close-ups of:
- the square 48-pin chip (its markings)
- any small round/square test pads or a row of holes near it, with any silk-screen labels (`SWD`, `DIO`, `CLK`, `GND`, `RST`, `3V3`)

Send them over. I'll mark which pads are SWDIO, SWCLK, NRST and GND before anything is connected.

## 3. Parts

- Female-to-female jumper wires (Pi header side)
- If the pads are bare: thin wire (30 AWG), a fine-tip soldering iron, or test hooks/pogo pins

## 4. Wiring (Pi 400 40-pin header on the back)

| Pi 400 pin | GPIO | Radio |
|---|---|---|
| 23 | GPIO11 | SWCLK |
| 22 | GPIO25 | SWDIO |
| 20 | GND | GND |
| 12 | GPIO18 | NRST (optional, only if step 5 fails without it) |

**Do not connect the Pi's 3.3 V or 5 V pins.** The radio runs from its own battery. Don't press PTT while wired up.

## 5. Run

On the Pi (Raspberry Pi OS Bookworm or newer):

```
sudo apt install openocd
cd backup
./backup.sh            # radio on, battery in
./backup.sh --srst     # only if the first one can't connect and NRST is wired
```

It prints the chip ID, flash size and protection state, reads the flash twice and checks both reads match, and
saves `sw9-backup-<date>.tar.gz`. Copy that file off the Pi and send me the printed output.

## If it says read protection is on

Stop. Don't run any "unlock" or "erase" command: on these chips, turning protection off erases the whole flash,
which is the thing we're trying to save. Send me the output and we'll pick another route.

## Finding the pad pinout without a multimeter (`pinscan.py`)

For the 4 test pads behind the MCU (numbered 1–4 left to right, with the display connector on the right).
Each pad goes to the Pi through its own **4.7k–22k resistor** (protects the Pi if a pad carries battery voltage).

| Pad | Resistor to Pi 400 pin |
|---|---|
| 1 | pin 23 (GPIO11) |
| 2 | pin 22 (GPIO25) |
| 3 | pin 12 (GPIO18) |
| 4 | pin 18 (GPIO24) |
| antenna connector metal | pin 20 (GND), plain wire |

No Pi 3.3 V or 5 V. Then, radio on:

```
python3 pinscan.py levels
python3 pinscan.py watch     # power-cycle the radio while it runs
python3 pinscan.py swd       # needs: sudo apt install openocd
```
