"""Create the locally installed XRabbids icon from a verified Control NCA image.

Only the generated ICO and its hashes belong in the user installation. This module never
copies a game image into the setup tree or release archive.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(8 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def write_ico(frames: dict[int, bytes], destination: Path) -> None:
    if tuple(sorted(frames)) != tuple(sorted(SIZES)):
        raise ValueError('Unexpected ICO frame set')
    header = struct.pack('<HHH', 0, 1, len(SIZES))
    entries = bytearray()
    offset = 6 + 16 * len(SIZES)
    payload = bytearray()
    for size in SIZES:
        frame = frames[size]
        prefix = PNG_SIGNATURE if size == 256 else struct.pack('<IiiHH', 40, size, 2 * size, 1, 32)
        if not frame.startswith(prefix):
            raise ValueError(f'Invalid icon frame ({size} px)')
        wh = 0 if size == 256 else size
        entries.extend(struct.pack('<BBBBHHII', wh, wh, 0, 0, 1, 32, len(frame), offset))
        payload.extend(frame)
        offset += len(frame)
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = destination.with_suffix(destination.suffix + '.partial')
    tmp.write_bytes(header + entries + payload)
    tmp.replace(destination)


def convert_control_image(source: Path, destination: Path, *, powershell: str = 'powershell.exe') -> dict:
    source = Path(source).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    script = Path(__file__).resolve().parent / 'icon_to_png.ps1'
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    with tempfile.TemporaryDirectory(prefix='xr-icon-') as temp:
        temp = Path(temp)
        frames_dir = temp / 'frames'
        command = [powershell, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', str(script),
                   '-Source', str(source), '-OutputDirectory', str(frames_dir)]
        run = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             encoding='utf-8', errors='replace', creationflags=flags)
        if run.returncode:
            raise RuntimeError('Control icon conversion failed: ' + run.stderr[-1200:])
        frames = {size: (frames_dir / f'{size}.{ "png" if size == 256 else "dib" }').read_bytes() for size in SIZES}
        write_ico(frames, Path(destination))
    return {'source_sha256': sha256(source), 'ico_sha256': sha256(Path(destination)),
            'source_bytes': source.stat().st_size, 'ico_bytes': Path(destination).stat().st_size,
            'sizes': list(SIZES)}


def upgrade_legacy_icon(path: Path) -> bool:
    if not valid_icon(path):
        return False
    raw = path.read_bytes()
    frames = {}
    for size, index in zip(SIZES, range(len(SIZES))):
        length, offset = struct.unpack_from('<II', raw, 6 + 16 * index + 8)
        frames[size] = raw[offset:offset + length]
    if not all(frame.startswith(PNG_SIGNATURE) for frame in frames.values()):
        return False
    with tempfile.TemporaryDirectory(prefix='xr-icon-upgrade-') as directory:
        image = Path(directory) / 'icon.png'
        image.write_bytes(frames[256])
        convert_control_image(image, path)
    return True


def valid_icon(path: Path, expected_sha256: str | None = None) -> bool:
    path = Path(path)
    try:
        with path.open('rb') as f:
            reserved, kind, count = struct.unpack('<HHH', f.read(6))
            if reserved or kind != 1 or count != len(SIZES):
                return False
            rows = [struct.unpack('<BBBBHHII', f.read(16)) for _ in range(count)]
        sizes = tuple(256 if row[0] == 0 else row[0] for row in rows)
        if sizes != SIZES:
            return False
        return expected_sha256 is None or sha256(path) == expected_sha256
    except (OSError, struct.error):
        return False
