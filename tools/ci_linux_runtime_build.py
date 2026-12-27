"""Compile the XRabbids Moria runtime for Linux x86-64 without game-derived inputs.

The generated Moria guest C and overlays are created from a user's local game files and are intentionally absent from
CI. This job validates the inherited SDL/Linux runtime path and Moria runtime compile definitions only.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import zipfile


ROOT = Path(__file__).resolve().parents[1]
UP_TOOLS = ROOT / 'source' / 'totk-pc-recomp-0.5.1' / 'tools'
RUNTIME = ROOT / 'source' / 'totk-pc-recomp-0.5.1' / 'runtime'


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)

    sys.path.insert(0, str(UP_TOOLS))
    import make_release_linux as linux_release

    # Keep upstream's pinned download/extraction cache out of the source tree.
    work = out / 'reference-work'
    linux_release.WORK = work
    linux_release.mr.WORK = work
    linux_release.mr.DL = out / 'downloads'

    llvm = linux_release.build_llvm(out)
    sysroot = linux_release.full_sysroot()
    linux_release.build_deps(out, llvm, sysroot)

    bin_dir = out / 'bin'
    bin_dir.mkdir(parents=True, exist_ok=True)
    ninja_zip = linux_release.mr.fetch('ninja-linux')
    with zipfile.ZipFile(ninja_zip) as archive:
        member = next((name for name in archive.namelist() if Path(name).name == 'ninja'), None)
        if member is None:
            raise RuntimeError('Pinned Ninja archive has no Linux ninja executable')
        target = bin_dir / 'ninja'
        target.write_bytes(archive.read(member))
    target.chmod(0o755)

    # build_game.py requires a layout even for --make-runtime-lib. An empty synthetic layout is sufficient because
    # the runtime library step compiles no guest module and receives no ExeFS/RomFS content.
    gen = out / 'generated-empty'
    gen.mkdir(exist_ok=True)
    (gen / 'layout.json').write_text('[]\n', encoding='ascii')
    build_out = out / 'runtime-build-v3'

    import build_game
    build_game.RT_FLAGS.extend(['-DMORIA_KINGDOM_BATTLE'])
    sys.argv = [str(UP_TOOLS / 'build_game.py'), '--make-runtime-lib', '--toolchain', str(llvm),
                '--sysroot', str(sysroot), '--cpu', 'v3', '--deps', str(out / 'runtime' / 'deps'),
                '--ninja', str(target), '--version', 'v121', '--gen', str(gen), '--runtime', str(RUNTIME),
                '--expected', str(UP_TOOLS / 'data' / 'expected-v1.2.1.json'), '--out', str(build_out), '--jobs', '4']
    build_game.main()

    library = build_out / 'libtotkrt.a'
    if not library.is_file() or library.stat().st_size < 1024 * 1024:
        raise RuntimeError('Linux runtime archive missing or unexpectedly small')
    report = {
        'status': 'compiled',
        'platform': 'Linux x86-64',
        'cpu': 'x86-64-v3',
        'runtime_archive': str(library.relative_to(out)),
        'runtime_archive_bytes': library.stat().st_size,
        'game_data_used': False,
        'guest_generated_c_compiled': False,
        'full_game_linked': False,
        'vulkan_gameplay_tested': False,
        'steam_deck_tested': False,
        'compile_defines': ['MORIA_KINGDOM_BATTLE'],
    }
    (out / 'linux-runtime-build.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
