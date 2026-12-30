# Capturing game haptics for evaluation

Everything pcm2erm does was validated against recorded haptics from real
games. If you want to evaluate the converter against a game we did not
cover — or contribute evidence for a failure mode — this is the workflow
that produced the corpus behind `benchmark.md`.

## What is being recorded

The PC sees the virtual DualSense as a USB audio device with a quad-channel
stream. Games write their haptics into it exactly as they would for a real
controller:

- channels 1/2: the controller speaker (often game audio, sometimes silent)
- channels 3/4: **the haptic PCM, stereo, 48 kHz**

The recording setup loops that endpoint back into a DAW. Any DAW works;
the reference corpus was recorded in REAPER.

## Setup

1. Connect the chain you actually play through (for example:
   DS4Windows with a virtual DualSense output). In the Windows sound
   settings, find the controller's audio endpoint — it appears as a
   playback device.
2. In the DAW, enable the same endpoint as an input using loopback
   capture. In REAPER this is a stereo/quad input pair armed for
   recording; exact routing depends on your audio driver. WASAPI loopback
   of the output endpoint is the reliable path on Windows.
3. Record at the device-native rate (**48 kHz**, 24-bit or float). The
   USB descriptor advertises exactly 48 kHz — anything else is your DAW
   resampling, which is harmless for analysis but adds a step.
4. Record video of the gameplay simultaneously if you need ground-truth
   alignment between haptic events and what was on screen. OBS is fine.
   For most analysis purposes, an annotated recording without video is
   already useful.

## What to capture

Content value is not uniform. Roughly in order of information density:

1. **Lateralized content** — anything where the game authors left/right
   position: directional impacts, sweeps, effects panned to one side.
   Centered content is the common case and the least informative.
2. **Continuous high-frequency textures** — vehicle engines, swimming,
   grinding, gliding. These exercise the allocation stability mechanisms.
3. **Impacts** — hits, landings, collisions. These exercise attack
   re-articulation.
4. **UI pulses** — menu ticks, confirmations. These are often frequency
   sweeps and exercise band migration.
5. **Layered content** — a quiet continuous effect under a loud one.
   Masking behavior lives here.

Thirty to ninety seconds per scene is plenty. Annotate what each segment
is — a rough label ("sprinting on grass", "menu navigation") is enough;
frame-accurate annotation is not needed.

## Sanity checks before analyzing

- Open the wav and confirm channels 3/4 actually contain signal (they are
  silent if the game fell back to legacy rumble instead of HD haptics —
  itself an interesting finding).
- Check for clipping: sustained runs of samples at full scale mean the
  capture chain clipped, not the game.
- Confirm stereo independence: if channels 3 and 4 are bit-identical
  everywhere, the capture collapsed to mono and lateralization analysis
  is impossible.

## From capture to converter input

The converter consumes the transport format — 3 kHz, 8-bit interleaved
stereo — not the 48 kHz capture. The resampling/quantization step matters
because the transport converter's quantization behavior is part of what
the DSP compensates for (see the box16/sinc64 section of `design.md`).
When evaluating, resample offline through the same conversion your chain
uses rather than a generic resampler.

## Contributing

Recorded game audio cannot be committed to this repository for copyright
reasons, which is exactly why the test vectors are synthetic. If your
capture demonstrates a failure mode, the useful contribution is:

1. a description of the scene and the wrong behavior,
2. the measurement (envelope plots, allocation over time),
3. ideally a **synthetic vector** that reproduces the same input
   structure — that can be committed and becomes a permanent regression
   test.
