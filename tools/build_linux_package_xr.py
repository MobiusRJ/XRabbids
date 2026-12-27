"""Build the portable XRabbids Linux installer folder, AppImage, and tar.xz.

All build inputs are pinned in the TOTK Linux release builder or below. The
result contains the installer and tools, never generated game files. A user
still supplies their own compatible game files when running the installer.
Run on Linux x86-64 with Python 3.12+, .NET 10, make, git, readelf/nm, and
xvfb-run. Existing output paths are never overwritten.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
UP_TOOLS = ROOT / 'source' / 'totk-pc-recomp-0.5.1' / 'tools'
RUNTIME = ROOT / 'source' / 'totk-pc-recomp-0.5.1' / 'runtime'
ASTCENC_URL = ('https://github.com/ARM-software/astc-encoder/releases/download/5.7.0/'
               'astcenc-5.7.0-linux-x64.zip')
ASTCENC_SHA256 = '6c6b299b17608e1ee74db9c491cdc793b12b2b104a4b52222e358d78ae0662a9'
TCL_URL = 'https://github.com/tcltk/tcl/archive/refs/tags/core-9-0-4.tar.gz'
TCL_SHA256 = 'fa2eb37e131e52bc8421d069f6ba755c81955b6bb8c42a2576369f0100c75c10'
TOP_FILES = (
    'VERSION', 'README.md', 'CHANGELOG.md', 'CREDITS.md', 'KNOWN_LIMITATIONS.md',
    'BASE_E_LICENCAS.md', 'LICENSE', 'TOTK-0.5.2-LICENSE.txt', 'XC3-0.2.20-LICENSE.txt',
    'NXNative-LICENSE.txt', 'TOTK-THIRD-PARTY-NOTICES.md', 'ASTC-ENCODER-LICENSE.txt',
    'run_game.py', 'preflight.py', 'recomplauncher.json',
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def copy_tree(src: Path, dst: Path) -> None:
    shutil.copytree(src, dst, symlinks=True, dirs_exist_ok=True)


def copy_project(stage: Path) -> None:
    """Use the public-file filters of the existing release builder."""
    sys.path.insert(0, str(ROOT))
    import make_release_xr as release

    for folder in ('assets', 'docs', 'installer', 'reference-tools', 'source'):
        for source in release.clean_files(folder):
            relative = source.relative_to(ROOT)
            target = stage / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    for name in TOP_FILES:
        source = ROOT / name
        if source.is_file():
            shutil.copy2(source, stage / name)


def fetch_astcenc(download_dir: Path, destination: Path, license_source: Path) -> None:
    """Fetch the official ARM x86-64 AVX2 encoder asset and verify its published SHA-256."""
    import urllib.request

    download_dir.mkdir(parents=True, exist_ok=True)
    archive = download_dir / 'astcenc-5.7.0-linux-x64.zip'
    if not archive.is_file() or sha256(archive) != ASTCENC_SHA256:
        archive.unlink(missing_ok=True)
        temporary = archive.with_suffix('.zip.part')
        temporary.unlink(missing_ok=True)
        request = urllib.request.Request(ASTCENC_URL, headers={'User-Agent': 'XRabbids-build'})
        with urllib.request.urlopen(request, timeout=120) as response, temporary.open('wb') as output:
            shutil.copyfileobj(response, output)
        if sha256(temporary) != ASTCENC_SHA256:
            temporary.unlink(missing_ok=True)
            raise RuntimeError('Official astcenc archive failed its pinned SHA-256 check')
        temporary.replace(archive)
    with zipfile.ZipFile(archive) as bundle:
        candidates = [name for name in bundle.namelist()
                      if Path(name).name.lower() == 'astcenc-avx2' and not name.endswith('/')]
        if len(candidates) != 1:
            raise RuntimeError(f'Expected one astcenc-avx2 in pinned archive, found {candidates}')
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(bundle.read(candidates[0]))
    destination.chmod(0o755)
    if not license_source.is_file():
        raise FileNotFoundError(f'astcenc license missing from project bundle: {license_source}')


def build_runtime_for_sysroot(tool_root: Path, llvm: Path, sysroot: Path) -> Path:
    """Compile the Moria runtime library only, then return its .d files for sysroot minimization."""
    sys.path.insert(0, str(UP_TOOLS))
    import build_game

    ninja = tool_root / 'bin' / 'ninja'
    generated = tool_root / 'generated-empty'
    generated.mkdir(parents=True, exist_ok=True)
    (generated / 'layout.json').write_text('[]\n', encoding='ascii')
    # The shared runtime archive is built without the user's game files. Its only
    # compile-time guest-layout value is FIRST_BASE from recomp/layout.py; the
    # actual per-install layout is generated later from that user's ExeFS.
    (generated / 'layout.h').write_text(
        '// Compile-only shared runtime layout; see recomp/layout.py FIRST_BASE.\n'
        '#pragma once\n'
        '#define MOD_MAIN_BASE 0x7000000000ull\n', encoding='ascii')
    runtime_root = tool_root / 'runtime'
    copy_tree(RUNTIME, runtime_root)
    build_out = tool_root / 'runtime-build'
    expected = UP_TOOLS / 'data' / 'expected-v1.2.1.json'
    build_game.RT_FLAGS.append('-DMORIA_KINGDOM_BATTLE')
    sys.argv = [str(UP_TOOLS / 'build_game.py'), '--make-runtime-lib', '--toolchain', str(llvm),
                '--sysroot', str(sysroot), '--cpu', 'v3', '--deps', str(runtime_root / 'deps'),
                '--ninja', str(ninja), '--version', 'v121', '--gen', str(generated),
                '--runtime', str(RUNTIME), '--expected', str(expected), '--out', str(build_out), '--jobs', '4']
    build_game.main()
    library = build_out / 'libtotkrt.a'
    if not library.is_file() or library.stat().st_size < 1 << 20:
        raise RuntimeError('Moria runtime static library is missing or unexpectedly small')
    shutil.copy2(library, runtime_root / 'libtotkrt.a')
    return build_out


def compile_hostcheck(tool_root: Path, llvm: Path, sysroot: Path) -> None:
    output = tool_root / 'bin' / 'xr-hostcheck'
    command = [str(llvm / 'bin' / 'clang'), '--target=x86_64-linux-gnu', f'--sysroot={sysroot}',
               '-fuse-ld=lld', '-O2', '-march=x86-64-v2', '-Wall', '-Wextra',
               '-I', str(tool_root / 'runtime' / 'deps' / 'include'),
               str(ROOT / 'installer' / 'hostcheck.c'), '-ldl', '-o', str(output)]
    subprocess.run(command, check=True)
    output.chmod(0o755)


def collect_linux_licenses(linux, tool_root: Path, sysroot: Path) -> None:
    """Use the vendored MacNativeGames license in this public source bundle."""
    source = UP_TOOLS / 'vendor' / 'macnativegames' / 'LICENSE'
    if not source.is_file():
        raise FileNotFoundError(f'MacNativeGames license missing from source bundle: {source}')
    license_root = tool_root / 'license-source'
    target = license_root / 'refs' / 'MacNativeGames' / 'LICENSE'
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    previous_root = linux.MAIN_ROOT
    linux.MAIN_ROOT = license_root
    try:
        linux.collect_licenses(tool_root, sysroot)
    finally:
        linux.MAIN_ROOT = previous_root


def remove_python_build_objects(tool_root: Path) -> None:
    """Drop CPython's link-time object; this package only runs the bundled interpreter."""
    for path in (tool_root / 'python' / 'lib').glob('python*/config-*/python.o'):
        path.unlink()


def is_required_sysroot_crt_object(path: Path, stage: Path) -> bool:
    """Allow only startup CRT objects selected by the upstream Linux builder for game links."""
    relative = path.relative_to(stage).as_posix()
    gcc_dir = 'bundle/llvm/sysroot/usr/lib/gcc/x86_64-linux-gnu/10/'
    system_dir = 'bundle/llvm/sysroot/usr/lib/x86_64-linux-gnu/'
    if relative.startswith(gcc_dir):
        return path.name.endswith('.o') and path.name.startswith('crt')
    if relative.startswith(system_dir):
        return path.name in {
            'Mcrt1.o', 'Scrt1.o', 'crt1.o', 'crti.o', 'crtn.o', 'gcrt1.o', 'grcrt1.o', 'rcrt1.o',
        }
    return False


def audit_required_sysroot_crt_objects(stage: Path) -> None:
    """Validate the narrowly allowlisted objects required by the bundled Linux SDK."""
    sysroot = stage / 'bundle' / 'llvm' / 'sysroot'
    objects = [path for path in sysroot.rglob('*.o') if path.is_file() and not path.is_symlink()]
    unexpected = [path.relative_to(stage).as_posix() for path in objects
                  if not is_required_sysroot_crt_object(path, stage)]
    if unexpected:
        raise RuntimeError('Unexpected object file in Linux SDK sysroot:\n' + '\n'.join(unexpected))
    for path in objects:
        header = subprocess.run(['readelf', '-h', str(path)], capture_output=True, text=True)
        if (header.returncode or not re.search(r'Type:\s+REL\b', header.stdout) or
                not re.search(r'Machine:\s+Advanced Micro Devices X86-64\b', header.stdout)):
            raise RuntimeError(f'Invalid x86-64 relocatable CRT object: {path.relative_to(stage)}')


def assemble_bundle(tool_root: Path, stage: Path, astc_downloads: Path) -> None:
    bundle = stage / 'bundle'
    (bundle / 'bin').mkdir(parents=True)
    (bundle / 'shader-tool').mkdir()
    (bundle / 'runtime').mkdir()
    (bundle / 'licenses').mkdir()

    copy_tree(tool_root / 'llvm', bundle / 'llvm')
    copy_tree(tool_root / 'python', bundle / 'python')
    copy_tree(tool_root / 'runtime' / 'deps', bundle / 'runtime' / 'deps')
    for name in ('hactool', 'ninja', 'libSDL3.so.0', 'xr-hostcheck'):
        source = tool_root / 'bin' / name
        if not source.is_file():
            raise FileNotFoundError(f'Linux bundle component missing: {source}')
        shutil.copy2(source, bundle / 'bin' / name)
    for name in ('totk_xlate', 'totk_xlate.id'):
        source = tool_root / 'bin' / name
        if not source.is_file():
            raise FileNotFoundError(f'Linux shader translator component missing: {source}')
        shutil.copy2(source, bundle / 'shader-tool' / name)
    for source in (tool_root / 'licenses').glob('*'):
        if source.is_file():
            shutil.copy2(source, bundle / 'licenses' / source.name)

    astc = tool_root / 'bin' / 'astcenc-avx2'
    astc_license = ROOT / 'ASTC-ENCODER-LICENSE.txt'
    fetch_astcenc(astc_downloads, astc, astc_license)
    shutil.copy2(astc, bundle / 'bin' / 'astcenc-avx2')
    shutil.copy2(astc_license, bundle / 'licenses' / 'astcenc-LICENSE.txt')

    # The upstream Python builder emits a TOTK release .pth. The XR app runs from its own root instead.
    for pth in (bundle / 'python' / 'lib').glob('python*/site-packages/totk-release.pth'):
        pth.unlink()

    all_paths = list(bundle.rglob('*'))
    broken = [path for path in all_paths if path.is_symlink() and not path.exists()]
    if broken:
        raise RuntimeError('Broken bundle symlink: ' + ', '.join(p.relative_to(stage).as_posix() for p in broken[:8]))
    manifest = {}
    for path in sorted((p for p in all_paths if p.is_file()), key=lambda p: p.as_posix()):
        manifest[path.relative_to(stage).as_posix()] = sha256(path)
    (stage / 'bundle-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')


def write_appimage_entry(stage: Path) -> None:
    app_run = '''#!/bin/sh
set -eu
HERE="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONNOUSERSITE=1
export TCL_LIBRARY="$HERE/bundle/python/lib/tcl9.0"
export TK_LIBRARY="$HERE/bundle/python/lib/tk9.0"
cd "$HERE"
exec "$HERE/bundle/python/bin/python3" -m installer.gui "$@"
'''
    (stage / 'AppRun').write_text(app_run, encoding='utf-8')
    (stage / 'AppRun').chmod(0o755)
    (stage / 'xrabbids.desktop').write_text(
        '[Desktop Entry]\nType=Application\nName=XRabbids Installer\n'
        'Comment=Build XRabbids from the user-provided game files\n'
        'Exec=AppRun\nIcon=xrabbids\nCategories=Game;\nTerminal=false\n', encoding='utf-8')
    # Reuse the already packaged project artwork. Keeping icon generation free of
    # host-only Pillow dependencies makes the builder reproducible in CI.
    (stage / 'xrabbids.png').symlink_to('assets/xrabbids-identity-source.png')
    (stage / '.DirIcon').symlink_to('xrabbids.png')
    recomplauncher = '''#!/bin/sh
set -eu
export PYTHONDONTWRITEBYTECODE=1
export PYTHONNOUSERSITE=1
HERE="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
if [ "${1-}" = "--launcher-prepare" ]; then
    exec "$HERE/bundle/python/bin/python3" -m installer.recomplauncher "$@"
fi
if [ -x "$HERE/game/Jogar_XRabbids.sh" ]; then
    exec "$HERE/game/Jogar_XRabbids.sh" "$@"
fi
printf '%s\\n' 'XRabbids is not prepared. Use RecompLauncher Easy Setup with your own game files.' >&2
exit 2
'''
    launcher = stage / 'XRabbids-RecompLauncher.sh'
    launcher.write_text(recomplauncher, encoding='utf-8')
    launcher.chmod(0o755)


def audit_glibc(stage: Path) -> None:
    """Audit shipped ELFs, excluding the bundled SDK sysroot used only to compile the player's game."""
    floor = (2, 34)
    sysroot = stage / 'bundle' / 'llvm' / 'sysroot'
    newest = (0, 0)
    by = []
    for path in sorted(stage.rglob('*')):
        if not path.is_file() or path.is_symlink() or sysroot in path.parents:
            continue
        with path.open('rb') as stream:
            if stream.read(4) != b'\x7fELF':
                continue
        result = subprocess.run(['readelf', '-V', str(path)], capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(f'readelf failed for packaged ELF {path.relative_to(stage)}')
        needed = max((tuple(map(int, item.split('.')[:2])) for item in
                      re.findall(r'GLIBC_(\d+\.\d+(?:\.\d+)?)', result.stdout)), default=(0, 0))
        if needed > newest:
            newest, by = needed, []
        if needed == newest:
            by.append(path.relative_to(stage).as_posix())
    if newest > floor:
        raise RuntimeError(f'glibc floor exceeded: {by[:8]} need {".".join(map(str, newest))}; '
                           f'maximum is {".".join(map(str, floor))}')
    print(f'package glibc floor: {".".join(map(str, newest))} (limit {".".join(map(str, floor))})')


def verify_stage(stage: Path, tool_root: Path) -> None:
    sys.path.insert(0, str(ROOT))
    import make_release_xr as release

    files = [p for p in stage.rglob('*') if p.is_file()]
    audit_required_sysroot_crt_objects(stage)
    forbidden = release.audit_files(p for p in files if not is_required_sysroot_crt_object(p, stage))
    if forbidden:
        raise RuntimeError('Public package audit failed:\n' + '\n'.join(forbidden))
    launcher_manifest_path = stage / 'recomplauncher.json'
    if not launcher_manifest_path.is_file():
        raise RuntimeError('Linux package is missing its root RecompLauncher manifest')
    launcher_manifest = json.loads(launcher_manifest_path.read_text(encoding='utf-8'))
    for section in ('prepare', 'start'):
        programs = launcher_manifest.get(section, {}).get('program', [])
        if 'XRabbids-RecompLauncher.sh' not in programs:
            raise RuntimeError(f'Linux RecompLauncher {section} program is missing')
    recomplauncher_script = stage / 'XRabbids-RecompLauncher.sh'
    if not recomplauncher_script.is_file() or not os.access(recomplauncher_script, os.X_OK):
        raise RuntimeError('Linux RecompLauncher wrapper is missing or not executable')
    launcher_probe = subprocess.run([str(recomplauncher_script), '--launcher-prepare', '--help'],
                                    cwd=stage, capture_output=True, text=True, timeout=30)
    if launcher_probe.returncode or '--base' not in launcher_probe.stdout:
        raise RuntimeError('Linux RecompLauncher prepare wrapper did not reach its CLI:\n' +
                           launcher_probe.stdout[-1500:] + launcher_probe.stderr[-1500:])
    manifest_path = stage / 'bundle-manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    actual = {p.relative_to(stage).as_posix(): sha256(p)
              for p in (stage / 'bundle').rglob('*') if p.is_file()}
    if manifest != actual:
        raise RuntimeError('bundle-manifest.json does not match staged Linux bundle')

    python = stage / 'bundle' / 'python' / 'bin' / 'python3'
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1',
               TCL_LIBRARY=str(stage / 'bundle' / 'python' / 'lib' / 'tcl9.0'),
               TK_LIBRARY=str(stage / 'bundle' / 'python' / 'lib' / 'tk9.0'))
    imports = subprocess.run([str(python), '-c', 'import tkinter, numpy, lz4.block, cryptography, cffi, pycparser, fontTools; print("bundle python ok")'],
                             cwd=stage, env=env, capture_output=True, text=True)
    if imports.returncode:
        raise RuntimeError('Bundled Python import check failed:\n' + imports.stderr[-3000:])

    check_root = stage.parent / 'installer-check'
    command = [str(python), '-m', 'installer', '--lang', 'en-US', '--dest', str(check_root / 'install'),
               '--temp', str(check_root / 'temp'), '--root', str(stage)]
    checked = subprocess.run(command, cwd=stage, env=env, capture_output=True, text=True, timeout=600)
    events = [json.loads(line) for line in checked.stdout.splitlines() if line.startswith('{')]
    errors = [event.get('id') for event in events if event.get('type') == 'error']
    release_version = (stage / 'VERSION').read_text(encoding='utf-8').strip()
    started = any(event.get('type') == 'start' and event.get('release') == release_version for event in events)
    if not started or errors != ['check.inputs_needed']:
        raise RuntimeError('Installer check-only pass did not stop at missing user game files:\n'
                           + checked.stdout[-2500:] + checked.stderr[-2500:])

    xvfb = shutil.which('xvfb-run')
    if not xvfb:
        raise RuntimeError('xvfb-run is required for the Linux installer GUI self-test')
    gui = subprocess.run([xvfb, '-a', str(python), '-m', 'installer.gui', '--selftest', '--root', str(stage)],
                         cwd=stage, env=env, capture_output=True, text=True, timeout=300)
    if gui.returncode:
        raise RuntimeError('Linux installer GUI self-test failed:\n' + gui.stdout[-2500:] + gui.stderr[-2500:])

    # Audit every ELF shipped outside the SDK sysroot against the Steam Runtime floor used by TOTK.
    audit_glibc(stage)


def write_linux_readme(stage: Path, version: str) -> None:
    readme = (
        f'# XRabbids {version} para Linux x86-64 — pacote experimental\n\n'
        'Esta versão inclui o instalador e as ferramentas para montar o jogo a partir dos arquivos do próprio usuário. '
        'Não inclui jogo, NSP/XCI, chaves, saves ou caches.\n\n'
        '**Validação:** a CI verifica a compilação do pacote, a janela do instalador e o fluxo que para na ausência '
        'dos arquivos do jogo. A equipe ainda não testou Vulkan, gameplay ou SteamOS/Steam Deck. Este pacote é '
        'experimental e precisa de validação por voluntários.\n\n'
        'Use uma distribuição Linux x86-64 com Vulkan 1.3, CPU x86-64-v3 e kernel Linux 6.7 ou posterior. '
        'Execute `./AppRun` ou abra o AppImage. Selecione seus próprios arquivos compatíveis do jogo e uma pasta '
        'de instalação vazia. Para atualizar/reparar, selecione a instalação XRabbids existente; preserve seus '
        'arquivos pessoais e confira o log do instalador caso algo falhe.\n\n'
        'Consulte `docs/LINUX-NATIVE-SUPPORT.md` e os avisos/licenças distribuídos. Não envie arquivos do jogo, '
        'chaves, saves ou caches nos reports.\n')
    # A Windows README copied from the workspace could carry the previous product version into this standalone build.
    (stage / 'README.md').write_text(readme, encoding='utf-8')
    (stage / 'README-LINUX.md').write_text(readme, encoding='utf-8')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--out', type=Path, required=True, help='new output directory; existing stage is never replaced')
    parser.add_argument('--version', help='package version (defaults to workspace VERSION)')
    args = parser.parse_args()
    if not sys.platform.startswith('linux') or not (os.uname().machine in ('x86_64', 'amd64')):
        raise SystemExit('Build this package on Linux x86-64')
    required_commands = ('dotnet', 'git', 'make', 'tar', 'readelf', 'nm', 'xvfb-run', 'pkg-config')
    missing_commands = [name for name in required_commands if shutil.which(name) is None]
    if missing_commands:
        raise SystemExit('Missing Linux build prerequisites: ' + ', '.join(missing_commands))
    try:
        host_python = tuple(map(int, sys.version_info[:2]))
    except TypeError:
        host_python = (0, 0)
    if host_python < (3, 12):
        raise SystemExit('The package builder requires Python 3.12 or newer')
    out = args.out.resolve()
    version = args.version or (ROOT / 'VERSION').read_text(encoding='utf-8-sig').strip()
    if not re.fullmatch(r'\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?', version):
        raise SystemExit(f'Invalid package version: {version}')
    stage = out / f'XRabbids-{version}-Linux-x86_64'
    tool_root = out / 'toolchain-work'
    if stage.exists() or tool_root.exists():
        raise SystemExit(f'Output already exists; choose a fresh --out directory: {out}')
    out.mkdir(parents=True, exist_ok=True)
    stage.mkdir()
    tool_root.mkdir()
    work = out / 'cache' / 'reference-work'
    downloads = out / 'cache' / 'downloads'

    # The upstream helper imports installer.guilogic from this checkout. Script execution
    # starts with tools/ on sys.path, so add both roots before importing either helper.
    sys.path.insert(0, str(UP_TOOLS))
    sys.path.insert(0, str(ROOT))
    import make_release_linux as linux
    import make_release as upstream_release

    linux.WORK = work
    linux.CHECK = out / 'linux-build-checks'
    upstream_release.WORK = work
    upstream_release.DL = downloads
    astc_pin = (ASTCENC_URL, ASTCENC_SHA256)
    linux.PINS['astcenc-linux'] = astc_pin
    upstream_release.PINS['astcenc-linux'] = astc_pin
    # The copied TOTK pin no longer matches the archive currently served for
    # the official Tcl 9.0.4 tag; verify this exact archive in the XR builder.
    linux.PINS['tcl-linux-src'] = (TCL_URL, TCL_SHA256)
    upstream_release.PINS['tcl-linux-src'] = (TCL_URL, TCL_SHA256)

    llvm = linux.build_llvm(tool_root)
    sysroot = linux.full_sysroot()
    linux.build_deps(tool_root, llvm, sysroot)
    linux.build_bin(tool_root, llvm, sysroot)
    runtime_build = build_runtime_for_sysroot(tool_root, llvm, sysroot)
    used = linux.used_sysroot_files(tool_root, llvm, sysroot, runtime_build)
    linux.build_sysroot(tool_root, sysroot, used)
    # The upstream helper imports bundled wheels to check Tk/NumPy. Keep that
    # check from writing __pycache__ files into the public bundle.
    old_no_bytecode = os.environ.get('PYTHONDONTWRITEBYTECODE')
    os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
    try:
        linux.build_python(tool_root, llvm, sysroot)
    finally:
        if old_no_bytecode is None:
            os.environ.pop('PYTHONDONTWRITEBYTECODE', None)
        else:
            os.environ['PYTHONDONTWRITEBYTECODE'] = old_no_bytecode
    remove_python_build_objects(tool_root)
    compile_hostcheck(tool_root, llvm, sysroot)
    collect_linux_licenses(linux, tool_root, sysroot)

    copy_project(stage)
    (stage / 'VERSION').write_text(version + '\n', encoding='ascii')
    assemble_bundle(tool_root, stage, downloads)
    write_linux_readme(stage, version)
    write_appimage_entry(stage)
    (stage / 'release-manifest.json').write_text(json.dumps({
        'format': 1, 'product': 'XRabbids', 'release_version': version,
        'game': 'Mario + Rabbids Kingdom Battle', 'original_game_version': '1.9.589692',
        'platform': 'Linux x86-64', 'release_status': 'experimental; Linux and SteamOS gameplay not maintainer-tested',
        'installer': 'AppImage and portable tar.xz',
        'uses_user_game_files': True, 'includes_game_data': False,
        'linux_ci_scope': 'bundle build, installer check-only pass, GUI self-test, existing installer-mode checks',
        'not_verified': ['Vulkan gameplay', 'SteamOS/Steam Deck', 'full local game compile and link'],
    }, indent=2) + '\n', encoding='utf-8')
    verify_stage(stage, tool_root)

    appimage = out / f'XRabbids-{version}-Linux-x86_64.AppImage'
    portable = out / f'XRabbids-{version}-Linux-x86_64.tar.xz'
    if appimage.exists() or portable.exists():
        raise SystemExit('Linux output artifact already exists; refusing to overwrite it')
    with tarfile.open(portable, 'w:xz', preset=6) as archive:
        archive.add(stage, arcname=stage.name)
    linux.write_appimage(stage, appimage)
    for path in (appimage, portable):
        path.chmod(0o755 if path == appimage else 0o644)

    sums = out / f'SHA256SUMS-Release-v{version}-Linux.txt'
    sums.write_text(''.join(f'{sha256(path)}  {path.name}\n' for path in (appimage, portable)), encoding='ascii')
    for line, path in zip(sums.read_text(encoding='ascii').splitlines(), (appimage, portable)):
        if line.split()[0] != sha256(path):
            raise RuntimeError(f'Linux artifact SHA-256 verification failed: {path.name}')

    xvfb = shutil.which('xvfb-run')
    env = dict(os.environ, APPIMAGE_EXTRACT_AND_RUN='1')
    if not xvfb:
        raise RuntimeError('xvfb-run is required for the AppImage self-test')
    appimage_test = subprocess.run([xvfb, '-a', str(appimage), '--selftest'], env=env,
                                   capture_output=True, text=True, timeout=300)
    if appimage_test.returncode:
        raise RuntimeError('AppImage self-test failed:\n' + appimage_test.stdout[-2500:]
                           + appimage_test.stderr[-2500:])

    report = {
        'status': 'package-built; Linux runtime not hardware-validated', 'version': version,
        'platform': 'Linux x86-64', 'stage': stage.name,
        'artifacts': {path.name: {'bytes': path.stat().st_size, 'sha256': sha256(path)}
                      for path in (appimage, portable, sums)},
        'game_data_used': False, 'vulkan_gameplay_tested': False, 'steam_deck_tested': False,
    }
    (out / 'linux-package-report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
