#include <stdio.h>
#include <string.h>
static const char *existing;
static int plat_dir_exists(const char *path) { return existing && !strcmp(path,existing); }
#define TITLE "010067300059A000"
#include "mod_root_subject.inc"

int main(void) {
    const char *paths[]={"Mod/romfs", "Mod/atmosphere/contents/010067300059A000/romfs",
                         "Mod/contents/010067300059A000/romfs", "Mod/010067300059A000/romfs"};
    char out[1024];
    for (unsigned i=0;i<sizeof paths/sizeof paths[0];i++) {
        existing=paths[i];find_root("Mod","romfs",out,sizeof out);
        if (strcmp(out,paths[i])) return 1;
    }
    existing="Mod/atmosphere/contents/0100F2C0115B6000/romfs";
    find_root("Mod","romfs",out,sizeof out);
    if (*out) return 2;
    puts("PASS: Kingdom Battle mod roots and title ID");
    return 0;
}
