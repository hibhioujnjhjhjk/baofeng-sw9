#!/bin/sh
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 deerhunter062109
# Run on the Raspberry Pi 400:  ./backup.sh [--srst]
# Reads the SW-9's MCU over SWD and writes nothing to it. Output: sw9-backup-<date>/
set -e
cd "$(dirname "$0")"
command -v openocd >/dev/null || { echo "install it first: sudo apt install openocd"; exit 1; }
openocd --version 2>&1 | grep -q ' 0\.1[2-9]' || { echo "needs OpenOCD 0.12 or newer"; openocd --version; exit 1; }
OUT=sw9-backup-$(date +%Y%m%d-%H%M%S)
mkdir -p "$OUT"
SRST="set NO_SRST 1"
[ "$1" = "--srst" ] && SRST="set USE_SRST 1"
sudo openocd -f pi400-swd.cfg -c "set OUT $OUT" -c "$SRST" -f sw9-target.cfg -f backup.tcl 2>&1 | tee "$OUT/openocd.log"
sudo chown -R "$(id -u):$(id -g)" "$OUT"
if cmp -s "$OUT/flash_a.bin" "$OUT/flash_b.bin"; then
	echo "flash read twice, identical: $(sha256sum "$OUT/flash_a.bin")"
else
	echo "WARNING: the two flash reads differ: check the wiring and run again"
	exit 1
fi
if python3 -c "import sys; d=open(sys.argv[1],'rb').read(); sys.exit(sum(b not in (0, 255) for b in d) > 2048)" "$OUT/flash_a.bin"; then
	echo "WARNING: flash reads as almost all 0xFF/0x00: likely read protection, see the log"
fi
tar czf "$OUT.tar.gz" "$OUT"
echo "done: $OUT.tar.gz  (keep it safe, copy it off the Pi)"
