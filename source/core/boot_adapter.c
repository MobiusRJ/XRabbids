#include "boot_adapter.h"
int mb_prepare(MbBoot *b, const MbProfile *p, uint64_t handle, uint64_t args, uint64_t ready, uint64_t inits, uint64_t finis, uint64_t out[5]) {
    if (!b || !p || !p->start_symbol || !p->modules || !p->module_count || !out || !ready || !inits || ready==inits || (p->callback_count!=2 && p->callback_count!=3) || (p->callback_count==3 && (!finis || finis==ready || finis==inits))) return -1;
    b->profile=p; b->state=0; b->initialized=0;
    out[0]=handle; out[1]=args; out[2]=ready; out[3]=inits; out[4]=p->callback_count==3?finis:0;
    return 2+(int)p->callback_count;
}
int mb_ready(MbBoot *b) { if (!b || !b->profile || b->state!=0) return -1; b->state=1; return 0; }
int mb_inits(MbBoot *b, MbInit fn, void *ctx) {
    if (!b || !b->profile || b->state!=1 || !fn) return -1;
    b->state=2;
    for (size_t i=0;i<b->profile->module_count;i++) {
        const MbModule *m=&b->profile->modules[i];
        if (fn(ctx,m->name,m->ctor_count)) { b->state=4; return -1; }
        b->initialized++;
    }
    b->state=3; return 0;
}
