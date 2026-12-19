/* Actual overlay arbitration and indexed lookup, driven by synthetic rows. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "mods.h"
#include "fs.h"
#include "audio_cat.h"
#include "romfs_overlay_subject.inc"

static ModInfo fake_mods[2];
static int conflicts;
ModInfo *mods_at(int i) { return &fake_mods[i]; }
void mods_conflict(int winner, int loser, ModPart part, uint32_t count) {
    if (winner == 11 && loser == 22 && part == MOD_PART_FILES) conflicts += (int)count;
}
void rt_log(const char *fmt, ...) { (void)fmt; }
void rt_fatal(const char *fmt, ...) { (void)fmt; abort(); }
int audio_cat_active(void) { return 0; }
void audio_cat_scan_bwav(const void *data, uint64_t size, int cat) { (void)data; (void)size; (void)cat; }
void audio_cat_tag_range(uint64_t addr, uint64_t size, int cat) { (void)addr; (void)size; (void)cat; }
static PlatFile test_file;
static int handle_source(uint64_t h, PlatFile **f, uint64_t *base, uint64_t *size) {
    if (h != ROMFS_HANDLE_BASE+1 && h != ROMFS_HANDLE_BASE+2) return 0;
    uint64_t index=h-ROMFS_HANDLE_BASE-1;
    uint32_t slot=overlay_slot(index ? 2 : 0);
    if (!slot) return 0;
    test_file.bytes=overlays[slot-1].path;
    *f=&test_file; *base=0; *size=strlen(test_file.bytes);
    return 1;
}
static int64_t read_at(PlatFile *f, void *buf, uint32_t size, uint64_t off) {
    memcpy(buf,f->bytes+off,size); return size;
}

static void push(uint64_t index, const char *name, const char *path, int priority, int mod) {
    Overlay entry = {0};
    entry.index=index; entry.name=strdup(name); entry.path=strdup(path); entry.prio=priority; entry.mod=mod;
    overlay_push(entry);
}

int main(void) {
    file_count=2; fake_mods[0].id=11; fake_mods[1].id=22;
    push(0,"a.bin","lower",2,2);
    push(0,"a.bin","upper",3,1);
    push(ADDED,"new.bin","new-lower",2,2);
    push(ADDED,"new.bin","new-upper",3,1);
    overlay_contest();
    added_init();
    qsort(overlays,noverlay,sizeof *overlays,overlay_order);
    uint32_t first=overlay_slot(0), extra=overlay_slot(2);
    if (!first || !extra || noverlay!=2 || nadded!=1 ||
        strcmp(overlays[first-1].path,"upper") || strcmp(overlays[extra-1].path,"new-upper") ||
        strcmp(added[0],"new.bin") || fake_mods[0].replaced!=1 || fake_mods[0].added!=1 ||
        fake_mods[1].overridden!=2 || conflicts!=2) return 1;
    char buf[32]={0};uint64_t got=0;
    if (romfs_read(&got,ROMFS_HANDLE_BASE+1,0,buf,sizeof buf) || got!=5 || memcmp(buf,"upper",5)) return 2;
    if (romfs_read(&got,ROMFS_HANDLE_BASE+2,4,buf,3) || got!=3 || memcmp(buf,"upp",3)) return 3;
    if (romfs_read(&got,ROMFS_HANDLE_BASE+1,-1,buf,1)!=FS_R_INVALID) return 4;
    puts("PASS: overlay priority and synthetic reads of selected bytes");
    return 0;
}
