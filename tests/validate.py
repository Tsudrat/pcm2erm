# Validate pcm2erm behavior against the committed test vectors.
#
# Two layers:
#  1. Regression: converter output must be byte-identical to the committed
#     expected outputs. Any intentional algorithm change must regenerate
#     them (and the diff reviewed like code).
#  2. Behavioral invariants: each vector documents a property the design
#     promises, independent of exact bytes.
#
# usage: python validate.py <path-to-pcm2erm_cli> [vectors_dir]

import os
import subprocess
import sys

import numpy as np

FS = 3000
FRAME = 32


def run_cli(cli, inp, outp):
    result = subprocess.run([cli, inp, outp], capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(f'cli failed on {inp}: {result.stderr!r}')


def load(path):
    data = np.fromfile(path, dtype=np.uint8)
    return data.reshape(-1, 2)


def frames(path):
    data = np.fromfile(path, dtype=np.int8)
    return len(data) // 64


def check(name, condition, detail=''):
    status = 'ok' if condition else 'FAIL'
    print(f'  [{status}] {name}' + (f' — {detail}' if detail and not condition else ''))
    return condition


def main():
    cli = sys.argv[1] if len(sys.argv) > 1 else './pcm2erm_cli'
    vectors = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(__file__), 'vectors')
    tmp = os.path.join(vectors, '.tmp_out.bin')
    failures = 0

    names = sorted(f[:-len('_in.bin')] for f in os.listdir(vectors) if f.endswith('_in.bin'))
    print(f'regression: {len(names)} vectors')
    for name in names:
        inp = os.path.join(vectors, name + '_in.bin')
        exp_path = os.path.join(vectors, name + '_expected.bin')
        run_cli(cli, inp, tmp)
        actual = load(tmp)
        expected = load(exp_path)
        same = actual.shape == expected.shape and np.array_equal(actual, expected)
        if not check(name, same, 'output differs from committed expectation'):
            failures += 1

    print('behavioral invariants:')

    def convert(name):
        inp = os.path.join(vectors, name + '_in.bin')
        run_cli(cli, inp, tmp)
        return load(tmp)

    def active_region(out):
        active = (out[:, 0] > 0) | (out[:, 1] > 0)
        return out[active], active

    out = convert('low_tone_centered')
    body = out[10:24]  # steady-state of the tone
    ok = check('low tone routes to heavy motor',
               np.all(body[:, 0] > 0) and np.all(body[:, 1] == 0),
               f'heavy={body[:, 0].tolist()} light={body[:, 1].tolist()}')
    failures += 0 if ok else 1

    out = convert('high_tone_centered')
    body = out[10:24]
    ok = check('high tone routes to light motor',
               np.all(body[:, 1] > 0) and np.all(body[:, 0] == 0))
    failures += 0 if ok else 1

    out = convert('band_migration')
    # after migration completes, output should be light-dominant
    tail = out[-14:-8]
    ok = check('band migration reaches the light motor',
               np.all(tail[:, 1] > 0) and np.all(tail[:, 0] == 0),
               f'tail heavy={tail[:, 0].tolist()}')
    failures += 0 if ok else 1

    out = convert('left_lateralized_high')
    body = out[12:24]
    ok = check('left-lateralized sustained content reallocates left (heavy)',
               np.mean(body[:, 0] > body[:, 1]) > 0.8,
               f'heavy={body[:, 0].tolist()} light={body[:, 1].tolist()}')
    failures += 0 if ok else 1

    out = convert('right_lateralized_low')
    body = out[12:24]
    ok = check('right-lateralized sustained content reallocates right (light)',
               np.mean(body[:, 1] > body[:, 0]) > 0.8)
    failures += 0 if ok else 1

    out = convert('stereo_sweep')
    body = out[12:44].astype(int)
    # the energy split between motors must oscillate over time
    frac = body[:, 0] / np.maximum(1, body[:, 0] + body[:, 1])
    ok = check('stereo sweep produces oscillating allocation',
               frac.max() - frac.min() > 0.5,
               f'heavy fraction range {frac.min():.2f}..{frac.max():.2f}')
    failures += 0 if ok else 1

    # The true centered invariant: reallocation must be inert, i.e. output
    # with strength 0 and strength 1 must be byte-identical.
    inp = os.path.join(vectors, 'centered_noise_in.bin')
    tmp0 = os.path.join(vectors, '.tmp_s0.bin')
    tmp1 = os.path.join(vectors, '.tmp_s1.bin')
    subprocess.run([cli, inp, tmp0, '--directional-strength=0'], capture_output=True, check=True)
    subprocess.run([cli, inp, tmp1, '--directional-strength=1'], capture_output=True, check=True)
    ok = check('centered noise is byte-invariant to directional strength',
               np.array_equal(load(tmp0), load(tmp1)))
    failures += 0 if ok else 1
    for extra in (tmp0, tmp1):
        if os.path.exists(extra):
            os.remove(extra)

    out = convert('loud_then_quiet')
    quiet_section = out[20:36]
    ok = check('quiet high effect after loud low is not dragged onto heavy',
               np.mean(quiet_section[:, 1] >= quiet_section[:, 0]) > 0.9,
               f'heavy={quiet_section[:, 0].tolist()} light={quiet_section[:, 1].tolist()}')
    failures += 0 if ok else 1

    out = convert('weak_tail')
    tail = out[-6:]
    ok = check('silence after a weak tail produces zero output',
               np.all(tail == 0),
               f'tail={tail.tolist()}')
    failures += 0 if ok else 1

    out = convert('impulse_train')
    active, _ = active_region(out)
    ok = check('impulse train produces distinct strong output',
               len(active) > 0 and active[:, 0].max() > 100)
    failures += 0 if ok else 1

    if os.path.exists(tmp):
        os.remove(tmp)
    print()
    if failures:
        print(f'{failures} FAILURE(s)')
        return 1
    print('all vectors passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
