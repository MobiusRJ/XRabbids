#pragma once

#include "vk_exec.h"

enum { XR_SNOW_SHADOW = 1, XR_SNOW_VOLUME, XR_SNOW_UBO };
enum { XR_DEPTH_DRAW = 1, XR_DEPTH_CLEAR, XR_DEPTH_COPY };

int xr_snow_mode(void);
void xr_snow_depth(const VkTexImage *img, unsigned mip, unsigned layer, unsigned layers,
                   uint64_t fence, int kind, int full);
void xr_snow_forget(VkImage image);
void xr_snow_image_info(const VkTexImage *img, uint64_t *bytes, uint32_t *uploads);
void xr_snow_mark(uint64_t frame);
