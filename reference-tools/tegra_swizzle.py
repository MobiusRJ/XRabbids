# SPDX-License-Identifier: MIT
# Python adaptation of ScanMountGoat/tegra_swizzle src/swizzle.rs and src/blockheight.rs.
# Copyright (c) 2021 SMG. Upstream revision d7ed318ce233a4d557d4a2f207ed5dc04ed813c0.
# Used by the local Prepare step to swizzle ASTC payloads; not linked into XRabbids.

from math import ceil

GOB_W, GOB_H, GOB_SIZE = 64, 8, 512


def block_height_mip0(height):
    h = height + height // 2
    if h >= 128:
        return 16
    if h >= 64:
        return 8
    if h >= 32:
        return 4
    if h >= 16:
        return 2
    return 1


def mip_block_height(mip_height, mip0):
    value = mip0
    while mip_height <= (value // 2) * 8 and value > 1:
        value //= 2
    return value


def swizzled_mip_size(width, height, block_height, bytes_per_pixel):
    width_in_gobs = ceil(width * bytes_per_pixel / GOB_W)
    block_height_in_bytes = GOB_H * block_height
    block_size = GOB_SIZE * block_height
    return ceil(height / block_height_in_bytes) * block_size * width_in_gobs


def _gob_offset(x, y):
    return (x // 32) * 256 + ((y % 8) // 2) * 64 + ((x % 32) // 16) * 32 + (y % 2) * 16 + (x % 16)


def swizzle_block_linear(width, height, source, block_height, bytes_per_pixel):
    width_bytes = width * bytes_per_pixel
    expected = width_bytes * height
    if len(source) < expected:
        raise ValueError(f"source has {len(source)} bytes, expected at least {expected}")
    width_in_gobs = ceil(width_bytes / GOB_W)
    block_size = GOB_SIZE * block_height
    block_height_bytes = GOB_H * block_height
    slice_size = ceil(height / block_height_bytes) * block_size * width_in_gobs
    result = bytearray(swizzled_mip_size(width, height, block_height, bytes_per_pixel))

    for y0 in range(0, height, GOB_H):
        block_y = y0 // block_height_bytes
        inner_row = (y0 % block_height_bytes) // GOB_H
        for x0 in range(0, width_bytes, GOB_W):
            block_x = x0 // GOB_W
            gob_base = block_y * block_size * width_in_gobs + inner_row * GOB_SIZE + block_x * block_size
            for dy in range(min(GOB_H, height - y0)):
                src = (y0 + dy) * width_bytes + x0
                for dx in range(min(GOB_W, width_bytes - x0)):
                    result[gob_base + _gob_offset(dx, dy)] = source[src + dx]
    return bytes(result)


def deswizzle_block_linear(width, height, source, block_height, bytes_per_pixel):
    width_bytes = width * bytes_per_pixel
    expected = swizzled_mip_size(width, height, block_height, bytes_per_pixel)
    if len(source) < expected:
        raise ValueError(f"source has {len(source)} bytes, expected at least {expected}")
    width_in_gobs = ceil(width_bytes / GOB_W)
    block_size = GOB_SIZE * block_height
    block_height_bytes = GOB_H * block_height
    result = bytearray(width_bytes * height)

    for y0 in range(0, height, GOB_H):
        block_y = y0 // block_height_bytes
        inner_row = (y0 % block_height_bytes) // GOB_H
        for x0 in range(0, width_bytes, GOB_W):
            block_x = x0 // GOB_W
            gob_base = block_y * block_size * width_in_gobs + inner_row * GOB_SIZE + block_x * block_size
            for dy in range(min(GOB_H, height - y0)):
                dst = (y0 + dy) * width_bytes + x0
                for dx in range(min(GOB_W, width_bytes - x0)):
                    result[dst + dx] = source[gob_base + _gob_offset(dx, dy)]
    return bytes(result)
