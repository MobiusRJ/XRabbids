from __future__ import annotations
import hashlib, json, os, pathlib, re, zipfile
ROOT=pathlib.Path(__file__).resolve().parent
VERSION=(ROOT/'VERSION').read_text(encoding='utf-8-sig').strip()
GAME='1.9.589692'
SETUP=f'XRabbids-{VERSION}-Setup.exe'
PACKAGE=f'XRabbids-{VERSION}-Package.zip'
SOURCE=f'XRabbids-{VERSION}-Source.zip'
REPORT=f'XRabbids-{VERSION}-Results.zip'
DENY_PARTS={'work','private-build','diagnostics','cache','build-cache','.git','__pycache__','generated_guest','user-assets'}
DENY_SUFFIXES={'.pyc','.o','.obj','.pdb','.map','.log','.rdc','.dmp','.nsp','.nsz','.xci','.xcz','.nca','.ncz','.keys','.spv'}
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
def zip_tree(path, files, folder):
    tmp=path.with_suffix(path.suffix+'.partial')
    with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as z:
        prefix=f'XRabbids-{VERSION}/'
        for p in files: z.write(p,prefix+p.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(tmp) as z:
        bad=z.testzip()
        if bad: raise SystemExit('corrupt archive entry: '+bad)
    tmp.replace(path)
def main():
    setup=ROOT/SETUP
    if not setup.is_file(): raise SystemExit(f'missing setup: {setup.name}')
    bundle_files=clean_files('bundle')
    bundle_manifest={p.relative_to(ROOT).as_posix():sha(p) for p in bundle_files}
    write_text_if_changed(ROOT/'bundle-manifest.json',json.dumps(bundle_manifest,indent=2)+'\n')
    roots=('assets','bundle','docs','installer','reference-tools','source','tests')
    package_files=[setup]+[p for d in roots for p in clean_files(d)]
    top=('VERSION','README.md','CHANGELOG.md','CREDITS.md','KNOWN_LIMITATIONS.md','BASE_E_LICENCAS.md','LICENSE','TOTK-0.5.2-LICENSE.txt','XC3-0.2.20-LICENSE.txt','NXNative-LICENSE.txt','TOTK-THIRD-PARTY-NOTICES.md','bundle-manifest.json','run_game.py','preflight.py')
    package_files += [ROOT/n for n in top if (ROOT/n).is_file()]
    source_dirs=('assets','docs','installer','reference-tools','source','tests')
    source_files=[p for d in source_dirs for p in clean_files(d)]
    source_files += [ROOT/n for n in ('VERSION','README.md','CHANGELOG.md','CREDITS.md','KNOWN_LIMITATIONS.md','TOTK-0.5.2-LICENSE.txt','XC3-0.2.20-LICENSE.txt','NXNative-LICENSE.txt','TOTK-THIRD-PARTY-NOTICES.md','BASE_E_LICENCAS.md','LICENSE','bundle-manifest.json','make_release_xr.py','run_game.py','preflight.py') if (ROOT/n).is_file()]
    issues=audit_files(package_files+source_files)
    if issues: raise SystemExit('\n'.join(issues))
    release=json.dumps({'format':1,'product':'XRabbids','release_version':VERSION,
      'release_status':'release','release_base':'0.1.0-beta.2',
      'user_validated_on_base':['setup','NSP import','icons','30/60 FPS selector'],
      'project_license':'MIT',
      'project_license_scope':'original XRabbids contributions only when no other rights holder or license is identified; no rights to the game or third-party material',
      'game':'Mario + Rabbids Kingdom Battle','original_game_version':GAME,'platform':'Windows x86-64',
      'setup_executable':SETUP,'setup_sha256':sha(setup),'graphics_defaults':{'TOTK_XR_VOLUME_CPU_DELTA':'1','TOTK_VK_NO_HOST_IMPORT':'1'},
      'custom_controller_glyphs':'deferred; original Nintendo glyphs only','public_game_art_included':False},indent=2)+'\n'
    write_text_if_changed(ROOT/'release-manifest.json',release)
    package_files.append(ROOT/'release-manifest.json')
    source_files.append(ROOT/'release-manifest.json')
    zip_tree(ROOT/PACKAGE,package_files,'package')
    zip_tree(ROOT/SOURCE,source_files,'source')
    report_files=[ROOT/n for n in ('README.md','CHANGELOG.md','CREDITS.md','KNOWN_LIMITATIONS.md','CONTINUITY_REPORT.md','release-manifest.json','VERSION')]
    zip_tree(ROOT/REPORT,report_files,'results')
    print(json.dumps({n:{'bytes':(ROOT/n).stat().st_size,'sha256':sha(ROOT/n)} for n in (SETUP,PACKAGE,SOURCE,REPORT)},indent=2))
if __name__=='__main__': main()
