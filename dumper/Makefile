# SPDX-License-Identifier: MIT
# Copyright (c) 2026 deerhunter062109
# make                     # the defaults below, all unconfirmed on an SW-9
# make UART_BASE=0x40004400 UART_APB2=0 TX_PORT=A TX_PIN=2 UART_CLK_HZ=8000000
CC      := arm-none-eabi-gcc
CPU     ?= -mcpu=cortex-m4 -mthumb -mfloat-abi=soft
DEFS    := $(foreach v,UART_BASE UART_APB2 UART_CLK_HZ UART_BAUD TX_PORT TX_PIN SYSMEM_BASE SYSMEM_LEN,$(if $($(v)),-D$(v)=$($(v))))
CFLAGS  := $(CPU) -Os -ffreestanding -ffunction-sections -std=gnu11 -Wall -Wextra -Werror $(DEFS)
all: dumper.bin
dumper.elf: dumper.c start.c dumper.ld dumper.h
	$(CC) $(CFLAGS) -o $@ dumper.c start.c -Tdumper.ld -nostdlib -Wl,--gc-sections
	arm-none-eabi-size $@
dumper.bin: dumper.elf
	arm-none-eabi-objcopy -O binary $< $@
	@echo "$$(stat -c %s $@) bytes; package it: python3 ../tools/kdh_tool.py pack $@ dumper.kdhx"
clean:
	rm -f host_test
	rm -f dumper.elf dumper.bin dumper.kdhx host_test

# Host check: the dumper's code against a fake chip, decoded back by the receiver
.PHONY: test
test: host_test
	./host_test /tmp/sw9_stream.bin /tmp/sw9_flash.bin /tmp/sw9_sysmem.bin
	python3 ../tools/recv_dump.py --from-file /tmp/sw9_stream.bin --out /tmp/sw9_recv
	cmp /tmp/sw9_recv/flash_08000000.bin /tmp/sw9_flash.bin
	cmp /tmp/sw9_recv/sysmem_1fffac00.bin /tmp/sw9_sysmem.bin
	@echo "dumper: output decodes back byte for byte"
host_test: host_test.c dumper.c dumper.h
	cc -O2 -std=gnu11 -Wall -Wextra -Werror -DSW9_HOST -I. -o $@ host_test.c dumper.c
