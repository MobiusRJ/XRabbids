/* Exercise the real RequestUpdate serializer/parser, with mixer and kernel mocked. */
#include "../source/totk-pc-recomp-0.5.1/runtime/audren.c"
#include <assert.h>
#include <setjmp.h>
static jmp_buf fail;
static int passes, rejects;
void rt_log(const char *fmt, ...) { if (!strcmp(fmt,"MORIA_AUDREN_REV4_UPDATE_PASS")) passes++; }
void ipc_backtrace(void) {}
void rt_fatal(const char *fmt, ...) { assert(!strcmp(fmt,"audren: %s")); rejects++; longjmp(fail,1); }
void plat_mutex_lock(PlatMutex *m) {(void)m;}
void plat_mutex_unlock(PlatMutex *m) {(void)m;}
void audio_mixer_update_effects(AudioRenderer *r) {(void)r;}
void audio_mixer_update_routing(AudioRenderer *r,const uint8_t *s,uint32_t sb,const uint8_t *m,uint32_t mb,int mc) {(void)r;(void)s;(void)sb;(void)m;assert(mb==2352&&mc==1);}
void audio_mixer_effect_result(AudioRenderer *r,int id,void *o,unsigned size) {(void)r;(void)id;(void)o;(void)size;abort();}
uint32_t audio_mixer_sink_written(AudioRenderer *r,int id) {(void)r;(void)id;return 0;}
static void voice_table_alias_test(void) {
    AudioRenderer renderer={0};
    ServerVoice voices[2]={0};
    renderer.param.voice_count=2; renderer.voices=voices;
    AudrenVoiceIn active={0};
    active.id=0; active.is_new=1; active.in_use=1; active.play_state=PLAY_STARTED;
    active.sample_format=FMT_PCM16; active.sample_rate=48000; active.channel_count=2; active.volume=1.0f;
    for (unsigned i=0;i<4;i++) active.wave_buffers[i].sent=1;
    active.wave_buffers[0]=(AudrenWaveBuffer){.address=0x1000,.size=9600,.start=0,.end=2400};
    update_voice_entry(&renderer,0,&active);
    assert(voices[0].in.in_use && voices[0].pending[0] && !voices[0].valid[0]);
    voices[0].played=2400; voices[0].consumed=3;
    voices[0].pending[1]=1; voices[0].valid[0]=1; voices[0].valid[2]=1;

    AudrenVoiceIn zero_inactive={0}; /* REV4 zeroed row: its ID aliases active voice 0. */
    update_voice_entry(&renderer,1,&zero_inactive);
    assert(voices[0].in.in_use && voices[0].played==2400 && voices[0].consumed==3);
    assert(voices[0].pending[0] && voices[0].pending[1] && voices[0].valid[0] && voices[0].valid[2]);
    assert(!voices[1].in.in_use);

    update_voice_entry(&renderer,0,&zero_inactive); /* legitimate deactivation */
    assert(!voices[0].in.in_use && voices[0].played==2400 && voices[0].consumed==3);
    AudrenVoiceOut inactive=voice_status(&voices[0]);
    assert(!inactive.played_samples && !inactive.wave_buffers_consumed);

    active.is_new=0;
    update_voice_entry(&renderer,0,&active); /* reactivation discards stale state */
    assert(voices[0].in.in_use && !voices[0].played && !voices[0].consumed);
    assert(!voices[0].pending[0] && !voices[0].pending[1] && !voices[0].valid[0] && !voices[0].valid[2]);
    voices[0].played=500;
    update_voice_entry(&renderer,1,&active); /* duplicate ID is still a separate physical row */
    assert(voices[0].played==500 && voices[1].in.in_use);
}
int main(void) {
    AudioRenderer r={0}; r.param.voice_count=32;r.param.sink_count=1;
    r.voices=calloc(32,sizeof *r.voices);r.pools=calloc(128,sizeof *r.pools);
    r.channels=calloc(192,sizeof *r.channels);r.sinks=calloc(1,sizeof *r.sinks);
    uint8_t *in=calloc(1,22224), *out=malloc(2866);assert(in&&out&&r.voices&&r.pools&&r.channels&&r.sinks);
    voice_table_alias_test();
    AudrenHeader h={.revision=AUDREN_REV(4),.behavior=16,.memory_pools=4096,.voices=11776,.voice_resources=3584,.mixes=2352,.sinks=320,.performance=16,.total=22224};
    memcpy(in,&h,sizeof h);
    AudrenPoolIn *pool=(void*)(in+64+16);pool[0].state=POOL_REQUEST_ATTACH;
    AudrenChannelIn *ch=(void*)(in+64+16+4096);for(int i=0;i<32;i++)ch[i].id=i;
    AudrenVoiceIn *v=(void*)(in+64+16+4096+3584);for(int i=0;i<32;i++)v[i].id=i;
    memset(out,0xa5,2866);request_update(&r,in,22224,out+1,2848,0);
    AudrenHeader got;memcpy(&got,out+1,sizeof got);
    assert(got.total==2848&&got.render_info==0&&got.performance==16&&got.behavior==176&&got.memory_pools==2048&&got.voices==512&&got.sinks==32);
    AudrenPoolOut po;memcpy(&po,out+1+64,sizeof po);assert(po.state==POOL_ATTACHED);
    assert(out[0]==0xa5&&out[2849]==0xa5&&passes==1);
    request_update(&r,in,22224,out+1,2848,0);assert(passes==1);
    memset(out,0xa5,2866);if(!setjmp(fail)){request_update(&r,in,22224,out+1,2847,0);abort();}assert(out[1]==0xa5);
    h.revision=AUDREN_REV(5);memcpy(in,&h,sizeof h);r.elapsed_frames=123;
    if(!setjmp(fail)){request_update(&r,in,22224,out+1,2848,0);abort();}
    memset(out,0xa5,2866);request_update(&r,in,22224,out+1,2864,0);memcpy(&got,out+1,sizeof got);
    uint64_t elapsed;memcpy(&elapsed,out+1+2848,8);assert(got.total==2864&&got.render_info==16&&elapsed==123&&out[0]==0xa5&&out[2865]==0xa5&&rejects==2);
    free(in);free(out);free(r.voices);free(r.pools);free(r.channels);free(r.sinks);puts("PASS: REV4 2848 bytes, REV5 2864 bytes, pool status, guards, two short buffers rejected");
}

