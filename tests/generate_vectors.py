# Generate synthetic test vectors for pcm2erm validation.
#
# Each vector is a stereo 3 kHz signed-8bit interleaved stream built from
# simple tones/noise, chosen to exercise a distinct converter behavior:
# frequency routing, ownership migration, attack articulation, directional
# reallocation, silence/tail handling, and quantization edge cases. The
# vectors are synthetic on purpose: they are copyright-free and can be
# committed, unlike recorded game captures.
#
# usage: python generate_vectors.py <output_dir>

import math
import os
import sys

import numpy as np

FS = 3000
FRAME = 32


def samples(frames):
    return frames * FRAME


def tone(freq, frames, amp=80.0, left=1.0, right=1.0, fs=FS):
    n = samples(frames)
    t = np.arange(n) / fs
    wave = np.sin(2 * math.pi * freq * t) * amp
    return np.stack([wave * left, wave * right], axis=1)


def silence(frames):
    return np.zeros((samples(frames), 2))


def sweep_stereo(freq, frames, amp=80.0, period_frames=16, fs=FS):
    # alternating left/right amplitude panning, like the ZZZ skill sweep
    n = samples(frames)
    t = np.arange(n) / fs
    wave = np.sin(2 * math.pi * freq * t) * amp
    pan = np.sin(2 * math.pi * np.arange(n) / (period_frames * FRAME * 2))
    left = wave * np.clip(pan * 1.5, 0.0, 1.0)
    right = wave * np.clip(-pan * 1.5, 0.0, 1.0)
    return np.stack([left, right], axis=1)


def noise(frames, amp=40.0, corr=1.0, seed=7):
    rng = np.random.default_rng(seed)
    n = samples(frames)
    base = rng.standard_normal(n) * amp
    if corr >= 1.0:
        return np.stack([base, base], axis=1)
    indep = rng.standard_normal(n) * amp
    right = corr * base + math.sqrt(1 - corr * corr) * indep
    return np.stack([base, right], axis=1)


def quantize(pcm):
    # interleaved signed 8-bit, matching the transport stream contract
    q = np.clip(np.round(pcm), -128, 127).astype(np.int8)
    inter = np.zeros((len(q), 2), dtype=np.int8)
    inter[:, 0] = q[:, 0]
    inter[:, 1] = q[:, 1]
    return inter.reshape(-1)


def impulse_train(frames, amp=100.0, width=6, gap=30, freq=60.0):
    out = np.zeros((samples(frames), 2))
    t = np.arange(width * FRAME) / FS
    burst = np.sin(2 * math.pi * freq * t) * amp * np.exp(-t / 0.01)
    pos = 0
    while pos + width * FRAME < len(out):
        out[pos:pos + width * FRAME, 0] += burst
        out[pos:pos + width * FRAME, 1] += burst
        pos += gap * FRAME
    return out


VECTORS = {}


def vector(name):
    def deco(fn):
        VECTORS[name] = fn
        return fn
    return deco


@vector('low_tone_centered')
def v_low():
    return np.vstack([silence(4), tone(60.0, 24, amp=80.0), silence(8)])


@vector('high_tone_centered')
def v_high():
    return np.vstack([silence(4), tone(240.0, 24, amp=80.0), silence(8)])


@vector('band_migration')
def v_migration():
    return np.vstack([silence(4), tone(60.0, 18, amp=80.0),
                      tone(240.0, 24, amp=80.0), silence(8)])


@vector('left_lateralized_high')
def v_left_high():
    return np.vstack([silence(4), tone(240.0, 24, amp=80.0, left=1.0, right=0.0),
                      silence(8)])


@vector('right_lateralized_low')
def v_right_low():
    return np.vstack([silence(4), tone(60.0, 24, amp=80.0, left=0.0, right=1.0),
                      silence(8)])


@vector('stereo_sweep')
def v_sweep():
    return np.vstack([silence(4), sweep_stereo(200.0, 48, amp=70.0), silence(8)])


@vector('centered_noise')
def v_noise():
    return np.vstack([silence(4), noise(36, amp=32.0, corr=1.0), silence(8)])


@vector('decorrelated_noise')
def v_decnoise():
    return np.vstack([silence(4), noise(36, amp=30.0, corr=0.3), silence(8)])


@vector('loud_then_quiet')
def v_loudquiet():
    return np.vstack([silence(4), tone(60.0, 12, amp=100.0),
                      tone(240.0, 24, amp=8.0), silence(8)])


@vector('impulse_train')
def v_impulses():
    return np.vstack([silence(4), impulse_train(80), silence(8)])


@vector('weak_tail')
def v_weak_tail():
    strong = tone(60.0, 12, amp=90.0)
    tail = tone(60.0, 24, amp=1.2)
    return np.vstack([silence(4), strong, tail, silence(8)])


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else 'vectors'
    os.makedirs(out_dir, exist_ok=True)
    for name, fn in VECTORS.items():
        pcm = fn()
        peak = np.max(np.abs(pcm))
        if peak > 127:
            print(f'{name}: WARNING clipping peak={peak}')
        quantize(pcm).tofile(os.path.join(out_dir, f'{name}_in.bin'))
        print(f'{name}: {len(pcm) // FRAME} frames written')


if __name__ == '__main__':
    main()
