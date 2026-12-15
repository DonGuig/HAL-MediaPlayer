// Parametric EQ: types, limits and response. The sound itself is processed on the player.

export type BandType = "bell" | "highpass" | "lowpass";
export type Band = { type: BandType; freq: number; gain: number; q: number };

export const MAX_BANDS = 10;
// The server has the same limits (utils/equalizer.py)
export const FREQ_RANGE = [20, 20000] as const;
export const GAIN_RANGE = [-18, 18] as const;
export const Q_RANGE = [0.1, 20] as const;
export const PREAMP_RANGE = [-24, 6] as const;

export const DEFAULT_Q: Record<BandType, number> = { bell: 1, highpass: 0.71, lowpass: 0.71 };

// The most common rate for video. Others only differ at the very top of the spectrum
const SAMPLE_RATE = 48000;

export const clamp = (value: number, [min, max]: readonly [number, number]) => Math.min(max, Math.max(min, value));

export const round = (value: number, digits: number) => Number(value.toFixed(digits));

export const toDb = (gain: number) => 20 * Math.log10(gain);

export const fromDb = (db: number) => 10 ** (db / 20);

// Gain of a band in dB: the analog filter with the frequency warping of the digital one,
// which gives the same result as the biquads of vlc_plugin/peq.c
function bandResponse(band: Band, freq: number): number {
  const warp = (f: number) => Math.tan((Math.PI * Math.min(f, SAMPLE_RATE * 0.475)) / SAMPLE_RATE);
  const w = warp(freq) / warp(band.freq);
  const real = 1 - w * w;
  const power = (imag: number) => real * real + imag * imag;
  if (band.type === "highpass") return 10 * Math.log10(w ** 4 / power(w / band.q));
  if (band.type === "lowpass") return 10 * Math.log10(1 / power(w / band.q));
  const a = 10 ** (band.gain / 40);
  return 10 * Math.log10(power((w * a) / band.q) / power(w / (a * band.q)));
}

export const response = (bands: Band[], freq: number) =>
  bands.reduce((total, band) => total + bandResponse(band, freq), 0);

// Highest point of the response, in dB. Never below 0: with no boost, some part of the spectrum stays at 0
export function peakResponse(bands: Band[]): number {
  const steps = 400;
  const [min, max] = FREQ_RANGE;
  let peak = 0;
  for (let i = 0; i <= steps; i++) peak = Math.max(peak, response(bands, min * (max / min) ** (i / steps)));
  // A narrow band can peak between two steps
  for (const band of bands) peak = Math.max(peak, response(bands, band.freq));
  return peak;
}

// A flat bell in the widest free part of the spectrum, so its point doesn't land on another one
export function newBand(bands: Band[]): Band {
  const edges = [FREQ_RANGE[0], ...bands.map((band) => band.freq).sort((a, b) => a - b), FREQ_RANGE[1]];
  let freq = 1000;
  let widest = 0;
  if (bands.length) {
    for (let i = 1; i < edges.length; i++) {
      const width = edges[i] / edges[i - 1];
      if (width > widest) {
        widest = width;
        freq = Math.round(Math.sqrt(edges[i] * edges[i - 1]));
      }
    }
  }
  return { type: "bell", freq, gain: 0, q: DEFAULT_Q.bell };
}

export const formatFreq = (freq: number) =>
  freq < 1000 ? `${Math.round(freq)} Hz` : `${round(freq / 1000, freq < 10000 ? 2 : 1)} kHz`;

export const formatDb = (db: number) => `${db > 0 ? "+" : ""}${db.toFixed(1).replace(/^-0\.0$/, "0.0").replace("-", "−")} dB`;
