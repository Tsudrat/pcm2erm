# Regenerate the documentation figures from the synthetic test vectors.
#
# usage: python generate_figures.py <path-to-pcm2erm_cli>
#
# Every figure is produced from the committed synthetic vectors, so the
# documentation is fully reproducible and copyright-clean.

import os
import subprocess
import sys

import numpy as np

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

FRAME = 32
FS = 3000
HERE = os.path.dirname(os.path.abspath(__file__))
VECTORS = os.path.join(HERE, '..', '..', 'tests', 'vectors')


def run(cli, name, extra=None):
    inp = os.path.join(VECTORS, name + '_in.bin')
    outp = os.path.join(HERE, '.tmp.bin')
    cmd = [cli, inp, outp] + (extra or [])
    subprocess.run(cmd, capture_output=True, check=True)
    out = np.fromfile(outp, dtype=np.uint8).reshape(-1, 2)
    os.remove(outp)
    return out


def load_input(name):
    data = np.fromfile(os.path.join(VECTORS, name + '_in.bin'), dtype=np.int8)
    n = len(data) // 64
    return data[:n * 64].reshape(n, 32, 2).astype(float) / 128.0


def input_envelope(pcm):
    le = np.sqrt((pcm[:, :, 0] ** 2).mean(axis=1))
    re = np.sqrt((pcm[:, :, 1] ** 2).mean(axis=1))
    return le, re


def fig_routing(cli):
    """Low and high tones route to opposite motors."""
    fig, axs = plt.subplots(2, 1, figsize=(9, 4.6), sharex=True)
    for ax, name, title in [
        (axs[0], 'low_tone_centered', 'centered 60 Hz tone'),
        (axs[1], 'high_tone_centered', 'centered 240 Hz tone'),
    ]:
        out = run(cli, name)
        t = np.arange(len(out)) * FRAME / FS * 1000
        ax.plot(t, out[:, 0] / 255.0, color='tab:red', lw=1.8, label='heavy (left grip)')
        ax.plot(t, out[:, 1] / 255.0, color='tab:blue', lw=1.8, label='light (right grip)')
        ax.set_ylim(-0.05, 1.1)
        ax.set_ylabel('motor command')
        ax.set_title(title, fontsize=11, loc='left')
        ax.grid(alpha=0.3)
    axs[0].legend(loc='upper right', fontsize=9)
    axs[1].set_xlabel('time (ms)')
    fig.suptitle('Frequency routing: the band decides the motor', fontsize=12)
    fig.tight_layout()
    fig.savefig(os.path.join(HERE, 'concept_frequency_routing.png'), dpi=140)
    plt.close(fig)


def fig_reallocation(cli):
    """Stereo sweep: without reallocation the sweep is flat buzz; with it,
    the allocation oscillates in antiphase tracking the input panning."""
    pcm = load_input('stereo_sweep')
    le, re = input_envelope(pcm)
    off = run(cli, 'stereo_sweep', ['--directional-strength=0'])
    on = run(cli, 'stereo_sweep', ['--directional-strength=1'])
    t = np.arange(len(off)) * FRAME / FS * 1000

    fig, axs = plt.subplots(3, 1, figsize=(9, 6.8), sharex=True)
    axs[0].plot(t, le, color='tab:red', lw=1.4, label='left channel')
    axs[0].plot(t, re, color='tab:blue', lw=1.4, label='right channel')
    axs[0].set_ylabel('input envelope')
    axs[0].legend(loc='upper right', fontsize=9)
    axs[0].set_title('input: a tone panning left/right', fontsize=11, loc='left')

    axs[1].plot(t, off[:, 0] / 255.0, color='tab:red', lw=1.4)
    axs[1].plot(t, off[:, 1] / 255.0, color='tab:blue', lw=1.4)
    axs[1].set_ylabel('motor command')
    axs[1].set_ylim(-0.05, 1.1)
    axs[1].set_title('reallocation off: frequency-pure — all light motor, no direction', fontsize=11, loc='left')

    axs[2].plot(t, on[:, 0] / 255.0, color='tab:red', lw=1.4)
    axs[2].plot(t, on[:, 1] / 255.0, color='tab:blue', lw=1.4)
    axs[2].set_ylabel('motor command')
    axs[2].set_ylim(-0.05, 1.1)
    axs[2].set_title('reallocation on: output energy tracks the panning in antiphase', fontsize=11, loc='left')
    axs[2].set_xlabel('time (ms)')
    for ax in axs:
        ax.grid(alpha=0.3)
    fig.suptitle('Directional reallocation on a stereo sweep', fontsize=12)
    fig.tight_layout()
    fig.savefig(os.path.join(HERE, 'concept_directional_reallocation.png'), dpi=140)
    plt.close(fig)


def fig_migration(cli):
    """Band migration: sustained low tone switches to high — ownership
    follows the real migration quickly, without flutter."""
    out = run(cli, 'band_migration')
    t = np.arange(len(out)) * FRAME / FS * 1000
    fig, ax = plt.subplots(figsize=(9, 3.2))
    ax.plot(t, out[:, 0] / 255.0, color='tab:red', lw=1.8, label='heavy (left grip)')
    ax.plot(t, out[:, 1] / 255.0, color='tab:blue', lw=1.8, label='light (right grip)')
    ax.set_ylim(-0.05, 1.1)
    ax.set_ylabel('motor command')
    ax.set_xlabel('time (ms)')
    ax.set_title('Frequency ownership: a 60 Hz tone becoming 240 Hz migrates once, cleanly', fontsize=11, loc='left')
    ax.legend(loc='upper right', fontsize=9)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(os.path.join(HERE, 'concept_ownership_migration.png'), dpi=140)
    plt.close(fig)


def fig_weak_tail(cli):
    """Quantization repair: weak unipolar -1 residue after a loud effect
    must not extend the tail."""
    pcm = load_input('weak_tail')
    le, re = input_envelope(pcm)
    out = run(cli, 'weak_tail')
    t = np.arange(len(out)) * FRAME / FS * 1000
    fig, axs = plt.subplots(2, 1, figsize=(9, 4.4), sharex=True)
    axs[0].plot(t, le, color='tab:purple', lw=1.4)
    axs[0].set_ylabel('input envelope')
    axs[0].set_title('input: loud tone decaying into sub-LSB quantization noise', fontsize=11, loc='left')
    axs[1].plot(t, out[:, 0] / 255.0, color='tab:red', lw=1.4, label='heavy')
    axs[1].plot(t, out[:, 1] / 255.0, color='tab:blue', lw=1.4, label='light')
    axs[1].set_ylabel('motor command')
    axs[1].set_xlabel('time (ms)')
    axs[1].set_title('output: the tail ends with the effect instead of idling on residue', fontsize=11, loc='left')
    axs[1].legend(loc='upper right', fontsize=9)
    for ax in axs:
        ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(os.path.join(HERE, 'concept_quantization_tail.png'), dpi=140)
    plt.close(fig)


def main():
    cli = sys.argv[1] if len(sys.argv) > 1 else './pcm2erm_cli'
    subprocess.run(['python', '-c', 'import numpy'], check=True, capture_output=True)
    fig_routing(cli)
    print('concept_frequency_routing.png')
    fig_reallocation(cli)
    print('concept_directional_reallocation.png')
    fig_migration(cli)
    print('concept_ownership_migration.png')
    fig_weak_tail(cli)
    print('concept_quantization_tail.png')


if __name__ == '__main__':
    main()
