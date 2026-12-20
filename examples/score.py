"""Generate an original 6.5-second cue. No downloads or pre-recorded audio."""

from pathlib import Path
import wave
import numpy as np

rate = 48000
mix = np.zeros((int(rate * 6.5), 2))
rng = np.random.default_rng(209)


def play(t0, note, decay, level, pan, pluck=False):
    pos = round(t0 * rate)
    n = min(len(mix) - pos, int(4 * decay * rate))
    if n <= 0:
        return
    t = np.arange(n) / rate
    p = 2 * np.pi * 440 * 2 ** ((note - 69) / 12) * t
    wavelet = (
        np.sin(p + 0.26 * np.exp(-10 * t) * np.sin(p * 2.006))
        + 0.18 * np.sin(p * 2.004)
        + 0.055 * np.sin(p * 3.01)
    )
    if pluck:
        wavelet += 0.28 * np.sin(4.012 * p) * np.exp(-7 * t) + 0.08 * np.sin(
            7 * p
        ) * np.exp(-25 * t)
    env = (1 - np.exp(-t * (230 if pluck else 35))) * np.exp(-t / decay)
    mix[pos : pos + n] += (
        level * (env * wavelet)[:, None] * np.sqrt([1.0 - pan, 1.0 + pan])
    )


for t0, chord in [
    (0, [38, 57, 60, 64, 69]),
    (1.63, [43, 53, 59, 62, 69]),
    (3.25, [36, 55, 59, 64, 67]),
    (4.88, [41, 57, 60, 64, 67]),
]:
    for j, note in enumerate(chord):
        play(t0 + 0.018 * j, note, 1.05, 0.084 if j else 0.19, 0.22 * (j - 2))
for i, (start, note) in enumerate(
    zip(
        [0.34, 0.66, 1.04, 1.68, 2.26, 2.84, 3.58, 4.04, 4.62, 5.31],
        [76, 79, 81, 83, 79, 74, 76, 79, 74, 72],
    )
):
    play(start, note, 0.48, 0.19, 0.28 * (-1) ** i, True)
    play(start + 0.192, note, 0.29, 0.037, -0.42 * (-1) ** i, True)
tail = np.clip(np.arange(len(mix))[::-1] / (rate * 0.36), 0, 1)
with wave.open("score.wav", "wb") as w:
    w.setparams((2, 2, rate, len(mix), "NONE", ""))
    w.writeframes((np.tanh(mix * 1.4) * tail[:, None] * 29500).astype("<i2").tobytes())
