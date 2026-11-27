// SPDX-License-Identifier: MIT
// Copyright (c) 2026 deerhunter062109
// P25 Phase 1 conventional receive from a discriminator tap: samples in, 8 kHz speech blocks out. The soft modem,
// framer, call layer and voice decoder are RadioFoundry's (third_party/radiofoundry); this is the provider that feeds
// them and the glue around them. No RTOS call: the caller feeds samples and pulls a 20 ms block every 20 ms.
#ifndef SW9_P25RX_H
#define SW9_P25RX_H
#include <stdbool.h>
#include <stdint.h>
#include "p25/p25.h"
#include "p25/p25Voice.h"

#define P25RX_BLOCK	160	// speech samples per 20 ms block, 8 kHz

typedef struct {
	uint32_t rate_hz;		// tap sample rate, 8000 or more
	uint16_t lo_hz, hi_hz;		// tap -3 dB band (lo 0 = DC coupled)
	uint16_t counts_per_khz;	// tap scale, 0 unknown
	uint16_t nac;			// P25_NAC_ANY for all
	uint16_t tgid;			// 0 every call
	// optional: every received voice frame (88 bits) with its FEC error byte
	void (*frame)(const uint8_t imbe[P25_IMBE_BYTES], uint8_t errs, void *ctx);
	// optional: a call started or its fields changed (active false: it ended)
	void (*call)(const p25_call_t *c, bool active, void *ctx);
	void *ctx;
} p25rx_cfg_t;

typedef struct {
	p25_call_stats_t call;
	p25_voice_stats_t voice;
	air_framer_stats_t framer;
	uint32_t chunks;
} p25rx_stats_t;

bool p25rx_start(const p25rx_cfg_t *cfg);
void p25rx_stop(void);
// n tap samples, the first taken at t_us
void p25rx_samples(const int16_t *x, uint16_t n, uint32_t t_us);
// Once per 20 ms: one block of speech (silence when no call plays). True while the voice stream runs
bool p25rx_audio(int16_t spk[P25RX_BLOCK]);
void p25rx_stats(p25rx_stats_t *out);
#endif
