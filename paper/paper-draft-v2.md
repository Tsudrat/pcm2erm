# Two Motors, Too Many Dimensions

*Retargeting Stereo Haptics to Asymmetric Rumble Motors*

<!--
Cloud handoff: comments marked CLOUD are editorial prompts, not paper text.
Use the VM captures and experiment logs to check the historical comparisons
against their actual revisions. Keep a result historical if it predates the
final converter. Do not silently relabel old plots as new runs. Keep game
names generic and raw captures private. Prefer one telling detail per case
over a catalogue of tuning runs. Target 4-6 pages in the eventual layout.
-->

## Abstract

A game asks for a heavy impact in the right hand. The controller has a
heavy motor, but it is in the left hand. This conflict arises when
translating stereo haptic waveforms to a pair of unequal eccentric rotating
mass (ERM) motors: the choice of motor determines both the character of a
vibration and where it originates. We describe **pcm2erm**, a real-time
converter that uses frequency content to allocate drive by default and
allows sustained stereo imbalance to move drive toward one grip. The
transfer cannot weaken the selected grip or increase the sum of the two
drive amplitudes before motor mapping. Recordings from two games illustrate
why the distinction between an impact and a moving texture matters. In one
effect, the dominant channel changed roughly every 80 ms, yet 20 of 22
detected attacks occurred during centered input. Steering only the attacks
missed most of the motion. We examine what survives in the motor commands
and where the hardware forces a choice.

## 1. Introduction

*Which hand should feel the release of a bowstring?*

In one of our recordings, the game answers twice. The low frequencies
suggest a heavy thump. The larger waveform in the right channel puts it
in the right grip. On a DualSense, the game can send that low-frequency
waveform straight to the right actuator. On a DualShock 4, the motor we
would choose for the thump is on the left.

This project began with a smaller question. Could someone playing a PC
game with an older controller use the haptic track the game already
produces for a newer one? Working on the output path in DS4Windows gave
us access to that track. It also made the mismatch unusually concrete:
by the time each block of stereo samples reached the old controller, we
had to turn it into two numbers.

<!-- CLOUD: If the development notes preserve a specific first encounter
with this mismatch, add two sentences here. Distinguish what someone felt
on a controller from what was discovered later in a plotted capture. -->

The useful question turned out to be *when to change our minds*. If the
input stays centered, the two motors are available to distinguish a rumble
from a buzz. If a sustained effect moves across the controller, insisting
on that distinction can erase the movement entirely. We use the frequency
split as a starting point and make the conditions for departing from it
explicit.

## 2. The Mapping Problem

An ERM motor spins an off-center mass. Changing its speed changes both
the rate and the strength of the vibration. The rotor also takes time to
accelerate and coast down. A sequence of motor commands therefore cannot
specify the frequency, amplitude, and timing of a waveform independently.

The asymmetry of the pair offers a useful shortcut. We can use the larger,
slower left motor for low-frequency content and the smaller, faster right
motor for high-frequency content. This is a choice of *texture*, not a
request for either rotor to spin at the input frequency.

| Dominant input | Stronger on the left | Stronger on the right |
| --- | --- | --- |
| Low frequencies | Both cues favor the heavy motor | Texture favors heavy; position favors light |
| High frequencies | Texture favors light; position favors heavy | Both cues favor the light motor |

*Table 1. A routing decision for a DualShock 4. In two of the four cases,
the same motor serves both purposes.*

There is a third case outside the table. A centered signal gives no
preferred side. Sending equal drive to both grips might seem neutral, but
it would give a centered thump and a centered buzz the same motor split.
We instead treat balance as a reason to leave frequency routing alone.
This choice can itself introduce a spatial bias: a centered buzz may
drive mostly the right grip.

<!-- CLOUD: For a hardware illustration, replace Table 1 with a diagram
of the two grip layouts and the two competing routes for the bow release.
Add verified hardware references for the actuator descriptions. -->

## 3. Method

The converter reads 32 stereo sample pairs at 3 kHz, or about 10.7 ms
of signed 8-bit PCM per frame. It emits two unsigned 8-bit commands.
The C++ implementation keeps state between frames and performs no heap
allocation or I/O while processing them.

### 3.1 Separating strength from texture

We estimate overall strength from the unfiltered stereo signal. In
parallel, a fourth-order Linkwitz-Riley crossover at 120 Hz separates
each channel into low and high bands. We pool power across channels
within each band and smooth it over time. The low band's share of the
combined band power gives an initial heavy-motor share.

Why measure strength separately? A tone passing through the crossover
can lose power in the sum of the two filtered power estimates even at
constant input amplitude. Using that sum for strength would turn a change
in frequency into an unintended dip in drive.

Near the crossover, small fluctuations can repeatedly change which motor
leads. We give the dominant band temporary *ownership*: it retains a
small lead while the evidence is ambiguous. With the default settings,
acquiring ownership takes two frames above a 55% share. Switching normally
takes four frames above 62%, but a decisive reversal can bypass the wait.
Silent frames cast no vote. At very low levels we use the measured split
so that the tail of a loud impact cannot indefinitely claim the next
quiet effect.

### 3.2 Giving short attacks time to register

A brief peak can end while a rotor is still accelerating. We detect a
rapid rise from the difference between fast and slow power estimates and
add a short pulse with a decaying tail. The pulse lasts about 42 ms in
this implementation, a design choice rather than a physical minimum.
Its initial split reflects both the onset spectrum and the channel
balance at that instant.

This works only when there is an onset to steer. A texture can travel
from one hand to the other without getting any louder.

### 3.3 Moving drive in one direction

For sustained effects, we track the two channel amplitudes separately.
Let $a_L$ and $a_R$ be the square roots of the smoothed channel powers.
For nonzero input, define the spatial target $s$ and signed imbalance $d$:

$$
s = \frac{a_L}{a_L+a_R}, \qquad d = 2s-1.
$$

By default, two consecutive sufficiently loud frames with $d>0.25$
confirm the left side; $d<-0.25$ does the same for the right. The
detector remembers the side through brief gaps, clearing it after nine
neutral frames. Remembering a side and moving drive are separate decisions.
As the smoothed imbalance approaches zero, so does the transfer weight.

Let $H$ and $L$ be the nonnegative heavy- and light-motor amplitudes
after frequency routing and attack shaping. For a positive budget
$B=H+L$, the current heavy share is $r=H/B$. Ignoring small numerical
guards, the constrained target is

$$
r^* =
\begin{cases}
\max(r,s) & \text{left confirmed}, \\
\min(r,s) & \text{right confirmed}, \\
r & \text{otherwise}.
\end{cases}
$$

With strength $k$ between zero and one and threshold $\theta=0.25$, we
interpolate toward that target:

$$
\alpha = k \min(1, |d|/\theta), \qquad
r' = r + \alpha(r^*-r).
$$

The new amplitudes are $H'=Br'$ and $L'=B(1-r')$. A zero budget
requires no transfer. The sum $H'+L'=H+L$ is preserved at this stage;
the result says nothing about mechanical energy or perceived intensity.

The maximum and minimum are important. Suppose a low rumble already
assigns 90% of the drive to the left motor. The input pans left, with
70% of the channel amplitude now on that side. Matching the pan literally
would *reduce* left drive from 90% to 70%. The constrained rule leaves it
at 90%. A confirmed pan can help its own side, never hurt it.

### 3.4 From amplitudes to motor commands

Each motor has a nonlinear drive curve and a first-order estimate of
rotor speed. We boost the command during spin-up and reduce it when the
estimated rotor is already coasting faster than requested. A weak start
from rest can receive a short extra kick. A newly constructed converter
assumes rest; a reset during playback makes no such assumption. Clearing
software state does not stop a spinning rotor.

The model is an approximation. Its purpose is to shape the commands;
it does not measure what happens at the player's hand.

## 4. Evaluation

We captured the two haptic channels at a virtual controller's 48 kHz
audio endpoint and simulated the conversion to the 3 kHz input format
offline. The material includes about 150 seconds of continuous play
from a character-action game and 13 labeled clips from an open-world
action RPG. We replayed the same inputs with individual mechanisms
changed or disabled.

The comparisons below come from [development experiments](../docs/benchmark.md).
Each addresses a particular design decision. They are not a single
benchmark of the final configuration against one common baseline.

<!-- CLOUD: Identify the converter revision, input mode, clip boundaries,
warm-up and settings behind each comparison. Verify the 20/22 count and
definition of centered input in the abstract and Section 5. For the two
plots, check whether transfer-only routing and live weighting were active;
regenerate if possible, otherwise retain the historical labels. -->

### 4.1 Does stability cost responsiveness?

We want to suppress rapid changes of the leading band in a noisy combat
texture without holding a deliberately rising effect on the heavy motor.
The two measurements pull in opposite directions.

| Routing during development | Spurious changes per second | Low-to-high transition |
| --- | ---: | ---: |
| Recompute each frame | 0.86 | ~38 ms |
| Ownership with reversal bypass | 0.04 | ~42 ms |

*Table 2. Band stability on combat material and response to a deliberate
frequency change. The transition time describes routing, not rotor speed.*

The additional delay was about 4 ms in this comparison. The distinction
between a noisy boundary and a clear reversal let us keep a relatively
long confirmation window without imposing it on every transition.

<!-- CLOUD: Supply the flip-counting rule, observation duration, migration
stimulus and timing estimator. Explain how sub-frame differences were
obtained with 10.7 ms frames, or report the original frame counts instead. -->

### 4.2 A moving texture with few attacks

![Recorded channel envelopes and motor commands during a stereo sweep](../docs/figures/evidence_sweep.png)

*Figure 1. A skill effect in the action game. Top: recorded channel
envelopes. Middle and bottom: normalized motor commands with sustained
redistribution disabled and enabled, respectively.*

Between about 90.4 and 91.2 seconds, the stronger input channel changes
roughly every 80 ms. The spectrum remains high throughout most of the
sweep. In the middle trace, the light motor holds nearly steady while
the heavy motor falls silent. The bottom trace recovers a sequence of
opposing rises and falls. Whether the rotors can follow those commands
quickly enough for a player to feel motion is a separate question.

### 4.3 A bow release on the wrong side

![Recorded bow release and corresponding heavy and light motor commands](../docs/figures/evidence_archery.png)

*Figure 2. A bow skill in the RPG, with the same panel order as Figure 1.
The two bursts differ in channel balance. The second, near 15.2 seconds,
is the clearest test of the trade-off.*

The first burst gives the two input channels similar amplitudes. In the
second, the right channel rises well above the left. Without sustained
redistribution, the heavy motor leads through much of that second burst.
With redistribution, the light motor takes the lead. The price of putting
the release in the right grip is visible in the same plot: less of the
low-frequency event reaches the heavy motor.

<!-- CLOUD: If the archived strength sweep has recoverable metric definitions,
add a short comparison with right-sided high-frequency climbing pulses as
a control. Define the windows and denominators; do not treat the archived
side and frequency scores as complementary shares. -->

## 5. What Didn't Work

**Steering only the attacks.** An onset seemed like a convenient place
to encode direction while leaving the rest of an effect free to express
texture. In the sweep section, however, 20 of 22 detected attacks fell
on centered input. The detector was answering a different question:
*when did something start?* The part we wanted to follow had already
started.

**Adding a pulse on each side change.** A short accent can make a quiet
signal more distinct in the command trace. In loud, continuous material,
the command often has little room to rise. In an early comparison, the
fraction of frames at the command ceiling rose from 3.8% to 10.3% for the
heavy motor and from 4.3% to 13.7% for the light one. This led us to move
existing drive between motors instead. A command at its ceiling does not
imply that the rotor has reached full speed.

**Following every imbalance.** At the edge of silence, one channel can
contain a single quantization step while the other contains zero. The
normalized imbalance then looks exactly like a deliberate hard pan.
Requiring a minimum amplitude before confirming a direction keeps that
one step from deciding where the next effect belongs.

<!-- CLOUD: Check the saturation baseline and frame population. If there is
a log or plot of the first failed approach that changed the design, use it
to replace a generic explanation here. Keep the section short. -->

## 6. Discussion and Conclusion

We evaluated what the converter sends to the motors, not what the player
ultimately feels. A particularly useful next test would replay the sweep
on a physical controller and ask whether the alternating commands feel
like movement, a change in texture, or neither. Agreement between software
implementations cannot answer that question.

The recordings cover only two games and contain few strongly left-sided
effects. Mirroring an input is easy; mirroring the hardware is not. A
rightward sweep ends on the faster rotor, while a leftward sweep ends on
the slower one. We should not assume that the two feel equally clear.

So which hand should feel the bowstring? For the recorded release, we
let the right motor take the lead. For a centered impact with much the
same spectrum, we would favor the left. The difference is the information
the game supplied about *where* the effect belongs. Two unequal motors
cannot reproduce the original waveform, but the choice between them can
still depend on what happens in the game.

### Reproduction notes

The [reference implementation](../src/pcm2erm.cpp), [synthetic regression
vectors](../tests/README.md), and [Python mirror](../research/mirror.py)
are available with this note. The game recordings are not distributed.
The synthetic tests check converter behavior; they do not reproduce the
recorded-game measurements in Section 4.

<!-- CLOUD: Add a compact parity statement only for the exact revisions,
modes and corpus sections compared. Link the experiment notes or describe
how to repeat the analysis with a reader's own recordings. -->
