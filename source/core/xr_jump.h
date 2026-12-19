/* XRabbids: scoped guest setjmp/longjmp. Outside runtime/ to preserve the original guest build key. */
#pragma once
#include "cpu.h"
#include "platform/platform.h"
typedef struct XrJumpScope XrJumpScope;
int xr_jump_base_cpu(Cpu *c);
uint64_t xr_jump_boundary_enter(Cpu *c);
void xr_jump_boundary_leave(Cpu *c, uint64_t previous);
void xr_jump_abandon(Cpu *c);
void xr_jump_abandon_thread(void);
XrJumpScope *xr_jump_enter(Cpu *c, uint64_t entry);
void xr_jump_leave(XrJumpScope *s);
PlatJmp *xr_jump_prepare(XrJumpScope *s, Cpu *c, uint64_t resume);
void xr_jump_resumed(XrJumpScope *s, Cpu *c);
_Noreturn void xr_guest_longjmp(Cpu *c);
_Noreturn void xr_uninstrumented_setjmp(Cpu *c);
