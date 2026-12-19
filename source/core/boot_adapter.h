#ifndef MORIA_BOOT_ADAPTER_H
#define MORIA_BOOT_ADAPTER_H
#include <stdint.h>
#include <stddef.h>
typedef struct { const char *name; uint64_t ctor_count; } MbModule;
typedef struct { const char *start_symbol; unsigned callback_count; const MbModule *modules; size_t module_count; } MbProfile;
typedef struct { const MbProfile *profile; unsigned state; size_t initialized; } MbBoot;
typedef int (*MbInit)(void *, const char *, uint64_t);
/* Pure adapter: host owns dispatch, lookup and error handling. No guest execution here. */
int mb_prepare(MbBoot *, const MbProfile *, uint64_t handle, uint64_t args, uint64_t ready, uint64_t inits, uint64_t finis, uint64_t out[5]);
int mb_ready(MbBoot *);
int mb_inits(MbBoot *, MbInit, void *);
#endif
