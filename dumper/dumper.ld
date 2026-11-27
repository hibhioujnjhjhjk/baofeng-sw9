/* SPDX-License-Identifier: MIT */
/* Copyright (c) 2026 deerhunter062109 */
/* The application area the vendor bootloader flashes to. Kept to 2 KB so it overwrites as little of the stock
   firmware as possible (the rest stays on the chip and is read out by this very dumper). */
MEMORY {
	FLASH (rx) : ORIGIN = 0x08001000, LENGTH = 2K
	RAM (rwx)  : ORIGIN = 0x20000000, LENGTH = 8K
}
_estack = ORIGIN(RAM) + LENGTH(RAM);
SECTIONS {
	.isr_vector : { KEEP(*(.isr_vector)) } > FLASH
	.text : { *(.text*) *(.rodata*) } > FLASH
	.bss (NOLOAD) : { *(.bss*) *(COMMON) } > RAM
	/DISCARD/ : { *(.ARM.exidx*) *(.data*) }
}
