// SPDX-License-Identifier: MIT
// Copyright (c) 2026 deerhunter062109
// The SW-9 P25 receive chain on the host: a discriminator recording (WAV, any rate >= 8 kHz, first channel) in,
// decoded speech (8 kHz WAV) out, the calls and counters printed.
//   p25rx_sim in.wav out.wav [--nac 0xF7E] [--tg 0] [--cpk 0] [--lo 0] [--hi 0] [--imbe-out frames.imbe]
//                            [--expect-frames N] [--max-bad N]
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "p25rx.h"
#include "wav.h"

static FILE *imbe_f;

static void on_frame(const uint8_t imbe[P25_IMBE_BYTES], uint8_t errs, void *ctx)
{
	(void)errs; (void)ctx;
	if (imbe_f)
		fwrite(imbe, 1, P25_IMBE_BYTES, imbe_f);
}

static void on_call(const p25_call_t *c, bool active, void *ctx)
{
	static p25_call_t last;
	static bool was;
	double *t = ctx;
	if (active && was && !memcmp(&last, c, sizeof(last)))
		return;
	if (active)
		printf("%8.3f s  call  NAC %03X  %s %u  from %u%s%s\n", *t, c->nac,
		       c->lc.lcf == P25_LCF_UNIT ? "unit" : "TG", c->lc.lcf == P25_LCF_UNIT ? (unsigned)c->lc.dst : c->lc.tgid,
		       (unsigned)c->lc.src, c->late ? "  (late entry)" : "",
		       c->have_alg && c->algid != P25_ALGID_CLEAR ? "  ENCRYPTED" : "");
	else
		printf("%8.3f s  end\n", *t);
	last = *c;
	was = active;
}

int main(int argc, char **argv)
{
	if (argc < 3) {
		fprintf(stderr, "usage: p25rx_sim in.wav out.wav [options]\n");
		return 2;
	}
	unsigned nac = P25_NAC_ANY, tg = 0, cpk = 0, lo = 0, hi = 0;
	long expect = -1, max_bad = -1;
	for (int i = 3; i + 1 < argc; i += 2) {
		const char *k = argv[i], *v = argv[i + 1];
		if (!strcmp(k, "--nac")) nac = (unsigned)strtoul(v, NULL, 0);
		else if (!strcmp(k, "--tg")) tg = (unsigned)strtoul(v, NULL, 0);
		else if (!strcmp(k, "--cpk")) cpk = (unsigned)strtoul(v, NULL, 0);
		else if (!strcmp(k, "--lo")) lo = (unsigned)strtoul(v, NULL, 0);
		else if (!strcmp(k, "--hi")) hi = (unsigned)strtoul(v, NULL, 0);
		else if (!strcmp(k, "--imbe-out")) imbe_f = fopen(v, "wb");
		else if (!strcmp(k, "--expect-frames")) expect = atol(v);
		else if (!strcmp(k, "--max-bad")) max_bad = atol(v);
		else { fprintf(stderr, "unknown option %s\n", k); return 2; }
	}
	uint32_t rate = 0, n = 0;
	int16_t *x = wav_read(argv[1], &rate, &n);
	if (!x || rate < 8000) {
		fprintf(stderr, "%s: not a 16-bit PCM WAV at 8 kHz or more\n", argv[1]);
		return 1;
	}
	double t = 0;
	p25rx_cfg_t cfg = { .rate_hz = rate, .lo_hz = (uint16_t)lo, .hi_hz = (uint16_t)(hi ? hi : (rate / 2 < 6000 ? rate * 9 / 20 : 6000)),
			    .counts_per_khz = (uint16_t)cpk, .nac = (uint16_t)nac, .tgid = (uint16_t)tg,
			    .frame = on_frame, .call = on_call, .ctx = &t };
	if (!p25rx_start(&cfg)) {
		fprintf(stderr, "P25 receive can't start on this tap (rate %u, band %u-%u Hz)\n", rate, cfg.lo_hz, cfg.hi_hz);
		return 1;
	}
	FILE *out = fopen(argv[2], "wb");
	if (!out) { perror(argv[2]); return 1; }
	wav_header(out, 8000, 0);
	uint32_t blk = rate / 50, nout = 0, tail = 50;	// 20 ms of tap per speech block; 1 s of silence to drain
	static int16_t zeros[48000 / 50 * 4];
	for (uint32_t at = 0; at < n || tail--; at += blk) {
		uint32_t m = at < n ? (n - at < blk ? n - at : blk) : blk;
		const int16_t *p = at < n ? x + at : zeros;
		if (m > sizeof(zeros) / sizeof(zeros[0]))
			m = sizeof(zeros) / sizeof(zeros[0]);
		p25rx_samples(p, (uint16_t)m, (uint32_t)((uint64_t)at * 1000000u / rate));
		t = (double)at / rate;
		int16_t spk[P25RX_BLOCK];
		p25rx_audio(spk);
		fwrite(spk, sizeof(int16_t), P25RX_BLOCK, out);
		nout += P25RX_BLOCK;
		if (at >= n && !tail)
			break;
	}
	wav_header(out, 8000, nout);
	fclose(out);
	if (imbe_f)
		fclose(imbe_f);
	p25rx_stats_t st;
	p25rx_stats(&st);
	p25rx_stop();
	printf("units %u  calls %u  voice frames %u (bad %u)  played %u  concealed %u  syncs %u  locks %u\n",
	       st.call.units, st.call.calls, st.call.voice, st.call.voice_bad, st.voice.rx_frames, st.voice.rx_concealed,
	       st.framer.syncs, st.framer.locks);
	free(x);
	if (expect >= 0 && (long)st.voice.rx_frames < expect) {
		fprintf(stderr, "FAIL: %u frames played, expected %ld\n", st.voice.rx_frames, expect);
		return 1;
	}
	if (max_bad >= 0 && (long)st.call.voice_bad > max_bad) {
		fprintf(stderr, "FAIL: %u bad frames, at most %ld\n", st.call.voice_bad, max_bad);
		return 1;
	}
	return 0;
}
