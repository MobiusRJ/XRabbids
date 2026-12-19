from pathlib import Path
import os, subprocess, tempfile
ROOT=Path(__file__).resolve().parents[1]
src=(ROOT/'source/totk-pc-recomp-0.5.1/runtime/nvn_api_obj.c').read_text(encoding='utf8')
a=src.index('#ifdef MORIA_KINGDOM_BATTLE\nstatic int xr_experimental_interval')
b=src.index('// NVNboolean nvnWindowInitialize',a)
helpers=src[a:b]
a=src.index('#define VSYNC_HZ 60ull')
b=src.index('// MacNativeGames nvn_pace.h',a)
pacing=src[a:b]
harness=r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
#define MORIA_KINGDOM_BATTLE 1
typedef struct { int interval; } win_t;
static const char *limit="30", *experimental="1";
static const char *cfg_get(const char *name) { return !strcmp(name,"TOTK_FPS_LIMIT")?limit:experimental; }
static int frame_step_realtime(void) { return 0; }
static uint64_t frame_step_cap_ns(void) { return 0; }
'''+helpers+pacing+r'''
int main(void) {
 win_t w={1};
 assert(xr_present_interval(&w)==2);
 assert(present_period(&w)==33333333ull);
 limit="60";
 assert(xr_present_interval(&w)==1);
 assert(present_period(&w)==16666666ull);
 experimental="0"; w.interval=2;
 assert(xr_present_interval(&w)==2);
 assert(present_period(&w)==33333333ull);
 limit="30"; w.interval=3;
 assert(xr_present_interval(&w)==2 && present_period(&w)==33333333ull);
 return 0;
}
'''
with tempfile.TemporaryDirectory() as d:
 d=Path(d); c=d/'fps.c'; exe=d/'fps.exe'; c.write_text(harness,encoding='utf8')
 compiler=ROOT/'bundle/llvm/bin/clang.exe'
 subprocess.run([str(compiler),str(c),'-o',str(exe)],check=True)
 subprocess.run([str(exe)],check=True)
print('FPS presentation helper: 30/60 passed; simulation timestep code is not linked or modified.')
