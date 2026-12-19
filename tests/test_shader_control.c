#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "xr_shader_control.h"
int main(void) {
    unsigned char *short_ctl = malloc(0x838), a[0x880], b[0x880], c[0x880];
    assert(short_ctl);
    memset(short_ctl, 0x5a, 0x838);
    unsigned n=0x838; memcpy(short_ctl+0x20, &n, 4);
    assert(xr_shader_control_length(short_ctl)==0x838);
    xr_shader_control_record(a,short_ctl);
    memset(b,0xcc,sizeof b);memcpy(b,short_ctl,0x838);
    xr_shader_control_record(c,b);
    assert(!memcmp(a,c,sizeof a));
    b[0x80]^=1;xr_shader_control_record(c,b);assert(memcmp(a,c,sizeof a));
    n=0x880;memcpy(b+0x20,&n,4);assert(xr_shader_control_length(b)==0x880);
    xr_shader_control_record(c,b);assert(!memcmp(b,c,sizeof b));
    free(short_ctl);return 0;
}
