"""Snowdrop prompt DDS decode/encode and bounded SDF v22 repacking helpers.

Callers supply the local RomFS cache and write generated overlays to a staging directory.
"""
from __future__ import annotations

from dataclasses import dataclass
import struct
import subprocess
from pathlib import Path

from snowdrop_sdf import SdfToc, Entry
from tegra_swizzle import (
    block_height_mip0,
    deswizzle_block_linear,
    mip_block_height,
    swizzle_block_linear,
    swizzled_mip_size,
)


@dataclass(frozen=True)
class DdsInfo:
    width: int
    height: int
    block_w: int
    block_h: int
    mip_count: int
    prefix_bytes: int
    mip_sizes: tuple[int, ...]


def dds_info(toc: SdfToc, entry: Entry, raw: bytes) -> DdsInfo:
    if not 0 <= entry.dds_index < len(toc.dds_headers):
        raise ValueError(f"{entry.name}: invalid DDS header index")
    _, header = toc.dds_headers[entry.dds_index]
    if header[:4] != b"DDS " or struct.unpack_from("<I", header, 4)[0] != 124:
        raise ValueError(f"{entry.name}: unsupported DDS header")
    height, width, pitch, _depth, declared_mips = struct.unpack_from("<IIIII", header, 12)
    dxgi = struct.unpack_from("<I", header, 128)[0]
    formats = {134: (4, 4), 135: (4, 4), 142: (5, 5), 143: (5, 5)}
    if dxgi not in formats:
        raise ValueError(f"{entry.name}: unsupported ASTC DXGI format {dxgi}")
    block_w, block_h = formats[dxgi]
    if width != 128 or height != 128 or pitch < 1:
        raise ValueError(f"{entry.name}: expected the measured 128x128 prompt texture")
    mip_count = max(1, declared_mips)
    if mip_count > 8:
        raise ValueError(f"{entry.name}: unreasonable mip count {mip_count}")
    sizes: list[int] = []
    bh0 = block_height_mip0((height + block_h - 1) // block_h)
    for mip in range(mip_count):
        w = max(1, width >> mip)
        h = max(1, height >> mip)
        bx = (w + block_w - 1) // block_w
        by = (h + block_h - 1) // block_h
        sizes.append(swizzled_mip_size(bx, by, mip_block_height(by, bh0), 16))
    total = sum(sizes)
    prefix = len(raw) - total
    if prefix not in (0, 4):
        raise ValueError(f"{entry.name}: ASTC mips need {total} bytes, DDS chunk has {len(raw)}")
    if prefix == 4 and struct.unpack_from("<I", raw, 0)[0] != pitch:
        raise ValueError(f"{entry.name}: 4-byte ASTC prefix does not match the DDS pitch")
    return DdsInfo(width, height, block_w, block_h, mip_count, prefix, tuple(sizes))


def _astc_header(info: DdsInfo, width: int, height: int) -> bytes:
    return bytes((0x13, 0xAB, 0xA1, 0x5C, info.block_w, info.block_h, 1,
                  width & 255, (width >> 8) & 255, (width >> 16) & 255,
                  height & 255, (height >> 8) & 255, (height >> 16) & 255,
                  1, 0, 0))


def decode_top(raw: bytes, info: DdsInfo, astcenc: Path, temp: Path) -> bytes:
    if len(raw) != info.prefix_bytes + sum(info.mip_sizes):
        raise ValueError("ASTC DDS payload length changed")
    bx = (info.width + info.block_w - 1) // info.block_w
    by = (info.height + info.block_h - 1) // info.block_h
    bh0 = block_height_mip0(by)
    linear = deswizzle_block_linear(bx, by, raw[info.prefix_bytes:info.prefix_bytes + info.mip_sizes[0]],
                                    mip_block_height(by, bh0), 16)
    astc = temp / "prompt-source.astc"
    png = temp / "prompt-source.png"
    astc.write_bytes(_astc_header(info, info.width, info.height) + linear)
    subprocess.run([str(astcenc), "-ds", str(astc), str(png)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return png.read_bytes()


def _mip_down(w: int, h: int, rows: list[bytearray]):
    nw, nh = max(1, w // 2), max(1, h // 2)
    result = []
    for y in range(nh):
        row = bytearray(nw * 4)
        for x in range(nw):
            for c in range(4):
                values = [rows[min(h - 1, y * 2 + dy)][min(w - 1, x * 2 + dx) * 4 + c]
                          for dy in (0, 1) for dx in (0, 1)]
                row[x * 4 + c] = (sum(values) + 2) // 4
        result.append(row)
    return nw, nh, result


def encode_icon(png: bytes, original: bytes, info: DdsInfo, astcenc: Path, temp: Path,
                png_read, png_write, quality="-medium") -> bytes:
    width, height, rows = png_read(png)
    if (width, height) != (info.width, info.height):
        raise ValueError("replacement icon dimensions changed")
    old = png_read(decode_top(original, info, astcenc, temp))[2]
    changed = [(x, y) for y in range(height) for x in range(width)
               if rows[y][x * 4:x * 4 + 4] != old[y][x * 4:x * 4 + 4]]
    if not changed:
        raise ValueError("symbol drawing did not change decoded pixels")
    x0, x1 = min(x for x, _ in changed), max(x for x, _ in changed)
    y0, y1 = min(y for _, y in changed), max(y for _, y in changed)
    payload = bytearray(original[:info.prefix_bytes])
    source = info.prefix_bytes
    bh0 = block_height_mip0((height + info.block_h - 1) // info.block_h)
    w, h = width, height
    for mip, swizzled_size in enumerate(info.mip_sizes):
        bx, by = (w + info.block_w - 1) // info.block_w, (h + info.block_h - 1) // info.block_h
        block_h = mip_block_height(by, bh0)
        raw_mip = original[source:source + swizzled_size]
        if len(raw_mip) != swizzled_size:
            raise ValueError(f"truncated ASTC mip {mip}")
        source += swizzled_size
        inp, astc = temp / f"prompt-in-{mip}.png", temp / f"prompt-out-{mip}.astc"
        inp.write_bytes(png_write(w, h, rows))
        subprocess.run([str(astcenc), "-cs", str(inp), str(astc), f"{info.block_w}x{info.block_h}", quality],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        linear = astc.read_bytes()[16:]
        expected = bx * by * 16
        if len(linear) != expected:
            raise ValueError(f"ASTC encoder returned {len(linear)} bytes for mip {mip}, expected {expected}")
        old_linear = deswizzle_block_linear(bx, by, raw_mip, block_h, 16)
        merged = bytearray(old_linear)
        bx0, bx1 = max(0, (x0 >> mip) // info.block_w), min(bx - 1, (x1 >> mip) // info.block_w)
        by0, by1 = max(0, (y0 >> mip) // info.block_h), min(by - 1, (y1 >> mip) // info.block_h)
        for by_i in range(by0, by1 + 1):
            for bx_i in range(bx0, bx1 + 1):
                offset = (by_i * bx + bx_i) * 16
                merged[offset:offset + 16] = linear[offset:offset + 16]
        encoded = swizzle_block_linear(bx, by, bytes(merged), block_h, 16)
        if len(encoded) != swizzled_size:
            raise ValueError(f"re-swizzled ASTC mip {mip} has wrong allocation")
        payload.extend(encoded)
        w, h, rows = _mip_down(w, h, rows)
    if len(payload) != len(original):
        raise ValueError("ASTC re-encoding changed the DDS chunk length")
    return bytes(payload)


def repack_button_group(data: bytes, toc: SdfToc, changed_raw: dict[str, bytes], zstd) -> tuple[bytes, bytes, dict]:
    """Repack the button DDS group in place, or move it into a verified free SDF range.

    The file data remains the same length. A moved group is represented by the SDF table's
    original fixed-width offsets; no neighboring file payload is shifted or overwritten.
    """
    prefix = "moria/baked/art/ui/button/"
    entries = sorted((e for e in toc.entries if e.part == 208 and e.name.startswith(prefix)), key=lambda e: e.offset)
    if len(entries) < 20:
        raise ValueError("button DDS set is incomplete in this SDF table")
    start = entries[0].offset
    end = entries[-1].offset + entries[-1].stored_size
    cursor_check = start
    for e in entries:
        if not e.compressed or len(e.page_sizes) != 1:
            raise ValueError(f"{e.name}: button group contains an unsupported paged or uncompressed entry")
        if e.offset != cursor_check:
            raise ValueError(f"button group is not contiguous at {e.name}; refusing to move SDF data")
        if e.offset + e.stored_size > len(data):
            raise ValueError(f"{e.name}: SDF frame exceeds the data file")
        frame = data[e.offset:e.offset + e.stored_size]
        try:
            decoded = zstd.decompress(frame)
        except Exception as exc:
            raise ValueError(f"{e.name}: original Zstd frame is invalid") from exc
        if len(decoded) != e.decoded_size:
            raise ValueError(f"{e.name}: original Zstd output size disagrees with the SDF table")
        if zstd.get_frame_size(frame) != e.stored_size:
            raise ValueError(f"{e.name}: source entry has trailing or multiple frames; refusing repack")
        cursor_check += e.stored_size
    if cursor_check != end or end - start > len(data):
        raise ValueError("button group bounds are inconsistent")

    packed_frames: list[tuple[object, bytes]] = []
    compressed_total = 0
    for e in entries:
        raw = changed_raw.get(e.name)
        if raw is None:
            # Preserve the original frame exactly for every untouched texture. Recompressing all 38
            # neighboring DDS chunks adds risk and can consume the headroom the repacker is meant to use.
            frame = data[e.offset:e.offset + e.stored_size]
            if len(frame) != e.stored_size:
                raise ValueError(f"{e.name}: original frame is truncated")
            raw = zstd.decompress(frame)
            if len(raw) != e.decoded_size:
                raise ValueError(f"{e.name}: original frame decodes to the wrong length")
        else:
            frames = [zstd.compress(raw, level=level) for level in (22, 19, 16)]
            frame = min(frames, key=len)
            if zstd.decompress(frame) != raw:
                raise ValueError(f"{e.name}: Zstd round-trip failed")
        if len(raw) != e.decoded_size:
            raise ValueError(f"{e.name}: replacement decoded length differs from the DDS table")
        packed_frames.append((e, frame))
        compressed_total += len(frame)
    allocation_start, allocation_end = start, end
    if compressed_total > end - start:
        # Original button chunks are adjacent. If an edited variant grows beyond their old span,
        # reserve an unreferenced gap among this SDF data file's entries. Never infer free space
        # from zeros: every table-referenced payload is treated as occupied.
        occupied = sorted((e.offset, e.offset + e.stored_size, e.name) for e in toc.entries
                          if e.part == 208 and not (e.name.startswith(prefix)))
        candidates = []
        gap_cursor = 0
        for lo, hi, _name in occupied:
            if lo > gap_cursor:
                aligned = (gap_cursor + 15) & ~15
                if lo - aligned >= compressed_total:
                    candidates.append((aligned, lo))
            gap_cursor = max(gap_cursor, hi)
        if gap_cursor < len(data):
            aligned = (gap_cursor + 15) & ~15
            if len(data) - aligned >= compressed_total:
                candidates.append((aligned, len(data)))
        if not candidates:
            raise ValueError(f"repacked button assets need {compressed_total} bytes; no unreferenced SDF gap can hold them")
        allocation_start, allocation_end = candidates[0]

    out = bytearray(data)
    updates: dict[tuple[str, int], tuple[int, int]] = {}
    cursor = allocation_start
    for e, frame in packed_frames:
        out[cursor:cursor + len(frame)] = frame
        updates[(e.name, e.part)] = (cursor, len(frame))
        cursor += len(frame)
    if cursor > allocation_end:
        raise ValueError("repacked button assets escaped the selected SDF range")
    new_toc = toc.patch(updates)
    check = SdfToc(new_toc)
    new_entries = sorted((check.find(name, part) for name, part in updates), key=lambda e: e.offset)
    previous_end = allocation_start
    for e in new_entries:
        if e.offset < previous_end or e.offset + e.stored_size > allocation_end:
            raise ValueError(f"repacked SDF range overlaps or escaped at {e.name}")
        payload = bytes(out[e.offset:e.offset + e.stored_size])
        if len(zstd.decompress(payload)) != e.decoded_size:
            raise ValueError(f"repacked payload verification failed for {e.name}")
        previous_end = e.offset + e.stored_size
    for e in new_entries:
        for other in check.entries:
            if other.part != e.part or other.name.startswith(prefix):
                continue
            if e.offset < other.offset + other.stored_size and other.offset < e.offset + e.stored_size:
                raise ValueError(f"repacked SDF range overlaps non-button entry {other.name}")
    return bytes(out), new_toc, {"range_start": allocation_start, "range_bytes": allocation_end - allocation_start,
                                "source_range_start": start, "source_range_bytes": end - start,
                                "packed_bytes": compressed_total, "entries": len(entries),
                                "slack_bytes": allocation_end - cursor,
                                "relocated": allocation_start != start}
