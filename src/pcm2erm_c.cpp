#include "pcm2erm_c.h"

#include <new>

#include "pcm2erm.h"

struct pcm2erm_converter {
    pcm2erm::Converter impl;
};

pcm2erm_converter* pcm2erm_create(void) {
    return new (std::nothrow) pcm2erm_converter;
}

void pcm2erm_destroy(pcm2erm_converter* converter) {
    delete converter;
}

void pcm2erm_reset(pcm2erm_converter* converter) {
    if (converter) converter->impl.Reset();
}

int pcm2erm_process_frame(pcm2erm_converter* converter, const int8_t* frame, int legacy_box16,
                          pcm2erm_output* output) {
    if (!converter || !frame || !output) return -1;
    const auto result = converter->impl.ProcessFrame(frame, legacy_box16 != 0);
    output->heavy_slow = result.heavy_slow;
    output->light_fast = result.light_fast;
    return 0;
}
