/*
 * VLC audio filter around the parametric EQ in peq.c, for VLC 3.0.x.
 *
 * VLC's own param_eq reads its settings once, when the filter opens. Here the server, which runs
 * libVLC in its own process, also loads this file with ctypes and calls halmp_peq_set().
 *
 * libVLC ignores --audio-filter: the only filter a media player can add is "equalizer", with
 * libvlc_media_player_set_equalizer(). So this filter takes that name, with a higher score than
 * VLC's graphic equalizer (0), which makes VLC choose this one.
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of
 * the GNU Lesser General Public License as published by the Free Software Foundation; either
 * version 2.1 of the License, or (at your option) any later version.
 */
#ifdef HAVE_CONFIG_H
# include "config.h"
#endif

#define MODULE_STRING "halmp_peq"
/* Only used by VLC to translate the descriptions */
#define N_(str) (str)

#include <pthread.h>
#include <stdlib.h>

#include <vlc_common.h>
#include <vlc_plugin.h>
#include <vlc_aout.h>
#include <vlc_block.h>
#include <vlc_filter.h>

#include "peq.h"

/* Kept for the life of the process: VLC creates a new filter at each start of the media */
static pthread_mutex_t settings_lock = PTHREAD_MUTEX_INITIALIZER;
static struct peq_settings settings;
static unsigned settings_version;

struct filter_sys_t {
    struct peq *eq;
    unsigned version;
};

__attribute__((visibility("default")))
void halmp_peq_set(int enabled, double preamp_db, const struct peq_band *bands, int count)
{
    if (count < 0)
        count = 0;
    if (count > PEQ_MAX_BANDS)
        count = PEQ_MAX_BANDS;
    pthread_mutex_lock(&settings_lock);
    settings.enabled = enabled;
    settings.preamp_db = preamp_db;
    settings.count = count;
    for (int i = 0; i < count; i++)
        settings.bands[i] = bands[i];
    settings_version++;
    pthread_mutex_unlock(&settings_lock);
}

static block_t *Process(filter_t *filter, block_t *block)
{
    filter_sys_t *sys = filter->p_sys;
    struct peq_settings changed;
    bool has_changed;

    pthread_mutex_lock(&settings_lock);
    has_changed = sys->version != settings_version;
    if (has_changed) {
        changed = settings;
        sys->version = settings_version;
    }
    pthread_mutex_unlock(&settings_lock);

    if (has_changed)
        peq_update(sys->eq, &changed);
    peq_process(sys->eq, (float *)block->p_buffer, block->i_nb_samples);
    return block;
}

static int Open(vlc_object_t *obj)
{
    filter_t *filter = (filter_t *)obj;
    filter_sys_t *sys = malloc(sizeof(*sys));
    if (sys == NULL)
        return VLC_ENOMEM;

    filter->fmt_in.audio.i_format = VLC_CODEC_FL32;
    aout_FormatPrepare(&filter->fmt_in.audio);
    filter->fmt_out.audio = filter->fmt_in.audio;

    pthread_mutex_lock(&settings_lock);
    sys->version = settings_version;
    sys->eq = peq_new(filter->fmt_in.audio.i_rate, aout_FormatNbChannels(&filter->fmt_in.audio), &settings);
    pthread_mutex_unlock(&settings_lock);
    if (sys->eq == NULL) {
        free(sys);
        return VLC_ENOMEM;
    }

    filter->p_sys = sys;
    filter->pf_audio_filter = Process;
    msg_Dbg(filter, "parametric EQ at %u Hz", filter->fmt_in.audio.i_rate);
    return VLC_SUCCESS;
}

static void Close(vlc_object_t *obj)
{
    filter_sys_t *sys = ((filter_t *)obj)->p_sys;
    peq_delete(sys->eq);
    free(sys);
}

vlc_module_begin()
    set_shortname("HALMP PEQ")
    set_description("HAL Media Player parametric EQ")
    set_capability("audio filter", 100)
    set_category(CAT_AUDIO)
    set_subcategory(SUBCAT_AUDIO_AFILTER)
    add_shortcut("halmp_peq", "equalizer")
    set_callbacks(Open, Close)
vlc_module_end()
