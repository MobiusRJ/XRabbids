#pragma once

// Numeric type flags in a sampled texture answer. The low bits still hold the NVN target.
enum {
    GFX_TEX_TARGET_MASK = 0x3f,
    GFX_TEX_SAMPLE_UINT = 0x40,
    GFX_TEX_SAMPLE_SINT = 0x80,
};
