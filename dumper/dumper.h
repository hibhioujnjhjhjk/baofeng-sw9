// SPDX-License-Identifier: MIT
// Copyright (c) 2026 deerhunter062109
// What the dumper needs to know about the radio, all unconfirmed until the board is traced. Override on the
// command line: make UART_BASE=0x40004400 TX_PORT=A TX_PIN=2 ...
#ifndef SW9_DUMPER_H
#define SW9_DUMPER_H
#include <stdint.h>

#ifdef SW9_HOST	// the host test runs the same code against a fake chip (host_test.c)
uint32_t *sw9_host_reg(uint32_t addr);
void sw9_host_put(uint8_t b);
#define REG32(a)	(*sw9_host_reg((uint32_t)(a)))
#define READ8(a)	(*(uint8_t *)sw9_host_reg((uint32_t)(a)))
#else
#define REG32(a)	(*(volatile uint32_t *)(a))
#define READ8(a)	(*(volatile uint8_t *)(a))
#endif

// AT32F4xx / STM32F1-style peripheral layout, the family the SW-9's relatives use
#define RCC_BASE	0x40021000u
#define RCC_APB2ENR	REG32(RCC_BASE + 0x18)
#define RCC_APB1ENR	REG32(RCC_BASE + 0x1C)
#define GPIO_BASE(p)	(0x40010800u + 0x400u * ((p) - 'A'))
#define FLASH_SIZE_KB	(REG32(0x1FFFF7E0u) & 0xFFFFu)
#define DEV_TYPE	(REG32(0x1FFFF7F3u) & 0xFFu)	// AT32: 4 = F413, 5 = F415, 9 = F421
#define UID_BASE	0x1FFFF7E8u

#ifndef UART_BASE
#define UART_BASE	0x40013800u	// USART1
#endif
#ifndef UART_APB2
#define UART_APB2	1		// USART1 is on APB2, USART2/3 on APB1
#endif
#ifndef UART_CLK_HZ
#define UART_CLK_HZ	8000000u	// the internal oscillator, which the dumper switches back to
#endif
#define RCC_CR		REG32(RCC_BASE + 0x00)
#define RCC_CFGR	REG32(RCC_BASE + 0x04)
#ifndef UART_BAUD
#define UART_BAUD	115200u
#endif
#ifndef SYSMEM_BASE
#define SYSMEM_BASE	0x1FFFAC00u	// as on the UV-18 Pro
#endif
#ifndef SYSMEM_LEN
#define SYSMEM_LEN	(18 * 1024u)
#endif
#ifndef TX_PORT
#define TX_PORT		'A'
#endif
#ifndef TX_PIN
#define TX_PIN		9
#endif
#endif
