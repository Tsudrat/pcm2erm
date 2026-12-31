# pcm2erm

[![Paper: PDF](https://img.shields.io/badge/Paper-PDF-D65025)](paper/pcm2erm-tech-report.pdf)
[![License: MIT](https://img.shields.io/badge/License-MIT-125F82)](LICENSE)

**Convert DualSense-style stereo haptics into rumble commands for controllers
like the DualShock 4.** `pcm2erm` is a small, dependency-free C++17 library
with a [C API](#c-api). Your application supplies the PCM stream and sends
the resulting commands to the controller.

What happens when a game calls for a heavy impact in the right hand, but
the heavy motor is on the left? On a DualShock 4, choosing between the two
eccentric rotating mass (ERM) motors changes both the texture of the
vibration and where it starts.

**[Two Motors, Too Many Dimensions](paper/pcm2erm-tech-report.pdf)**\
*Retargeting Stereo Haptics to Asymmetric Rumble Motors* · Tsudrat · 6 pages

## How it works

- **Texture.** Low frequencies favor the heavy motor, high frequencies the
  light one. Hysteresis keeps the lead from flickering between motors.
- **Timing.** Short pulses emphasize attacks that motor inertia can blur.
  A first-order rotor model helps compensate for spin-up and coast-down.
- **Direction.** Sustained stereo imbalance can shift drive toward the
  corresponding grip. The transfer preserves the sum of the two amplitudes
  before motor mapping and never takes drive away from the confirmed side.

![recorded stereo sweep: flat frequency-pure buzz vs directional reallocation](docs/figures/evidence_sweep.png)

*A recorded stereo sweep from Zenless Zone Zero (top). Frequency routing alone keeps the light
motor nearly steady (middle). With directional transfer, the motor commands
alternate with the input (bottom).*

The project began as an experiment in a DS4Windows fork. We tested the
converter offline on haptic recordings from *Zenless Zone Zero* and
*Genshin Impact*. See the [design notes](docs/design.md) and
[benchmarks](docs/benchmark.md) for the trade-offs and results.

## Input format

Each frame contains **32 stereo sample pairs** at 3 kHz (64 bytes of
interleaved signed 8-bit PCM, left first). Resample other rates before
calling the converter. Each frame produces two motor intensities, 0–255.

## Usage

```cpp
#include "pcm2erm.h"

pcm2erm::Converter converter;   // or Converter(Params{...}) to tune

// for each 64-byte frame of interleaved s8 stereo at 3 kHz:
pcm2erm::MotorOutput out = converter.ProcessFrame(frame_bytes);
// out.heavy_slow -> large motor intensity 0..255 (left grip)
// out.light_fast -> small motor intensity 0..255 (right grip)
```

`ProcessFrame` is realtime-safe: no allocation, no exceptions, no I/O,
bounded work per frame. The reference implementation depends only on the
C++ standard library (C++17).

For inputs produced by the legacy box16 transport conversion, keep the
default `legacy_box16_quantization=true` — it repairs an asymmetric -1 LSB
residue that otherwise produces ghost tails after quiet effects. For
symmetrically truncated inputs (sinc64), pass `false`.

## C API

[`pcm2erm_c.h`](include/pcm2erm_c.h) exposes the default tuning through a C ABI. Create one
handle per stream with `pcm2erm_create()` and check for `NULL`. Call
`pcm2erm_process_frame(handle, frame, legacy_box16, &output)` for each
64-byte frame (`1` for box16, `0` for sinc64). Use `pcm2erm_reset(handle)`
to clear state and `pcm2erm_destroy(handle)` when done.

The implementation still requires C++17. Link the static library with a
C++ linker, or configure CMake with `-DBUILD_SHARED_LIBS=ON` for a shared library.

## CLI tool

`pcm2erm_cli` converts a raw interleaved s8 stereo file into motor
bytes, mostly for testing and offline analysis:

```sh
pcm2erm_cli input.bin output.bin [--sinc64] [--directional-strength=X]
```

## Building and testing

```sh
cmake -B build
cmake --build build
ctest --test-dir build --output-on-failure
```

The test suite (`tests/validate.py`, requires Python + numpy) checks the
committed synthetic vectors both for byte-exact regression and for the
behavioral invariants each vector documents — frequency routing direction,
band migration, directional reallocation, centered-content invariance,
silence tails. See the [test notes](tests/README.md).

## Repository layout

- [C++ API](include/pcm2erm.h) and [implementation](src/pcm2erm.cpp)
- [CLI](tools/) and [synthetic regression vectors](tests/vectors/)
- [Python mirror and experiment methodology](research/)
- [Technical report](paper/pcm2erm-tech-report.pdf) and [LaTeX source](paper/latex/)

## License

[MIT](LICENSE) © 2026 Tsudrat

*Zenless Zone Zero* and *Genshin Impact* are trademarks of their respective
owners. This project is independent and is not affiliated with or endorsed
by miHoYo or HoYoverse.
