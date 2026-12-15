/*
 * Parametric EQ: a cascade of biquads. No VLC dependency, so it can be tested on its own.
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of
 * the GNU Lesser General Public License as published by the Free Software Foundation; either
 * version 2.1 of the License, or (at your option) any later version.
 */
#ifndef HALMP_PEQ_H
#define HALMP_PEQ_H

#define PEQ_MAX_BANDS 10

enum peq_type { PEQ_BELL = 0, PEQ_HIGH_PASS = 1, PEQ_LOW_PASS = 2 };

/* Same layout as Band in utils/equalizer.py */
struct peq_band {
    int type;
    double freq;    /* Hz */
    double gain_db; /* bell only */
    double q;
};

struct peq_settings {
    int enabled;
    double preamp_db;
    int count;
    struct peq_band bands[PEQ_MAX_BANDS];
};

struct peq;

/* Returns NULL when out of memory */
struct peq *peq_new(unsigned rate, unsigned channels, const struct peq_settings *settings);
void peq_delete(struct peq *eq);

/* Crossfades to the new settings. During a crossfade, they wait for it to end. */
void peq_update(struct peq *eq, const struct peq_settings *settings);

/* Processes interleaved samples in place */
void peq_process(struct peq *eq, float *samples, unsigned frames);

#endif
