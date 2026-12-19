"""Build the installed, local launcher with a private Control NCA icon when available."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from .local_icon import valid_icon


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def build(root: Path, install_dir: Path, destination: Path, fallback: Path) -> dict:
    """Build XRabbids.exe; proprietary artwork is read only from destination/user-assets."""
    root, install_dir, destination, fallback = map(Path, (root, install_dir, destination, fallback))
    icon = install_dir / 'user-assets' / 'game-icon.ico'
    if not valid_icon(icon):
        icon = None
    if icon is None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(fallback, destination)
        return {'sha256': sha256(destination), 'icon': 'project-fallback'}

    tools = root / 'bundle' / 'llvm' / 'bin'
    compiler = tools / 'x86_64-w64-mingw32-clang.exe'
    windres = tools / 'llvm-windres.exe'
    source = root / 'installer' / 'game-launcher' / 'game_launcher.c'
    if not all(p.is_file() for p in (compiler, windres, source)):
        raise RuntimeError('Toolchain for local launcher resource is incomplete')
    release = (root / 'VERSION').read_text(encoding='utf-8').strip()
    core, _, suffix = release.partition('-')
    numbers = [int(part) for part in core.split('.')]
    if suffix:
        numbers.append(int(suffix.rsplit('.', 1)[-1]))
    while len(numbers) < 4:
        numbers.append(0)
    version_numbers = ','.join(str(part) for part in numbers[:4])
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='xr-local-launcher-', dir=destination.parent) as td:
        work = Path(td)
        shutil.copy2(icon, work / 'game.ico')
        rc = work / 'game.rc'
        rc.write_text(f'1 ICON "game.ico"\n'
                      '1 VERSIONINFO\n'
                      f' FILEVERSION {version_numbers}\n PRODUCTVERSION {version_numbers}\n'
                      ' FILEFLAGSMASK 0x3fL\n FILEFLAGS 0\n FILEOS 0x00040004L\n'
                      ' FILETYPE 0x00000001L\n FILESUBTYPE 0\nBEGIN\n'
                      ' BLOCK "StringFileInfo" BEGIN BLOCK "040904B0" BEGIN\n'
                      ' VALUE "CompanyName", "XRabbids contributors\\0"\n'
                      ' VALUE "FileDescription", "XRabbids Game Launcher\\0"\n'
                      f' VALUE "FileVersion", "{release}\\0"\n'
                      ' VALUE "InternalName", "XRabbids\\0"\n'
                      ' VALUE "OriginalFilename", "XRabbids.exe\\0"\n'
                      ' VALUE "ProductName", "XRabbids\\0"\n'
                      f' VALUE "ProductVersion", "{release}\\0"\n'
                      ' VALUE "GameVersion", "1.9.589692\\0"\n'
                      ' END END\n BLOCK "VarFileInfo" BEGIN VALUE "Translation", 0x0409, 1200 END\nEND\n',
                      encoding='ascii')
        obj = work / 'game-res.o'
        exe = work / 'XRabbids.exe'
        env = dict(os.environ, PATH=str(tools) + os.pathsep + os.environ.get('PATH', ''))
        subprocess.run([str(windres), str(rc), '-O', 'coff', '-o', str(obj)], cwd=work, env=env,
                       check=True, capture_output=True)
        subprocess.run([str(compiler), '-O2', '-mwindows', '-municode', str(source), str(obj),
                        '-o', str(exe)], cwd=work, env=env, check=True, capture_output=True)
        if not exe.is_file() or exe.stat().st_size < 1024:
            raise RuntimeError('Local launcher build did not produce a PE executable')
        shutil.copy2(exe, destination)
    return {'sha256': sha256(destination), 'icon': 'control-nca', 'icon_sha256': sha256(icon)}
