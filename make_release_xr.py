from __future__ import annotations
import argparse, hashlib, json, os, pathlib, re, zipfile
ROOT=pathlib.Path(__file__).resolve().parent
VERSION=(ROOT/'VERSION').read_text(encoding='utf-8-sig').strip()
GAME='1.9.589692'
SETUP=f'XRabbids-{VERSION}-Setup.exe'
PACKAGE=f'XRabbids-{VERSION}-Package.zip'
SOURCE=f'XRabbids-{VERSION}-Source.zip'
WINDOWS=f'XRabbids-{VERSION}-Windows-x64.zip'
REPORT=f'XRabbids-{VERSION}-Results.zip'
DENY_PARTS={'work','private-build','diagnostics','cache','build-cache','.git','__pycache__','generated_guest','user-assets'}
DENY_SUFFIXES={'.pyc','.o','.obj','.pdb','.map','.log','.rdc','.dmp','.nsp','.nsz','.xci','.xcz','.nca','.ncz',
               '.keys','.spv','.dds','.sdf','.sdfdata','.sdftoc','.sdfver','.bntx','.barch'}
DENY_NAMES={'prod.keys','libmoria_guest.a','main.npdm','rtld','subsdk0','sdk','game-icon.ico','game-icon-source.json'}
CRT_OBJECTS={
    'CRT_fp10.o','CRT_fp8.o','CRT_glob.o','CRT_noglob.o','binmode.o','crt1.o','crt1u.o','crt2.o','crt2u.o',
    'crtbegin.o','crtend.o','dllcrt1.o','dllcrt2.o','gcrt0.o','gcrt1.o','gcrt2.o','txtmode.o',
}
TEXT_SUFFIXES={'.py','.c','.cc','.cpp','.h','.hpp','.md','.txt','.json','.toml','.rc','.ini','.bat','.ps1','.yml','.yaml','.xml','.cfg','.rst','.html'}
PRIVATE_MARKERS=tuple(x.lower() for x in os.environ.get('XRABBIDS_AUDIT_PRIVATE_MARKERS','').split(os.pathsep) if x)
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def write_text_if_changed(path, data):
    if not path.is_file() or path.read_text(encoding='utf-8') != data:
        path.write_text(data,encoding='utf-8')
def required_crt(p):
    return p.parent.as_posix().endswith('bundle/llvm/x86_64-w64-mingw32/lib') and p.name in CRT_OBJECTS
def clean_files(folder):
    out=[]
    for p in sorted((ROOT/folder).rglob('*')):
        if not p.is_file(): continue
        rel=p.relative_to(ROOT)
        if any(x.lower() in DENY_PARTS for x in rel.parts): continue
        if (p.suffix.lower() in DENY_SUFFIXES and not required_crt(p)) or p.name.lower() in DENY_NAMES: continue
        if p.suffix.lower()=='.exe' and folder=='tests': continue
        if p.name=='kingdom_battle_romfs_inventory.json': continue
        out.append(p)
    return out
def audit_files(files):
    issues=[]
    for p in files:
        if p.name.lower() in DENY_NAMES or (p.suffix.lower() in DENY_SUFFIXES and not required_crt(p)):
            issues.append(f'forbidden file: {p.relative_to(ROOT)}')
        if p.suffix.lower() in TEXT_SUFFIXES:
            data=p.read_text(encoding='utf-8',errors='replace').lower()
            for marker in PRIVATE_MARKERS:
                if marker.lower() in data: issues.append(f'private workstation path: {p.relative_to(ROOT)}')
    return sorted(set(issues))
def zip_tree(path, files, folder=None, remap=None):
    tmp=path.with_suffix(path.suffix+'.partial')
    remap=remap or {}
    with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as z:
        prefix=f'XRabbids-{VERSION}/' if folder else ''
        for p in files: z.write(p,prefix+remap.get(p,p.relative_to(ROOT).as_posix()))
    with zipfile.ZipFile(tmp) as z:
        bad=z.testzip()
        if bad: raise SystemExit('corrupt archive entry: '+bad)
    tmp.replace(path)
def previous_version():
    for line in (ROOT/'CHANGELOG.md').read_text(encoding='utf-8').splitlines():
        match=re.match(r'^##\s+(\d+\.\d+\.\d+)(?:\s|$)',line)
        if match and match.group(1)!=VERSION:
            return match.group(1)
    return None

def main(argv=None):
    ap=argparse.ArgumentParser(description='Build local XRabbids release ZIPs; never publishes or uploads.')
    ap.add_argument('--output-dir',type=pathlib.Path,default=ROOT,
                    help='isolated directory for the release ZIPs and SHA256 list')
    ap.add_argument('--setup',type=pathlib.Path,help='compiled setup PE; defaults to <output-dir>/<setup name>')
    ap.add_argument('--validation-basis',default='beta2-test-install',
                    help='validated local base used for this release (metadata only)')
    ap.add_argument('--linux-appimage', type=pathlib.Path,
                    help='CI-built Linux AppImage to record and include in the release checksum list')
    ap.add_argument('--linux-tar-xz', type=pathlib.Path,
                    help='CI-built portable Linux archive to record and include in the release checksum list')
    args=ap.parse_args(argv)
    if bool(args.linux_appimage) != bool(args.linux_tar_xz):
        raise SystemExit('provide both --linux-appimage and --linux-tar-xz')
    linux_paths=[]
    if args.linux_appimage:
        linux_paths=[args.linux_appimage.resolve(), args.linux_tar_xz.resolve()]
        expected_names=(f'XRabbids-{VERSION}-Linux-x86_64.AppImage',
                        f'XRabbids-{VERSION}-Linux-x86_64.tar.xz')
        if tuple(p.name for p in linux_paths) != expected_names:
            raise SystemExit('Linux artifact filenames do not match the release version')
        if any(not p.is_file() for p in linux_paths):
            raise SystemExit('a supplied Linux release artifact is missing')
    output_dir=args.output_dir.resolve();output_dir.mkdir(parents=True,exist_ok=True)
    setup=(args.setup.resolve() if args.setup else output_dir/SETUP)
    if not setup.is_file(): raise SystemExit(f'missing setup: {setup.name}')
    if ROOT not in setup.parents: raise SystemExit('setup must be inside this workspace')
    bundle_files=clean_files('bundle')
    bundle_manifest={p.relative_to(ROOT).as_posix():sha(p) for p in bundle_files}
    write_text_if_changed(ROOT/'bundle-manifest.json',json.dumps(bundle_manifest,indent=2)+'\n')
    roots=('assets','bundle','docs','installer','reference-tools','source','tests')
    package_files=[setup]+[p for d in roots for p in clean_files(d)]
    top=('VERSION','README.md',f'RELEASE_NOTES_v{VERSION}.md','CHANGELOG.md','CREDITS.md','KNOWN_LIMITATIONS.md','BASE_E_LICENCAS.md','LICENSE','TOTK-0.5.2-LICENSE.txt','XC3-0.2.20-LICENSE.txt','NXNative-LICENSE.txt','TOTK-THIRD-PARTY-NOTICES.md','bundle-manifest.json','run_game.py','preflight.py','recomplauncher.json','XRabbids-RecompLauncher.cmd')
    package_files += [ROOT/n for n in top if (ROOT/n).is_file()]
    source_dirs=('assets','docs','installer','reference-tools','source','tests')
    source_files=[p for d in source_dirs for p in clean_files(d)]
    source_files += [ROOT/n for n in ('VERSION','README.md',f'RELEASE_NOTES_v{VERSION}.md','CHANGELOG.md','CREDITS.md','KNOWN_LIMITATIONS.md','TOTK-0.5.2-LICENSE.txt','XC3-0.2.20-LICENSE.txt','NXNative-LICENSE.txt','TOTK-THIRD-PARTY-NOTICES.md','BASE_E_LICENCAS.md','LICENSE','bundle-manifest.json','make_release_xr.py','run_game.py','preflight.py','recomplauncher.json','XRabbids-RecompLauncher.cmd') if (ROOT/n).is_file()]
    issues=audit_files(package_files+source_files)
    if issues: raise SystemExit('\n'.join(issues))
    release=json.dumps({'format':1,'product':'XRabbids','release_version':VERSION,
      'release_status':'prepared-for-manual-publication','release_base':previous_version(),
      'validation_basis':args.validation_basis,
      'release_scope':['4K non-playable story-scene color correction',
                       'improved gameplay performance in tested areas',
                       'native Snowdrop resolution through 4K and guest scene size in performance overlay',
                       'experimental Linux x86-64 distribution; CI checked, maintainer gameplay untested'],
      'project_license':'MIT',
      'project_license_scope':'original XRabbids contributions only when no other rights holder or license is identified; no rights to the game or third-party material',
      'game':'Mario + Rabbids Kingdom Battle','original_game_version':GAME,'platform':'Windows x86-64',
      'setup_executable':SETUP,'setup_sha256':sha(setup),'graphics_defaults':{'TOTK_XR_VOLUME_CPU_DELTA':'1','TOTK_VK_NO_HOST_IMPORT':'1'},
      'setup_in_package':True,'setup_in_windows_x64':False,
      'controller_prompts':{'xbox':'generated locally during Prepare from the user-provided game assets',
                            'playstation':'generated locally during Prepare from the user-provided game assets',
                            'physical_layout_independent':True},
      'icon_extraction':'best-effort; failure keeps a valid local/project XRabbids fallback and installation continues',
      'recomplauncher':{'distribution':'Windows x86-64 only','game_id':'010067300059A000',
                        'update_id':'010067300059A800','independent_optional_dlc_slots':4,
                        'windows_zip_manifest_at_root':True,'linux_package_available_via_recomplauncher':False},
      'linux_distribution':({'channel':'GitHub release assets only','tested_on_linux':False,
                             'tested_on_steamos_or_steam_deck':False,
                             'artifacts':[p.name for p in linux_paths],
                             'checksums_file':f'SHA256SUMS-Release-v{VERSION}-Linux.txt'}
                            if linux_paths else {'channel':'not included in this generator run'}),
      'public_game_art_included':False},indent=2)+'\n'
    write_text_if_changed(ROOT/'release-manifest.json',release)
    package_files.append(ROOT/'release-manifest.json')
    source_files.append(ROOT/'release-manifest.json')
    package_path=output_dir/PACKAGE;windows_path=output_dir/WINDOWS;source_path=output_dir/SOURCE
    zip_tree(package_path,package_files,'package',{setup:SETUP})
    zip_tree(windows_path,[p for p in package_files if p != setup])
    zip_tree(source_path,source_files,'source')
    sums_path=output_dir/f'SHA256SUMS-Release-v{VERSION}.txt'
    archive_paths=(package_path,source_path,windows_path,*linux_paths)
    sums=''.join(f'{sha(p)}  {p.name}\n' for p in archive_paths)
    write_text_if_changed(sums_path,sums)
    for line,p in zip(sums.splitlines(),archive_paths):
        expected=line.split()[0]
        if sha(p)!=expected: raise SystemExit(f'SHA-256 verification failed: {p.name}')
    print(json.dumps({p.name:{'bytes':p.stat().st_size,'sha256':sha(p)} for p in (*archive_paths,sums_path)},indent=2))
if __name__=='__main__': main()
