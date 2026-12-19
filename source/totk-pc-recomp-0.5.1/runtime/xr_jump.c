/* Scoped nonlocal jumps for the Kingdom Battle SDK44 ABI. Never jump across a host callback or CPU. */
#ifdef MORIA_KINGDOM_BATTLE
#include "host.h"
#include "../../core/xr_jump.h"
#include <stdlib.h>
#include <string.h>

/* SDK 4.4.0 setjmp stores X19..X30, SP at +0x68, D8..D15 at +0x70. +0x60 is untouched. */
typedef struct XrPoint {
    struct XrPoint *next;
    uint64_t buffer, resume, sp, x[12], d[8];
    int depth;
    PlatJmp host;
} XrPoint;
typedef struct XrState XrState;
struct XrJumpScope {
    struct XrJumpScope *prev;
    XrState *state;
    uint64_t boundary, entry;
    XrPoint *points;
};
struct XrState {
    XrState *next;
    Cpu *cpu;
    uint64_t boundary;
    XrJumpScope *top;
    unsigned scopes, points;
};
static _Thread_local XrState *states;
static _Thread_local uint64_t serial;
static XrState *state(Cpu *c) {
    for (XrState *s=states;s;s=s->next) if(s->cpu==c) return s;
    return NULL;
}
static void drop_top(XrState *s) {
    XrJumpScope *f=s->top;
    s->top=f->prev;
    while(f->points) { XrPoint *p=f->points; f->points=p->next; free(p); --s->points; }
    --s->scopes; free(f);
}
void xr_jump_abandon(Cpu *c) {
    XrState **q=&states;
    while(*q && (*q)->cpu!=c) q=&(*q)->next;
    if(!*q) return;
    XrState *s=*q; *q=s->next;
    while(s->top) drop_top(s);
    free(s);
}
void xr_jump_abandon_thread(void) { while(states) xr_jump_abandon(states->cpu); }
uint64_t xr_jump_boundary_enter(Cpu *c) {
    if(!xr_jump_base_cpu(c)) return UINT64_MAX;
    XrState *s=state(c);
    if(!s) {
        s=calloc(1,sizeof *s); if(!s) rt_fatal("XRabbids: jump state allocation");
        s->cpu=c; s->next=states; states=s;
    }
    uint64_t prev=s->boundary;
    if(++serial==0 || serial==UINT64_MAX) rt_fatal("XRabbids: jump boundary overflow");
    s->boundary=serial;
    return prev;
}
void xr_jump_boundary_leave(Cpu *c,uint64_t previous) {
    if(previous==UINT64_MAX) return;
    XrState *s=state(c);
    if(!s || !s->boundary || (s->top && s->top->boundary==s->boundary))
        rt_fatal("XRabbids: jump boundary leave with invalid scope");
    s->boundary=previous;
    if(!previous) {
        if(s->top) rt_fatal("XRabbids: jump boundary leaked scopes");
        xr_jump_abandon(c);
    }
}
XrJumpScope *xr_jump_enter(Cpu *c,uint64_t entry) {
    if(!xr_jump_base_cpu(c)) rt_fatal("XRabbids: setjmp in guest fiber not yet supported");
    XrState *s=state(c);
    if(!s || !s->boundary || s->scopes>=256) rt_fatal("XRabbids: invalid jump scope at %#llx",(unsigned long long)entry);
    XrJumpScope *f=calloc(1,sizeof *f); if(!f) rt_fatal("XRabbids: jump scope allocation");
    f->state=s; f->boundary=s->boundary; f->entry=entry; f->prev=s->top; s->top=f; ++s->scopes;
    return f;
}
void xr_jump_leave(XrJumpScope *f) {
    XrState *s=f->state;
    if(state(s->cpu)!=s || s->top!=f || s->boundary!=f->boundary) rt_fatal("XRabbids: invalid jump scope leave");
    drop_top(s);
}
static int depth(Cpu *c) { return c->thread && kern_host_track ? *kern_host_depth(c->thread) : 0; }
static int writable(uint64_t a,uint64_t n) {
    if(!a || a+n<a) return 0;
    uint64_t end=a+n;
    while(a<end) { uint64_t next=0; if(plat_mem_state(a,end,&next)!=PLAT_PROT_RW || next<=a) return 0; a=next; }
    return 1;
}
PlatJmp *xr_jump_prepare(XrJumpScope *f,Cpu *c,uint64_t resume) {
    XrState *s=state(c); uint64_t buf=c->x[0];
    if(!s || f->state!=s || s->top!=f || f->boundary!=s->boundary || c->x[30]!=resume || (c->sp&15) || (buf&7) || !writable(buf,0xb0))
        rt_fatal("XRabbids: invalid setjmp context buffer=%#llx resume=%#llx",(unsigned long long)buf,(unsigned long long)resume);
    /* Reusing a jmp_buf replaces its older checkpoint, including in a nested scope. */
    for(XrJumpScope *g=s->top;g;g=g->prev) {
        XrPoint **q=&g->points;
        while(*q) { if((*q)->buffer==buf) { XrPoint *p=*q; *q=p->next; free(p); --s->points; } else q=&(*q)->next; }
    }
    if(s->points>=1024) rt_fatal("XRabbids: too many live jump buffers");
    XrPoint *p=calloc(1,sizeof *p); if(!p) rt_fatal("XRabbids: jump point allocation");
    p->buffer=buf;p->resume=resume;p->sp=c->sp;p->depth=depth(c);
    for(unsigned i=0;i<12;i++) { p->x[i]=c->x[19+i]; ST64(buf+8*i,p->x[i]); }
    ST64(buf+0x68,p->sp);
    for(unsigned i=0;i<8;i++) { p->d[i]=(uint64_t)c->v[8+i]; ST64(buf+0x70+8*i,p->d[i]); }
    c->x[2]=c->sp; /* side effect of the SDK's MOV x2,sp */
    p->next=f->points;f->points=p;++s->points;
    return &p->host;
}
void xr_jump_resumed(XrJumpScope *f,Cpu *c) {
    if(state(c)!=f->state || f->state->top!=f || f->boundary!=f->state->boundary || !c->x[0]) rt_fatal("XRabbids: invalid resumed jump");
    rt_fpcr_sync(c); /* host jump restores saved MXCSR; SDK44 longjmp does not restore FPCR */
}
_Noreturn void xr_uninstrumented_setjmp(Cpu *c) {
    char lr[128]; rt_fatal("XRabbids: uninstrumented setjmp caller %s buffer=%#llx",ldr_describe(c->x[30],lr,sizeof lr),(unsigned long long)c->x[0]);
}
_Noreturn void xr_guest_longjmp(Cpu *c) {
    XrState *s=state(c); uint64_t buf=c->x[0],val=c->x[1];
    XrJumpScope *target=NULL; XrPoint *p=NULL;
    for(XrJumpScope *f=s?s->top:NULL;f&&!p;f=f->prev)
        for(XrPoint *q=f->points;q;q=q->next) if(q->buffer==buf){target=f;p=q;break;}
    if(!p || target->boundary!=s->boundary || depth(c)!=p->depth || c->sp>p->sp)
        rt_fatal("XRabbids: longjmp has no safe live context (unknown, expired, cross-boundary or cross-fiber)");
    /* Check the actual guest buffer, not just the host record. Reject altered or copied contexts. */
    uint64_t raw[22];
    if(!plat_mem_read(buf,raw,sizeof raw) || memcmp(raw,p->x,sizeof p->x) || raw[13]!=p->sp || memcmp(raw+14,p->d,sizeof p->d))
        rt_fatal("XRabbids: longjmp buffer differs from saved SDK44 state");
    while(s->top!=target) drop_top(s);
    for(unsigned i=0;i<12;i++) c->x[19+i]=p->x[i];
    for(unsigned i=0;i<8;i++) c->v[8+i]=p->d[i];
    c->sp=p->sp;c->x[2]=p->sp;c->x[0]=val?val:1;c->pc=p->resume;
    plat_jmp_go(&p->host);
    __builtin_unreachable();
}
#endif
