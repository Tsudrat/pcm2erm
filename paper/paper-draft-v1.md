# Perceptual Re-authoring of Stereo Haptic PCM for Mismatched ERM Motors

**Draft — working notes toward an arXiv-style tech report**
*Authors: TBD · Status: skeleton with evidence wired in*

---

## Abstract

Modern games author haptics as stereo PCM waveforms for the DualSense
controller's two matched wideband voice-coil actuators. Most PC gamepads,
however, carry two *mismatched* eccentric rotating mass (ERM) motors — a
large slow rotor in the left grip and a small fast one in the right grip —
which cannot reproduce the waveform at all. We frame conversion between
these actuator families as **perceptual re-authoring** rather than signal
processing: the converter classifies what kind of event is happening and
re-expresses it within the target hardware's physical envelope. We identify
a structural conflict unique to mismatched-motor hardware — frequency
content and stereo position compete for the same two actuators — and present
a realtime converter built around frequency-band ownership, attack
re-articulation, and energy-conserving directional reallocation. The
converter is evaluated offline against a corpus of haptics recorded from
commercial games, with byte-exact agreement across independent C#, C++, and
Python implementations. We also report negative results: several plausible
mechanisms fail for structural rather than parametric reasons.

## 1. Introduction

*(Positioning: DualSense HD haptics adoption in PC games is growing; the
legacy-rumble fallback many games include is often absent or perfunctory.
Players using DualShock 4 or Xbox-style controllers through input-mapping
software lose the haptic channel entirely — e.g., upstream input-mapping
software drops the PCM stream on the floor for non-DualSense output devices.
Meanwhile the two actuator families are physically incompatible: voice-coil
actuators are wideband, position-controlled, and matched; ERM motors are
frequency-deaf, amplitude-coupled, slow, and mismatched.)*

Contributions:

1. A formulation of PCM→ERM conversion as perceptual re-authoring, with
   the frequency/stereo actuator conflict made explicit.
2. A small realtime converter (≈500 lines, allocation-free hot path)
   implementing frequency ownership, attack re-articulation, directional
   reallocation, and rotor compensation.
3. An evaluation methodology: recorded in-game haptics transport-simulated
   offline, cross-validated byte-exactly across three implementations in
   three languages.
4. Documented negative results with measurements.

## 2. Hardware constraints

- DualSense: two matched linear resonant actuators, wideband (~10–500 Hz
  authored content), frequency and amplitude independent, stereo free.
- ERM pair: heavy rotor τ ≈ 40 ms in left grip, light rotor τ ≈ 20 ms in
  right grip. Vibration frequency is coupled to intensity (rotation rate);
  nothing under ~20 ms exists physically.
- Consequence: the only shared perceptual axis is **texture character** —
  heavy feels low/thuddy, light feels high/buzzy.

## 3. The frequency/stereo conflict

On matched actuators, stereo position is free — left and right are equal
channels. On the mismatched pair, "left" *is* the heavy motor and "right"
*is* the light motor: routing by frequency (timbre) and routing by stereo
(position) are the same dial turned for different reasons. Any static
mapping sacrifices one axis. The corpus shows both axes matter in practice:
combat impacts concentrate at 20–70 Hz, authored textures at 160–250 Hz,
and directional content — while sparse — appears in deliberate, salient
moments (skill sweeps alternating channels every ~80 ms; sustained
lateralized releases of 200–400 ms).

## 4. Converter architecture

*(One subsection per mechanism, each motivated by a measured failure of the
simpler approach. Reference pipeline figure.)*

### 4.1 Band split and allocation
120 Hz crossover; slow band envelopes decide the allocation ratio (what kind
of event), fast total envelope decides magnitude (how much now).

### 4.2 Frequency ownership
Frame-fresh allocation flutters on noise-like spectra straddling the
crossover: measured 0.86 spurious band flips/s on combat recordings.
Ownership hysteresis (enter 0.62 share, clamp margin, decisive-opposite
bypass at 0.80) reduces this to 0.04 flips/s at a cost of ~4 ms additional
migration latency. Evidence rules: silent frames do not vote; very quiet
input routes by measurement — both rules trace to boundary bugs where a loud
event's release tail captured subsequent quiet effects.

### 4.3 Attack re-articulation
ERM rotors cannot render transients; onsets are detected (fast−slow envelope
split) and re-authored as shaped pulses (~8 ms flat, 11 ms decay, 42 ms
total — the shortest event the motors can physically render). Weaker side
masked below ratio 0.35. Attack-time stereo mixing honors input balance at
onset.

### 4.4 Directional reallocation
Attack stereo is structurally inert on continuous lateralized textures —
they do not re-trigger onsets (measured: 20 of 22 combat attack pulses fired
during centered input; attack spatial mix strength 0.0→1.0 changes nothing).
Reallocation: while a lateralized side is hysteresis-confirmed, existing
output energy is redistributed toward the side-matched motor in proportion
to live channel balance. Energy-conserving (an additive variant tripled
command saturation and was rejected); hysteresis-gated (centered content is
byte-invariant); amplitude-gated (quantization edge noise otherwise triggers
false directions). Cost is explicit: frequency character is sacrificed while
lateralized — the strength parameter exposes this tradeoff. *(Include sweep
evidence figure: flat buzz vs antiphase oscillation; archery evidence
figure.)*

### 4.5 Rotor compensation
First-order rotor model per motor; feedforward boost during spin-up, brake
reduction during coast, startup kicks from rest. Command saturation is not
physical saturation — soft clipping is deliberately absent.

### 4.6 Input contract repair
Legacy transport conversion (box16 averaging) floors small negative means
to −1 while truncating small positives to 0, producing phantom release
tails. Targeted repair (zero −1 only in weak frames, preserving bipolar
sub-LSB oscillation) cuts ghost-tail force ratio from ~1.4% to ~0.7% of
peak and shortens tails (18.1 ms → 16.0 ms stop time), while strong content
is bit-exact.

## 5. Methodology

- **Corpus**: haptics recorded in-game from two commercial titles (a
  character-action game and an open-world action RPG) across combat,
  sustained textures, UI pulses, stereo sweeps, archery mechanics. Captured
  at the virtual controller's 48 kHz audio endpoint; transport-simulated to
  the 3 kHz/8-bit interleaved stereo wire format offline. *Corpus is not
  redistributable (copyright); methodology and synthetic regression vectors
  are published instead.*
- **Metrics**: allocation structure over time, ownership flip rates,
  migration latency, saturation fractions, direction agreement on
  lateralized sections, byte-invariance on centered content.
- **Cross-validation**: the converter was implemented independently in C#
  (production), C++ (reference), and Python (research mirror). Outputs are
  byte-identical across all three on ~1800 frames spanning six corpus
  sections, plus 11 synthetic vectors exercising each mechanism. Parameter
  experiments in the Python mirror therefore transfer directly to shipped
  code.

## 6. Results

*(Quantitative table: ownership flips, migration latency, saturation,
direction agreement, strength tradeoff measurements. Caveat: perceptual
validation on physical hardware is ongoing; offline numbers establish
structure, not feel.)*

## 7. Negative results

- **Continuous stereo mixing**: affects quantization noise everywhere; no
  clean separation from signal.
- **Additive directional accents**: loud continuous content has no headroom;
  saturation tripled.
- **Attack-time spatial mixing as the stereo mechanism**: structurally
  inert where lateralization actually happens (continuous textures).
- **Soft clipping / compression**: command ceiling ≠ physical saturation;
  costs contrast for no benefit.
- **Envelope/ownership evidence refactoring** (separating evidence envelope
  from output envelope): byte-identical output on the entire real corpus;
  the theoretical staleness window is structurally inert.

## 8. Limitations and future work

- Perceptual validation on hardware is the binding constraint; several
  parameters (reallocation strength, brake gain) are candidates for user
  studies rather than offline tuning.
- Single actuator-pair target; other ERM geometries (symmetric motors,
  trigger actuators) unexplored.
- The crossover and envelope constants are corpus-informed but not
  learned; a data-driven fitting pass is future work.
- Corpus is two games; broader genre coverage may reveal new structure.

## 9. Related work

*(To survey: haptic transduction / perceptual coding of vibrotactile
signals; audio-to-haptics conversion literature; HD haptic authoring tools;
ERM vs LRA actuator characterization; game industry middleware.)*

---

### Drafting notes (not part of the paper)

- Decide venue/format: arXiv tech report (cs.HC or eess.AS?) vs blog-post
  style. arXiv needs LaTeX eventually; draft in Markdown now.
- Hardware test results (PR #12 protocol) slot into §6 — the paper is
  materially stronger with them; keep draft frozen until user testing done?
- Game names: keep genre-only references, consistent with repo policy.
- Figures available: pipeline.svg, concept_*.png, evidence_sweep.png,
  evidence_archery.png — all already in docs/figures/.
- The negative-results section is arguably the most valuable part for the
  community; consider promoting it in the abstract.
