#ifndef XR_SNOWDROP_RESOLUTION_H
#define XR_SNOWDROP_RESOLUTION_H
#ifdef __cplusplus
extern "C" {
#endif
unsigned xr_resolution_limit(void);
void xr_resolution_boot(unsigned *width, unsigned *height);
void xr_resolution_output(unsigned *width, unsigned *height);
unsigned xr_resolution_scale_bits(void);
void xr_resolution_record(unsigned width, unsigned height);
int xr_resolution_scene(unsigned *width, unsigned *height);
#ifdef __cplusplus
}
#endif
#endif
