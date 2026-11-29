# Baofeng SW-9 firmware research (2026-11-27)

## Hardware (FCC ID 2AJGM-SW9 internal photos)
- Main PCB silkscreen `BF_UV36_V03`; keypad `BF_UV36_KEY_V03`; PTT `BF_UV36_PTT_V01`. Internal codename: UV36 / "UV36PRO".
- RF transceiver: **FD6818** (marking `FD6818 CS4053XA`), same family as the older UV-17 Pro GPS / UV-18 Pro.
- Broadcast/SW receiver: Si4732 (per manual).
- MCU: 48-pin QFN, marking not legible in FCC photos (UV-17 Pro family uses an AT32F415-class part, per OK2MOP).
- Separate BT module, 2.0" TFT, 2500 mAh BC-36UV battery.

## Software
- Factory CPS: `Baofeng_UV-29_PRO_SW-9_CPS_v1.6.1.zip` ("BF-UVPROs CPS", .NET, decompiles cleanly with ILSpy).
- Handshake `PROGRAMCOLORPROU`, radio answers model string `UV36PRO`; same XOR-obfuscated protocol as CHIRP's `baofeng_uv17Pro.py` UV17ProGPS driver.
- CPS freq limits: 136-174 / 220-260 / 350-400 / 400-520 MHz; 10 zones x 100 ch; power levels 3; GPS forced off for SW-9.
- CHIRP: no SW-9 model; vendors say use "UV-17ProGPS".

## Firmware status
- No SW-9 firmware file or updater has been published (Baofeng download page lists CPS/manuals only).
- No custom/open firmware exists. No open firmware supports FD6818 radios yet (RadioFoundry only lists FD6818 DB25-D batches as untested).
- Related tooling: amoxu/Baofeng-UV-5RM-5RH-RE (.BF encrypt/decrypt for this vendor's bootloader family), FD6818 programming guide (glaver.org/blog/UV-17/FD6818.pdf).

## Custom-firmware feasibility (sibling UV-17/18 Pro platform, same FD6818 + KDH vendor stack)
- Leaked factory images `UV17PRO_6818_V1.18`, `UV18PRO_6818_V1.14`, `UV17PRO_401_NRF_V1.11` (.kdhx, amoxu issue #6) decrypt with OK2MOP `bao_fw_tool.py` crypt() (XOR KDHT/RBGI per 1 KB block, blocks 0-1 and last plain). Verified: decrypted blocks disassemble cleanly as Thumb (near-0 invalid opcodes vs 20-60 raw).
- Image: ~118 KB, vector SP 0x20005C80, reset 0x08001279 -> app at 0x08001000 after a 4 KB KDH bootloader. Peripheral layout STM32F1-style (GPIOA 0x40010800) = AT32F415 class (128 KB flash / 32 KB RAM per OK2MOP).
- Bootloader (dumped from UV-18 Pro): marker `HWPRO02`, keys `KDHTRBGI`, uses FLASH regs 0x40022000 + unlock keys; sys-bootloader region holds Artery DFU (so Artery MCU confirmed on UV-18 Pro).
- Update protocol (KDH_Bootloader .NET tool, `BootHelper.cs`/`PackageFmt.cs`): serial, handshake `PROGRAM`+model tag+`U` -> 0x06, `UPDATE` -> 0x06; frames `AA cmd arg lenHi lenLo data crc16(0x1021, over cmd..data) EF`; cmds 0x42 into-boot, 0x01 handshake ("BOOTLOADER"), 0x04 pkg count, 0x03 1 KB data, 0x05 region-2, 0x45 end. Model tag for colour BF radios = `BFCOLORS` (MODELTYPE_BFH802; SW-9 CPS namespace is `BF_H802_CPS`). Only XOR obfuscation, no signature -> unsigned custom images are accepted (OK2MOP ran his own PlatformIO build on a UV-18 Pro this way).
- Template project: DualTachyon RT-890 OEFW / OEFW-community RT-890 custom firmware (KDH colour radio, AT32F421 + BK4819, flashed through the same bootloader family).

## Risks
- No SW-9 stock firmware exists publicly; flashing anything erases it. Need a dump first: SWD (ST-Link/Pico, if RDP is off) or a 1 KB-dumper image (loses first 1 KB of app).
- Wrong image for HW revision -> boots but broken (OK2MOP: UV-18 Pro Max image on UV-18 Pro ran at <10% speed due to missing FM chip). Calibration lives in SPI flash; back it up via CPS first.

## RadioFoundry fit (github.com/RadioFoundry/RadioFoundry, MIT)
- Has an MIT FD6818 driver (`drivers/rf/fd6818`, from DM-32UV/RT10) and ST7789/ST7735 display drivers; platforms only `stm32f4` and `hrc7000`; FM-only boards allowed (`dmr = NULL`).
- Size check (md380 board, arm-gcc 13.3): FM-only default build 300 KB flash / 132 KB RAM; with APRS, debug link, USB, GPS, crash log, P25/NXDN off: 189 KB flash / 105 KB RAM. An AT32F415-class part (128 KB / 32 KB) can't hold it. Upstream port only works if the SW-9 MCU is much bigger.
- Upstream clean-room rule: implementers must not read vendor disassembly/decompiled code; facts enter only as prose in `docs/spec/hardware-<b>.md`.

## P25 Phase 1 receive (user goal: P25 P1 RX only, no DMR)
- RadioFoundry already has it, MIT/ISC: soft C4FM modem (`core/air/air_softmodem.c`, 3.3 KB, any discriminator tap >= 8 kHz), P25 framer/FEC/engine (`core/p25`, `core/fec`), integer IMBE decoder (`core/mbe`). Whole P25 feature incl. TX/encoder ~40 KB flash, ~6.6 KB RAM. Soft modem used 8.5 % CPU on hrc7000 at 8 kHz.
- Upstream build ties `CONFIG_P25` to `CONFIG_DMR=y` (contacts); a lean SW-9 firmware would lift those modules instead.
- On the DM-32UV the receive tap is the HR_C7000 DMR chip's ADC fed by FD6818 AF; the SW-9 has no DMR chip, so the tap must be an MCU ADC on the FD6818 AF line (wiring unknown; may need a wire mod).
- Need flat (no de-emphasis, no 300 Hz HPF) discriminator audio from the FD6818. BK4819-class AF type in 0x47 bits 11:8 has non-audio output types; whether one is flat on the FD6818 is unverified.
- Built (fw/): RadioFoundry P25 RX stack + own glue. Host end-to-end tests pass (bit-exact IMBE frames at 8/48 kHz,
  18 dB SNR, 150 ppm, DC offset; NAC filter). Cortex-M4 soft-float link: 29 KB flash, 10.7 KB RAM.
- tools/kdh_tool.py: KDH package scrambler (checked against the UV-17 Pro V1.18 package) and a dry-run update stream
  (frames, CRC, handshake) with tests; no serial code. Two package formats exist: the UV-17/18 Pro .kdhx files are a
  bare scrambled image, the KDH_Bootloader updater expects a 16-byte two-region header. Region 2 is written to the
  MCU's system-memory config area (per amoxu's UV-5RM notes), so the tool never generates one. Which format the SW-9
  takes is unknown.
- dumper/: 516-byte on-chip flash dumper (UART, CRC-checked records) + tools/recv_dump.py, for a read-protected MCU.
  Host-tested against a fake chip. Defaults from the UV-18 Pro dumper (USART1 PA9/PA10, sysmem 0x1FFFAC00, bare .kdhx); unconfirmed on an SW-9.
- backup/: read-only SWD backup for a Raspberry Pi 400 (bcm2835gpio, peripheral base 0xFE000000, OpenOCD 0.12+).
  Config parses; untested on hardware. Debian's OpenOCD 0.11 has no `adapter gpio` syntax, 0.12 is in Bookworm.

## Live radio results (2026-11-27, owner's SW-9: Radio 1.00 / FW 0.05 / HW 1.00)
- Bluetooth Data mode (BLE `walkie-talkie`, service ffe0, char ffe1): ACKs `PROGRAMCOLORPROU`, ignores `PROGRAMBFCOLORSU`. CPS read works over it: model `UV36PRO`, 33,664-byte settings backup (`tools/ble_probe.py backup`).
- Updater mode: hold SK1 + SK2 at power-on, screen shows "UPDATE...". BLE is off in this mode.
- Side 2-pin Kenwood jack, CH340 cable proven on UV-5R/880S/DM-32 (and RadioFoundry flash): no answer from the factory CPS or `kdh_tool probe`, in normal mode (COLORPRO) or updater mode (COLORPRO, BFCOLORS at 115200, 57600, 9600). TIDRADIO TD-BL-2 BLE dongle (data chars ff01/ff02; ff21/ff22 is the dongle's own channel) also gets no answer in normal mode.
- Conclusion: the side jack appears to carry no serial, so the bootloader's wired port is internal. Next is opening the radio for UART/SWD pads.

## Board inspection (2026-11-27, photos)
- Main PCB `BF_UV36_V03`, dated 2025-02-24. MCU is a 48-pin QFN next to crystal "R24 A9C4"; its top marking is blank or scratched in the photos. 8-pin SOIC "516A-UGLI 542" is near it.
- Back side, behind the MCU, next to the display FPC: an outlined row of 4 square test pads, no parts. The pads show pogo-pin scuffs, which suggests factory programming (SWD or UART). Pinout not yet measured.
- Close-ups: the MCU is a 48-pin QFN (12 pins/side) with no marking at all on top (blank or sanded), so its make can only come from its SWD debug ID. The 8-pin chip in the shielded bay above it is a 3PEAK LM2904B dual op-amp (audio stage; candidate for the RX audio/discriminator path to check later). SOT-23-5 "VKZB" near the MCU is likely its regulator; SOT-23-6 "169 546" sits next to the op-amp.
- Manual (owner read-through): the only programming method documented is wireless (Bluetooth); no wired CPS programming is mentioned. Consistent with the silent side jack. The 4-pad header is the likely factory firmware path.
- The USB-C port is on the battery pack (charging only), so it can't reach the radio's MCU.
- 4-pad levels (good ground on the board): radio on, pads 1/3/4 HIGH and pad 2 floats; radio off, pads 1/3/4 LOW and pad 2 floats. `watch` with a pull: no data bursts on any pad, only power-on edges (a few bounces on 3 and 4).
- SWD tries with SWCLK=pad 2 and SWDIO=pad 3 or pad 4: "cannot read IDR". **Running them keyed the transmitter** (red TX LED each time), so pad 3 or 4 is probably the PTT line (active low). Don't drive pads 3/4 with the battery in and no antenna/dummy load.
- `watch --trace` with 3 PTT presses: pad 4 went low/high 3 times with switch bounce -> **pad 4 = PTT key (active low)**. Pad 3 shows short unexplained bursts (~6 changes) in some runs, none in others; `swd` now refuses to drive pads 3 and 4.
- Serial probe (Pi UART, pad 2 <- Pi TX pin 8, pad 1 -> Pi RX pin 10): KDH hello with BFCOLORS and COLORPRO at 115200/57600/38400/19200/9600 got no answer (serial console disabled; radio mode for the valid run not recorded). Next: pad 3 as radio TX (pin 10), passive listen during boot/PTT/UPDATE, then the probe loop in both modes.
- Pi gotcha: raspi-config can leave `serial-getty@ttyS0` running, which blocks `/dev/serial0` (permission denied) and can eat replies; `sudo systemctl disable --now serial-getty@ttyS0`.
- Serial listen with pad 3 on Pi RX (pin 10): 0 bytes in 30 s; probe loop with pad 3 as RX: no answer at any tag/baud. SWD SWCLK=pad 2 SWDIO=pad 1: "cannot read IDR"; pad 1 read "floats" in that run (was HIGH before; wire check pending). Next: reversed pair 1,2, `pulse 3` to see if pad 3 is reset, then connect-under-reset (`swd --reset-pad 3`).
- Pads 1/2 had bad joints until 2026-11-29 (read "floats"); after resoldering all 4 pads read HIGH on / LOW off, so earlier pad 1/2 serial and SWD results don't count. `watch --trace` over 6 power cycles: pads 1/2/3 rise together at the instant of power-on (hardware pull-ups or supply, no data); pad 4 (PTT) rises ~0.1 s later (firmware pull-up). SWD pairs 2,1 and 1,2 with good joints: "cannot read IDR". Added `swd --allow 3` for the pad-3 pairs.
- Good joints, 2026-11-29: SWD "cannot read IDR" on every ordered pair of pads 1-3 (with pad 3 allowed), and on every pair with the third pad held low as reset. `pulse 3` (pad 3 low 2 s) didn't visibly key TX. So no SWD on these pads at 50 kHz, or the debug port is disabled/locked. Serial on pads 1/2 must be redone (earlier runs had bad joints).
