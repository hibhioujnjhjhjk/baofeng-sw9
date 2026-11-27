// SPDX-License-Identifier: MIT
// Copyright (c) 2026 deerhunter062109
// Test signal: 8 kHz speech (raw s16le) -> IMBE -> a P25 Phase 1 voice call -> C4FM -> the discriminator output a
// receiver would see, as a WAV, with noise, offset and clock error. The P25 and vocoder parts are RadioFoundry's.
//   p25gen in.pcm out.wav [--rate 48000] [--snr 30] [--cpk 2000] [--offset 0] [--ppm 0] [--nac 0x293]
//                         [--tg 1] [--src 1234567] [--imbe-out frames.imbe]
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "p25/p25.h"
#include "air/air_syms.h"
#include "mbe/imbe.h"
#include "mbe/mbe_est.h"
#include "wav.h"

#define SPAN	8	// pulse half-length in symbols
#define ALPHA	0.2
#define RS	4800.0

static uint64_t rng_s = 0x9E3779B97F4A7C15ull;
static double gauss(void)
{
	double u, v;
	do {
		rng_s ^= rng_s << 13; rng_s ^= rng_s >> 7; rng_s ^= rng_s << 17;
		u = ((rng_s >> 11) + 1.0) / 9007199254740993.0;
		rng_s ^= rng_s << 13; rng_s ^= rng_s >> 7; rng_s ^= rng_s << 17;
		v = (rng_s >> 11) / 9007199254740992.0;
	} while (u <= 0);
	return sqrt(-2 * log(u)) * cos(2 * M_PI * v);
}

// The C4FM frequency pulse: raised cosine x the inverse of the integrate and dump's sinc, so a one-symbol average
// of it is the raised cosine (zero ISI), sampled at `step` symbols per tap
static double *pulse(double step, int *len)
{
	int half = (int)ceil(SPAN / step);
	double *h = calloc((size_t)(2 * half + 1), sizeof(double));
	const int NF = 2000;
	double fmax = (1 + ALPHA) / 2;	// in units of RS
	for (int i = -half; i <= half; i++) {
		double t = i * step, acc = 0;
		for (int k = 0; k < NF; k++) {
			double f = (k + 0.5) * fmax / NF, rc;
			if (f <= (1 - ALPHA) / 2)
				rc = 1;
			else
				rc = 0.5 * (1 + cos(M_PI / ALPHA * (f - (1 - ALPHA) / 2)));
			double x = M_PI * f;
			acc += 2 * rc * (x / sin(x)) * cos(2 * M_PI * f * t);
		}
		h[i + half] = acc * fmax / NF;
	}
	*len = 2 * half + 1;
	return h;
}

int main(int argc, char **argv)
{
	if (argc < 3) {
		fprintf(stderr, "usage: p25gen in.pcm out.wav [options]\n");
		return 2;
	}
	double rate = 48000, snr = 30, cpk = 2000, offset = 0, ppm = 0;
	unsigned nac = 0x293, tg = 1, src = 1234567;
	const char *imbe_out = NULL;
	for (int i = 3; i + 1 < argc; i += 2) {
		const char *k = argv[i], *v = argv[i + 1];
		if (!strcmp(k, "--rate")) rate = atof(v);
		else if (!strcmp(k, "--snr")) snr = atof(v);
		else if (!strcmp(k, "--cpk")) cpk = atof(v);
		else if (!strcmp(k, "--offset")) offset = atof(v);
		else if (!strcmp(k, "--ppm")) ppm = atof(v);
		else if (!strcmp(k, "--nac")) nac = (unsigned)strtoul(v, NULL, 0);
		else if (!strcmp(k, "--tg")) tg = (unsigned)strtoul(v, NULL, 0);
		else if (!strcmp(k, "--src")) src = (unsigned)strtoul(v, NULL, 0);
		else if (!strcmp(k, "--imbe-out")) imbe_out = v;
		else { fprintf(stderr, "unknown option %s\n", k); return 2; }
	}
	FILE *in = fopen(argv[1], "rb");
	if (!in) { perror(argv[1]); return 1; }
	fseek(in, 0, SEEK_END);
	long nb = ftell(in);
	fseek(in, 0, SEEK_SET);
	int16_t *pcm = malloc((size_t)nb + 2);
	if (fread(pcm, 1, (size_t)nb, in) != (size_t)nb) { fclose(in); return 1; }
	fclose(in);
	uint32_t nframes = (uint32_t)(nb / 2 / MBE_FRAME_LEN);

	// Speech to IMBE frames
	static imbe_state_t qs;
	static mbe_est_state_t est;
	static mbe_params_t pr;
	static int32_t buf[MBE_BUF_WORDS];
	imbe_enc_mem_t em = { .s = &qs, .est = &est, .p = &pr, .buf = buf };
	imbe_enc_init(&em);
	uint8_t (*frames)[IMBE_BYTES] = malloc((size_t)nframes * IMBE_BYTES + 1);
	for (uint32_t i = 0; i < nframes; i++)
		imbe_enc_frame(&em, pcm + (size_t)i * MBE_FRAME_LEN, frames[i]);
	if (imbe_out) {
		FILE *f = fopen(imbe_out, "wb");
		fwrite(frames, IMBE_BYTES, nframes, f);
		fclose(f);
	}

	// The call, symbol by symbol
	static p25_call_tx_t t;
	p25_lc_t lc = { .lcf = P25_LCF_GROUP, .tgid = (uint16_t)tg, .src = src };
	p25_call_tx_begin(&t, (uint16_t)nac, &lc, P25_SS_UNKNOWN);
	size_t cap = 1 << 16, nsym = 0;
	int8_t *sym = malloc(cap);
	uint32_t fi = 0;
	bool ended = false;
	for (int guard = 0; guard < 1000000; guard++) {
		uint16_t first, n = p25_call_tx_ready(&t, &first);
		if (n) {
			if (nsym + n > cap)
				sym = realloc(sym, cap *= 2);
			for (uint16_t k = 0; k < n; k++)
				sym[nsym++] = air_sym_level(air_sym_get(t.unit, (uint16_t)(first + k)));
			p25_call_tx_sent(&t, n);
			continue;
		}
		if (p25_call_tx_done(&t))
			break;
		if (!ended && fi < nframes && p25_call_tx_wants_voice(&t)) {
			p25_call_tx_voice(&t, frames[fi++]);
		} else if (!ended) {
			p25_call_tx_end(&t, imbe_silence);
			ended = true;
		} else {
			fprintf(stderr, "transmitter stalled\n");
			return 1;
		}
	}

	// C4FM: levels x 600 Hz through the pulse, sampled at rate on a clock off by ppm, then noise and offset
	double sps = RS / rate;	// symbols per output sample
	int plen;
	const int OS = 16;	// pulse table oversampling per output sample
	double *h = pulse(sps / OS, &plen);
	int phalf = plen / 2;
	double lead_s = 0.3, tail_s = 0.3;
	uint32_t nout = (uint32_t)((lead_s + tail_s) * rate + nsym / sps);
	FILE *out = fopen(argv[2], "wb");
	if (!out) { perror(argv[2]); return 1; }
	wav_header(out, (uint32_t)rate, nout);
	double sigma_hz = 1800.0 / pow(10, snr / 20), scale = cpk / 1000.0;
	for (uint32_t i = 0; i < nout; i++) {
		double ts = (i / rate - lead_s) * RS * (1 + ppm * 1e-6);	// in symbols
		double hz = 0;
		long k0 = (long)floor(ts) - SPAN, k1 = (long)ceil(ts) + SPAN;
		for (long k = k0; k <= k1; k++) {
			if (k < 0 || (size_t)k >= nsym)
				continue;
			double d = (ts - k) * OS / sps;
			long j = lround(d) + phalf;
			if (j >= 0 && j < plen)
				hz += sym[k] * 600.0 * h[j];
		}
		bool carrier = ts >= -2 && ts < nsym + 2;
		hz += carrier ? sigma_hz * gauss() : 3000 * gauss();	// no carrier: discriminator noise
		double v = hz * scale + offset;
		int16_t s16 = (int16_t)(v > 32767 ? 32767 : v < -32768 ? -32768 : lround(v));
		uint8_t b[2];
		wav_u16(b, (uint16_t)s16);
		fwrite(b, 1, 2, out);
	}
	wav_header(out, (uint32_t)rate, nout);
	fclose(out);
	printf("p25gen: %u voice frames, %zu symbols, %u samples at %.0f Hz, NAC %03X TG %u SRC %u\n",
	       nframes, nsym, nout, rate, nac, tg, src);
	return 0;
}
