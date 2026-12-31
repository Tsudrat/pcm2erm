# Benchmark evidence

The design choices in pcm2erm were iterated against **recorded in-game
DualSense haptic streams** rather than synthetic tones alone. This document
summarizes the corpus, the evaluation harness, and the evidence behind
each major decision. Game recordings are copyrighted material and are not
distributed; the corpus structure and the harness are described so the
methodology can be repeated with your own captures.

## Corpus

Two capture sets, recorded by looping the virtual DualSense's USB audio
render endpoint back into a DAW (channels 3/4 carry the haptics):

**Zenless Zone Zero** — character-action game, ~150 s of continuous gameplay

- combat early/dense/late: impacts, dense combat textures, skill effects
- a messaging-UI section: nine near-identical complex pulse events
  (~600 ms, migrating low→high frequency) plus one exactly 2× amplitude —
  a natural consistency benchmark
- combat_late 90.4–91.3 s: an authored **stereo sweep** — input channels
  alternate cleanly every ~80 ms, asymmetry ±0.6, high-frequency texture
- combat_late 92.0–92.5 s: the same alternation in low-frequency content

**Genshin Impact** — open-world action RPG, 13 short labeled captures

- sustained high-frequency textures: swimming strokes, wind-glider flight
  (~183 Hz centroid)
- menu wheel spinning: high-frequency UI ticks (~460 Hz), slow then fast —
  a tick-texture articulation benchmark
- sword impacts on trees: low-frequency impulses (~43 Hz)
- climbing: perfectly looped right-channel-only hand-over-hand pulses
  (~490 ms apart) — the cleanest lateralized impulse sequence in the sets
- charged archery: charge-up then release dynamics; three consecutive
  shots each carry a ~200–300 ms right-lateralized (asym ≈ 0.3) sustained
  component, and the skill release is strongly right-lateralized
  (asym 0.46–0.95) low-frequency content

The two UI sets offer a useful contrast: feedback centers around 260–320 Hz
in *Genshin Impact* and 130 Hz in *Zenless Zone Zero*.

Notable absences in both sets: almost no strongly **left**-lateralized
content, and very few discrete lateralized impacts. Real games author
lateralization mostly as continuous textures, not discrete panned hits.
This shaped the stereo design fundamentally.

## Harness

The converter is deterministic per frame (32 stereo samples in, two motor
bytes out), so evaluation is a byte-exact offline simulation: feed the
recorded stream through the converter, measure output allocation,
articulation, saturation, and a first-order rotor-force model. The same
harness runs ablations — every mechanism described in `design.md` was
compared against variants with it changed or removed.

## Evidence behind the major decisions

### Frequency ownership hysteresis

Combat recordings show 0.86 spurious ownership flips per second with
frame-fresh band allocation — audible as unstable grit. Hysteresis with an
opposite-spectrum bypass drops this to 0.04/s while a deliberate
low→high frequency migration still completes in ~42 ms (only ~4 ms slower
than unclamped). Modeled total output force actually *increases* slightly
(+3%) because energy stops splitting across both motors during flutter.

### Attack-time stereo is necessary but structurally insufficient

In the surrounding combat in *Zenless Zone Zero*, 20 of 22 attack pulses fire during
*centered* input — the directional content evolves continuously without
re-triggering onsets. Varying the attack spatial mixing strength 0.0 → 1.0
changes direction agreement on real lateralized frames barely at all
(0.612 regardless of setting). Continuous lateralization is simply
invisible to an onset-triggered mechanism.

### Directional reallocation, and why energy-conserving

The first design added directional **accent pulses** at confirmed side
changes. It worked in quiet content but tripled saturation in loud
continuous content (heavy 3.8%→10.3%, light 4.3%→13.7% frames at ceiling)
— exactly the content where sweeps live has no headroom. The shipped
design redistributes existing energy instead: saturation slightly
*decreases* versus baseline, total output energy stays within ~3%, and
centered files across the whole corpus are byte-invariant. On the sweep
section the output oscillates in antiphase with the authored L/R
alternation; without reallocation the same section is a flat one-motor
buzz with no directional content.


![recorded sweep evidence](figures/evidence_sweep.png)

A stereo skill sweep in *Zenless Zone Zero*: frequency-pure output (middle) renders the
entire lateralized section as flat light-motor buzz; reallocation (bottom)
tracks the authored panning in antiphase.

![recorded archery evidence](figures/evidence_archery.png)

A bow release in *Genshin Impact* is the sharpest conflict in the corpus:
the low-frequency effect is stronger on the right. Frequency routing favors
the left-grip heavy motor;
reallocation moves the energy to the correct side at the cost of frequency
character.

### Quiet-input ownership gating

A loud low-frequency event followed directly by a sustained quiet
high-frequency texture showed the ownership clamp dragging quiet content
onto the heavy motor for ~10 frames after the spectrum flipped — the
decaying release envelope was being used as evidence. Gating evidence to
real input (silent frames do not vote; very quiet input routes by
measurement) fixed both boundaries; a scenario-matrix ablation then
showed the fresh-evidence alternative (never use envelope state) causes
allocation flutter in amplitude-modulated content — the smooth envelope
acting as evidence is a feature for stability, it just cannot be the
only source.

### box16 quantization repair

Legacy box16 conversion floors small negative means to −1 while positive
means truncate to 0. Measured on UI pulse tails: the ghost rumble after
effects end carries ~1.4% of peak modeled force and extends the tail by
~2 ms. The repair (zero −1 only in frames whose max amplitude is 1 LSB
and which show no positive evidence) cuts this to ~0.7% while leaving
strong content bit-exact — including strong frames that legitimately
contain −1 samples, which an earlier broader cleanup corrupted.

### Things measured and rejected

- **Soft clipping / compression**: command saturation is not physical
  rotor saturation; compressing costs contrast for no benefit.
- **Sustained stereo mixing without hysteresis gating**: trades frequency
  purity continuously even for noise-level channel imbalance.
- **Frequency-dependent perceptual weighting, extra braking**: need
  on-hardware judgment, offline metrics cannot settle them.
- **Lower/higher crossover**: corpus band structure supports the 120 Hz
  split; nearby values behave similarly, no evidence for change.

## Cross-implementation validation

The algorithm exists in two implementations that must agree exactly:

- the C# implementation in the DS4Windows experimental pipeline
- this C++ reference implementation

Validation: six corpus sections covering the important paths
(lateralized sweep, archery charge/release, menu-wheel ticks, climbing
pulses, swimming texture, grass noise — 234/187/328/300/400/400 frames)
are fed through both. Output is **byte-identical** on every frame. The
same vectors validate the Python research mirror used for experiments,
so all three implementations agree exactly.

## Remaining open questions

These are known to matter but cannot be settled offline; they are the
calibration targets for on-hardware testing:

- Directional reallocation strength: is full-strength (1.0) too much
  frequency sacrifice for the directional benefit? The constant is a
  single dial.
- Whether alternating heavy/light accents at 5–8 Hz read as "sweeping
  motion" or as noise — motor inertia is right at the edge of the sweep
  rates games author.
- High-frequency perceptual weighting and brake strength.

## Directional reallocation strength tradeoff

Measured on the archery corpus section (the strongest frequency-vs-direction
conflict: right-lateralized low-frequency content), output energy fraction
landing on the side-matched motor vs the frequency-correct motor:

| strength | side-matched energy | frequency-pure energy |
|---|---|---|
| 0.0 | 0.38 | 0.83 |
| 0.5 | 0.52 | 0.63 |
| 0.7 | 0.52 | 0.54 |
| 1.0 | 0.59 | 0.46 |

Climbing-style content (right-lateralized *and* high-frequency) has no
conflict — both motors are the same target — and renders ~0.96 on both
metrics at any strength. The tradeoff only exists where lateralization and
spectrum disagree. Side-matched energy at full strength does not reach 1.0
because the reallocation target follows the live channel balance rather
than snapping to a hard side; partial panning tilts partially by design.

Which point on this curve feels right is a hardware perception question
the offline evidence cannot answer.
