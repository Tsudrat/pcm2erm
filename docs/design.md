# Design rationale

This document explains why pcm2erm is shaped the way it is. The conversion
problem is fundamentally lossy; every mechanism here exists because a
simpler approach was tried and measured against real game haptics, or
because the physics forces it. The evidence referenced throughout is in
`benchmark.md`.

## The problem

DualSense HD haptics are a stereo PCM waveform authored for two matched
wideband linear actuators — one in each grip. The signal has:

- **frequency content** spanning roughly 10–500 Hz (impacts are low,
  textures are high, UI pulses sweep),
- **stereo position** (events can be left, right, centered, or sweeping),
- **amplitude envelope** (attack transients, sustained bodies, release
  tails).

The target hardware — two ERM motors — is almost insultingly different:

- The motors are **mismatched**: a large heavy rotor in the left grip
  (slow, powerful, low-pass feel) and a small light rotor in the right
  grip (fast, weaker, crisper). They are not two equal channels; they are
  two different instruments that happen to be wired to the same stereo
  bus.
- They are **slow**: the heavy rotor has a spin-up/coast time constant of
  roughly 40 ms, the light one 20 ms. Nothing under ~20 ms exists
  physically no matter what the command says.
- They are **frequency-deaf**: an ERM motor at intensity *x* spins at
  some rate and shakes at that rotation frequency; you do not get to
  choose the vibration frequency independently of intensity. There is no
  sense in which 80 Hz content can be "played" as 80 Hz.

So the conversion is not audio processing. It is closer to what a haptics
authoring tool does: given a rich signal, decide **what kind of event is
happening** and **how strong it should feel**, then express that on the
available actuators. The question the design answers, per 10.7 ms frame:
how hard should each motor spin right now?

![pipeline overview](figures/pipeline.svg)

## Frequency routing

The only reliable perceptual axis the two motors share is **texture
character**: heavy motor output feels low/thuddy, light motor output feels
high/buzzy. So the first split is frequency:

- A crossover at 120 Hz (two cascaded biquads per band per channel — a
  fourth-order Linkwitz–Riley pair) separates the input into low and high
  bands.
- Band envelopes decide the allocation ratio; the total unfiltered
  envelope decides how much output is needed now.

The 120 Hz crossover is supported by corpus analysis: combat impacts
concentrate at 20–70 Hz, authored high-frequency textures at 160–250 Hz,
UI pulses sweep across. The middle is genuinely sparse in practice.

The allocation ratio uses the **slow** band envelopes — what kind of event
this is — while the output magnitude follows the **fast** total envelope —
how much is happening now. Splitting these two questions is what keeps
sustained textures stable while attacks stay punchy.

![frequency routing on centered tones](figures/concept_frequency_routing.png)

## Frequency ownership

The naive version of band allocation computes the ratio fresh every frame.
Real content is not that clean: noise-like textures straddle the
crossover, and the measured ratio jitters around 50/50. Frame-fresh
allocation then flutters energy between the two motors at random — a
 gritty artifact with no authored counterpart, measured at 0.86 spurious
band flips per second on combat recordings.

Ownership makes band allocation an **event-level** decision:

- Once a band consistently dominates (share above 0.62 for a few frames),
  it **owns** the event: ambiguous spectra are clamped to keep at least
  55% of the allocation on the owning motor.
- A **decisive opposite** spectrum (above 0.80) is a real migration, not
  noise, and bypasses the clamp — this is how frequency-sweeping UI
  pulses still travel between motors in ~40 ms.
- Ownership evidence must come from actual input: silent frames neither
  confirm nor extend ownership, and very quiet input keeps whatever
  ownership exists but is routed by measurement — otherwise a loud
  event's release tail would drag the next quiet effect onto the wrong
  motor. (These two rules each fixed a demonstrated boundary bug.)
- Short gaps do not end an event; long silence releases ownership.

The measured effect: spurious ownership flips drop from 0.86/s to 0.04/s
on the combat corpus, while deliberate band migration costs only ~4 ms of
extra latency versus the unclamped baseline.

![ownership migration](figures/concept_ownership_migration.png)

## Attack re-articulation

ERM motors cannot reproduce fast transients — the rotor physically cannot
accelerate in one frame. Left alone, every crisp impact becomes a soft
swell. The converter instead **detects** onsets (fast envelope minus slow
envelope per band and overall) and **re-authors** them as shaped pulses:
roughly 8 ms flat then an 11 ms exponential decay, about 42 ms in total —
the shortest event the motors can actually render.

Two subtleties matter:

- **Masking**: when one side of the pulse is much weaker than the other
  (ratio 0.35), it is dropped entirely. Simultaneous heavy+light output at
  very different strengths mostly feels like the stronger one anyway, and
  the physical coupling through the shell does additional masking.
- **Attack stereo**: at onset time, the pulse allocation is pulled toward
  the input's stereo balance (spatial mix 0.70). Attacks are when side
  information is most perceptible, and a transient is broadband anyway,
  so the frequency cost of honoring stereo is minimal. See the next
  section for why this is necessary but not sufficient.

## Stereo: the fundamental conflict, and directional reallocation

Here is the hardest constraint of the whole design: **frequency and
stereo position compete for the same two actuators**. On the DualSense,
left/right are two equal actuators, so stereo position is free — it costs
nothing. On ERM hardware, "left" means the heavy motor and "right" means
the light motor. Routing by frequency (timbre) and routing by stereo
(position) are literally the same dial turned for different reasons.

The corpus makes the conflict concrete:

- Most game haptics are **centered or near-centered** — stereo is used
  sparingly, usually for deliberate moments (skill sweeps, directional
  impacts).
- When lateralized content does come, it is mostly **continuous
  directional texture**, not discrete onsets. In the ACT-game recordings the
  clearest example is a skill sweep: input channels alternate smoothly
  every ~80 ms for a second. Archery releases are 200–400 ms of sustained
  right-lateralized energy.

Attack-time stereo mixing handles the onset case but cannot handle the
continuous case, because continuous textures **do not re-trigger onsets**:
the energy envelope is already up, so nothing detects. Measured on the
sweep section: 20 of 22 attack pulses fired during centered input, and
varying the attack spatial mixing strength from 0.0 to 1.0 changes almost
nothing (direction agreement 0.612 regardless) — the mechanism is
structurally inert exactly where lateralization actually happens.

**Directional reallocation** is the answer implemented here:

- A detector tracks the signed stereo asymmetry on fast per-channel
  envelopes. When one side exceeds 0.25 asymmetry for two confirming
  frames, that side is **active**; sustained centered content releases it
  after a short lease.
- While a side is active, the output energy is **redistributed** toward
  the side-matched motor in proportion to the live channel balance —
  continuously, so a smooth sweep becomes a smooth oscillation of energy
  between the grips.

The design choices, and why:

- **Amplitude-sum-preserving, not additive.** (The pre-mapping motor
  amplitudes are redistributed, not added to; this is a drive-budget
  invariant, not a guarantee about mechanical energy after nonlinear
  motor mapping.) The first implementation added
  directional accent pulses on top of the sustained output. Loud
  continuous content — exactly where directional sweeps live — has no
  headroom: saturation tripled and the accents flattened against the
  ceiling. Reallocation moves existing energy instead; total output
  energy is conserved within a few percent and saturation slightly
  *decreases*.
- **Hysteresis-gated activation, not continuous mixing.** Raw continuous
  stereo mixing would affect noise-level channel imbalance everywhere.
  Gating makes centered content **byte-identical** to the frequency-pure
  baseline — verified across the whole corpus.
- **Amplitude-gated evidence.** The leading edge of an event is often one
  or two quantization steps in a single channel, which reads as fully
  lateralized. Without an amplitude floor this produced false direction
  triggers in quiet charge-up moments.
- **Self-scaling.** The reallocation target follows the live channel
  balance: mildly panned content tilts mildly, hard-panned content tilts
  fully. The strength parameter is the master dial for the tradeoff.

The cost is real and should be understood: reallocation buys directional
expression **with frequency character**. A left-panned high-frequency
texture moved onto the heavy motor loses its buzzy timbre while it is
being spatialized. This tradeoff is fundamental — there is no mapping on
two mismatched motors that preserves both — and the strength parameter is
how it gets tuned. What the corpus evidence says is that the alternative
is not "perfect frequency purity" but "no directional expression at all".

![directional reallocation on a stereo sweep](figures/concept_directional_reallocation.png)

## Motor compensation

The final layer models each rotor as a first-order system (τ ≈ 40 ms
heavy, 20 ms light) tracking the commands actually sent, and compensates:

- **Feedforward**: while the target is above the modeled rotor speed, the
  command is boosted — the motor reaches the intended intensity sooner.
- **Brake**: while the target is below the modeled speed, the command is
  cut below target — the rotor sheds energy faster and quiet textures are
  not smeared by coasting.
- **Startup kick**: a motor at rest for more than a frame or two gets two
  frames of elevated command to break static friction, and a small floor
  keeps intentional output above the no-rotation zone.

This is also why command saturation is not treated as a problem: a
command at the byte ceiling is not the same as a physically saturated
rotor, and the feedforward intentionally overdrives during spin-up. Soft
clipping the command would only cost intensity.

## Input contracts: box16 and sinc64

The library consumes the 3 kHz transport stream, but that stream is itself
a lossy conversion of the 48 kHz source, and the two real-world converters
differ in a way that matters at low level:

- **box16** averages each block of 16 input samples. It is cheap and
  legacy-default, but it *floors* small negative means to −1 while small
  positive means truncate to 0. Quiet content therefore carries a phantom
  negative bias, and release tails read as permanent weak signal: a ghost
  rumble after effects end.
- **sinc64** is a proper windowed resampler with symmetric truncation
  toward zero; −1 is a real weak signal there.

For box16 inputs the converter applies a targeted repair: frames whose
strongest sample is ±1 have their −1 samples zeroed, **unless** the same
frame also contains positive samples — a genuinely bipolar sub-LSB
oscillation, which is real signal. Stronger frames are never touched
(this boundary was itself a bug caught in review: an earlier version
zeroed −1 in all frames, measurably altering strong content). The repair
cuts the ghost-tail force ratio from ~1.4% to ~0.7% of peak force and
stops release tails measurably sooner, while strong content is
bit-exact with the unrepaired path.

![weak tail behavior](figures/concept_quantization_tail.png)

## What is deliberately not done

- **No soft clipping / compression** of loud content. Command saturation
  is not physical saturation; compression would cost contrast for no
  measured benefit.
- **No waveform matching.** The output is not trying to be a filtered
  version of the input. Perceptual structure — events, textures,
  directions — is what survives.
- **No use of audio channels 1/2.** Some games mirror game audio or
  controller-speaker content there; the haptic design treats channels 3/4
  as the only input.

## Realtime properties

Per frame: 32 stereo samples through four cascaded biquad sections per
channel, a handful of exponential envelopes, one allocation and two motor
mappings. No allocation, no exceptions, no I/O, no unbounded loops. The
implementation is a few hundred lines and easy to audit — that is a
feature: haptics pipelines run inside input-device hot paths where
surprises are expensive.
