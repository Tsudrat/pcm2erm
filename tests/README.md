# Tests

`vectors/` holds synthetic input streams (`*_in.bin`, raw interleaved s8
stereo at 3 kHz) and their expected converter output (`*_expected.bin`,
heavy/light motor bytes per frame).

- `generate_vectors.py` rebuilds the inputs. Vectors are synthetic on
  purpose so they can be committed; recorded game captures cannot.
- `validate.py <path-to-pcm2erm_cli>` checks byte-exact regression plus
  the behavioral invariants each vector documents.

If an intentional algorithm change alters outputs, regenerate the
expected files with the CLI and review the diff like code.
