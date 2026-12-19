#ifdef MORIA_KINGDOM_BATTLE
#include "moria_boot_bridge.h"
#include "platform/platform.h"
#include "../../core/boot_adapter.h"
#include "../../profiles/kingdom_battle_boot.h"
#include <stdio.h>
static MbBoot boot;
static uint64_t ready_addr, inits_addr;
static const RtLoaded *find_module(const char *name);
#ifdef MORIA_SDK_PROBE
/* 1/2/3: SDK regression; 4: first RomFS read; 5: continue to NVN lookup; 6: device and queue; 7: real Vulkan submission; 8: first completed game draw submission; 9: three accepted game swapchain presents; 10: 900 accepted presents, sampled readbacks. */
static int probe_mode;
static int live_main, first_read_logged;
static uint64_t read_count, read_bytes;
static uint64_t device_initialized;
static int bootstrap_resolved, queue_ready, vulkan_ready, submit_ready;
static uint64_t draw_fence, draw_count;
static int draw_ready;
static unsigned present_count;
static int xr_long_visual;
static int xr_gameplay;
static int xr_continue_after_3600;
static unsigned xr_capture_first, xr_capture_count;
/* Called only after successful byte transfer. Mode 4 retains the exact prior stop. */
void moria_probe_romfs_read(uint64_t done, uint64_t offset) {
    if (!done || !__atomic_load_n(&live_main,__ATOMIC_ACQUIRE)) return;
    __atomic_add_fetch(&read_bytes,done,__ATOMIC_RELAXED);
    uint64_t n=__atomic_add_fetch(&read_count,1,__ATOMIC_ACQ_REL);
    if (n==1) {
        rt_log("moria: first RomFS read after nnMain entry: %llu bytes at offset %llu",
               (unsigned long long)done,(unsigned long long)offset);
        rt_log("MORIA_FIRST_ROMFS_READ_PASS");
        __atomic_store_n(&first_read_logged,1,__ATOMIC_RELEASE);
        if (probe_mode==4) plat_exit(0);
    }
}
int moria_probe_nvn_active(void) {
    return (probe_mode>=5 && probe_mode<=10) && __atomic_load_n(&live_main,__ATOMIC_ACQUIRE);
}
void moria_probe_nvn_resolved(const char *name, uint64_t address) {
    if (!moria_probe_nvn_active()) return;
    uint64_t reads=__atomic_load_n(&read_count,__ATOMIC_ACQUIRE);
    rt_log("moria: NVN lookup %s -> %#llx; RomFS reads=%llu bytes=%llu",name,
           (unsigned long long)address,(unsigned long long)reads,
           (unsigned long long)__atomic_load_n(&read_bytes,__ATOMIC_RELAXED));
    if (address && __atomic_load_n(&first_read_logged,__ATOMIC_ACQUIRE)) {
        if (!__atomic_exchange_n(&bootstrap_resolved,1,__ATOMIC_ACQ_REL))
            rt_log("MORIA_NVN_BOOTSTRAP_RESOLVED");
        if (probe_mode==5) plat_exit(0); /* Prior regression. */
    }
}
int moria_probe_nvn_calls_active(void) {
    return probe_mode>=6 && moria_probe_nvn_active();
}
void moria_probe_nvn_device(uint64_t device) {
    if (!moria_probe_nvn_calls_active()) return;
    if (!device || !__atomic_load_n(&bootstrap_resolved,__ATOMIC_ACQUIRE))
        rt_fatal("moria: device initialized before valid NVN bootstrap");
    __atomic_store_n(&device_initialized,device,__ATOMIC_RELEASE);
    rt_log("MORIA_NVN_DEVICE_INIT_PASS");
}
void moria_probe_nvn_queue(uint64_t queue, uint64_t device) {
    if (!moria_probe_nvn_calls_active()) return;
    if (!queue || !device || device!=__atomic_load_n(&device_initialized,__ATOMIC_ACQUIRE))
        rt_fatal("moria: NVN queue without matching initialized device");
    rt_log("moria: NVN queue %#llx for device %#llx (%s backend)",
           (unsigned long long)queue,(unsigned long long)device,probe_mode>=7?"vulkan":"null");
    __atomic_store_n(&queue_ready,1,__ATOMIC_RELEASE);
    rt_log("MORIA_NVN_QUEUE_INIT_PASS");
    if (probe_mode==6) plat_exit(0); /* Preserve the approved null-backend checkpoint. */
}
int moria_probe_vulkan_active(void) {
    return probe_mode>=7 && moria_probe_nvn_active();
}
void moria_probe_vulkan_ready(void) {
    if (!moria_probe_vulkan_active()) return;
    if (!__atomic_exchange_n(&vulkan_ready,1,__ATOMIC_ACQ_REL))
        rt_log("MORIA_VULKAN_READY");
}
void moria_probe_vulkan_submit(int handles,int recorded,uint64_t fence,uint64_t completed) {
    if (!moria_probe_vulkan_active() || handles<=0 || !recorded) return;
    if (!__atomic_load_n(&queue_ready,__ATOMIC_ACQUIRE) || !__atomic_load_n(&vulkan_ready,__ATOMIC_ACQUIRE) || !fence || completed<fence)
        rt_fatal("moria: Vulkan submit checkpoint lacks initialized queue/device or completed fence");
    if (!__atomic_exchange_n(&submit_ready,1,__ATOMIC_ACQ_REL)) {
        rt_log("moria: Vulkan recorded submission handles=%d recorded=%d fence=%llu completed=%llu",handles,recorded,
               (unsigned long long)fence,(unsigned long long)completed);
        rt_log("MORIA_VULKAN_SUBMIT_PASS");
    }
    if (probe_mode==7) plat_exit(0); /* Preserve the approved transfer checkpoint. */
}
/* Called under the Vulkan submission lock before recording. The count belongs
   to this timeline value, including any split parts preceding the final signal. */
void moria_probe_draw_begin(uint64_t fence) {
    if (probe_mode<8 || !moria_probe_vulkan_active()) return;
    __atomic_store_n(&draw_count,0,__ATOMIC_RELAXED);
    __atomic_store_n(&draw_fence,fence,__ATOMIC_RELEASE);
}
void moria_probe_draw_recorded(uint64_t fence) {
    if (probe_mode<8 || !moria_probe_vulkan_active()) return;
    if (!fence || fence!=__atomic_load_n(&draw_fence,__ATOMIC_ACQUIRE))
        rt_fatal("moria: draw recorded outside its submission");
    __atomic_add_fetch(&draw_count,1,__ATOMIC_RELAXED);
}
uint64_t moria_probe_draw_count(uint64_t fence) {
    if (probe_mode<8 || !moria_probe_vulkan_active() || !fence ||
        fence!=__atomic_load_n(&draw_fence,__ATOMIC_ACQUIRE)) return 0;
    return __atomic_load_n(&draw_count,__ATOMIC_ACQUIRE);
}
int moria_probe_vulkan_wait_required(int recorded,uint64_t draws) {
    return moria_probe_vulkan_active() && ((draws && (probe_mode==8 || !__atomic_load_n(&draw_ready,__ATOMIC_ACQUIRE))) || (recorded>0 &&
           !__atomic_load_n(&submit_ready,__ATOMIC_ACQUIRE)));
}
void moria_probe_draw_submit(int handles,uint64_t draws,uint64_t fence,uint64_t completed) {
    if (probe_mode<8 || !moria_probe_vulkan_active() || !draws || __atomic_load_n(&draw_ready,__ATOMIC_ACQUIRE)) return;
    if (handles<=0 || !__atomic_load_n(&submit_ready,__ATOMIC_ACQUIRE) ||
        !__atomic_load_n(&queue_ready,__ATOMIC_ACQUIRE) || !__atomic_load_n(&vulkan_ready,__ATOMIC_ACQUIRE) ||
        !fence || completed<fence)
        rt_fatal("moria: draw submission lacks completed timeline or prior GPU checkpoint");
    if (__atomic_exchange_n(&draw_ready,1,__ATOMIC_ACQ_REL)) return;
    rt_log("moria: game draw submission handles=%d draw calls=%llu fence=%llu completed=%llu",handles,
           (unsigned long long)draws,(unsigned long long)fence,(unsigned long long)completed);
    rt_log("MORIA_VULKAN_DRAW_PASS");
    if (probe_mode==8) plat_exit(0); /* Preserve draw regression. */
}
int moria_probe_presentation_mode(void) { return !xr_gameplay && (probe_mode==9 || probe_mode==10); }
int moria_probe_present_active(void) {
    return moria_probe_presentation_mode() && moria_probe_vulkan_active() && __atomic_load_n(&draw_ready,__ATOMIC_ACQUIRE);
}
/* All calls from presentation are serialized by g_pl. Capture only a bounded set of accepted-frame ordinals. */
unsigned moria_probe_capture_next(void) {
    if (!moria_probe_present_active()) return 0;
    unsigned n=__atomic_load_n(&present_count,__ATOMIC_ACQUIRE)+1;
    if (probe_mode==9) return n;
    if (n >= xr_capture_first && n - xr_capture_first < xr_capture_count) return n;
    if (xr_long_visual && (n==1200 || n==1800 || n==2400 || n==3000 || n==3600)) return n;
    return n==1 || n==30 || n==120 || n==300 || n==600 || n==900 ? n : 0;
}
int moria_probe_extended_present(void) { return probe_mode==10 && !xr_gameplay; }
/* Only the real swapchain flip calls this, with an eligible game blit.
   Accepted means VK_SUCCESS (not OUT_OF_DATE, SUBOPTIMAL or a synthetic success). */
void moria_probe_present_result(int accepted, unsigned width, unsigned height, int readback) {
    if (!moria_probe_present_active() || !accepted || !width || !height) return;
    unsigned n=__atomic_add_fetch(&present_count,1,__ATOMIC_ACQ_REL);
    if (probe_mode==9 || n<=3 || n%30==0 || readback)
        rt_log("moria: accepted game present %u (%ux%u), readback=%d",n,width,height,readback);
    if (n==1) rt_log("MORIA_FIRST_PRESENT_ACCEPTED");
    if (n==3) {
        rt_log("MORIA_VULKAN_PRESENT_PASS");
        if (probe_mode==9) plat_exit(0);
    }
    if (probe_mode==10 && n==900) {
        rt_log("MORIA_EXTENDED_PRESENT_PASS");
        if (!xr_long_visual) plat_exit(0);
    }
    if (probe_mode==10 && xr_long_visual && n==3600) {
        rt_log("XR_LONG_VISUAL_PASS");
        if (!xr_continue_after_3600) plat_exit(0);
    }
}
int moria_probe_live_main(void) { return __atomic_load_n(&live_main,__ATOMIC_ACQUIRE); }
void moria_probe_select(int mode) {
    if (mode < 1 || mode > 10) rt_fatal("moria: invalid SDK probe mode");
    probe_mode=mode;
    char gameplay_flag[8];
    xr_gameplay = mode == 10 && plat_getenv("TOTK_XR_GAMEPLAY", gameplay_flag, sizeof gameplay_flag) == 1 &&
                  gameplay_flag[0] == '1';
    if (xr_gameplay) rt_log("XR_GAMEPLAY: continuous play with diagnostic captures disabled");
    char burst[32];
    char tail;
    unsigned first, count;
    if (mode == 10 && plat_getenv("TOTK_XR_CAPTURE_BURST", burst, sizeof burst) &&
        sscanf(burst, "%u:%u%c", &first, &count, &tail) == 2 &&
        first > 0 && first <= 3600 && count > 0 && count <= 48) {
        xr_capture_first = first;
        xr_capture_count = count;
        rt_log("moria: capture burst first=%u count=%u", first, count);
    } else {
        xr_capture_first = xr_capture_count = 0;
    }
    char xr_long_flag[8];
    xr_long_visual=mode==10 && plat_getenv("TOTK_XR_LONG_VISUAL",xr_long_flag,sizeof xr_long_flag)==1 && xr_long_flag[0]=='1';
    if (xr_long_visual) rt_log("XR_LONG_VISUAL_ENABLED: 3600 accepted presents");
    char xr_continue_flag[8];
    xr_continue_after_3600=xr_long_visual && plat_getenv("TOTK_XR_CONTINUE_AFTER_3600",xr_continue_flag,sizeof xr_continue_flag)==1 && xr_continue_flag[0]=='1';
    if (xr_continue_after_3600) rt_log("XR_LONG_VISUAL_CONTINUE: keeping the game open after 3600 accepted presents");
    __atomic_store_n(&draw_ready,0,__ATOMIC_RELAXED);
    __atomic_store_n(&present_count,0,__ATOMIC_RELAXED);
    __atomic_store_n(&submit_ready,0,__ATOMIC_RELAXED);
    __atomic_store_n(&draw_fence,0,__ATOMIC_RELAXED);
    __atomic_store_n(&draw_count,0,__ATOMIC_RELAXED);
    __atomic_store_n(&queue_ready,0,__ATOMIC_RELAXED);
    __atomic_store_n(&vulkan_ready,0,__ATOMIC_RELAXED);
    __atomic_store_n(&device_initialized,0,__ATOMIC_RELAXED);
    __atomic_store_n(&bootstrap_resolved,0,__ATOMIC_RELAXED);
    __atomic_store_n(&live_main,0,__ATOMIC_RELEASE);
    __atomic_store_n(&first_read_logged,0,__ATOMIC_RELAXED);
    __atomic_store_n(&read_count,0,__ATOMIC_RELAXED);
    __atomic_store_n(&read_bytes,0,__ATOMIC_RELAXED);
}
void moria_probe_before_main(Cpu *c) {
    const RtLoaded *sdk=find_module("sdk");
    if ((probe_mode!=3 && probe_mode!=4 && probe_mode!=5 && probe_mode!=6 && probe_mode!=7 && probe_mode!=8 && probe_mode!=9 && probe_mode!=10) || boot.state!=3 || boot.initialized!=3 || !sdk ||
        c->x[30]!=sdk->base+KB_START_OFFSET+0x4c)
        rt_fatal("moria: unexpected nnMain entry, mode=%d state=%u lr=%#llx",probe_mode,
                 (unsigned)boot.state,(unsigned long long)c->x[30]);
    for (size_t i=0;i<kb_boot_profile.module_count;i++) {
        const RtLoaded *m=find_module(kb_boot_profile.modules[i].name);
        if (!m || !mem_guest_readable(m->ctor_flag,4) || LD32(m->ctor_flag)!=2)
            rt_fatal("moria: final ctor state mismatch at nnMain");
    }
    rt_log("MORIA_NNMAIN_ENTRY_PASS");
    if (probe_mode==3) plat_exit(0);
    __atomic_store_n(&live_main,1,__ATOMIC_RELEASE);
    rt_log("MORIA_NNMAIN_BODY_ATTEMPT");
}
#endif
static const RtLoaded *find_module(const char *name) {
    for (int i=0;i<ldr_count();i++) {
        const RtLoaded *m=ldr_module(i);
        if (m && !m->plugin && !strcmp(m->name,name)) return m;
    }
    return NULL;
}
static int init_module(void *opaque, const char *name, uint64_t count) {
    Cpu *c=opaque;
    const RtLoaded *m=find_module(name);
    if (!m || !m->init || !m->ctor_flag || m->init_array_size != count*8 ||
        !rt_dispatch_lookup(m->init) || !mem_guest_readable(m->ctor_flag,4)) return -1;
    uint32_t before=LD32(m->ctor_flag);
    rt_log("moria: ENTER %s DT_INIT, count=%llu state=%u", name,(unsigned long long)count,before);
    if (before!=0) return -1;
    rt_call(c,m->init,0);
    uint32_t after=LD32(m->ctor_flag);
    rt_log("moria: LEAVE %s DT_INIT, state=%u",name,after);
    // Candidate order and state requirement, NOT established for the live game.
    return after==2 ? 0 : -1;
}
static void ready(Cpu *c) {
    (void)c;
    if (mb_ready(&boot)) rt_fatal("moria: loader_ready out of order");
    rt_log("moria: loader_ready");
#ifdef MORIA_SDK_PROBE
    const RtLoaded *sdk=find_module("sdk");
    if (!sdk || c->x[30]!=sdk->base+KB_START_OFFSET+0x34 || probe_mode<1 || probe_mode>10)
        rt_fatal("moria: invalid loader_ready call site/mode");
    rt_log("MORIA_FIRST_CALLBACK_PASS");
    if (probe_mode==1) plat_exit(0);
#endif
}
static void inits(Cpu *c) {
#ifdef MORIA_SDK_PROBE
    const RtLoaded *sdk=find_module("sdk");
    if (boot.state!=1 || !sdk || c->x[30]!=sdk->base+KB_START_OFFSET+0x48 || probe_mode<2 || probe_mode>10)
        rt_fatal("moria: unexpected module_inits call site/order");
    rt_log("MORIA_SECOND_CALLBACK_PASS");
    if (probe_mode==2) plat_exit(0);
    rt_log("moria: testing candidate module order main, subsdk0, sdk");
#endif
    if (mb_inits(&boot,init_module,c)) rt_fatal("moria: module_inits failed at index %llu",(unsigned long long)boot.initialized);
    rt_log("moria: module_inits complete");
#ifdef MORIA_SDK_PROBE
    rt_log("MORIA_CONSTRUCTORS_PASS");
#endif
}
void moria_boot_register(void) {
    ready_addr=hostfn_register("<moria loader_ready>",ready);
    inits_addr=hostfn_register("<moria module_inits>",inits);
}
void moria_boot_guest_main(Cpu *c) {
    uint32_t handle=kern_main_thread(&c);
    uint64_t start=ldr_symbol(kb_boot_profile.start_symbol);
    const RtLoaded *sdk=find_module("sdk");
    if (!sdk || start!=sdk->base+KB_START_OFFSET || !rt_dispatch_lookup(start)) rt_fatal("moria: Start mismatch");
    uint64_t a[5];
    if (mb_prepare(&boot,&kb_boot_profile,handle,0,ready_addr,inits_addr,0,a)!=4) rt_fatal("moria: invalid boot profile");
    rt_log("moria: ENTER nn::init::Start (two callbacks)");
    rt_call(c,start,4,a[0],a[1],a[2],a[3]);
    rt_fatal("moria: nn::init::Start returned (unexpected)");
}
#endif
