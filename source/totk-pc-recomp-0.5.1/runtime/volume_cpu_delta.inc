/* Alpha.2 diagnostic. Keep an exact copy of the CPU staging data, then copy
 * only changed texels on a tracked refresh after a storage image bind. */
enum { CPU_DELTA_IMAGE_BYTES = 2 << 20, CPU_DELTA_TOTAL_BYTES = 8 << 20 };
static size_t cpu_delta_bytes;

static void cpu_delta_forget(Tex *e) {
    if (!e->cpu_delta_copy) return;
    cpu_delta_bytes -= e->cpu_delta_size;
    free(e->cpu_delta_copy);
    e->cpu_delta_copy = NULL;
    e->cpu_delta_size = 0;
}

static int cpu_delta_enabled(void) {
    static int enabled = -1;
    if (enabled < 0) {
        const char *mode = cfg_get("TOTK_XR_VOLUME_CPU_DELTA");
        enabled = mode && !strcmp(mode, "1");
    }
    return enabled;
}

static int cpu_delta_refresh(Tex *e, VkCommandBuffer cb, VkBuffer buffer, const uint8_t *staging,
                             const VkBufferImageCopy *region, int native_32bit) {
    static volatile int32_t n_delta;
    if (!cpu_delta_enabled() || !native_32bit || !e->pub.mirrored || e->pub.gpu_owned ||
        e->pub.type != VK_IMAGE_TYPE_3D || e->pub.aspect != VK_IMAGE_ASPECT_COLOR_BIT ||
        e->pub.levels != 1 || e->pub.layers != 1) return 0;

    const uint32_t width = region->imageExtent.width, height = region->imageExtent.height;
    const uint32_t depth = region->imageExtent.depth;
    if (region->bufferRowLength != width || region->bufferImageHeight != height) return 0;
    const size_t size = (size_t)width * height * depth * 4;
    if (!size || size > CPU_DELTA_IMAGE_BYTES) return 0;
    if (e->cpu_delta_size != size) cpu_delta_forget(e);
    if (!e->cpu_delta_copy) {
        if (size > CPU_DELTA_TOTAL_BYTES - cpu_delta_bytes) return 0;
        e->cpu_delta_copy = malloc(size);
        if (!e->cpu_delta_copy) return 0;
        e->cpu_delta_size = size;
        cpu_delta_bytes += size;
        memcpy(e->cpu_delta_copy, staging + region->bufferOffset, size);
        return 0;
    }

    const uint8_t *source = staging + region->bufferOffset;
    if (!e->storage_bound || e->last_ch != 1 || e->wt_n) {
        memcpy(e->cpu_delta_copy, source, size);
        return 0;
    }

    VkBufferImageCopy changed[128];
    uint32_t count = 0, copied = 0;
    const size_t row_bytes = (size_t)width * 4;
    for (uint32_t z = 0; z < depth; ++z) {
        for (uint32_t y = 0; y < height; ++y) {
            size_t row = ((size_t)z * height + y) * row_bytes;
            const uint8_t *old = e->cpu_delta_copy + row;
            const uint8_t *now = source + row;
            if (!memcmp(old, now, row_bytes)) continue;
            for (uint32_t x = 0; x < width;) {
                if (!memcmp(old + x * 4, now + x * 4, 4)) {
                    ++x;
                    continue;
                }
                uint32_t first = x++;
                while (x < width && memcmp(old + x * 4, now + x * 4, 4)) ++x;
                changed[count++] = (VkBufferImageCopy){
                    .bufferOffset = region->bufferOffset + row + first * 4,
                    .imageSubresource = region->imageSubresource,
                    .imageOffset = {(int32_t)first, (int32_t)y, (int32_t)z},
                    .imageExtent = {x - first, 1, 1},
                };
                copied += x - first;
                if (count == sizeof changed / sizeof *changed) {
                    vkCmdCopyBufferToImage(cb, buffer, e->pub.image, VK_IMAGE_LAYOUT_GENERAL, count, changed);
                    count = 0;
                }
            }
        }
    }
    if (count) vkCmdCopyBufferToImage(cb, buffer, e->pub.image, VK_IMAGE_LAYOUT_GENERAL, count, changed);
    memcpy(e->cpu_delta_copy, source, size);
    log_limited(&n_delta, "XR_VOLUME_CPU_DELTA: %ux%ux%u, %u of %zu texels copied", width, height, depth,
                copied, size / 4);
    return 1;
}
