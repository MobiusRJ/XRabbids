/* NVN1 shader-control length contract, matching NXNative hle_nvn.c keys_hash. */
#ifndef XR_SHADER_CONTROL_H
#define XR_SHADER_CONTROL_H
#include <stdint.h>
#include <string.h>
enum { XR_SHADER_CONTROL_MAX = 0x880, XR_SHADER_CONTROL_MIN = 0x760 };
static inline uint32_t xr_shader_control_length(const uint8_t *control) {
    uint32_t own;
    memcpy(&own, control + 0x20, sizeof own);
    return own >= XR_SHADER_CONTROL_MIN && own < XR_SHADER_CONTROL_MAX ? own : XR_SHADER_CONTROL_MAX;
}
/* A fixed-size record has unused storage after the declared control, not guest data. */
static inline void xr_shader_control_record(uint8_t *dst, const uint8_t *src) {
    uint32_t n = xr_shader_control_length(src);
    memcpy(dst, src, n);
    memset(dst + n, 0, XR_SHADER_CONTROL_MAX - n);
}
#endif
