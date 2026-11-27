# SPDX-License-Identifier: MIT
# Copyright (c) 2026 deerhunter062109
RF      := third_party/radiofoundry
B       := build
CFLAGS  ?= -O2 -g
CFLAGS  += -std=gnu11 -Wall -Wextra -Wno-unused-parameter -Wshadow -Werror -Isrc -I$(RF)/core -I$(RF)/hal
RFSRC   := $(RF)/core/air/air_framer.c $(RF)/core/air/air_session.c $(RF)/core/air/air_softmodem.c \
           $(RF)/core/p25/p25_unit.c $(RF)/core/p25/p25_rx.c $(RF)/core/p25/p25_call.c $(RF)/core/p25/p25_engine.c \
           $(RF)/core/p25/p25Voice.c $(wildcard $(RF)/core/mbe/*.c) \
           $(RF)/core/fec/golay.c $(RF)/core/fec/hamming.c $(RF)/core/fec/rs63.c $(RF)/core/fec/gf64.c \
           $(RF)/core/fec/bch63.c $(RF)/core/fec/trellis.c
RXSRC   := src/p25rx.c $(RFSRC)
HDRS    := $(wildcard src/*.h host/*.h $(RF)/core/*/*.h $(RF)/hal/*.h $(RF)/core/*.h)

.PHONY: all host test clean
all host: $(B)/p25gen $(B)/p25rx_sim

$(B)/p25gen: host/p25gen.c $(RFSRC) $(HDRS)
	@mkdir -p $(B)
	$(CC) $(CFLAGS) -Ihost -o $@ host/p25gen.c $(RFSRC) -lm
$(B)/p25rx_sim: host/p25rx_sim.c $(RXSRC) $(HDRS)
	@mkdir -p $(B)
	$(CC) $(CFLAGS) -Ihost -o $@ host/p25rx_sim.c $(RXSRC) -lm

V := tests/data/test_transmission.pcm
test: host
	tests/run.sh
clean:
	rm -rf $(B)

# Target build for the SW-9 (Cortex-M4, no FPU assumed): proves the receive chain fits. Not flashable yet
ARMCC   ?= arm-none-eabi-gcc
ACFLAGS := -mcpu=cortex-m4 -mthumb -mfloat-abi=soft -Os -g -ffunction-sections -fdata-sections -std=gnu11 -Wall \
           -Wextra -Wno-unused-parameter -Wshadow -Werror -Isrc -I$(RF)/core -I$(RF)/hal
.PHONY: arm
arm: $(B)/sw9_p25rx.elf
$(B)/sw9_p25rx.elf: arm/main.c arm/sw9.ld $(RXSRC) $(HDRS)
	@mkdir -p $(B)
	$(ARMCC) $(ACFLAGS) -flto -o $@ arm/main.c $(RXSRC) -Tarm/sw9.ld -nostartfiles --specs=nano.specs \
		-Wl,--gc-sections -Wl,--print-memory-usage
	arm-none-eabi-size $@
