from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'source/totk-pc-recomp-0.5.1/runtime/frame_rate.c'


def c_function(text, name):
    match = re.search(r'\b' + re.escape(name) + r'\s*\([^;{}]*\)\s*\{', text)
    if not match:
        raise AssertionError(f'C function not found: {name}')
    start = text.rfind('\n', 0, match.start()) + 1
    brace = text.index('{', match.start())
    depth = 0
    for end in range(brace, len(text)):
        if text[end] == '{':
            depth += 1
        elif text[end] == '}':
            depth -= 1
            if depth == 0:
                return text[start:end+1]
    raise AssertionError(f'unclosed C function: {name}')


class FpsGuestPatchTest(unittest.TestCase):
    def test_30_60_changes_switch_the_guest_patch_both_directions(self):
        source = SOURCE.read_text(encoding='utf-8')
        code = c_function(source, 'limit_parse') + '\n' + c_function(source, 'frame_limit_live')
        harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define LIMIT_MIN_HZ 30
#define LIMIT_MAX_HZ 240
static int fps60_set=-2, limit_read=0, limit_hz=-1;
static unsigned limit_seen=0, version=1;
static int patch_enabled=-1, switch_calls=0;
static const char *setting="30", *old_setting="";
static void *step_word=0;
static unsigned cfg_version(void){ return version; }
static const char *cfg_get(const char *key){ return !strcmp(key,"TOTK_FPS_LIMIT")?setting:old_setting; }
static void rt_log(const char *format,...){ (void)format; }
static int rt_patch_set(const char *name){ assert(!strcmp(name,"fps60")); return 7; }
static void rt_patch_switch(int id,int enabled){ assert(id==7);patch_enabled=enabled;switch_calls++; }
static double gfx_window_refresh_hz(void){ return 60.0; }
'''+code+r'''
int main(void){
 frame_limit_live(); assert(patch_enabled==0 && switch_calls==1 && limit_hz==30);
 setting="60"; version++; frame_limit_live();
 assert(patch_enabled==1 && switch_calls==2 && limit_hz==60);
 setting="30"; version++; frame_limit_live();
 assert(patch_enabled==0 && switch_calls==3 && limit_hz==30);
 frame_limit_live(); assert(switch_calls==3);
 return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            cfile=Path(tmp)/'fps_guest_patch.c'; exe=Path(tmp)/'fps_guest_patch.exe'
            cfile.write_text(harness,encoding='utf-8')
            compiler=ROOT/'bundle/llvm/bin/clang.exe'
            subprocess.run([str(compiler),str(cfile),'-o',str(exe)],check=True,capture_output=True)
            subprocess.run([str(exe)],check=True,capture_output=True)


if __name__ == '__main__':
    unittest.main()
