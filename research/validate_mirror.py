# Validate the Python mirror (research/mirror.py) against the committed
# synthetic vectors — the same byte-exact regression the C++ implementation
# is held to. Run from the repository root:
#
#   python research/validate_mirror.py

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mirror import convert_stream


def main():
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
    vdir = os.path.join(root, 'tests', 'vectors')
    failures = 0
    count = 0
    for f in sorted(os.listdir(vdir)):
        if not f.endswith('_in.bin'):
            continue
        name = f[:-len('_in.bin')]
        data = np.fromfile(os.path.join(vdir, f), dtype=np.int8)
        out = np.array(convert_stream(data.tolist()), dtype=np.uint8)
        expected = np.fromfile(os.path.join(vdir, name + '_expected.bin'),
                               dtype=np.uint8).reshape(-1, 2)
        same = out.shape == expected.shape and bool((out == expected).all())
        count += 1
        if not same:
            failures += 1
            print(f'FAIL {name}')
        else:
            print(f'ok   {name}')
    print()
    if failures:
        print(f'{failures}/{count} vectors FAILED')
        return 1
    print(f'all {count} vectors byte-exact')
    return 0


if __name__ == '__main__':
    sys.exit(main())
