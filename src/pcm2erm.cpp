#include "pcm2erm.h"

#include <algorithm>
#include <cmath>

namespace pcm2erm {

namespace {
constexpr double kFrameMs = Converter::kSamplesPerChannelPerFrame * 1000.0 / Converter::kSampleRate;

inline double Clamp01(double v) {
    return std::min(1.0, std::max(0.0, v));
}
constexpr double kPi = 3.14159265358979323846;
}  // namespace

double Converter::Biquad::Process(double input) {
    double output = b0 * input + z1;
    z1 = b1 * input - a1 * output + z2;
    z2 = b2 * input - a2 * output;
    return output;
}

void Converter::Biquad::Reset() {
    z1 = z2 = 0.0;
}

Converter::Biquad Converter::MakeBiquad(double cutoff_hz, bool high_pass, double sample_rate) {
    double omega = 2.0 * kPi * cutoff_hz / sample_rate;
    double sine = std::sin(omega);
    double cosine = std::cos(omega);
    double alpha = sine / (2.0 * std::sqrt(0.5));
    double a0 = 1.0 + alpha;
    double cosine_term = high_pass ? 1.0 + cosine : 1.0 - cosine;
    Biquad b;
    b.b0 = cosine_term * 0.5 / a0;
    b.b1 = (high_pass ? -cosine_term : cosine_term) / a0;
    b.b2 = b.b0;
    b.a1 = -2.0 * cosine / a0;
    b.a2 = (1.0 - alpha) / a0;
    return b;
}

Converter::Converter(Params params) : p_(params) {
    for (int channel = 0; channel < 2; channel++) {
        for (int section = 0; section < 2; section++) {
            low_pass_[channel][section] = MakeBiquad(p_.crossover_hz, false, kSampleRate);
            high_pass_[channel][section] = MakeBiquad(p_.crossover_hz, true, kSampleRate);
        }
    }
    attack_ = 1.0 - std::exp(-kFrameMs / 3.0);
    release_ = 1.0 - std::exp(-kFrameMs / 12.0);
    slow_attack_ = 1.0 - std::exp(-kFrameMs / 55.0);
    fast_attack_ = 1.0 - std::exp(-kFrameMs / 4.0);
    directional_attack_ = 1.0 - std::exp(-kFrameMs / p_.directional_smoothing_ms);
}

void Converter::Reset() {
    ClearEnergyState();
    for (int motor = 0; motor < 2; motor++) {
        previous_command_[motor] = 0.0;
        motor_model_speed_[motor] = 0.0;
        // Unlike construction, a reset typically happens mid-stream: the
        // physical motor may still be coasting or externally driven, so the
        // startup kick must not be armed here.
        off_frames_[motor] = 0;
        startup_frames_remaining_[motor] = 0;
    }
    silent_frames_ = 0;
    frequency_owner_ = 0;
    frequency_owner_count_ = 0;
    frequency_owner_candidate_ = 0;
    direction_side_ = 0;
    direction_candidate_ = 0;
    direction_count_ = 0;
    direction_neutral_frames_ = 0;
}

void Converter::ClearEnergyState() {
    for (auto& channel : low_pass_)
        for (auto& section : channel) section.Reset();
    for (auto& channel : high_pass_)
        for (auto& section : channel) section.Reset();
    accumulated_low_left_ = accumulated_low_right_ = 0.0;
    accumulated_high_left_ = accumulated_high_right_ = 0.0;
    accumulated_total_left_ = accumulated_total_right_ = 0.0;
    frame_power_ = 0.0;
    frame_samples_ = 0;
    block_samples_ = 0;
    low_power_envelope_ = 0.0;
    high_power_envelope_ = 0.0;
    total_power_envelope_ = 0.0;
    left_power_envelope_ = 0.0;
    right_power_envelope_ = 0.0;
    fast_low_power_ = slow_low_power_ = 0.0;
    fast_high_power_ = slow_high_power_ = 0.0;
    fast_total_power_ = slow_total_power_ = 0.0;
    pulse_active_ = false;
    pulse_age_ms_ = 0.0;
    pulse_low_level_ = 0.0;
    pulse_high_level_ = 0.0;
    transient_cooldown_ = 0;
    fast_directional_left_power_ = 0.0;
    fast_directional_right_power_ = 0.0;
    // Frequency ownership intentionally survives this hard reset; it has a
    // separate, longer silence lease so very short gaps do not look like
    // frequency reversals. Reset() still clears it fully. The direction-
    // detection state is likewise kept: it has its own neutral lease, and
    // clearing it here would re-open reallocation when a decaying pulse dips
    // below the noise gate in the middle of one continuous lateralized event.
}

void Converter::ProcessSample(double left, double right) {
    frame_power_ += (left * left + right * right) * 0.5;
    frame_samples_++;
    accumulated_total_left_ += left * left;
    accumulated_total_right_ += right * right;

    double low_left = left, high_left = left;
    double low_right = right, high_right = right;
    for (int section = 0; section < 2; section++) {
        low_left = low_pass_[0][section].Process(low_left);
        high_left = high_pass_[0][section].Process(high_left);
        low_right = low_pass_[1][section].Process(low_right);
        high_right = high_pass_[1][section].Process(high_right);
    }

    accumulated_low_left_ += low_left * low_left;
    accumulated_low_right_ += low_right * low_right;
    accumulated_high_left_ += high_left * high_left;
    accumulated_high_right_ += high_right * high_right;
    block_samples_++;
}

MotorOutput Converter::ProcessFrame(const int8_t* frame, bool legacy_box16_quantization) {
    bool preserve_weak_bipolar_left = false;
    bool preserve_weak_bipolar_right = false;
    bool zero_weak_negative_residue_left = false;
    bool zero_weak_negative_residue_right = false;
    if (legacy_box16_quantization) {
        int max_abs_left = 0, max_abs_right = 0;
        bool positive_left = false, positive_right = false;
        bool negative_left = false, negative_right = false;
        for (int sample = 0; sample < kSamplesPerChannelPerFrame; sample++) {
            int left_raw = frame[sample * 2];
            int right_raw = frame[sample * 2 + 1];
            max_abs_left = std::max(max_abs_left, std::abs(left_raw));
            max_abs_right = std::max(max_abs_right, std::abs(right_raw));
            positive_left |= left_raw > 0;
            positive_right |= right_raw > 0;
            negative_left |= left_raw < 0;
            negative_right |= right_raw < 0;
        }
        preserve_weak_bipolar_left = max_abs_left <= 1 && positive_left && negative_left;
        preserve_weak_bipolar_right = max_abs_right <= 1 && positive_right && negative_right;
        zero_weak_negative_residue_left = max_abs_left <= 1 && !preserve_weak_bipolar_left;
        zero_weak_negative_residue_right = max_abs_right <= 1 && !preserve_weak_bipolar_right;
    }

    for (int sample = 0; sample < kSamplesPerChannelPerFrame; sample++) {
        int left_raw = frame[sample * 2];
        int right_raw = frame[sample * 2 + 1];
        // Legacy box16 floors every small negative mean to -1 while small
        // positive means truncate to zero. Exact -1 can therefore be
        // quantization residue rather than a trustworthy negative half-cycle
        // of the source wave. Keep it only when the same weak frame has
        // positive evidence too; there it may be part of a genuine bipolar
        // sub-LSB oscillation. Leave stronger frames unchanged: their -1
        // samples may be real low-amplitude waveform content.
        double left = legacy_box16_quantization && left_raw == -1 && zero_weak_negative_residue_left
                          ? 0.0
                          : left_raw / 128.0;
        double right =
            legacy_box16_quantization && right_raw == -1 && zero_weak_negative_residue_right
                ? 0.0
                : right_raw / 128.0;
        ProcessSample(left, right);
    }

    return FinishFrame();
}

double Converter::Follow(double current, double target) const {
    double coefficient = target > current ? attack_ : release_;
    return current + (target - current) * coefficient;
}

static double DominanceKeep(double value, double total) {
    double fraction = value / total;
    return std::clamp((fraction - 0.08) / (0.18 - 0.08), 0.0, 1.0);
}

double Converter::FrequencyOwnershipShare(double raw_low_share, bool current_frame_silent) {
    auto clamp_to_owner = [&](double share) -> double {
        // A decisive opposite spectrum is a real migration, not noise; keep
        // the clamp only for ambiguous band evidence.
        bool clear_opposite =
            (frequency_owner_ > 0 && 1.0 - share > p_.owner_clear_opposite_share) ||
            (frequency_owner_ < 0 && share > p_.owner_clear_opposite_share);
        if (clear_opposite) return share;
        if (frequency_owner_ > 0) return std::max(share, 0.5 + p_.owner_clamp_margin);
        if (frequency_owner_ < 0) return std::min(share, 0.5 - p_.owner_clamp_margin);
        return share;
    };

    // A silent input frame contains no new frequency evidence, even when the
    // release envelope is still decaying from an earlier loud frame. Do not
    // award or retain pending confirmation votes from silence; an established
    // owner may still shape a strong release tail.
    if (current_frame_silent) {
        frequency_owner_candidate_ = 0;
        frequency_owner_count_ = 0;
    }

    // Very quiet input may still be audible, even though it is not reliable
    // enough to create or migrate the stored owner. Leave the ownership state
    // unchanged, but do not force that input or its release tail onto the
    // previous owner's motor.
    if (std::sqrt(std::max(0.0, total_power_envelope_)) < p_.owner_minimum_amplitude) {
        return raw_low_share;
    }

    if (current_frame_silent) {
        return clamp_to_owner(raw_low_share);
    }

    double high_share = 1.0 - raw_low_share;
    int candidate = frequency_owner_;
    if (frequency_owner_ > 0 && high_share > p_.owner_switch_share) {
        candidate = -1;
    } else if (frequency_owner_ < 0 && raw_low_share > p_.owner_switch_share) {
        candidate = 1;
    }

    if (frequency_owner_ == 0) {
        int entering = 0;
        if (raw_low_share > p_.owner_enter_share) {
            entering = 1;
        } else if (high_share > p_.owner_enter_share) {
            entering = -1;
        }

        if (entering == 0) {
            frequency_owner_candidate_ = 0;
            frequency_owner_count_ = 0;
        } else if (entering == frequency_owner_candidate_) {
            frequency_owner_count_++;
        } else {
            frequency_owner_candidate_ = entering;
            frequency_owner_count_ = 1;
        }

        if (frequency_owner_candidate_ != 0 &&
            frequency_owner_count_ >= p_.owner_enter_confirm_frames) {
            frequency_owner_ = frequency_owner_candidate_;
            frequency_owner_candidate_ = 0;
            frequency_owner_count_ = 0;
        }
    } else if (candidate != frequency_owner_ && candidate != 0) {
        frequency_owner_count_++;
        if (frequency_owner_count_ >= p_.owner_switch_confirm_frames) {
            frequency_owner_ = candidate;
            frequency_owner_count_ = 0;
        }
    } else {
        frequency_owner_count_ = 0;
    }

    return clamp_to_owner(raw_low_share);
}

MotorOutput Converter::FinishFrame() {
    int sample_count = std::max(1, block_samples_);
    double frame_rms = std::sqrt(frame_power_ / std::max(1, frame_samples_));
    bool current_frame_silent = frame_rms < p_.noise_gate * 0.7;
    if (current_frame_silent) {
        silent_frames_++;
    } else {
        silent_frames_ = 0;
    }
    frame_power_ = 0.0;
    frame_samples_ = 0;

    double low_now_power =
        std::max(0.0, (accumulated_low_left_ + accumulated_low_right_) / sample_count * 0.5);
    double high_now_power =
        std::max(0.0, (accumulated_high_left_ + accumulated_high_right_) / sample_count * 0.5);
    double total_now_left = std::max(0.0, accumulated_total_left_ / sample_count);
    double total_now_right = std::max(0.0, accumulated_total_right_ / sample_count);
    double total_now_power = std::max(0.0, (total_now_left + total_now_right) * 0.5);
    accumulated_low_left_ = accumulated_low_right_ = 0.0;
    accumulated_high_left_ = accumulated_high_right_ = 0.0;
    accumulated_total_left_ = accumulated_total_right_ = 0.0;
    block_samples_ = 0;

    low_power_envelope_ = Follow(low_power_envelope_, low_now_power);
    high_power_envelope_ = Follow(high_power_envelope_, high_now_power);
    total_power_envelope_ = Follow(total_power_envelope_, total_now_power);
    left_power_envelope_ = Follow(left_power_envelope_, total_now_left);
    right_power_envelope_ = Follow(right_power_envelope_, total_now_right);
    fast_low_power_ += fast_attack_ * (low_now_power - fast_low_power_);
    slow_low_power_ += slow_attack_ * (low_now_power - slow_low_power_);
    fast_high_power_ += fast_attack_ * (high_now_power - fast_high_power_);
    slow_high_power_ += slow_attack_ * (high_now_power - slow_high_power_);
    fast_total_power_ += fast_attack_ * (total_now_power - fast_total_power_);
    slow_total_power_ += slow_attack_ * (total_now_power - slow_total_power_);

    // Split the two questions ERM re-authoring must answer: the slow band
    // ratio decides what kind of event this is, while the fast unfiltered
    // envelope decides how much output is needed now.
    double band_power = std::max(low_power_envelope_ + high_power_envelope_, 1e-12);
    double total_amplitude = std::sqrt(std::max(0.0, total_power_envelope_));
    double raw_low_share = std::max(0.0, low_power_envelope_) / band_power;
    double low_share = FrequencyOwnershipShare(raw_low_share, current_frame_silent);
    double low_total = total_amplitude * low_share;
    double high_total = total_amplitude * (1.0 - low_share);

    double band_total = low_total + high_total + 1e-12;
    low_total *= DominanceKeep(low_total, band_total);
    high_total *= DominanceKeep(high_total, band_total);

    double left_amplitude = std::sqrt(std::max(0.0, left_power_envelope_));
    double right_amplitude = std::sqrt(std::max(0.0, right_power_envelope_));
    double stereo_total = left_amplitude + right_amplitude + 1e-12;
    double stereo_asymmetry = std::abs(left_amplitude - right_amplitude) / stereo_total;
    high_total *= 1.0 + (p_.high_frequency_output_gain - 1.0) * (1.0 - stereo_asymmetry);

    double heavy = low_total;
    double light = high_total;

    if (transient_cooldown_ > 0) {
        transient_cooldown_--;
    }

    double low_onset_power = std::max(0.0, fast_low_power_ - slow_low_power_);
    double high_onset_power = std::max(0.0, fast_high_power_ - slow_high_power_);
    double total_onset_power = std::max(0.0, fast_total_power_ - slow_total_power_);
    double total_onset_threshold = std::max(0.0006, slow_total_power_ * 0.8);
    if (total_onset_power > total_onset_threshold && transient_cooldown_ == 0) {
        double low_evidence = std::max(std::sqrt(low_onset_power), std::sqrt(low_now_power));
        double high_evidence = std::max(std::sqrt(high_onset_power), std::sqrt(high_now_power));
        double evidence = low_evidence + high_evidence + 1e-12;
        double low_fraction = low_evidence / evidence;
        double high_fraction = high_evidence / evidence;

        // Sustained output stays frequency-pure. Stereo position is instead
        // encoded in the attack, where the fast grip motors can communicate
        // side information without turning the whole texture into the wrong
        // timbre. Centered attacks leave the frequency allocation unchanged.
        double left_now_amplitude = std::sqrt(total_now_left);
        double right_now_amplitude = std::sqrt(total_now_right);
        double spatial_total = left_now_amplitude + right_now_amplitude + 1e-12;
        double spatial_asymmetry =
            std::abs(left_now_amplitude - right_now_amplitude) / spatial_total;
        double spatial_mix = p_.pulse_spatial_amount * spatial_asymmetry;
        double spatial_low_fraction = left_now_amplitude / spatial_total;
        double spatial_high_fraction = right_now_amplitude / spatial_total;
        low_fraction = (1.0 - spatial_mix) * low_fraction + spatial_mix * spatial_low_fraction;
        high_fraction = (1.0 - spatial_mix) * high_fraction + spatial_mix * spatial_high_fraction;

        double low_transient = std::sqrt(total_onset_power) * low_fraction;
        double high_transient = std::sqrt(total_onset_power) * high_fraction;

        double weaker = std::min(low_transient, high_transient);
        double stronger = std::max(low_transient, high_transient);
        if (stronger > 0.0 && weaker < stronger * p_.mask_ratio) {
            if (low_transient < high_transient) {
                low_transient = 0.0;
            } else {
                high_transient = 0.0;
            }
        }

        pulse_low_level_ = std::min(1.0, low_transient * p_.pulse_gain);
        pulse_high_level_ = std::min(1.0, high_transient * p_.pulse_gain);
        pulse_age_ms_ = 0.0;
        pulse_active_ = true;
        transient_cooldown_ = p_.pulse_cooldown_frames;
    }

    if (pulse_active_) {
        double shape = pulse_age_ms_ < 8.0 ? 1.0 : std::exp(-(pulse_age_ms_ - 8.0) / 11.0);
        heavy += pulse_low_level_ * shape;
        light += pulse_high_level_ * shape;
        pulse_age_ms_ += kFrameMs;
        if (pulse_age_ms_ > 42.0) {
            pulse_active_ = false;
        }
    }

    // Sustained output is frequency-pure, and attack-time stereo mixing only
    // engages on energetic onsets. Continuous lateralized content (stereo
    // sweeps, panned skill effects) rarely re-triggers onsets, so it would
    // render with no directional expression at all. While a lateralized side
    // is confirmed, redistribute the existing output energy toward the
    // side-matched motor instead: total output energy is conserved, centered
    // content is never touched, and loud continuous textures need no headroom
    // they do not have.
    fast_directional_left_power_ +=
        directional_attack_ * (total_now_left - fast_directional_left_power_);
    fast_directional_right_power_ +=
        directional_attack_ * (total_now_right - fast_directional_right_power_);
    double directional_left = std::sqrt(std::max(0.0, fast_directional_left_power_));
    double directional_right = std::sqrt(std::max(0.0, fast_directional_right_power_));
    double directional_total = directional_left + directional_right + 1e-12;
    double signed_asymmetry = (directional_left - directional_right) / directional_total;

    int observed_side = 0;
    if (signed_asymmetry > p_.directional_threshold) {
        observed_side = 1;
    } else if (signed_asymmetry < -p_.directional_threshold) {
        observed_side = -1;
    }
    // Near-silent frames carry no reliable direction evidence: the leading
    // edge of an event can be one or two quantization steps in a single
    // channel and would otherwise read as fully lateralized.
    if (current_frame_silent ||
        directional_left + directional_right < p_.directional_minimum_amplitude) {
        observed_side = 0;
    }

    if (observed_side != 0 && observed_side == direction_candidate_) {
        direction_count_++;
    } else if (observed_side != 0) {
        direction_candidate_ = observed_side;
        direction_count_ = 1;
    } else {
        direction_candidate_ = 0;
        direction_count_ = 0;
    }

    if (direction_candidate_ != 0 && direction_count_ >= p_.directional_confirm_frames) {
        direction_side_ = direction_candidate_;
    }
    if (observed_side != 0) {
        direction_neutral_frames_ = 0;
    } else {
        direction_neutral_frames_++;
        if (direction_neutral_frames_ >= p_.directional_neutral_lease_frames) {
            direction_side_ = 0;
        }
    }

    if (direction_side_ != 0 && p_.directional_strength > 0.0) {
        // Scale by live lateralization evidence: centered input carries no
        // direction to express, even while the neutral lease keeps the
        // confirmed side alive for brief dips in ongoing lateralized content.
        double evidence = std::min(1.0, std::abs(signed_asymmetry) / p_.directional_threshold);
        double weight = Clamp01(p_.directional_strength) * evidence;
        double energy = heavy + light;
        double target_heavy = energy * directional_left / directional_total;
        double target_light = energy * directional_right / directional_total;
        if (energy > 1e-12) {
            // Directional transfer, never replacement: reallocation only moves
            // energy toward the confirmed grip. When frequency routing already
            // favors that grip at least as much as the stereo balance does, the
            // frequency split stands — otherwise panning toward a grip would
            // paradoxically weaken it.
            if (direction_side_ > 0) {
                target_heavy = std::max(target_heavy, heavy);
                target_light = energy - target_heavy;
            } else {
                target_light = std::max(target_light, light);
                target_heavy = energy - target_light;
            }
        }
        heavy += (target_heavy - heavy) * weight;
        light += (target_light - light) * weight;
    }

    if (silent_frames_ > p_.owner_silence_reset_frames) {
        frequency_owner_ = 0;
        frequency_owner_count_ = 0;
        frequency_owner_candidate_ = 0;
    }

    if (silent_frames_ >= 2) {
        if (silent_frames_ == 2) {
            ClearEnergyState();
        }
        MapMotor(0.0, 0);
        MapMotor(0.0, 1);
        return {0, 0};
    }

    return {MapMotor(heavy, 0), MapMotor(light, 1)};
}

uint8_t Converter::MapMotor(double value, int motor) {
    if (value < p_.noise_gate) {
        previous_command_[motor] = 0.0;
        off_frames_[motor]++;
        startup_frames_remaining_[motor] = 0;
        UpdateMotorModel(motor, 0.0);
        return 0;
    }

    double normalized = Clamp01(value * p_.gain);
    normalized = std::pow(normalized, motor == 1 ? p_.light_output_gamma : p_.gamma);
    double floor = motor == 0 ? 0.105 : 0.085;
    double startup = motor == 0 ? 0.28 : 0.20;
    if (normalized > 0.0 && normalized < floor) {
        normalized = floor;
    }
    if (previous_command_[motor] == 0.0 && off_frames_[motor] >= 2) {
        startup_frames_remaining_[motor] = 2;
    }
    if (startup_frames_remaining_[motor] > 0) {
        normalized = std::max(normalized, startup);
        startup_frames_remaining_[motor]--;
    }

    double model_error = std::max(0.0, normalized - motor_model_speed_[motor]);
    normalized = std::min(1.0, normalized + p_.feedforward_gain * model_error);
    double model_overspeed = std::max(0.0, motor_model_speed_[motor] - normalized);
    normalized = std::max(0.0, normalized - p_.brake_gain * model_overspeed);
    previous_command_[motor] = normalized;
    off_frames_[motor] = 0;
    UpdateMotorModel(motor, normalized);
    // Match C# Math.Round(double): round half to even, which is what
    // std::rint does under the default floating-point rounding mode.
    return static_cast<uint8_t>(std::rint(Clamp01(normalized) * 255.0));
}

void Converter::UpdateMotorModel(int motor, double command) {
    double tau_seconds = motor == 0 ? 0.040 : 0.020;
    double coefficient = 1.0 - std::exp(-(kFrameMs / 1000.0) / tau_seconds);
    motor_model_speed_[motor] += (command - motor_model_speed_[motor]) * coefficient;
}

}  // namespace pcm2erm
