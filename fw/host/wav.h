// SPDX-License-Identifier: MIT
// Copyright (c) 2026 deerhunter062109
// Minimal 16-bit PCM WAV read/write for the host tools
#ifndef SW9_WAV_H
#define SW9_WAV_H
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static inline void wav_u32(uint8_t *p, uint32_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); p[2] = (uint8_t)(v >> 16); p[3] = (uint8_t)(v >> 24); }
static inline void wav_u16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); }
static inline uint32_t wav_g32(const uint8_t *p) { return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }
static inline uint16_t wav_g16(const uint8_t *p) { return (uint16_t)(p[0] | p[1] << 8); }

// Header for n mono samples; call again with the final n after writing
static inline void wav_header(FILE *f, uint32_t rate, uint32_t n)
{
	uint8_t h[44];
	memcpy(h, "RIFF", 4); wav_u32(h + 4, 36 + n * 2); memcpy(h + 8, "WAVEfmt ", 8);
	wav_u32(h + 16, 16); wav_u16(h + 20, 1); wav_u16(h + 22, 1); wav_u32(h + 24, rate); wav_u32(h + 28, rate * 2);
	wav_u16(h + 32, 2); wav_u16(h + 34, 16); memcpy(h + 36, "data", 4); wav_u32(h + 40, n * 2);
	fseek(f, 0, SEEK_SET);
	fwrite(h, 1, 44, f);
}

// Whole file, first channel only. NULL on error
static inline int16_t *wav_read(const char *path, uint32_t *rate, uint32_t *n)
{
	FILE *f = fopen(path, "rb");
	if (!f)
		return NULL;
	fseek(f, 0, SEEK_END);
	long len = ftell(f);
	fseek(f, 0, SEEK_SET);
	uint8_t *b = malloc((size_t)len);
	if (!b || fread(b, 1, (size_t)len, f) != (size_t)len || len < 12 || memcmp(b, "RIFF", 4) || memcmp(b + 8, "WAVE", 4)) {
		fclose(f); free(b);
		return NULL;
	}
	fclose(f);
	uint16_t ch = 0, bits = 0;
	int16_t *out = NULL;
	for (long at = 12; at + 8 <= len;) {
		uint32_t sz = wav_g32(b + at + 4);
		const uint8_t *d = b + at + 8;
		if (!memcmp(b + at, "fmt ", 4) && sz >= 16) {
			ch = wav_g16(d + 2); *rate = wav_g32(d + 4); bits = wav_g16(d + 14);
		} else if (!memcmp(b + at, "data", 4) && ch && bits == 16) {
			if (at + 8 + (long)sz > len)
				sz = (uint32_t)(len - at - 8);
			*n = sz / 2 / ch;
			out = malloc(*n * sizeof(int16_t) + 2);
			for (uint32_t i = 0; out && i < *n; i++)
				out[i] = (int16_t)wav_g16(d + (size_t)i * 2 * ch);
			break;
		}
		at += 8 + sz + (sz & 1);
	}
	free(b);
	return out;
}
#endif
