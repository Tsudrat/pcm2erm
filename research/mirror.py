"""Python reference mirror of the pcm2erm algorithm.

This is a direct transliteration of src/pcm2erm.cpp, written for readability
and experimentation rather than speed. It is byte-exact with the C++ reference
implementation and the production C# implementation on every validation vector
(see research/validate_mirror.py).

The point of a third implementation is methodological: experiments are far
easier to run in Python, and having the mirror byte-validated means conclusions
drawn from it transfer to the shipped implementations.
"""

import math

SAMPLE_RATE = 3000
SAMPLES_PER_FRAME = 32
FRAME_MS = SAMPLES_PER_FRAME * 1000.0 / SAMPLE_RATE

DEFAULTS = dict(
    crossover_hz=120.0,
    noise_gate=0.004,
    gain=2.0,
    gamma=0.75,
    high_frequency_output_gain=1.15,
    pulse_gain=3.0,
    mask_ratio=0.35,
    pulse_spatial_amount=0.70,
    pulse_cooldown_frames=6,
    owner_enter_share=0.55,
    owner_switch_share=0.62,
    owner_clamp_margin=0.05,
    owner_clear_opposite_share=0.80,
    owner_minimum_amplitude=0.015,
    owner_enter_confirm_frames=2,
    owner_switch_confirm_frames=4,
    owner_silence_reset_frames=12,
    directional_strength=1.0,
    light_output_gamma=0.75,
    directional_threshold=0.25,
    directional_minimum_amplitude=0.02,
    directional_smoothing_ms=15.0,
    directional_confirm_frames=2,
    directional_neutral_lease_frames=9,
    feedforward_gain=0.35,
    brake_gain=0.50,
)


def make_biquad(cutoff_hz, high_pass, sample_rate=SAMPLE_RATE):
    omega = 2.0 * math.pi * cutoff_hz / sample_rate
    sine = math.sin(omega)
    cosine = math.cos(omega)
    alpha = sine / (2.0 * math.sqrt(0.5))
    a0 = 1.0 + alpha
    cosine_term = 1.0 + cosine if high_pass else 1.0 - cosine
    return dict(
        b0=cosine_term * 0.5 / a0,
        b1=(-cosine_term if high_pass else cosine_term) / a0,
        b2=cosine_term * 0.5 / a0,
        a1=-2.0 * cosine / a0,
        a2=(1.0 - alpha) / a0,
        z1=0.0, z2=0.0,
    )


def biquad_process(f, x):
    out = f['b0'] * x + f['z1']
    f['z1'] = f['b1'] * x - f['a1'] * out + f['z2']
    f['z2'] = f['b2'] * x - f['a2'] * out
    return out


def clamp01(v):
    return min(1.0, max(0.0, v))


class Converter:
    def __init__(self, **overrides):
        p = dict(DEFAULTS)
        p.update(overrides)
        self.p = p
        self.low_pass = [[make_biquad(p['crossover_hz'], False) for _ in range(2)]
                         for _ in range(2)]
        self.high_pass = [[make_biquad(p['crossover_hz'], True) for _ in range(2)]
                          for _ in range(2)]
        self.attack = 1.0 - math.exp(-FRAME_MS / 3.0)
        self.release = 1.0 - math.exp(-FRAME_MS / 12.0)
        self.slow_attack = 1.0 - math.exp(-FRAME_MS / 55.0)
        self.fast_attack = 1.0 - math.exp(-FRAME_MS / 4.0)
        self.directional_attack = 1.0 - math.exp(-FRAME_MS / p['directional_smoothing_ms'])
        self.reset()
        # Construction means a physically stationary motor: arm the startup kick
        # exactly as if two silent frames had passed. Reset() does not re-arm it.
        self.off_frames = [2, 2]

    def reset(self):
        self.clear_energy_state()
        self.previous_command = [0.0, 0.0]
        self.motor_model_speed = [0.0, 0.0]
        self.off_frames = [0, 0]  # mid-stream reset: motor state unknown, no kick
        self.startup_frames_remaining = [0, 0]
        self.silent_frames = 0
        self.frequency_owner = 0
        self.frequency_owner_count = 0
        self.frequency_owner_candidate = 0
        self.direction_side = 0
        self.direction_candidate = 0
        self.direction_count = 0
        self.direction_neutral_frames = 0

    def clear_energy_state(self):
        for channel in self.low_pass + self.high_pass:
            for section in channel:
                section['z1'] = section['z2'] = 0.0
        self.accumulated_low_left = self.accumulated_low_right = 0.0
        self.accumulated_high_left = self.accumulated_high_right = 0.0
        self.accumulated_total_left = self.accumulated_total_right = 0.0
        self.frame_power = 0.0
        self.frame_samples = 0
        self.block_samples = 0
        self.low_power_envelope = 0.0
        self.high_power_envelope = 0.0
        self.total_power_envelope = 0.0
        self.left_power_envelope = 0.0
        self.right_power_envelope = 0.0
        self.fast_low_power = self.slow_low_power = 0.0
        self.fast_high_power = self.slow_high_power = 0.0
        self.fast_total_power = self.slow_total_power = 0.0
        self.pulse_active = False
        self.pulse_age_ms = 0.0
        self.pulse_low_level = 0.0
        self.pulse_high_level = 0.0
        self.transient_cooldown = 0
        self.fast_directional_left_power = 0.0
        self.fast_directional_right_power = 0.0
        # Ownership and direction detection survive this hard reset; see the
        # design notes in docs/design.md (or the C++ source comments).

    # -- per-sample ---------------------------------------------------------

    def process_sample(self, left, right):
        self.frame_power += (left * left + right * right) * 0.5
        self.frame_samples += 1
        self.accumulated_total_left += left * left
        self.accumulated_total_right += right * right

        low_left = high_left = left
        low_right = high_right = right
        for section in range(2):
            low_left = biquad_process(self.low_pass[0][section], low_left)
            high_left = biquad_process(self.high_pass[0][section], high_left)
            low_right = biquad_process(self.low_pass[1][section], low_right)
            high_right = biquad_process(self.high_pass[1][section], high_right)

        self.accumulated_low_left += low_left * low_left
        self.accumulated_low_right += low_right * low_right
        self.accumulated_high_left += high_left * high_left
        self.accumulated_high_right += high_right * high_right
        self.block_samples += 1

    def process_frame(self, frame, legacy_box16_quantization=True):
        """frame: sequence of 64 signed bytes, interleaved L/R at 3 kHz.
        returns (heavy_slow_byte, light_fast_byte)."""
        preserve = [False, False]
        zero_residue = [False, False]
        if legacy_box16_quantization:
            for ch in range(2):
                raw = [frame[s * 2 + ch] for s in range(SAMPLES_PER_FRAME)]
                max_abs = max(abs(v) for v in raw)
                positive = any(v > 0 for v in raw)
                negative = any(v < 0 for v in raw)
                preserve[ch] = max_abs <= 1 and positive and negative
                zero_residue[ch] = max_abs <= 1 and not preserve[ch]

        for s in range(SAMPLES_PER_FRAME):
            values = []
            for ch in range(2):
                raw = frame[s * 2 + ch]
                if raw >= 128:  # int8 sign correction if fed uint8
                    raw -= 256
                # Legacy box16 floors small negative means to -1 while small
                # positive means truncate to zero; exact -1 can be quantization
                # residue. Keep it only with positive evidence in the same weak
                # frame; leave stronger frames unchanged.
                if (legacy_box16_quantization and raw == -1 and zero_residue[ch]):
                    values.append(0.0)
                else:
                    values.append(raw / 128.0)
            self.process_sample(values[0], values[1])

        return self.finish_frame()

    # -- per-frame ----------------------------------------------------------

    def follow(self, current, target):
        coefficient = self.attack if target > current else self.release
        return current + (target - current) * coefficient

    @staticmethod
    def dominance_keep(value, total):
        fraction = value / total
        return clamp01((fraction - 0.08) / (0.18 - 0.08))

    def frequency_ownership_share(self, raw_low_share, current_frame_silent):
        p = self.p

        def clamp_to_owner(share):
            # A decisive opposite spectrum is a real migration, not noise;
            # keep the clamp only for ambiguous band evidence.
            clear_opposite = (
                (self.frequency_owner > 0 and 1.0 - share > p['owner_clear_opposite_share']) or
                (self.frequency_owner < 0 and share > p['owner_clear_opposite_share']))
            if clear_opposite:
                return share
            if self.frequency_owner > 0:
                return max(share, 0.5 + p['owner_clamp_margin'])
            if self.frequency_owner < 0:
                return min(share, 0.5 - p['owner_clamp_margin'])
            return share

        # Silent frames carry no frequency evidence; quiet input is real but
        # not reliable enough to create or migrate the stored owner.
        if current_frame_silent:
            self.frequency_owner_candidate = 0
            self.frequency_owner_count = 0

        if math.sqrt(max(0.0, self.total_power_envelope)) < p['owner_minimum_amplitude']:
            return raw_low_share

        if current_frame_silent:
            return clamp_to_owner(raw_low_share)

        high_share = 1.0 - raw_low_share
        candidate = self.frequency_owner
        if self.frequency_owner > 0 and high_share > p['owner_switch_share']:
            candidate = -1
        elif self.frequency_owner < 0 and raw_low_share > p['owner_switch_share']:
            candidate = 1

        if self.frequency_owner == 0:
            entering = 0
            if raw_low_share > p['owner_enter_share']:
                entering = 1
            elif high_share > p['owner_enter_share']:
                entering = -1

            if entering == 0:
                self.frequency_owner_candidate = 0
                self.frequency_owner_count = 0
            elif entering == self.frequency_owner_candidate:
                self.frequency_owner_count += 1
            else:
                self.frequency_owner_candidate = entering
                self.frequency_owner_count = 1

            if (self.frequency_owner_candidate != 0 and
                    self.frequency_owner_count >= p['owner_enter_confirm_frames']):
                self.frequency_owner = self.frequency_owner_candidate
                self.frequency_owner_candidate = 0
                self.frequency_owner_count = 0
        elif candidate != self.frequency_owner and candidate != 0:
            self.frequency_owner_count += 1
            if self.frequency_owner_count >= p['owner_switch_confirm_frames']:
                self.frequency_owner = candidate
                self.frequency_owner_count = 0
        else:
            self.frequency_owner_count = 0

        return clamp_to_owner(raw_low_share)

    def finish_frame(self):
        p = self.p
        sample_count = max(1, self.block_samples)
        frame_rms = math.sqrt(self.frame_power / max(1, self.frame_samples))
        current_frame_silent = frame_rms < p['noise_gate'] * 0.7
        self.silent_frames = self.silent_frames + 1 if current_frame_silent else 0
        self.frame_power = 0.0
        self.frame_samples = 0

        low_now_power = max(0.0,
            (self.accumulated_low_left + self.accumulated_low_right) / sample_count * 0.5)
        high_now_power = max(0.0,
            (self.accumulated_high_left + self.accumulated_high_right) / sample_count * 0.5)
        total_now_left = max(0.0, self.accumulated_total_left / sample_count)
        total_now_right = max(0.0, self.accumulated_total_right / sample_count)
        total_now_power = max(0.0, (total_now_left + total_now_right) * 0.5)
        self.accumulated_low_left = self.accumulated_low_right = 0.0
        self.accumulated_high_left = self.accumulated_high_right = 0.0
        self.accumulated_total_left = self.accumulated_total_right = 0.0
        self.block_samples = 0

        self.low_power_envelope = self.follow(self.low_power_envelope, low_now_power)
        self.high_power_envelope = self.follow(self.high_power_envelope, high_now_power)
        self.total_power_envelope = self.follow(self.total_power_envelope, total_now_power)
        self.left_power_envelope = self.follow(self.left_power_envelope, total_now_left)
        self.right_power_envelope = self.follow(self.right_power_envelope, total_now_right)
        self.fast_low_power += self.fast_attack * (low_now_power - self.fast_low_power)
        self.slow_low_power += self.slow_attack * (low_now_power - self.slow_low_power)
        self.fast_high_power += self.fast_attack * (high_now_power - self.fast_high_power)
        self.slow_high_power += self.slow_attack * (high_now_power - self.slow_high_power)
        self.fast_total_power += self.fast_attack * (total_now_power - self.fast_total_power)
        self.slow_total_power += self.slow_attack * (total_now_power - self.slow_total_power)

        # Split the two questions ERM re-authoring must answer: the slow band
        # ratio decides what kind of event this is, while the fast unfiltered
        # envelope decides how much output is needed now.
        band_power = max(self.low_power_envelope + self.high_power_envelope, 1e-12)
        total_amplitude = math.sqrt(max(0.0, self.total_power_envelope))
        raw_low_share = max(0.0, self.low_power_envelope) / band_power
        low_share = self.frequency_ownership_share(raw_low_share, current_frame_silent)
        low_total = total_amplitude * low_share
        high_total = total_amplitude * (1.0 - low_share)

        band_total = low_total + high_total + 1e-12
        low_total *= self.dominance_keep(low_total, band_total)
        high_total *= self.dominance_keep(high_total, band_total)

        left_amplitude = math.sqrt(max(0.0, self.left_power_envelope))
        right_amplitude = math.sqrt(max(0.0, self.right_power_envelope))
        stereo_total = left_amplitude + right_amplitude + 1e-12
        stereo_asymmetry = abs(left_amplitude - right_amplitude) / stereo_total
        high_total *= 1.0 + (p['high_frequency_output_gain'] - 1.0) * (1.0 - stereo_asymmetry)

        heavy = low_total
        light = high_total

        # -- attack transients ----------------------------------------------
        if self.transient_cooldown > 0:
            self.transient_cooldown -= 1

        low_onset_power = max(0.0, self.fast_low_power - self.slow_low_power)
        high_onset_power = max(0.0, self.fast_high_power - self.slow_high_power)
        total_onset_power = max(0.0, self.fast_total_power - self.slow_total_power)
        total_onset_threshold = max(0.0006, self.slow_total_power * 0.8)
        if total_onset_power > total_onset_threshold and self.transient_cooldown == 0:
            low_evidence = max(math.sqrt(low_onset_power), math.sqrt(low_now_power))
            high_evidence = max(math.sqrt(high_onset_power), math.sqrt(high_now_power))
            evidence = low_evidence + high_evidence + 1e-12
            low_fraction = low_evidence / evidence
            high_fraction = high_evidence / evidence

            # Stereo position is encoded in the attack, where fast grip motors
            # can communicate side information without turning the whole
            # texture into the wrong timbre.
            left_now_amplitude = math.sqrt(total_now_left)
            right_now_amplitude = math.sqrt(total_now_right)
            spatial_total = left_now_amplitude + right_now_amplitude + 1e-12
            spatial_asymmetry = abs(left_now_amplitude - right_now_amplitude) / spatial_total
            spatial_mix = p['pulse_spatial_amount'] * spatial_asymmetry
            spatial_low_fraction = left_now_amplitude / spatial_total
            spatial_high_fraction = right_now_amplitude / spatial_total
            low_fraction = (1.0 - spatial_mix) * low_fraction + spatial_mix * spatial_low_fraction
            high_fraction = (1.0 - spatial_mix) * high_fraction + spatial_mix * spatial_high_fraction

            low_transient = math.sqrt(total_onset_power) * low_fraction
            high_transient = math.sqrt(total_onset_power) * high_fraction

            weaker = min(low_transient, high_transient)
            stronger = max(low_transient, high_transient)
            if stronger > 0.0 and weaker < stronger * p['mask_ratio']:
                if low_transient < high_transient:
                    low_transient = 0.0
                else:
                    high_transient = 0.0

            self.pulse_low_level = min(1.0, low_transient * p['pulse_gain'])
            self.pulse_high_level = min(1.0, high_transient * p['pulse_gain'])
            self.pulse_age_ms = 0.0
            self.pulse_active = True
            self.transient_cooldown = p['pulse_cooldown_frames']

        if self.pulse_active:
            shape = 1.0 if self.pulse_age_ms < 8.0 else math.exp(-(self.pulse_age_ms - 8.0) / 11.0)
            heavy += self.pulse_low_level * shape
            light += self.pulse_high_level * shape
            self.pulse_age_ms += FRAME_MS
            if self.pulse_age_ms > 42.0:
                self.pulse_active = False

        # -- directional reallocation ---------------------------------------
        self.fast_directional_left_power += (
            self.directional_attack * (total_now_left - self.fast_directional_left_power))
        self.fast_directional_right_power += (
            self.directional_attack * (total_now_right - self.fast_directional_right_power))
        directional_left = math.sqrt(max(0.0, self.fast_directional_left_power))
        directional_right = math.sqrt(max(0.0, self.fast_directional_right_power))
        directional_total = directional_left + directional_right + 1e-12
        signed_asymmetry = (directional_left - directional_right) / directional_total

        observed_side = 0
        if signed_asymmetry > p['directional_threshold']:
            observed_side = 1
        elif signed_asymmetry < -p['directional_threshold']:
            observed_side = -1
        # Near-silent frames carry no reliable direction evidence.
        if (current_frame_silent or
                directional_left + directional_right < p['directional_minimum_amplitude']):
            observed_side = 0

        if observed_side != 0 and observed_side == self.direction_candidate:
            self.direction_count += 1
        elif observed_side != 0:
            self.direction_candidate = observed_side
            self.direction_count = 1
        else:
            self.direction_candidate = 0
            self.direction_count = 0

        if (self.direction_candidate != 0 and
                self.direction_count >= p['directional_confirm_frames']):
            self.direction_side = self.direction_candidate
        if observed_side != 0:
            self.direction_neutral_frames = 0
        else:
            self.direction_neutral_frames += 1
            if self.direction_neutral_frames >= p['directional_neutral_lease_frames']:
                self.direction_side = 0

        if self.direction_side != 0 and p['directional_strength'] > 0.0:
            # Scale by live lateralization evidence: centered input carries no
            # direction to express, even while the neutral lease keeps the
            # confirmed side alive for brief dips in ongoing lateralized content.
            evidence = min(1.0, abs(signed_asymmetry) / p['directional_threshold'])
            weight = clamp01(p['directional_strength']) * evidence
            energy = heavy + light
            target_heavy = energy * directional_left / directional_total
            target_light = energy * directional_right / directional_total
            if energy > 1e-12:
                # Directional transfer, never replacement: reallocation only
                # moves energy toward the confirmed grip. When frequency routing
                # already favors that grip at least as much as the stereo balance
                # does, the frequency split stands — otherwise panning toward a
                # grip would paradoxically weaken it.
                if self.direction_side > 0:
                    # left-dominant input: the left grip is the heavy motor
                    target_heavy = max(target_heavy, heavy)
                    target_light = energy - target_heavy
                else:
                    # right-dominant input: the right grip is the light motor
                    target_light = max(target_light, light)
                    target_heavy = energy - target_light
            heavy += (target_heavy - heavy) * weight
            light += (target_light - light) * weight

        # -- silence handling and output ------------------------------------
        if self.silent_frames > p['owner_silence_reset_frames']:
            self.frequency_owner = 0
            self.frequency_owner_count = 0
            self.frequency_owner_candidate = 0

        if self.silent_frames >= 2:
            if self.silent_frames == 2:
                self.clear_energy_state()
            self.map_motor(0.0, 0)
            self.map_motor(0.0, 1)
            return (0, 0)

        return (self.map_motor(heavy, 0), self.map_motor(light, 1))

    # -- motor output stage ---------------------------------------------------

    def map_motor(self, value, motor):
        p = self.p
        if value < p['noise_gate']:
            self.previous_command[motor] = 0.0
            self.off_frames[motor] += 1
            self.startup_frames_remaining[motor] = 0
            self.update_motor_model(motor, 0.0)
            return 0

        normalized = clamp01(value * p['gain'])
        normalized = normalized ** (p['light_output_gamma'] if motor == 1 else p['gamma'])
        floor = 0.105 if motor == 0 else 0.085
        startup = 0.28 if motor == 0 else 0.20
        if 0.0 < normalized < floor:
            normalized = floor
        if self.previous_command[motor] == 0.0 and self.off_frames[motor] >= 2:
            self.startup_frames_remaining[motor] = 2
        if self.startup_frames_remaining[motor] > 0:
            normalized = max(normalized, startup)
            self.startup_frames_remaining[motor] -= 1

        model_error = max(0.0, normalized - self.motor_model_speed[motor])
        normalized = min(1.0, normalized + p['feedforward_gain'] * model_error)
        model_overspeed = max(0.0, self.motor_model_speed[motor] - normalized)
        normalized = max(0.0, normalized - p['brake_gain'] * model_overspeed)
        self.previous_command[motor] = normalized
        self.off_frames[motor] = 0
        self.update_motor_model(motor, normalized)
        return int(round(clamp01(normalized) * 255.0))

    def update_motor_model(self, motor, command):
        tau_seconds = 0.040 if motor == 0 else 0.020
        coefficient = 1.0 - math.exp(-(FRAME_MS / 1000.0) / tau_seconds)
        self.motor_model_speed[motor] += (command - self.motor_model_speed[motor]) * coefficient


def convert_stream(pcm_int8_interleaved, legacy_box16_quantization=True, **overrides):
    """Convert a bytes-like of interleaved s8 stereo into a list of
    (heavy, light) byte pairs, one per 64-byte frame."""
    converter = Converter(**overrides)
    frames = len(pcm_int8_interleaved) // 64
    out = []
    for i in range(frames):
        frame = pcm_int8_interleaved[i * 64:(i + 1) * 64]
        out.append(converter.process_frame(frame, legacy_box16_quantization))
    return out
