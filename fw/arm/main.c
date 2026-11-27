// SPDX-License-Identifier: MIT
// Copyright (c) 2026 deerhunter062109
// Size and fit check for the SW-9 target: the P25 receive chain linked as it would run on the radio, with the
// board's ADC tap and speaker output stubbed (the real pins are not known yet).
#include <stdint.h>
#include <string.h>
#include "p25rx.h"

extern uint32_t _sidata, _sdata, _edata, _sbss, _ebss, _estack;
int main(void);

void Reset_Handler(void)
{
	memcpy(&_sdata, &_sidata, (size_t)((uint8_t *)&_edata - (uint8_t *)&_sdata));
	memset(&_sbss, 0, (size_t)((uint8_t *)&_ebss - (uint8_t *)&_sbss));
	main();
	for (;;) {
	}
}
static void Default_Handler(void) { for (;;) { } }
__attribute__((section(".isr_vector"), used)) static const void *const vectors[16] = {
	&_estack, Reset_Handler, Default_Handler, Default_Handler, Default_Handler, Default_Handler, Default_Handler,
};

// Stubs until the board is known: an ADC DMA half-buffer of discriminator samples, a speaker DAC/PWM block
static volatile int16_t adc_half[160];
static volatile int16_t spk_out[P25RX_BLOCK];

int main(void)
{
	p25rx_cfg_t cfg = { .rate_hz = 8000, .hi_hz = 3600, .nac = P25_NAC_ANY };
	if (!p25rx_start(&cfg))
		for (;;) {
		}
	for (uint32_t t = 0;; t += 20000) {
		int16_t x[160], spk[P25RX_BLOCK];
		for (int i = 0; i < 160; i++)
			x[i] = adc_half[i];
		p25rx_samples(x, 160, t);
		p25rx_audio(spk);
		for (int i = 0; i < P25RX_BLOCK; i++)
			spk_out[i] = spk[i];
	}
}
