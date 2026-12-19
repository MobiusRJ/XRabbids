"""Compile unmodified arbitration functions extracted from the real RomFS reader."""
import re
import subprocess
from pathlib import Path

root=Path(__file__).resolve().parents[1]
runtime=root/'source/totk-pc-recomp-0.5.1/runtime'
source=(runtime/'romfs.c').read_text(encoding='utf-8')
out=root/'build-tools/romfs-overlay-test'
out.mkdir(parents=True,exist_ok=True)

def function(name, public=False):
    prefix=r'uint32_t\s+' if public else r'static\s+'
    match=re.search(r'^'+prefix+r'[^\n]*\b'+re.escape(name)+r'\([^\n]*\)\s*\{',source,re.M)
    if not match:raise ValueError('Runtime function not found: '+name)
    start=match.start(); i=match.end(); depth=1
    while depth and i<len(source):
        if source[i]=='{':depth+=1
        elif source[i]=='}':depth-=1
        i+=1
    if depth:raise ValueError('Unbalanced runtime function: '+name)
    return source[start:i]

def typedef(name):
    pattern=r'typedef struct \{[^\n]*\}\s*'+name+r'\s*;'
    match=re.search(pattern,source)
    if not match:raise ValueError('Runtime structure not found: '+name)
    return match.group()

header='''#include <inttypes.h>
#define ADDED UINT64_MAX
#define READ_CHUNK (64u << 20)
#include "fs.h"
#include "audio_cat.h"
typedef struct { const char *bytes; } PlatFile;
static PlatFile *image;
static const uint8_t *image_map;
static uint8_t handle_audio_cat[16];
static int handle_source(uint64_t, PlatFile **, uint64_t *, uint64_t *);
static int64_t read_at(PlatFile *, void *, uint32_t, uint64_t);
void rt_log(const char *, ...);
void rt_fatal(const char *, ...);
'''+typedef('Identity')+'\n'+typedef('Overlay')+'''
static uint64_t file_count;
static Overlay *overlays;
static size_t noverlay, overlay_cap;
static char **added;
static size_t nadded;
'''
for name in ('need','overlay_slot','overlay_push','contest_order','owner_name','overlay_contest','overlay_order','added_order','added_init'):
    header+='\n'+function(name)+'\n'
header+='\n'+function('romfs_read',public=True)+'\n'
(out/'romfs_overlay_subject.inc').write_text(header,encoding='utf-8')
exe=out/'test.exe'
cc=root/'bundle/llvm/bin/x86_64-w64-mingw32-clang.exe'
subprocess.run([str(cc),'-std=gnu11','-Wall','-Wextra','-I',str(runtime),'-I',str(out),
                str(root/'tests/romfs_overlay_test.c'),'-o',str(exe)],check=True)
subprocess.run([str(exe)],check=True)
