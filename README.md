# pcm2erm

Perceptual re-authoring of stereo haptic PCM for two ERM rumble motors.

Modern game haptics (DualSense HD haptics, and any stereo PCM haptic
stream) are authored for two matched wideband voice-coil actuators. Classic
gamepads — DualShock 4, most Xbox-style controllers — have instead two
mismatched **eccentric rotating mass (ERM)** motors: a large slow one in
the left grip, a small fast one in the right grip. Feeding them the PCM
directly or naively mixing it down sounds and feels wrong: everything
becomes either mush or monotone buzzing.

`pcm2erm` is a small realtime library that converts a stereo haptic PCM
stream into per-frame intensity commands for those two motors. It does not
try to reproduce the waveform — ERM motors physically cannot — it
**re-authors** the signal so that the perceptually important structure
survives:

- **Frequency content is routed by response character.** Low-frequency
  energy goes to the heavy motor, high-frequency energy to the light one.
- **Frequency ownership is sticky.** Events are assigned to a band with
  hysteresis, so ambiguous spectra do not flutter the allocation frame to
  frame, while decisive spectral migrations still pass through quickly.
- **Attack transients are re-articulated** as short shaped pulses that cut
  through motor inertia, carrying onset strength and coarse stereo
  position.
- **Stereo position in sustained content is preserved by directional
  reallocation**: while a lateralized side is confirmed, the output energy
  is redistributed toward the side-matched motor in proportion to the live
  channel balance — energy-conserving, and inert on centered content.
- **Motor physics are compensated** with a first-order rotor model:
  feedforward boost while spinning up, brake reduction while coasting
  down, startup kicks from rest.

![recorded stereo sweep: flat frequency-pure buzz vs directional reallocation](docs/figures/evidence_sweep.png)

*A recorded stereo skill sweep (top). Frequency-pure conversion renders it
as flat one-motor buzz (middle); directional reallocation tracks the
authored panning across the grips (bottom).*

The algorithm was developed and validated against recorded in-game
DualSense haptic streams (combat impacts, sustained textures, UI pulses,
stereo skill sweeps) as part of the DS4Windows DualSense haptics pipeline;
see `docs/design.md` for the design rationale and `docs/benchmark.md` for
the evidence.

## Input format

The converter expects the **3 kHz / 8-bit interleaved stereo** stream used
by the DualSense Bluetooth transport: frames of 32 interleaved sample
pairs (64 bytes) at 3 kHz, signed 8-bit, full scale ±128. Streams at other
rates must be resampled first — the transport conversion is out of scope
for this library, but `docs/design.md` discusses what we know about the
two real-world converters (legacy `box16` averaging and `sinc64`) because
their quantization behavior is an input contract the library understands.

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

`include/pcm2erm_c.h` exposes the default tuning through a C ABI. Create one
handle per stream with `pcm2erm_create()` and check for `NULL`. Call
`pcm2erm_process_frame(handle, frame, legacy_box16, &output)` for each
64-byte frame (`1` for box16, `0` for sinc64). Use `pcm2erm_reset(handle)`
to clear state and `pcm2erm_destroy(handle)` when done.

The implementation still requires C++17. Link the static library with a
C++ linker, or configure CMake with `-DBUILD_SHARED_LIBS=ON` for a shared library.

## CLI tool

`tools/pcm2erm_cli` converts a raw interleaved s8 stereo file into motor
bytes, mostly for testing and offline analysis:

```
pcm2erm_cli input.bin output.bin [--sinc64] [--directional-strength=X]
```

## Building and testing

```
cmake -B build
cmake --build build
ctest --test-dir build --output-on-failure
```

The test suite (`tests/validate.py`, requires Python + numpy) checks the
committed synthetic vectors both for byte-exact regression and for the
behavioral invariants each vector documents — frequency routing direction,
band migration, directional reallocation, centered-content invariance,
silence tails. See `tests/README.md`.

## Repository layout

- `include/pcm2erm.h` — public API and tunable parameters
- `src/pcm2erm.cpp` — the whole algorithm
- `tools/` — CLI converter for tests and experiments
- `tests/` — test-vector validation
- `research/` — Python mirror (byte-exact) and the experiment methodology
- `docs/design.md` — why the algorithm is shaped this way, with figures
- `docs/benchmark.md` — the recorded-corpus evidence behind the design

## Status

Reference implementation extracted from the DS4Windows experimental
DualSense haptics pipeline (C#), where it is byte-identical in behavior.
The parameter defaults are validated offline against recorded game
corpora; final perceptual tuning happens on real hardware.
