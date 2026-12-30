# Research harness

This directory holds the experimentation tooling behind the design decisions
documented in `../docs/benchmark.md`. It is not part of the library — nothing
here is needed to use pcm2erm — but it is how every parameter in the library
was chosen, and how future changes should be evaluated.

## Contents

- `mirror.py` — a Python transliteration of the algorithm, written for
  readability and experiments. **Byte-exact** with the C++ reference
  implementation (and with the production C# implementation it was extracted
  from) on every validation vector. Because of that, parameter experiments
  run in Python transfer directly to the shipped implementations.
- `validate_mirror.py` — reruns the byte-exact regression of the mirror
  against the committed synthetic vectors. Run it after any change to
  `mirror.py`; a deliberate algorithm change should produce diffs that are
  reviewed like code, after which the expected outputs are regenerated.

## How the corpus evaluation worked

The recordings themselves are copyrighted game capture and are not in this
repository. The methodology, so it can be repeated with your own captures:

1. **Capture.** The virtual DualSense exposes its haptic stream as a USB
   audio endpoint. Looping that endpoint back into a DAW records the raw
   haptics: channels 3/4 of the quad stream carry the haptic PCM, channels
   1/2 the controller speaker. Record the video feed simultaneously when
   you need ground-truth alignment with game events.
2. **Transport simulation.** The capture is 48 kHz/24-bit float; the
   Bluetooth transport carries 3 kHz/8-bit interleaved stereo. Resample
   offline through the same conversion the transport uses. Two converters
   exist in the wild — legacy `box16` averaging and `sinc64` — and their
   quantization behavior differs; evaluate against the one your chain uses.
   (`docs/design.md` discusses what we know about both.)
3. **Conversion.** Feed the quantized stream through the mirror frame by
   frame and record the motor bytes. Keep per-frame diagnostics (envelopes,
   ownership, reallocation state) alongside; aggregate statistics alone hide
   exactly the frame-level structure you care about.
4. **Evaluation.** The questions that mattered, in order:
   - *Safety*: is centered content byte-invariant under the change?
   - *Saturation*: fraction of frames at command ceiling, per motor —
     saturation is not inherently wrong (loud content should slam), but
     a change that triples it is eating the dynamic range.
   - *Structure*: does the output allocation track the input structure
     (frequency bands, panning, event onsets) when you plot it? Plot first,
     aggregate second.
   - *Cross-validation*: any candidate that survives must produce
     byte-identical output across implementations before it ships.

## The synthetic vectors as first-class regression

`../tests/vectors` are synthetic on purpose: they are copyright-free and can
be committed, which the corpus cannot. Each vector exists to exercise one
specific path (frequency routing, migration, reallocation, silence tails,
quantization edges). When a corpus finding leads to an algorithm change,
add a synthetic vector that captures the finding — the corpus proves the
problem exists, the vector keeps it fixed.

## Hard-won methodological notes

- **Normalize before you convert.** The mirror expects float input in ±1.0;
  feeding raw int8 produces confidently wrong, fully-saturated output that
  looks like a converter bug. This exact mistake cost a night-time debugging
  session once; the records are normalized `(int8)/128.0` now.
- **Cold vs warm state.** The converter is stateful with long leases
  (ownership survives 12 silent frames). Comparing implementations from
  different start offsets is meaningless unless both start cold at the same
  frame.
- **The analysis motor model is not the converter's.** Offline "felt force"
  plots use a separate rotor simulation; spikes in that plot can be artifacts
  of the analysis model rather than the command stream. Compare command
  bytes first.
