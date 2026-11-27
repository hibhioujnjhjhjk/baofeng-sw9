/* SPDX-License-Identifier: MIT */
/* Copyright (c) 2026 deerhunter062109 */
/* ASSUMED memory map (from the UV-17/18 Pro relatives, not yet confirmed on an SW-9): 128 KB flash with a 4 KB
   vendor bootloader at 0x08000000, the application from 0x08001000; 32 KB RAM */
MEMORY {
	FLASH (rx) : ORIGIN = 0x08001000, LENGTH = 124K
	RAM (rwx)  : ORIGIN = 0x20000000, LENGTH = 32K
}
_estack = ORIGIN(RAM) + LENGTH(RAM);
SECTIONS {
	.isr_vector : { KEEP(*(.isr_vector)) } > FLASH
	.text : { *(.text*) *(.rodata*) . = ALIGN(4); } > FLASH
	.ARM.exidx : { *(.ARM.exidx*) } > FLASH
	_sidata = LOADADDR(.data);
	.data : { _sdata = .; *(.data*) . = ALIGN(4); _edata = .; } > RAM AT > FLASH
	.bss (NOLOAD) : { _sbss = .; *(.bss*) *(COMMON) . = ALIGN(4); _ebss = .; } > RAM
	.stack (NOLOAD) : { . = ALIGN(8); . += 4K; } > RAM
}
