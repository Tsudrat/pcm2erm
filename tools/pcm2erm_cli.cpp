// pcm2erm_cli: convert a raw interleaved s8 stereo stream into motor bytes.
//
// usage: pcm2erm_cli <input.bin> <output.bin> [--sinc64] [--directional-strength=X]
//
// Input is raw signed 8-bit interleaved stereo (L,R,L,R,...) at 3 kHz,
// 64 bytes per frame. Output is two motor bytes per frame (heavy, light).
// --sinc64 treats the input as symmetrically truncated; the default
// applies the legacy box16 quantization-residue cleanup.

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>

#include "pcm2erm.h"

int main(int argc, char** argv) {
    if (argc < 3) {
        std::fprintf(stderr, "usage: pcm2erm_cli <input.bin> <output.bin> [--sinc64] [--directional-strength=X]\n");
        return 2;
    }
    bool legacy_box16 = true;
    double directional_strength = -1.0;  // negative: keep library default
    for (int i = 3; i < argc; i++) {
        if (std::strcmp(argv[i], "--sinc64") == 0) {
            legacy_box16 = false;
        } else if (std::strncmp(argv[i], "--directional-strength=", 23) == 0) {
            char* end = nullptr;
            directional_strength = std::strtod(argv[i] + 23, &end);
            if (end == argv[i] + 23 || *end != '\0' || directional_strength < 0.0 ||
                directional_strength > 1.0) {
                std::fprintf(stderr, "invalid --directional-strength value: %s\n", argv[i] + 23);
                return 2;
            }
        } else {
            std::fprintf(stderr, "unknown option: %s\n", argv[i]);
            return 2;
        }
    }

    FILE* input_file = std::fopen(argv[1], "rb");
    if (!input_file) {
        std::fprintf(stderr, "cannot open input: %s\n", argv[1]);
        return 2;
    }
    std::fseek(input_file, 0, SEEK_END);
    long input_size = std::ftell(input_file);
    std::fseek(input_file, 0, SEEK_SET);
    std::vector<int8_t> input(input_size);
    if (std::fread(input.data(), 1, input_size, input_file) != static_cast<size_t>(input_size)) {
        std::fprintf(stderr, "cannot read input\n");
        return 2;
    }
    std::fclose(input_file);

    constexpr int frame_length = pcm2erm::Converter::kInterleavedFrameLength;
    if (input.size() % frame_length != 0) {
        std::fprintf(stderr, "warning: %zu trailing bytes do not form a full frame, discarded\n",
                     input.size() % frame_length);
    }
    int frames = static_cast<int>(input.size()) / frame_length;
    std::vector<uint8_t> output(frames * 2);
    pcm2erm::Params params;
    if (directional_strength >= 0.0) params.directional_strength = directional_strength;
    pcm2erm::Converter converter(params);
    for (int frame = 0; frame < frames; frame++) {
        pcm2erm::MotorOutput result =
            converter.ProcessFrame(input.data() + frame * frame_length, legacy_box16);
        output[frame * 2] = result.heavy_slow;
        output[frame * 2 + 1] = result.light_fast;
    }

    FILE* output_file = std::fopen(argv[2], "wb");
    if (!output_file) {
        std::fprintf(stderr, "cannot open output: %s\n", argv[2]);
        return 2;
    }
    std::fwrite(output.data(), 1, output.size(), output_file);
    std::fclose(output_file);
    std::printf("processed %d frames\n", frames);
    return 0;
}
