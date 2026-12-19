"""Build and execute the controller mapping test, independent of XRabbids."""
import subprocess
from pathlib import Path

root=Path(__file__).resolve().parents[1]
runtime=root/'source/totk-pc-recomp-0.5.1/runtime'
out=root/'build-tools/input-layout-test.exe'
out.parent.mkdir(parents=True,exist_ok=True)
cc=root/'bundle/llvm/bin/x86_64-w64-mingw32-clang.exe'
subprocess.run([str(cc),'-std=c11','-Wall','-Wextra','-I',str(runtime),
                str(runtime/'input_map.c'),str(root/'tests/input_layout_test.c'),'-lm','-o',str(out)],check=True)
subprocess.run([str(out)],check=True)
