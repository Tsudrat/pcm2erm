// pcm2erm: perceptual re-authoring of stereo haptic PCM for two ERM motors.
//
// DualSense-style HD haptics arrive as a stereo 3 kHz / 8-bit PCM stream
// (after transport conversion) meant for two matched voice-coil actuators.
// Classic gamepad motors are two mismatched eccentric rotating mass (ERM)
// motors: a large slow one in the left grip and a small fast one in the
// right grip. This library converts the PCM stream into per-frame motor
// intensity commands for those two motors.
//
// The conversion is not waveform reproduction; it is perceptual
// re-authoring. Frequency content is routed to the motor whose response
// character matches it (low -> heavy, high -> light), attack transients are
// re-articulated as short pulses that survive motor inertia, stereo
// position is carried by directional reallocation of the output energy,
// and a first-order motor model compensates spin-up and coasting lag.
//
// Reference implementation. No allocation, no exceptions, no dependencies
// beyond the C++ standard library; safe for realtime use.

#pragma once

#include <cstdint>

namespace pcm2erm {

// Tunable parameters. The defaults reproduce the behavior validated against
// the recorded game corpus; see docs/design.md for the rationale behind
// each group and docs/benchmark.md for the evidence.
struct Params {
    // Frequency routing.
    double crossover_hz = 120.0;
    double noise_gate = 0.004;
    double gain = 2.0;
    double gamma = 0.75;
    double high_frequency_output_gain = 1.15;

    // Frequency ownership hysteresis: which band "owns" an event while the
    // spectrum is ambiguous, so allocation does not flutter frame to frame.
    double owner_enter_share = 0.55;
    double owner_switch_share = 0.62;
    double owner_clamp_margin = 0.05;
    double owner_clear_opposite_share = 0.80;
    double owner_minimum_amplitude = 0.015;
    int owner_enter_confirm_frames = 2;
    int owner_switch_confirm_frames = 4;
    int owner_silence_reset_frames = 12;

    // Attack transient re-articulation.
    double pulse_gain = 3.0;
    double mask_ratio = 0.35;
    int pulse_cooldown_frames = 6;
    double pulse_spatial_amount = 0.70;

    // Directional reallocation: while a lateralized side is confirmed,
    // redistribute output energy toward the side-matched motor in
    // proportion to the live channel balance. Energy-conserving; centered
    // content is never touched. 0.0 disables the mechanism.
    double directional_strength = 1.0;
    // Perceptual equalization for the weaker light rotor: a lower gamma lifts
    // weak/mid output more than strong output. Same as gamma = original behavior.
    double light_output_gamma = 0.75;
    double directional_threshold = 0.25;
    double directional_minimum_amplitude = 0.02;
    double directional_smoothing_ms = 15.0;
    int directional_confirm_frames = 2;
    int directional_neutral_lease_frames = 9;

    // Motor compensation: first-order model of rotor speed, feedforward
    // boost while spinning up, brake reduction while coasting down.
    double feedforward_gain = 0.35;
    double brake_gain = 0.50;
};

struct MotorOutput {
    uint8_t heavy_slow;  // large motor (left grip on DS4)
    uint8_t light_fast;  // small motor (right grip on DS4)
};

class Converter {
public:
    static constexpr int kSampleRate = 3000;
    static constexpr int kSamplesPerChannelPerFrame = 32;
    static constexpr int kInterleavedFrameLength = kSamplesPerChannelPerFrame * 2;

    explicit Converter(Params params = Params{});
    ~Converter() = default;

    Converter(const Converter&) = delete;
    Converter& operator=(const Converter&) = delete;

    // Process one frame of 32 interleaved stereo samples (L,R,L,R,...).
    // Input samples are signed 8-bit; full scale is +-128.
    //
    // legacy_box16_quantization should be true when the input was produced
    // by the legacy "box16" transport conversion, which floors every small
    // negative mean to -1 while small positive means truncate to zero.
    // Frames whose strongest sample is +-1 then have their -1 residue
    // zeroed unless positive evidence in the same frame shows a genuine
    // bipolar sub-LSB oscillation. Pass false for symmetrically truncated
    // inputs (e.g. sinc64) where -1 is a real weak signal.
    MotorOutput ProcessFrame(const int8_t* frame, bool legacy_box16_quantization = true);

    void Reset();

private:
    struct Biquad {
        double b0, b1, b2, a1, a2;
        double z1 = 0.0, z2 = 0.0;
        double Process(double input);
        void Reset();
    };

    Params p_;

    Biquad low_pass_[2][2];
    Biquad high_pass_[2][2];

    double attack_;
    double release_;
    double slow_attack_;
    double fast_attack_;
    double directional_attack_;

    double previous_command_[2] = {0.0, 0.0};
    double motor_model_speed_[2] = {0.0, 0.0};
    int off_frames_[2] = {2, 2};  // construction means a stationary motor
    int startup_frames_remaining_[2] = {0, 0};

    double accumulated_low_left_ = 0.0, accumulated_low_right_ = 0.0;
    double accumulated_high_left_ = 0.0, accumulated_high_right_ = 0.0;
    double accumulated_total_left_ = 0.0, accumulated_total_right_ = 0.0;
    double frame_power_ = 0.0;
    int frame_samples_ = 0;
    int block_samples_ = 0;
    int silent_frames_ = 0;

    double low_power_envelope_ = 0.0, high_power_envelope_ = 0.0;
    double total_power_envelope_ = 0.0;
    double left_power_envelope_ = 0.0, right_power_envelope_ = 0.0;
    double fast_low_power_ = 0.0, slow_low_power_ = 0.0;
    double fast_high_power_ = 0.0, slow_high_power_ = 0.0;
    double fast_total_power_ = 0.0, slow_total_power_ = 0.0;
    bool pulse_active_ = false;
    double pulse_age_ms_ = 0.0;
    double pulse_low_level_ = 0.0, pulse_high_level_ = 0.0;
    int transient_cooldown_ = 0;

    // -1 high, +1 low, 0 undecided.
    int frequency_owner_ = 0;
    int frequency_owner_count_ = 0;
    int frequency_owner_candidate_ = 0;

    double fast_directional_left_power_ = 0.0;
    double fast_directional_right_power_ = 0.0;
    // +1 left, -1 right, 0 neutral.
    int direction_side_ = 0;
    int direction_candidate_ = 0;
    int direction_count_ = 0;
    int direction_neutral_frames_ = 0;

    void ProcessSample(double left, double right);
    MotorOutput FinishFrame();
    void ClearEnergyState();
    double Follow(double current, double target) const;
    double FrequencyOwnershipShare(double raw_low_share, bool current_frame_silent);
    uint8_t MapMotor(double value, int motor);
    void UpdateMotorModel(int motor, double command);

    static Biquad MakeBiquad(double cutoff_hz, bool high_pass, double sample_rate);
};

}  // namespace pcm2erm
