#!/bin/sh
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 deerhunter062109
# End-to-end P25 receive tests on generated C4FM: speech -> IMBE -> P25 call -> discriminator WAV -> p25rx -> frames
set -e
cd "$(dirname "$0")/.."
B=build/test; mkdir -p $B
V=tests/data/test_transmission.pcm
pass=0
run() {	# name, gen options, rx options, min frames played, max bad frames, exact (1: frames bit-exact from the start)
	./build/p25gen $V $B/$1.wav --imbe-out $B/$1_tx.imbe $2 >/dev/null
	./build/p25rx_sim $B/$1.wav $B/$1_out.wav --imbe-out $B/$1_rx.imbe --expect-frames $4 --max-bad $5 $3 > $B/$1.log \
		|| { cat $B/$1.log; echo "FAIL $1"; exit 1; }
	if [ "$6" = 1 ]; then
		cmp -n "$(stat -c %s $B/$1_tx.imbe)" $B/$1_tx.imbe $B/$1_rx.imbe >/dev/null || { echo "FAIL $1: frames differ"; exit 1; }
	fi
	echo "ok   $1: $(tail -1 $B/$1.log)"
	pass=$((pass + 1))
}
run clean48k     "--rate 48000 --snr 40"                    "--cpk 2000" 104 0 1
run clean8k      "--rate 8000 --snr 40"                     "--cpk 2000" 104 0 1
run unknown_scale "--rate 48000 --snr 40 --cpk 1300"        ""           90  0 0
run noisy        "--rate 48000 --snr 18"                    "--cpk 2000" 95  4 0
run clock_offset "--rate 48000 --snr 30 --ppm 150 --offset 900" "--cpk 2000" 104 0 1
run nac_filter_other "--rate 48000 --nac 0x123"             "--cpk 2000 --nac 0x293" 0 0 0
grep -q 'played 0 ' $B/nac_filter_other.log || { echo "FAIL nac_filter_other: a call of another NAC played"; exit 1; }
echo "all $pass passed"
