#pragma once
#include "host.h"
// Experimental bridge; only activated by MORIA_KINGDOM_BATTLE in boot.c.
void moria_boot_register(void);
void moria_boot_guest_main(Cpu *c);
