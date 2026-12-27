/* Standalone test of actual runtime mappings; no game, SDL, saves or game assets. */
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "input_map.h"

void rt_log(const char *fmt, ...) { (void)fmt; }
const char *cfg_get(const char *name) { (void)name; return NULL; }
double cfg_double(const char *name) { (void)name; return 15.0; }

static int face(int layout, int pad, int expected) {
    uint8_t down[PAD_COUNT] = {0};
    down[pad] = 1;
    return input_map_pad_buttons(down, layout) == (1ull << expected);
}

int main(void) {
    input_map_reset();
    if (!face(PAD_LAYOUT_NINTENDO, PAD_SOUTH, B_B) ||
        !face(PAD_LAYOUT_NINTENDO, PAD_EAST, B_A) ||
        !face(PAD_LAYOUT_NINTENDO, PAD_WEST, B_Y) ||
        !face(PAD_LAYOUT_NINTENDO, PAD_NORTH, B_X) ||
        !face(PAD_LAYOUT_XBOX, PAD_SOUTH, B_A) ||
        !face(PAD_LAYOUT_XBOX, PAD_EAST, B_B) ||
        !face(PAD_LAYOUT_XBOX, PAD_WEST, B_X) ||
        !face(PAD_LAYOUT_XBOX, PAD_NORTH, B_Y)) return 1;
    for (int layout=PAD_LAYOUT_NINTENDO;layout<=PAD_LAYOUT_XBOX;layout++) {
        if (!face(layout,PAD_L,B_L) || !face(layout,PAD_R,B_R) ||
            !face(layout,PAD_ZL,B_ZL) || !face(layout,PAD_ZR,B_ZR) ||
            !face(layout,PAD_START,B_PLUS) || !face(layout,PAD_BACK,B_MINUS)) return 3;
    }
    if (input_pad_layout_pick("xbox", 1) != PAD_LAYOUT_XBOX ||
        input_pad_layout_pick("nintendo", 0) != PAD_LAYOUT_NINTENDO ||
        input_prompts_pick("playstation", "nintendo") != PROMPTS_PLAYSTATION ||
        input_prompts_pick("nintendo", "xbox") != PROMPTS_NINTENDO ||
        input_prompts_pick("xbox", "nintendo") != PROMPTS_XBOX ||
        input_prompts_pick("playstation", "xbox") != PROMPTS_PLAYSTATION) return 2;
    if (input_prompts_folder(PROMPTS_NINTENDO, "nintendo") != NULL ||
        input_prompts_folder(PROMPTS_NINTENDO, "xbox") != NULL ||
        strcmp(input_prompts_folder(PROMPTS_XBOX, "nintendo"), "romfs-patches-xbox") ||
        strcmp(input_prompts_folder(PROMPTS_XBOX, "xbox"), "romfs-patches-xbox-label") ||
        strcmp(input_prompts_folder(PROMPTS_PLAYSTATION, "nintendo"), "romfs-patches-playstation") ||
        strcmp(input_prompts_folder(PROMPTS_PLAYSTATION, "xbox"), "romfs-patches-playstation-xbox")) return 4;
    puts("PASS: face buttons and independent symbol selection");
    return 0;
}
