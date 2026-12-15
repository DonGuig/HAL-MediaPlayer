/*
 * Parametric EQ: a cascade of biquads. No VLC dependency, so it can be tested on its own.
 * Coefficients from the RBJ Audio EQ Cookbook, as in VLC's param_eq.c.
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of
 * the GNU Lesser General Public License as published by the Free Software Foundation; either
 * version 2.1 of the License, or (at your option) any later version.
 */
#include "peq.h"

#include <math.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

#define PI 3.14159265358979323846
#define FADE_SECONDS 0.02
/* Far below audible: stops a decaying filter from computing with denormals during silence */
#define SILENCE 1e-30

struct biquad {
    double b0, b1, b2, a1, a2;
};

/* The last two samples of a signal, most recent first */
struct history {
    double z1, z2;
};

struct bank {
    int count;
    double gain;
    struct biquad biquads[PEQ_MAX_BANDS];
    /* Per channel, PEQ_MAX_BANDS + 1 signals: the input, then the output of each band.
     * Keeping real signals (direct form 1) lets a new bank take over from another one. */
    struct history *histories;
};

struct peq {
    unsigned rate, channels;
    struct bank banks[2];
    int current;
    unsigned fade_length;
    unsigned fade_left; /* 0: not fading. Otherwise fading to the other bank */
    bool has_pending;
    struct peq_settings pending;
};

static double clamp(double value, double min, double max)
{
    return value < min ? min : value > max ? max : value;
}

static struct biquad make_biquad(const struct peq_band *band, unsigned rate)
{
    double freq = clamp(band->freq, 1.0, rate * 0.475);
    double q = clamp(band->q, 0.05, 100.0);
    double w0 = 2.0 * PI * freq / rate;
    double cosw = cos(w0);
    double alpha = sin(w0) / (2.0 * q);
    double b0, b1, b2, a0, a1 = -2.0 * cosw, a2;

    if (band->type == PEQ_HIGH_PASS) {
        b0 = (1.0 + cosw) / 2.0;
        b1 = -(1.0 + cosw);
        b2 = b0;
        a0 = 1.0 + alpha;
        a2 = 1.0 - alpha;
    } else if (band->type == PEQ_LOW_PASS) {
        b0 = (1.0 - cosw) / 2.0;
        b1 = 1.0 - cosw;
        b2 = b0;
        a0 = 1.0 + alpha;
        a2 = 1.0 - alpha;
    } else {
        double a = pow(10.0, clamp(band->gain_db, -40.0, 40.0) / 40.0);
        b0 = 1.0 + alpha * a;
        b1 = a1;
        b2 = 1.0 - alpha * a;
        a0 = 1.0 + alpha / a;
        a2 = 1.0 - alpha / a;
    }
    return (struct biquad){ b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0 };
}

static void set_bank(struct peq *eq, struct bank *bank, const struct peq_settings *settings)
{
    bank->count = 0;
    bank->gain = 1.0;
    if (!settings->enabled)
        return;
    bank->count = settings->count < 0 ? 0
                : settings->count > PEQ_MAX_BANDS ? PEQ_MAX_BANDS : settings->count;
    bank->gain = pow(10.0, settings->preamp_db / 20.0);
    for (int i = 0; i < bank->count; i++)
        bank->biquads[i] = make_biquad(&settings->bands[i], eq->rate);
}

static struct history *bank_histories(const struct bank *bank, unsigned channel)
{
    return bank->histories + channel * (PEQ_MAX_BANDS + 1);
}

static void start_fade(struct peq *eq, const struct peq_settings *settings)
{
    const struct bank *from = &eq->banks[eq->current];
    struct bank *to = &eq->banks[!eq->current];

    set_bank(eq, to, settings);
    /* Continue from the signals of the current bank. Extra bands start from its output. */
    for (unsigned ch = 0; ch < eq->channels; ch++) {
        const struct history *src = bank_histories(from, ch);
        struct history *dst = bank_histories(to, ch);
        for (int i = 0; i <= PEQ_MAX_BANDS; i++)
            dst[i] = src[i < from->count ? i : from->count];
    }
    eq->fade_left = eq->fade_length;
}

struct peq *peq_new(unsigned rate, unsigned channels, const struct peq_settings *settings)
{
    struct peq *eq = calloc(1, sizeof(*eq));
    if (eq == NULL)
        return NULL;
    eq->rate = rate;
    eq->channels = channels;
    eq->fade_length = (unsigned)(rate * FADE_SECONDS) + 1;
    for (int i = 0; i < 2; i++) {
        eq->banks[i].histories = calloc((size_t)channels * (PEQ_MAX_BANDS + 1), sizeof(struct history));
        if (eq->banks[i].histories == NULL) {
            peq_delete(eq);
            return NULL;
        }
    }
    set_bank(eq, &eq->banks[eq->current], settings);
    return eq;
}

void peq_delete(struct peq *eq)
{
    if (eq == NULL)
        return;
    free(eq->banks[0].histories);
    free(eq->banks[1].histories);
    free(eq);
}

void peq_update(struct peq *eq, const struct peq_settings *settings)
{
    if (eq->fade_left > 0) {
        eq->pending = *settings;
        eq->has_pending = true;
    } else {
        start_fade(eq, settings);
    }
}

static inline double run_bank(const struct bank *bank, struct history *h, double x)
{
    for (int i = 0; i < bank->count; i++) {
        const struct biquad *c = &bank->biquads[i];
        double y = c->b0 * x + c->b1 * h[i].z1 + c->b2 * h[i].z2
                 - c->a1 * h[i + 1].z1 - c->a2 * h[i + 1].z2;
        h[i].z2 = h[i].z1;
        h[i].z1 = x;
        x = y;
    }
    h[bank->count].z2 = h[bank->count].z1;
    h[bank->count].z1 = x;
    return x * bank->gain;
}

static void clean_histories(struct peq *eq, struct bank *bank)
{
    size_t count = (size_t)eq->channels * (PEQ_MAX_BANDS + 1);
    for (size_t i = 0; i < count; i++) {
        struct history *h = &bank->histories[i];
        /* A NaN or infinity in the media would otherwise stay in the filter forever */
        if (!isfinite(h->z1) || fabs(h->z1) < SILENCE)
            h->z1 = 0.0;
        if (!isfinite(h->z2) || fabs(h->z2) < SILENCE)
            h->z2 = 0.0;
    }
}

static void process_fade(struct peq *eq, float *samples, unsigned frames)
{
    const struct bank *from = &eq->banks[eq->current];
    const struct bank *to = &eq->banks[!eq->current];

    for (unsigned n = 0; n < frames; n++) {
        double t = 1.0 - (double)(eq->fade_left - n) / eq->fade_length;
        double mix = t * t * (3.0 - 2.0 * t);
        for (unsigned ch = 0; ch < eq->channels; ch++) {
            double x = *samples;
            double a = run_bank(from, bank_histories(from, ch), x);
            double b = run_bank(to, bank_histories(to, ch), x);
            *samples++ = (float)(a + (b - a) * mix);
        }
    }
    eq->fade_left -= frames;
    if (eq->fade_left == 0)
        eq->current = !eq->current;
}

static void process_steady(struct peq *eq, float *samples, unsigned frames)
{
    const struct bank *bank = &eq->banks[eq->current];

    if (bank->count == 0 && bank->gain == 1.0) {
        /* Nothing to apply: leave the samples as they are, only remember the last two */
        for (unsigned n = frames > 2 ? frames - 2 : 0; n < frames; n++)
            for (unsigned ch = 0; ch < eq->channels; ch++)
                run_bank(bank, bank_histories(bank, ch), samples[n * eq->channels + ch]);
        return;
    }
    for (unsigned ch = 0; ch < eq->channels; ch++) {
        struct history *h = bank_histories(bank, ch);
        for (unsigned n = 0; n < frames; n++) {
            float *sample = &samples[n * eq->channels + ch];
            *sample = (float)run_bank(bank, h, *sample);
        }
    }
}

void peq_process(struct peq *eq, float *samples, unsigned frames)
{
    while (frames > 0) {
        unsigned count = frames;
        if (eq->fade_left > 0) {
            if (count > eq->fade_left)
                count = eq->fade_left;
            process_fade(eq, samples, count);
            if (eq->fade_left == 0 && eq->has_pending) {
                eq->has_pending = false;
                start_fade(eq, &eq->pending);
            }
        } else {
            process_steady(eq, samples, count);
        }
        samples += (size_t)count * eq->channels;
        frames -= count;
    }
    clean_histories(eq, &eq->banks[0]);
    clean_histories(eq, &eq->banks[1]);
}
