# Parametric EQ. The processing is done by our own VLC filter (see vlc_plugin/), loaded by VLC and,
# through ctypes, by this module: both get the same copy, so the settings are set directly in memory.

import ctypes
import math
import os
import threading
from pathlib import Path

import vlc

import __main__

PLUGIN_PATH = Path(__file__).parents[1] / "vlc_plugin" / "build" / "libhalmp_peq_plugin.so"

MAX_BANDS = 10
# Same order as enum peq_type in vlc_plugin/peq.h
BAND_TYPES = ["bell", "highpass", "lowpass"]
# The same limits are in the client (lib/eq.ts)
FREQ_RANGE = (20, 20000)
GAIN_RANGE = (-18, 18)
Q_RANGE = (0.1, 20)
PREAMP_RANGE = (-24, 6)


class Band(ctypes.Structure):
    # Same layout as struct peq_band in vlc_plugin/peq.h
    _fields_ = [("type", ctypes.c_int), ("freq", ctypes.c_double),
                ("gain_db", ctypes.c_double), ("q", ctypes.c_double)]


def clamp(value, limits) -> float:
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("EQ values must be finite numbers")
    return min(max(value, limits[0]), limits[1])


def clean_band(band: dict) -> dict:
    if band["type"] not in BAND_TYPES:
        raise ValueError(f"EQ band type must be one of {', '.join(BAND_TYPES)}")
    return {
        "type": band["type"],
        "freq": clamp(band["freq"], FREQ_RANGE),
        "gain": clamp(band.get("gain", 0), GAIN_RANGE),
        "q": clamp(band["q"], Q_RANGE),
    }


def clean_bands(bands: list) -> list:
    if len(bands) > MAX_BANDS:
        raise ValueError(f"The EQ is limited to {MAX_BANDS} bands")
    return [clean_band(band) for band in bands]


class Equalizer:
    def __init__(self):
        self._lock = threading.Lock()
        self._plugin = self._load_plugin()
        cfg = __main__.cfg_handler.cfg
        self.enabled = bool(cfg.get("eq_enabled", False))
        try:
            self.preamp = clamp(cfg.get("eq_preamp", 0), PREAMP_RANGE)
            self.bands = clean_bands(cfg.get("eq_bands", []))
        except Exception as e:
            print(f"Ignoring the saved EQ: {e}")
            self.enabled, self.preamp, self.bands = False, 0.0, []
        self._apply()

    @staticmethod
    def _load_plugin():
        if not PLUGIN_PATH.exists():
            print("EQ not available: the VLC filter isn't built")
            return None
        try:
            plugin = ctypes.CDLL(str(PLUGIN_PATH))
            plugin.halmp_peq_set.argtypes = [ctypes.c_int, ctypes.c_double, ctypes.POINTER(Band), ctypes.c_int]
            plugin.halmp_peq_set.restype = None
            return plugin
        except (OSError, AttributeError) as e:
            print(f"EQ not available: {e}")
            return None

    @property
    def available(self) -> bool:
        return self._plugin is not None

    def prepare_vlc(self):
        """ To call before creating the VLC instance, which looks for plugins """
        if self.available:
            # VLC looks there in addition to its own plugins folder
            paths = [str(PLUGIN_PATH.parent), os.environ.get("VLC_PLUGIN_PATH")]
            os.environ["VLC_PLUGIN_PATH"] = os.pathsep.join(filter(None, paths))

    def attach(self, media_player):
        """ Adds the filter to the player. It stays there even with the EQ off: adding it later
        would interrupt the sound """
        if self.available:
            # The only way to add a filter with libVLC. This flat VLC equalizer isn't used itself:
            # our filter takes over its name (see halmp_peq.c)
            media_player.set_equalizer(vlc.AudioEqualizer())

    def _apply(self):
        if self._plugin:
            bands = (Band * MAX_BANDS)(*[
                Band(BAND_TYPES.index(b["type"]), b["freq"], b["gain"], b["q"]) for b in self.bands])
            self._plugin.halmp_peq_set(self.enabled, self.preamp, bands, len(self.bands))

    def get_state(self) -> dict:
        return {"available": self.available, "enabled": self.enabled,
                "preamp": self.preamp, "bands": self.bands}

    def set_enabled(self, enabled: bool):
        with self._lock:
            self.enabled = enabled
            self._apply()
            __main__.cfg_handler.change_config("eq_enabled", enabled)
        self._notify()

    def set_settings(self, preamp, bands: list, save=True):
        """ save=False: only heard, for the steps of a change still being made """
        preamp, bands = clamp(preamp, PREAMP_RANGE), clean_bands(bands)
        with self._lock:
            self.preamp, self.bands = preamp, bands
            self._apply()
            if save:
                __main__.cfg_handler.change_config("eq_preamp", preamp)
                __main__.cfg_handler.change_config("eq_bands", bands)
        if save:
            self._notify()

    def reset(self):
        self.set_settings(0, [])
        self.set_enabled(False)

    def _notify(self):
        __main__.socketio.emit("eq", self.get_state())
