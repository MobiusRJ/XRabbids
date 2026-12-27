/* Kingdom Battle SDK 4.4 AudioOut HLE. Design derived from xc2-recomp 0.1.14
 * runtime/ov_audio_out.c (MIT, Copyright (c) 2026 Valiantsin Dzerakh;
 * see LICENSE-XC2.txt at the workspace root). PCM stream, FIFO release and
 * timed no-device mode. Polling worker avoids SDL callback lock inversion.
 * Not an implementation of the separate audren:u renderer protocol. */
#ifdef MORIA_KINGDOM_BATTLE
#include <SDL3/SDL.h>
#include <limits.h>
#include <math.h>
#include "host.h"
#include "cfg.h"
#include "platform/platform.h"
#define OUT_MAX 8
#define QUEUE_MAX 64
#define DEVICE_NAME "AudioTvOutput"
enum { STARTED=0, STOPPED=1 };
typedef struct {uint64_t guest, end;} AudioQueued;
typedef struct {
    uint64_t guest,event,appended,played,clock_ns,frac;
    uint32_t rate,channels,state;
    SDL_AudioStream *stream;
    float stream_gain;
    int stream_gain_valid;
    AudioQueued q[QUEUE_MAX];
    unsigned nq;
    int notified;
    uint64_t trace_appends,trace_rejects,trace_releases;
} AudioOut;
static AudioOut outs[OUT_MAX];
static PlatMutex lock=PLAT_MUTEX_INIT;
static int worker_started,sdl_ready=-1;
static float device_gain=1.0f;
/* Diagnostic only: uses the existing TOTK_TRACE=audio flag. */
static int trace_audioout(void){return (rt_trace & RT_TRACE_AUDIO)!=0;}
static int trace_sample(uint64_t n){return n<=8 || n%100==0;}

/* Shared with the inherited IAudioDevice mixer (no public header changes). */
extern void moria_audio_mixer_device_gain(float gain);
static float master_gain(void) {
    double pct=cfg_double("TOTK_VOLUME");
    return (float)((pct<0?0:pct>300?300:pct)*3.0/100.0);
}
static double master_setting(void) { double pct=cfg_double("TOTK_VOLUME");return pct<0?0:pct>300?300:pct; }
static void sync_stream_gain(AudioOut *o) {
    if(!o->stream)return;
    float gain=device_gain*master_gain();
    if(!o->stream_gain_valid||o->stream_gain!=gain){
        if(!SDL_SetAudioStreamGain(o->stream,gain))rt_fatal("moria audout: SDL gain failed: %s",SDL_GetError());
        o->stream_gain=gain;o->stream_gain_valid=1;
    }
}
static AudioOut *find(uint64_t guest) {
    for(unsigned i=0;i<OUT_MAX;i++)if(outs[i].guest==guest)return &outs[i];
    return NULL;
}
static AudioOut *need(Cpu *c) {
    AudioOut *o=arg_x(c,0)?find(arg_x(c,0)):NULL;
    if(!o)rt_fatal("moria audout: unknown AudioOut %#llx",(unsigned long long)arg_x(c,0));
    return o;
}
static void refresh(AudioOut *o,uint64_t now) {
    if(o->state!=STARTED)return;
    if(o->stream) {
        int q=SDL_GetAudioStreamQueued(o->stream);
        if(q<0)rt_fatal("moria audout: SDL queue query failed: %s",SDL_GetError());
        if((uint64_t)q<=o->appended && o->appended-(uint64_t)q>o->played)o->played=o->appended-(uint64_t)q;
    }else{
        uint64_t ns=now>=o->clock_ns?now-o->clock_ns:0;
        /* The queue is bounded; if a long sleep elapsed, all queued data has drained. */
        if(ns>3600000000000ull)ns=3600000000000ull;
        uint64_t units=ns*o->rate+o->frac,frames=units/1000000000ull;
        o->frac=units%1000000000ull;
        uint64_t bytes=frames*2*o->channels,left=o->appended-o->played;
        o->played+=bytes<left?bytes:left;
        if(o->played==o->appended)o->frac=0;
    }
    o->clock_ns=now;
}
static unsigned collect_events(uint64_t *events) {
    unsigned n=0;plat_mutex_lock(&lock);
    uint64_t now=plat_now_ns();
    for(unsigned i=0;i<OUT_MAX;i++){
        AudioOut *o=&outs[i];if(!o->guest)continue;refresh(o,now);
        if(o->event&&o->nq&&!o->notified&&o->played>=o->q[0].end){o->notified=1;events[n++]=o->event;}
    }
    plat_mutex_unlock(&lock);return n;
}
static void event_worker(void *arg) {
    (void)arg;
    for(;;){uint64_t events[OUT_MAX];unsigned n=collect_events(events);
        for(unsigned i=0;i<n;i++)kern_signal_system_event(events[i]);
        plat_sleep_ms(4);
    }
}
static void open_default_event(Cpu *c) {
    uint64_t guest=arg_x(c,0),event=arg_x(c,1),param=arg_x(c,2);
    if(!guest||!event||!param||!mem_guest_readable(param,8))rt_fatal("moria audout: invalid open arguments");
    /* InitializeAudioOutParameter in SDK 4.4 writes rate=0 and channels=0, tag=0xCAFE. */
    int32_t rate=(int32_t)LD32(param);uint16_t channels=LD16(param+4),tag=LD16(param+6);
    if(!rate)rate=48000;if(!channels)channels=2;
    if((rate!=48000&&rate!=32000)||(channels!=1&&channels!=2&&channels!=6)||tag!=0xcafe)
        rt_fatal("moria audout: unsupported parameter rate=%d channels=%u tag=%#x",rate,channels,tag);
    kern_bind_system_event(c,event,1);
    plat_mutex_lock(&lock);
    if(find(guest))rt_fatal("moria audout: duplicate open");
    AudioOut *o=find(0);if(!o)rt_fatal("moria audout: too many open streams");
    *o=(AudioOut){.guest=guest,.event=event,.rate=(uint32_t)rate,.channels=channels,.state=STOPPED};
    if(sdl_ready<0){const char *mode=cfg_get("TOTK_AUDIO");sdl_ready=((mode&&!strcmp(mode,"none"))||cfg_get("TOTK_AUDIO_OFF"))?0:(SDL_InitSubSystem(SDL_INIT_AUDIO)?1:0);}
    if(sdl_ready){SDL_AudioSpec spec={.format=SDL_AUDIO_S16LE,.channels=channels,.freq=rate};
        o->stream=SDL_OpenAudioDeviceStream(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK,&spec,NULL,NULL);
        sync_stream_gain(o);
    }
    int real=o->stream!=NULL;
    if(!worker_started){if(!plat_thread_spawn(event_worker,NULL,"moria-audout",0))rt_fatal("moria audout: cannot start event worker");worker_started=1;}
    if(trace_audioout())rt_log("XR_AUDOUT open guest=%#llx game_gain=%.3f menu_pct=%.1f master=%.3f effective=%.3f configured_device=%s (AudioOut uses default)",(unsigned long long)guest,(double)device_gain,master_setting(),(double)master_gain(),(double)(device_gain*master_gain()),cfg_get("TOTK_AUDIO_DEVICE")?cfg_get("TOTK_AUDIO_DEVICE"):"default");
    plat_mutex_unlock(&lock);
    rt_log("moria: AudioOut opened %d Hz %u channels (%s)",rate,channels,real?"SDL3 device":"timed silent fallback");
    rt_log("MORIA_AUDIO_OUT_OPEN_PASS");ret_x(c,0);
}
static void close_out(Cpu *c){plat_mutex_lock(&lock);AudioOut *o=need(c);SDL_AudioStream *s=o->stream;if(trace_audioout())rt_log("XR_AUDOUT close guest=%#llx appended=%llu played=%llu calls=%llu rejected=%llu released=%llu",(unsigned long long)o->guest,(unsigned long long)o->appended,(unsigned long long)o->played,(unsigned long long)o->trace_appends,(unsigned long long)o->trace_rejects,(unsigned long long)o->trace_releases);memset(o,0,sizeof *o);plat_mutex_unlock(&lock);if(s)SDL_DestroyAudioStream(s);}
static void start_out(Cpu *c){plat_mutex_lock(&lock);AudioOut *o=need(c);if(o->state==STOPPED){if(o->stream&&!SDL_ResumeAudioStreamDevice(o->stream))rt_fatal("moria audout: SDL resume failed: %s",SDL_GetError());o->clock_ns=plat_now_ns();o->state=STARTED;}if(trace_audioout())rt_log("XR_AUDOUT start guest=%#llx nq=%u gain=%.3f",(unsigned long long)o->guest,o->nq,(double)device_gain);plat_mutex_unlock(&lock);ret_x(c,0);}
static void stop_out(Cpu *c){plat_mutex_lock(&lock);AudioOut *o=need(c);if(o->state==STARTED){if(o->stream&&!SDL_PauseAudioStreamDevice(o->stream))rt_fatal("moria audout: SDL pause failed: %s",SDL_GetError());refresh(o,plat_now_ns());o->state=STOPPED;}if(trace_audioout())rt_log("XR_AUDOUT stop guest=%#llx nq=%u",(unsigned long long)o->guest,o->nq);plat_mutex_unlock(&lock);}
static void append_out(Cpu *c){
    uint64_t buf=arg_x(c,1);if(!buf||!mem_guest_readable(buf,32))rt_fatal("moria audout: invalid buffer descriptor");
    /* Verified SDK SetAudioOutBufferInfo(out, data, capacity, size): STP x1,x2,[x0,#8]; STR x3,[x0,#24]. */
    uint64_t data=LD64(buf+8),cap=LD64(buf+16),size=LD64(buf+24);
    plat_mutex_lock(&lock);AudioOut *o=need(c);refresh(o,plat_now_ns());
    const char *why=NULL;
    if(!size)why="empty";
    else if(size>cap)why="size_gt_capacity";
    else if(size>INT_MAX)why="size_gt_INT_MAX";
    else if(size%(2*o->channels))why="channel_alignment";
    else if(!data||!mem_guest_readable(data,size))why="unreadable_pcm";
    else if(o->nq==QUEUE_MAX)why="queue_full";
    else if(UINT64_MAX-o->appended<size)why="counter_overflow";
    for(unsigned i=0;i<o->nq;i++)if(o->q[i].guest==buf&&!why)why="duplicate_buffer";
    if(!why&&o->stream){sync_stream_gain(o);if(!SDL_PutAudioStreamData(o->stream,(const void *)(uintptr_t)data,(int)size))why="SDL_PutAudioStreamData";}
    int ok=why==NULL;
    if(ok){o->appended+=size;o->q[o->nq++]=(AudioQueued){buf,o->appended};}
    if(trace_audioout()){
        uint64_t seq=++o->trace_appends;
        if(!ok){
            if(trace_sample(++o->trace_rejects))rt_log("XR_AUDOUT reject guest=%#llx seq=%llu reason=%s bytes=%llu cap=%llu channels=%u state=%u nq=%u",(unsigned long long)o->guest,(unsigned long long)seq,why,(unsigned long long)size,(unsigned long long)cap,o->channels,o->state,o->nq);
        }else if(trace_sample(seq)){
            unsigned peak[6]={0};
            const unsigned char *pcm=(const unsigned char *)(uintptr_t)data;
            /* Inspect at most 8192 complete frames of the accepted S16LE buffer. */
            uint64_t frames=size/(2*o->channels);if(frames>8192)frames=8192;
            for(uint64_t k=0;k<frames;k++)for(unsigned ch=0;ch<o->channels;ch++){
                uint64_t i=2*(k*o->channels+ch);
                int v=(int)pcm[i]+256*(int)pcm[i+1];if(v>=32768)v-=65536;
                unsigned a=(unsigned)(v<0?-v:v);if(a>peak[ch])peak[ch]=a;
            }
            rt_log("XR_AUDOUT append guest=%#llx seq=%llu bytes=%llu state=%u nq=%u game_gain=%.3f menu_pct=%.1f master=%.3f effective=%.3f peak=%u,%u,%u,%u,%u,%u inspected_frames=%llu appended=%llu played=%llu",(unsigned long long)o->guest,(unsigned long long)seq,(unsigned long long)size,o->state,o->nq,(double)device_gain,master_setting(),(double)master_gain(),(double)(device_gain*master_gain()),peak[0],peak[1],peak[2],peak[3],peak[4],peak[5],(unsigned long long)frames,(unsigned long long)o->appended,(unsigned long long)o->played);
        }
    }
    plat_mutex_unlock(&lock);ret_x(c,(uint64_t)ok);
}
static void released_out(Cpu *c){
    uint64_t buf=0;plat_mutex_lock(&lock);AudioOut *o=need(c);refresh(o,plat_now_ns());
    if(o->nq&&o->played>=o->q[0].end){buf=o->q[0].guest;memmove(o->q,o->q+1,(--o->nq)*sizeof *o->q);o->notified=0;if(trace_audioout()&&trace_sample(++o->trace_releases))rt_log("XR_AUDOUT release guest=%#llx count=%llu nq=%u played=%llu",(unsigned long long)o->guest,(unsigned long long)o->trace_releases,o->nq,(unsigned long long)o->played);}
    plat_mutex_unlock(&lock);ret_x(c,buf);
}
static void state_out(Cpu *c){plat_mutex_lock(&lock);uint32_t s=need(c)->state;plat_mutex_unlock(&lock);ret_x(c,s);}
static void channels_out(Cpu *c){plat_mutex_lock(&lock);uint32_t n=need(c)->channels;plat_mutex_unlock(&lock);ret_x(c,n);}
static void list_device(Cpu *c){int32_t n=(int32_t)arg_x(c,1);char *out=arg_p(c,0);if(n<=0){ret_x(c,0);return;}if(!out||!mem_guest_readable((uintptr_t)out,256))rt_fatal("moria audout: invalid device name buffer");memset(out,0,256);memcpy(out,DEVICE_NAME,sizeof DEVICE_NAME);ret_x(c,1);}
static void set_device_volume(Cpu *c){const char *name=arg_p(c,0);float v=arg_s(c,0);if(!name||!mem_guest_readable((uintptr_t)name,256)||strncmp(name,DEVICE_NAME,256)||!isfinite(v)||v<0)rt_fatal("moria audout: invalid device volume request");plat_mutex_lock(&lock);device_gain=v;if(trace_audioout())rt_log("XR_AUDOUT game_gain=%.3f master=%.3f effective=%.3f",(double)v,(double)master_gain(),(double)(v*master_gain()));for(unsigned i=0;i<OUT_MAX;i++)sync_stream_gain(&outs[i]);moria_audio_mixer_device_gain(v);plat_mutex_unlock(&lock);}
HOST_OVERRIDE("_ZN2nn5audio19OpenDefaultAudioOutEPNS0_8AudioOutEPNS_2os11SystemEventERKNS0_17AudioOutParameterE",open_default_event);
HOST_OVERRIDE("_ZN2nn5audio13CloseAudioOutEPNS0_8AudioOutE",close_out);
HOST_OVERRIDE("_ZN2nn5audio13StartAudioOutEPNS0_8AudioOutE",start_out);
HOST_OVERRIDE("_ZN2nn5audio12StopAudioOutEPNS0_8AudioOutE",stop_out);
HOST_OVERRIDE("_ZN2nn5audio20AppendAudioOutBufferEPNS0_8AudioOutEPNS0_14AudioOutBufferE",append_out);
HOST_OVERRIDE("_ZN2nn5audio25GetReleasedAudioOutBufferEPNS0_8AudioOutE",released_out);
HOST_OVERRIDE("_ZN2nn5audio16GetAudioOutStateEPKNS0_8AudioOutE",state_out);
HOST_OVERRIDE("_ZN2nn5audio23GetAudioOutChannelCountEPKNS0_8AudioOutE",channels_out);
HOST_OVERRIDE("_ZN2nn5audio19ListAudioDeviceNameEPNS0_15AudioDeviceNameEi",list_device);
HOST_OVERRIDE("_ZN2nn5audio26SetAudioDeviceOutputVolumeEPKNS0_15AudioDeviceNameEf",set_device_volume);
#endif
