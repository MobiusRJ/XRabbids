from pathlib import Path
import subprocess, tempfile
root=Path(__file__).resolve().parents[1]
src=root/'source/totk-pc-recomp-0.5.1/runtime/audren.c'
rt=src.parent
cc=root/'bundle/llvm/bin/clang.exe'
source=src.read_text(encoding='utf-8')
def function(name):
    marker='static '+('AudrenVoiceOut ' if name=='voice_status' else 'void ' if name=='voice_reset' else 'void ')+name+'('
    start=source.index(marker)
    brace=source.index('{',start); depth=0
    for end in range(brace,len(source)):
        if source[end]=='{': depth+=1
        elif source[end]=='}':
            depth-=1
            if depth==0:return source[start:end+1]
    raise RuntimeError(name+' body not closed')
harness=r'''#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <stdlib.h>
#include <assert.h>
#include "audren.h"
static void need(int ok,const char *what){(void)what;if(!ok)abort();}
'''+ '\n'.join(function(n) for n in ('voice_reset','update_voice','update_voice_entry','voice_status')) + r'''
int main(void){
 AudioRenderer r={0}; ServerVoice slots[2]={0}; r.param.voice_count=2; r.voices=slots;
 AudrenVoiceIn active={0}; active.id=0; active.is_new=1; active.in_use=1; active.play_state=PLAY_STARTED;
 active.sample_format=FMT_PCM16; active.sample_rate=48000; active.channel_count=2; active.volume=1.f;
 active.wave_buffers[0]=(AudrenWaveBuffer){.address=0x1000,.size=9600,.start=0,.end=2400};
 update_voice_entry(&r,0,&active); assert(slots[0].in.in_use&&slots[0].pending[0]);
 slots[0].played=2400; slots[0].consumed=3; slots[0].pending[1]=1; slots[0].valid[0]=1;
 AudrenVoiceIn zero={0}; update_voice_entry(&r,1,&zero);
 assert(slots[0].in.in_use&&slots[0].played==2400&&slots[0].consumed==3);
 assert(slots[0].pending[0]&&slots[0].pending[1]&&slots[0].valid[0]&&!slots[1].in.in_use);
 update_voice_entry(&r,0,&zero); assert(!slots[0].in.in_use);
 AudrenVoiceOut out=voice_status(&slots[0]); assert(!out.played_samples&&!out.wave_buffers_consumed);
 active.is_new=0; update_voice_entry(&r,0,&active);
 assert(slots[0].in.in_use&&!slots[0].played&&!slots[0].consumed&&!slots[0].valid[0]);
 puts("PASS: zeroed inactive REV4 row preserves active voice; legitimate deactivate/reactivate works"); return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='xr-audren-test-') as td:
    c=Path(td)/'test.c'; exe=Path(td)/'test.exe'; c.write_text(harness,encoding='utf-8')
    subprocess.run([str(cc),'-std=c11','-I',str(rt),str(c),'-o',str(exe)],check=True,cwd=root)
    subprocess.run([str(exe)],check=True,cwd=root)
