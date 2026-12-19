import os, pathlib, shutil
ROOT=pathlib.Path(__file__).resolve().parent
def candidates(raw):
    names=['x86_64-w64-mingw32-clang.exe','clang.exe'] if os.name=='nt' else ['clang']
    if raw:
        p=pathlib.Path(os.path.expandvars(raw.strip().strip('"'))).expanduser()
        if p.is_dir():
            for sub in ('bin',''):
                for n in names: yield p/sub/n
        else: yield pathlib.Path(shutil.which(str(p)) or p)
        return
    for n in names:
        p=shutil.which(n)
        if p: yield pathlib.Path(p)
    if os.name=='nt':
        for base in (ROOT, ROOT.parent, pathlib.Path.home()/'Downloads',pathlib.Path('C:/')):
            for folder in sorted(base.glob('llvm-mingw*')):
                for n in names: yield folder/'bin'/n
        for n in names: yield pathlib.Path('C:/msys64/ucrt64/bin')/n

