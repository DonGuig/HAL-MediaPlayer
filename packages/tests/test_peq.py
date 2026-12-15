"""Tests the parametric EQ (vlc_plugin/peq.c) without VLC. Needs a C compiler, runs on macOS and Linux:
python3 packages/tests/test_peq.py"""
import cmath
import ctypes
import math
import random
import subprocess
import tempfile
import unittest
from pathlib import Path

PLUGIN_DIR = Path(__file__).parents[1] / "server/halmp_server/vlc_plugin"
MAX_BANDS = 10
BELL, HIGH_PASS, LOW_PASS = 0, 1, 2


class Band(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("freq", ctypes.c_double),
                ("gain_db", ctypes.c_double), ("q", ctypes.c_double)]


class Settings(ctypes.Structure):
    _fields_ = [("enabled", ctypes.c_int), ("preamp_db", ctypes.c_double),
                ("count", ctypes.c_int), ("bands", Band * MAX_BANDS)]


def settings(*bands, preamp=0.0, enabled=True):
    res = Settings(enabled, preamp, len(bands))
    for i, band in enumerate(bands):
        res.bands[i] = Band(*band)
    return res


def analog_gain(band, freq, rate):
    """Expected gain from the analog prototype, with the bilinear transform's frequency warping.
    Written from the transfer functions, not from the coefficients, so it's an independent check."""
    kind, f0, gain_db, q = band
    s = 1j * math.tan(math.pi * freq / rate) / math.tan(math.pi * f0 / rate)
    if kind == HIGH_PASS:
        return abs(s * s / (s * s + s / q + 1))
    if kind == LOW_PASS:
        return abs(1 / (s * s + s / q + 1))
    a = 10 ** (gain_db / 40)
    return abs((s * s + s * a / q + 1) / (s * s + s / (a * q) + 1))


def db(gain):
    return 20 * math.log10(max(gain, 1e-12))


class PeqTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        path = Path(cls.tmp.name) / "libpeq_test.so"
        subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                        "-o", str(path), str(PLUGIN_DIR / "peq.c"), "-lm"], check=True)
        cls.lib = ctypes.CDLL(str(path))
        cls.lib.peq_new.restype = ctypes.c_void_p
        cls.lib.peq_new.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(Settings)]
        cls.lib.peq_delete.argtypes = [ctypes.c_void_p]
        cls.lib.peq_update.argtypes = [ctypes.c_void_p, ctypes.POINTER(Settings)]
        cls.lib.peq_process.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_float), ctypes.c_uint]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def new(self, cfg, rate=48000, channels=1):
        eq = self.lib.peq_new(rate, channels, ctypes.byref(cfg))
        self.addCleanup(self.lib.peq_delete, eq)
        return eq

    def process(self, eq, samples, channels=1, block=1024):
        out = []
        for start in range(0, len(samples), block * channels):
            part = samples[start:start + block * channels]
            buf = (ctypes.c_float * len(part))(*part)
            self.lib.peq_process(eq, buf, len(part) // channels)
            out.extend(buf)
        return out

    def measure(self, cfg, freqs, rate):
        """Gain at each frequency, from the impulse response"""
        impulse = [1.0] + [0.0] * (rate // 2 - 1)
        response = self.process(self.new(cfg, rate), impulse)
        res = []
        for freq in freqs:
            step, phase, total = cmath.exp(-2j * math.pi * freq / rate), 1, 0
            for sample in response:
                total += sample * phase
                phase *= step
            res.append(abs(total))
        return res

    def test_response(self):
        freqs = [25, 80, 250, 1000, 3000, 9000, 16000]
        cases = [(BELL, 1000, 9, 1), (BELL, 80, -12, 4), (BELL, 12000, 6, 0.7),
                 (HIGH_PASS, 80, 0, 0.707), (HIGH_PASS, 300, 0, 3), (LOW_PASS, 4000, 0, 0.707)]
        for rate in (44100, 48000):
            for band in cases:
                gains = self.measure(settings(band), freqs, rate)
                for freq, gain in zip(freqs, gains):
                    expected = db(analog_gain(band, freq, rate))
                    if expected > -70:  # below, float precision limits the measure
                        self.assertAlmostEqual(db(gain), expected, delta=0.05, msg=f"{band} at {freq} Hz, {rate}")

    def test_bands_and_preamp_add_up(self):
        bands = [(HIGH_PASS, 60, 0, 0.707), (BELL, 500, 6, 2), (BELL, 600, -4, 1), (LOW_PASS, 8000, 0, 1)]
        freqs = [100, 550, 4000]
        for freq, gain in zip(freqs, self.measure(settings(*bands, preamp=-5), freqs, 48000)):
            expected = -5 + sum(db(analog_gain(b, freq, 48000)) for b in bands)
            self.assertAlmostEqual(db(gain), expected, delta=0.05)

    def test_off_is_bit_exact(self):
        noise = [ctypes.c_float(random.uniform(-1, 1)).value for _ in range(5000)]
        for cfg in (settings((BELL, 1000, 12, 1), preamp=-6, enabled=False), settings()):
            self.assertEqual(self.process(self.new(cfg), noise), noise)

    def test_channels_are_independent(self):
        band = (BELL, 1000, 9, 1)
        noise = [random.uniform(-0.5, 0.5) for _ in range(3000)]
        mono = self.process(self.new(settings(band)), noise)
        for channels in (2, 6):
            # Signal on the last channel only, and a different block size
            mixed = [x if ch == channels - 1 else 0.0 for x in noise for ch in range(channels)]
            out = self.process(self.new(settings(band), channels=channels), mixed, channels, block=333)
            self.assertEqual(out[channels - 1::channels], mono)
            self.assertTrue(all(x == 0.0 for x in out[0::channels]))

    def test_changes_do_not_click(self):
        # A click is a jump in the signal: compare the second differences with those of the plain sine.
        # 16 dB louder than the input at most, so 8 times its curvature is a generous limit.
        rate, freq = 48000, 100
        sine = [0.1 * math.sin(2 * math.pi * freq * n / rate) for n in range(rate // 4)]
        limit = 8 * 0.1 * (2 * math.pi * freq / rate) ** 2
        steps = [settings(), settings((BELL, 100, 12, 1)), settings((BELL, 130, 12, 1)),
                 settings((BELL, 130, 12, 1), (HIGH_PASS, 60, 0, 0.707)), settings((LOW_PASS, 300, 0, 1)),
                 settings((BELL, 100, 12, 1), enabled=False), settings(preamp=-20)]
        for before in steps:
            for after in steps:
                eq = self.new(before)
                out = self.process(eq, sine[:6011])
                self.lib.peq_update(eq, ctypes.byref(after))
                out += self.process(eq, sine[6011:])
                worst = max(abs(out[i - 1] - 2 * out[i] + out[i + 1]) for i in range(5500, len(out) - 1))
                self.assertLess(worst, limit)

    def test_last_change_wins_during_a_fade(self):
        eq = self.new(settings())
        for gain in range(1, 13):
            self.lib.peq_update(eq, ctypes.byref(settings(preamp=-gain)))
            self.process(eq, [0.5] * 100)
        out = self.process(eq, [0.5] * 5000)
        self.assertAlmostEqual(db(out[-1] / 0.5), -12, delta=0.001)

    def test_extreme_settings_stay_stable(self):
        noise = [random.uniform(-1, 1) for _ in range(48000)]
        bands = [(kind, freq, 18, q) for kind in (BELL, HIGH_PASS, LOW_PASS) for freq in (20, 20000) for q in (0.1,)]
        for rate in (8000, 48000, 192000):
            out = self.process(self.new(settings(*bands), rate), noise + [0.0] * rate)
            self.assertTrue(all(math.isfinite(x) for x in out))
            self.assertLess(max(map(abs, out[-100:])), 1e-3)

    def test_recovers_from_nan(self):
        eq = self.new(settings((BELL, 1000, 9, 1)))
        self.process(eq, [0.1] * 1000 + [math.nan] + [0.1] * 23)
        self.assertTrue(all(math.isfinite(x) for x in self.process(eq, [0.1] * 1000)))


if __name__ == "__main__":
    unittest.main()
