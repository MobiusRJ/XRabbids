"""Read and patch the SDF v22 file table used by the local prompt-asset experiment.

This module edits only existing fixed-width table fields. It deliberately refuses
unknown versions, overlaps, offset-width changes, and table-length changes.
"""
from __future__ import annotations

from dataclasses import dataclass
import struct
import zlib

import compression.zstd as zstd


@dataclass
class Entry:
    name: str
    part: int
    offset: int
    offset_pos: int
    offset_width: int
    compressed: bool
    decoded_size: int
    size: int | None
    size_pos: int | None
    size_width: int
    page_sizes: tuple[tuple[int, int, int], ...]
    dds_index: int

    @property
    def stored_size(self) -> int:
        return sum(v for v, _, _ in self.page_sizes) if self.compressed else self.decoded_size


class SdfToc:
    def __init__(self, blob: bytes):
        self.blob = bytes(blob)
        if len(blob) < 28 or blob[:4] != b"WEST":
            raise ValueError("unsupported SDF table magic")
        self.version = struct.unpack_from("<I", blob, 4)[0]
        if self.version != 0x16:
            raise ValueError(f"only this game's SDF v22 table is supported, got v{self.version}")
        self.raw_size, self.compressed_size, self.first_part, self.part_count, self.dds_count = struct.unpack_from(
            "<IIIII", blob, 8
        )
        pos = 28
        _, pos = self._cstr(blob, pos)
        pos += 32
        _, pos = self._cstr(blob, pos)
        if pos >= len(blob):
            raise ValueError("truncated SDF identity header")
        flag = blob[pos]
        pos += 1 + (0x140 if flag else 0)
        pos += self.part_count * 4
        for _ in range(self.part_count):
            _, pos = self._cstr(blob, pos)
            pos += 32
            _, pos = self._cstr(blob, pos)
        self.dds_headers = []
        for _ in range(self.dds_count):
            if pos + 204 > len(blob):
                raise ValueError("truncated SDF DDS-header table")
            self.dds_headers.append((struct.unpack_from("<I", blob, pos)[0], blob[pos + 4 : pos + 204]))
            pos += 204
        self.table_offset = pos
        if pos + self.compressed_size > len(blob):
            raise ValueError("compressed SDF file table exceeds file length")
        self.signature = struct.unpack_from("<I", blob, pos)[0]
        packed = blob[pos : pos + self.compressed_size]
        if self.signature in (0xDFF25B82, 0xFD2FB528):
            raw = zstd.decompress(packed)
        elif self.signature == 0x184D2204:
            raise ValueError("LZ4 SDF table is unsupported by this experiment")
        else:
            raw = zlib.decompress(packed)
        if len(raw) != self.raw_size:
            raise ValueError("SDF file-table decoded length does not match its header")
        self.raw_table = bytes(raw)
        self.entries: list[Entry] = []
        self._visits = 0
        self._parse_node(0, "", 0)
        if not self.entries:
            raise ValueError("SDF file table has no entries")

    @staticmethod
    def _cstr(data: bytes, pos: int) -> tuple[str, int]:
        end = data.index(0, pos)
        return data[pos:end].decode("ascii", "replace"), end + 1

    def _uvar(self, pos: int, width: int) -> tuple[int, int]:
        if width < 0 or pos + width > len(self.raw_table):
            raise ValueError("truncated SDF variable-width field")
        return int.from_bytes(self.raw_table[pos : pos + width], "little"), pos + width

    def _parse_node(self, pos: int, prefix: str, depth: int) -> int:
        self._visits += 1
        if self._visits > 2_000_000 or depth > 400 or pos >= len(self.raw_table):
            raise ValueError("SDF file-table traversal exceeded safe bounds")
        ch = self.raw_table[pos]
        if 1 <= ch <= 31:
            end = pos + 1 + ch
            if end > len(self.raw_table):
                raise ValueError("truncated SDF path component")
            return self._parse_node(end, prefix + self.raw_table[pos + 1 : end].decode("latin1"), depth + 1)
        if 65 <= ch <= 90:
            flags = ch - 65
            count = flags & 7
            extra_pairs = (flags >> 3) & 1
            cur = pos + 1
            if count:
                cur += 4  # stable entry ID, not needed for paths or sizes
                hdr = self.raw_table[cur]
                cur += 1
                dds_width = hdr & 3
                dds_index = 0
                if dds_width:
                    dds_index, cur = self._uvar(cur, dds_width)
                for _ in range(count):
                    control = self.raw_table[cur]
                    cur += 1
                    size_width = (control & 3) + 1
                    offset_width = (control >> 2) & 7
                    compressed = (control >> 5) & 1
                    decoded_size, cur = self._uvar(cur, size_width)
                    size_pos = cur
                    stored_size = None
                    if compressed:
                        stored_size, cur = self._uvar(cur, size_width)
                    offset_pos = cur
                    offset = 0
                    if offset_width:
                        offset, cur = self._uvar(cur, offset_width)
                    part, cur = self._uvar(cur, 2)
                    pages: list[tuple[int, int, int]] = []
                    if compressed:
                        page_count = (decoded_size + 0xFFFF) >> 16
                        if page_count > 1:
                            for _page in range(page_count):
                                page_pos = cur
                                value, cur = self._uvar(cur, 2)
                                pages.append((value, page_pos, 2))
                        else:
                            pages.append((stored_size, size_pos, size_width))
                    self.entries.append(
                        Entry(prefix, part, offset, offset_pos, offset_width, bool(compressed), decoded_size,
                              stored_size, size_pos if compressed else None, size_width, tuple(pages), dds_index)
                    )
            if extra_pairs:
                pair_count = self.raw_table[cur]
                cur += 1 + pair_count * 2
            return cur
        if pos + 5 > len(self.raw_table):
            raise ValueError("truncated SDF branch node")
        other = struct.unpack_from("<I", self.raw_table, pos + 1)[0]
        self._parse_node(pos + 5, prefix, depth + 1)
        self._parse_node(other, prefix, depth + 1)
        return pos + 5

    def find(self, name: str, part: int) -> Entry:
        matches = [e for e in self.entries if e.name == name and e.part == part]
        if len(matches) != 1:
            raise ValueError(f"expected one SDF entry for {name} in part {part}, found {len(matches)}")
        return matches[0]

    def patch(self, updates: dict[tuple[str, int], tuple[int, int]]) -> bytes:
        """Apply (new offset, new stored size) to named single-frame entries."""
        raw = bytearray(self.raw_table)
        for (name, part), (new_offset, new_size) in updates.items():
            entry = self.find(name, part)
            if not entry.compressed or len(entry.page_sizes) != 1 or entry.size_pos is None:
                raise ValueError(f"{name}: only one-page compressed entries can be resized")
            self._write_fixed(raw, entry.offset_pos, entry.offset_width, new_offset, f"{name} offset")
            self._write_fixed(raw, entry.size_pos, entry.size_width, new_size, f"{name} size")
        if len(raw) != len(self.raw_table):
            raise ValueError("SDF table patch changed the raw table length")
        if self.signature in (0xDFF25B82, 0xFD2FB528):
            packed = zstd.compress(bytes(raw), level=19)
        else:
            packed = zlib.compress(bytes(raw), level=9)
        out = bytearray(self.blob[: self.table_offset] + packed + self.blob[self.table_offset + self.compressed_size :])
        struct.pack_into("<I", out, 12, len(packed))
        struct.pack_into("<I", out, 8, len(raw))
        verified = SdfToc(bytes(out))
        if len(verified.entries) != len(self.entries):
            raise ValueError("repacked SDF TOC changed the entry count")
        for key, (new_offset, new_size) in updates.items():
            entry = verified.find(*key)
            if entry.offset != new_offset or entry.stored_size != new_size:
                raise ValueError(f"repacked SDF TOC did not preserve the requested range for {key[0]}")
        return bytes(out)

    @staticmethod
    def _write_fixed(raw: bytearray, pos: int, width: int, value: int, label: str) -> None:
        if width == 0:
            if value != 0:
                raise ValueError(f"{label} cannot be represented by its original zero-width field")
            return
        if value < 0 or value >= 1 << (8 * width):
            raise ValueError(f"{label} exceeds its original {width}-byte field")
        raw[pos : pos + width] = value.to_bytes(width, "little")
