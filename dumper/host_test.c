// SPDX-License-Identifier: MIT
// Copyright (c) 2026 deerhunter062109
// Runs the dumper's own code against a fake chip and writes its serial output to a file, so the receiver
// (tools/recv_dump.py) is tested against the real thing.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "dumper.h"

#define FLASH_KB	64
static uint32_t junk;
static uint8_t flash[FLASH_KB * 1024], sysmem[SYSMEM_LEN], usd[256], info[256];
static FILE *out;

uint32_t *sw9_host_reg(uint32_t addr)
{
	static uint32_t sr = 1u << 7;	// TXE always set
	if (addr >= 0x08000000 && addr < 0x08000000 + sizeof(flash))
		return (uint32_t *)(flash + (addr - 0x08000000));
	if (addr >= SYSMEM_BASE && addr < SYSMEM_BASE + sizeof(sysmem))
		return (uint32_t *)(sysmem + (addr - SYSMEM_BASE));
	if (addr >= 0x1FFFF800 && addr < 0x1FFFF800 + sizeof(usd))
		return (uint32_t *)(usd + (addr - 0x1FFFF800));
	if (addr >= 0x1FFFF7E0 && addr < 0x1FFFF7E0 + sizeof(info))
		return (uint32_t *)(info + (addr - 0x1FFFF7E0));
	static uint32_t rcc_cr, rcc_cfgr;
	if (addr == UART_BASE)
		return &sr;
	if (addr == RCC_BASE) {
		rcc_cr |= 1u << 1;	// HSIRDY
		return &rcc_cr;
	}
	if (addr == RCC_BASE + 4)
		return &rcc_cfgr;
	return &junk;
}
void sw9_host_put(uint8_t b) { fputc(b, out); }
int main(int argc, char **argv)
{
	if (argc != 4) {
		fprintf(stderr, "usage: host_test stream.bin flash.bin sysmem.bin\n");
		return 2;
	}
	for (size_t i = 0; i < sizeof(flash); i++)
		flash[i] = (uint8_t)(i * 31 + (i >> 8));
	for (size_t i = 0; i < sizeof(sysmem); i++)
		sysmem[i] = (uint8_t)(255 - i);
	memcpy(info, &(uint32_t){ FLASH_KB }, 4);
	out = fopen(argv[1], "wb");
	extern int main_dumper(void);
	main_dumper();
	fclose(out);
	FILE *f = fopen(argv[2], "wb"); fwrite(flash, 1, sizeof(flash), f); fclose(f);
	f = fopen(argv[3], "wb"); fwrite(sysmem, 1, sizeof(sysmem), f); fclose(f);
	return 0;
}
