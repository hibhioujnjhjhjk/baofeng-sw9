// SPDX-License-Identifier: MIT
// Copyright (c) 2026 deerhunter062109
#include "p25rx.h"
#include <string.h>
#include "air/air_softmodem.h"
#include "p25/p25_engine.h"
#include "mbe/imbe.h"

static struct {
	p25rx_cfg_t cfg;
	uint32_t now_us;
	air_event_cb_t cb;
	void *cb_ctx;
	bool open;
	uint32_t chunks;
	audio_block_cb_t acb;
	void *actx;
} s;
static air_softmodem_t modem;
static p25_engine_t eng;
static p25_voice_mem_t vmem;
static const p25_engine_hooks_t *vh;

// ── The tap: only its description matters, samples come through p25rx_samples ──
static bool bb_start(void) { return true; }
static uint16_t bb_read(int16_t *buf, uint16_t max) { (void)buf; (void)max; return 0; }
static void bb_stop(void) {}
static hal_baseband_t bb = { .rx_channels = 1, .rx_start = bb_start, .rx_read = bb_read, .rx_stop = bb_stop };

// ── A receive-only provider on the soft modem ──
static void modem_out(const air_chunk_t *c, void *ctx)
{
	(void)ctx;
	air_event_t e = { .kind = AIR_EV_RX, .t_us = c->t_us, .chunk = c };

	s.chunks++;
	if (s.cb)
		s.cb(&e, s.cb_ctx);
}
static uint32_t pv_fit(const air_profile_t *p) { return air_softmodem_rx_fit(p, &bb); }
static bool pv_open(const air_profile_t *p, air_event_cb_t cb, void *ctx)
{
	s.cb = cb;
	s.cb_ctx = ctx;
	s.open = air_softmodem_rx_open(&modem, p, s.cfg.rate_hz, s.cfg.counts_per_khz, modem_out, NULL);
	return s.open;
}
static void pv_close(void) { s.open = false; s.cb = NULL; }
static void pv_restart(void) { air_softmodem_rx_reset(&modem); }
static bool pv_tx_begin(void) { return false; }
static bool pv_tx_queue(const air_tx_chunk_t *c) { (void)c; return false; }
static uint8_t pv_tx_space(void) { return 0; }
static void pv_tx_none(void) {}
static uint32_t pv_now(void) { return s.now_us; }
static const hal_air_t provider = {
	.fit = pv_fit, .open = pv_open, .close = pv_close, .rx_restart = pv_restart,
	.tx_begin = pv_tx_begin, .tx_queue = pv_tx_queue, .tx_space = pv_tx_space, .tx_end = pv_tx_none,
	.tx_abort = pv_tx_none, .now_us = pv_now,
	.tx_chunk_syms = AIR_CHUNK_SYMS_MAX, .tx_queue_depth = 1, .time_accuracy_us = 100,
};

// ── Audio: the voice path's stream, pulled by p25rx_audio ──
static bool au_start(audio_block_cb_t cb, void *ctx) { s.acb = cb; s.actx = ctx; return true; }
static void au_stop(void) { s.acb = NULL; }
static const hal_audio_t audio = { .start = au_start, .stop = au_stop };

// ── Hooks: the voice path's, plus the caller's ──
static void h_start(const p25_call_t *c, void *ctx)
{
	vh->rx_start(c, ctx);
	if (s.cfg.call)
		s.cfg.call(c, true, s.cfg.ctx);
}
static void h_update(const p25_call_t *c, void *ctx)
{
	vh->rx_update(c, ctx);
	if (s.cfg.call)
		s.cfg.call(c, true, s.cfg.ctx);
}
static void h_voice(const uint8_t imbe[P25_IMBE_BYTES], uint8_t errs, void *ctx)
{
	vh->rx_voice(imbe, errs, ctx);
	if (s.cfg.frame)
		s.cfg.frame(imbe, errs, s.cfg.ctx);
}
static void h_end(void *ctx)
{
	vh->rx_end(ctx);
	if (s.cfg.call)
		s.cfg.call(&eng.view.rx, false, s.cfg.ctx);
}
static const p25_engine_hooks_t hooks = { .rx_start = h_start, .rx_update = h_update, .rx_voice = h_voice, .rx_end = h_end };

bool p25rx_start(const p25rx_cfg_t *cfg)
{
	memset(&s, 0, sizeof(s));
	s.cfg = *cfg;
	bb.rx_rate_hz = cfg->rate_hz;
	bb.rx_lo_hz = cfg->lo_hz;
	bb.rx_hi_hz = cfg->hi_hz;
	bb.rx_counts_per_khz = cfg->counts_per_khz;
	vh = p25VoiceHooks();
	p25VoiceInit(&audio);
	p25VoiceBegin(&vmem);
	p25_engine_cfg_t ec = { .rx_nac = cfg->nac, .tx_nac = cfg->nac, .rx_tgid = cfg->tgid, .silence = imbe_silence };
	if (!p25_engine_begin(&eng, &provider, &ec, &hooks, NULL)) {
		p25VoiceEnd();
		return false;
	}
	return true;
}

void p25rx_stop(void)
{
	p25_engine_end(&eng);
	p25VoiceEnd();
}

void p25rx_samples(const int16_t *x, uint16_t n, uint32_t t_us)
{
	s.now_us = t_us + (uint32_t)((uint64_t)n * 1000000u / s.cfg.rate_hz);
	if (s.open)
		air_softmodem_rx(&modem, x, n, t_us);
}

bool p25rx_audio(int16_t spk[P25RX_BLOCK])
{
	static const int16_t mic[P25RX_BLOCK];

	p25VoicePoll();
	if (!s.acb) {
		memset(spk, 0, P25RX_BLOCK * sizeof(spk[0]));
		return false;
	}
	s.acb(mic, spk, s.actx);
	return true;
}

void p25rx_stats(p25rx_stats_t *out)
{
	out->call = eng.rx.stats;
	p25VoiceGetStats(&out->voice);
	out->framer = eng.session.fr.stats;
	out->chunks = s.chunks;
}
