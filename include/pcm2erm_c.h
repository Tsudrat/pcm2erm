#pragma once

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct pcm2erm_converter pcm2erm_converter;

typedef struct {
    uint8_t heavy_slow;
    uint8_t light_fast;
} pcm2erm_output;

// One handle per stream, with default tuning. Returns NULL on allocation failure.
pcm2erm_converter* pcm2erm_create(void);
void pcm2erm_destroy(pcm2erm_converter* converter);
void pcm2erm_reset(pcm2erm_converter* converter);

// frame: 32 interleaved L/R pairs at 3 kHz (64 bytes).
// legacy_box16: 1 for legacy box16 quantization, 0 for symmetric inputs (sinc64).
// Returns 0 on success, -1 for a null pointer. No allocation during processing.
int pcm2erm_process_frame(pcm2erm_converter* converter, const int8_t* frame, int legacy_box16,
                          pcm2erm_output* output);

#ifdef __cplusplus
}
#endif
