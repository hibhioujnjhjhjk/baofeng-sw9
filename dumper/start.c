// SPDX-License-Identifier: MIT
// Copyright (c) 2026 deerhunter062109
#include <stdint.h>

extern uint32_t _estack;
int main_dumper(void);
void Reset_Handler(void) { main_dumper(); for (;;) { } }
static void Default_Handler(void) { for (;;) { } }
__attribute__((section(".isr_vector"), used)) static const void *const vectors[16] = {
	&_estack, Reset_Handler, Default_Handler, Default_Handler, Default_Handler, Default_Handler, Default_Handler,
};
