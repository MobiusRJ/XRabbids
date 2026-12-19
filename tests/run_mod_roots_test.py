"""Run the unmodified mod-root resolver with synthetic directory results."""
import re
import subprocess
from pathlib import Path

root=Path(__file__).resolve().parents[1]
source=(root/'source/totk-pc-recomp-0.5.1/runtime/mods.c').read_text(encoding='utf-8')
start=source.index('static void find_root(')
end=source.index('\nstatic int ends_with_ci',start)
body=source[start:end]
if not re.search(r'#ifdef MORIA_KINGDOM_BATTLE\s+#define TITLE "010067300059A000"',source):
    raise ValueError('Unexpected Kingdom Battle title identifier')
out=root/'build-tools/mod-roots-test';out.mkdir(parents=True,exist_ok=True)
(out/'mod_root_subject.inc').write_text(body,encoding='utf-8')
exe=out/'test.exe';cc=root/'bundle/llvm/bin/x86_64-w64-mingw32-clang.exe'
subprocess.run([str(cc),'-std=c11','-Wall','-Wextra','-I',str(out),str(root/'tests/mod_roots_test.c'),'-o',str(exe)],check=True)
subprocess.run([str(exe)],check=True)
