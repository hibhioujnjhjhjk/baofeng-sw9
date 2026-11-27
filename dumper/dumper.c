// SPDX-License-Identifier: MIT
// Copyright (c) 2026 deerhunter062109
// Flash dumper: a throwaway firmware that reads the radio's own flash and sends it out the programming cable.
// It runs on the chip, so read protection doesn't stop it. It writes nothing. Flashing it overwrites the start of
// the stock firmware, which is the point: it's for when the debugger can't read the chip.
//
// Output: "SW9DUMP1" then, for each 256-byte chunk, a record
//   "R" addr(4, little endian) len(2) data(len) crc16(2)    CRC-16/XMODEM over addr..data
// ending with "SW9DONE.". tools/recv_dump.py turns that back into .bin files.
#include "dumper.h"

// Back to the internal oscillator, undivided, so the baud rate is known whatever the bootloader left running
static void clock_reset(void)
{
	RCC_CR |= 1u << 0;			// HSION
	while (!(RCC_CR & (1u << 1)))		// HSIRDY
		;
	RCC_CFGR &= ~3u;			// system clock = HSI
	while (RCC_CFGR & (3u << 2))
		;
	RCC_CFGR &= ~0x3FF0u;			// AHB, APB1, APB2 prescalers = 1
	RCC_CR &= ~(1u << 24);			// PLL off
}

static void uart_init(void)
{
	RCC_APB2ENR |= 1u << (2 + (TX_PORT - 'A'));	// the port's clock
#if UART_APB2
	RCC_APB2ENR |= 1u << 14;			// USART1
#else
	RCC_APB1ENR |= 1u << (17 + ((UART_BASE - 0x40004400u) / 0x400u));
#endif
	// push-pull alternate function, 50 MHz: CRL/CRH nibble = 0xB
	uint32_t cr = GPIO_BASE(TX_PORT) + (TX_PIN < 8 ? 0x00 : 0x04);	// CRL / CRH
	uint32_t sh = (TX_PIN % 8) * 4;
	REG32(cr) = (REG32(cr) & ~(0xFu << sh)) | (0xBu << sh);

	REG32(UART_BASE + 0x08) = (UART_CLK_HZ + UART_BAUD / 2) / UART_BAUD;	// BRR
	REG32(UART_BASE + 0x0C) = (1u << 13) | (1u << 3);			// CR1: UE, TE
}

static void put(uint8_t b)
{
#ifdef SW9_HOST
	sw9_host_put(b);
#else
	while (!(REG32(UART_BASE + 0x00) & (1u << 7)))	// SR.TXE
		;
	REG32(UART_BASE + 0x04) = b;
#endif
}

static uint16_t crc;

static void emit(uint8_t b)
{
	crc ^= (uint16_t)b << 8;
	for (int i = 0; i < 8; i++)
		crc = (crc & 0x8000) ? (uint16_t)((crc << 1) ^ 0x1021) : (uint16_t)(crc << 1);
	put(b);
}

static void region(uint32_t addr, uint32_t len)
{
	for (uint32_t at = addr; at < addr + len; at += 256) {
		uint16_t n = addr + len - at < 256 ? (uint16_t)(addr + len - at) : 256;
		put('R');
		crc = 0;
		for (int i = 0; i < 4; i++)
			emit((uint8_t)(at >> (8 * i)));
		emit((uint8_t)n);
		emit((uint8_t)(n >> 8));
		for (uint16_t i = 0; i < n; i++)
			emit(READ8(at + i));
		uint16_t c = crc;
		put((uint8_t)(c >> 8));
		put((uint8_t)c);
	}
}

int main_dumper(void)
{
	clock_reset();
	uart_init();
	for (const char *p = "SW9DUMP1"; *p; p++)
		put((uint8_t)*p);
	region(0x1FFFF7E0, 256);		// chip ID, flash size, UID (also 0x1FFFF7F3 device type)
	uint32_t kb = FLASH_SIZE_KB;
	if (kb < 16 || kb > 1024)
		kb = 128;
	region(0x08000000, kb * 1024);		// the bootloader and the stock firmware
	// Last, because a region this chip doesn't have faults and hangs the dumper, by which point the flash is
	// already out: the system memory (the updater's second region lives here; 0x1FFFAC00 on the UV-18 Pro,
	// 0x1FFFE400 on the UV-5RM) and the user system data at 0x1FFFF800
	region(SYSMEM_BASE, SYSMEM_LEN);
	region(0x1FFFF800, 256);
	for (const char *p = "SW9DONE."; *p; p++)
		put((uint8_t)*p);
#ifndef SW9_HOST
	for (;;)
		;
#endif
	return 0;
}
