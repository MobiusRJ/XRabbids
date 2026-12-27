"""Bind XRabbids resolution policy to the verified 1.9.589692 lift sites."""
UNITS = ("main_0074", "main_0075", "main_0093", "main_0100")

SCALE_WRITER = r"""
void f_7000abf250(Cpu *c);
static void xr_apply_scene_scale(Cpu *c) {
    uint64_t slot = LD64(0x700318fa18ull);
    unsigned requested = xr_resolution_scale_bits();
    if (slot != 0x7002f231f8ull || LD32(slot) == requested) return;
    uint64_t x8 = c->x[8], x9 = c->x[9], x10 = c->x[10], x11 = c->x[11];
    u128 v0 = c->v[0], v1 = c->v[1];
    c->v[0] = requested;
    f_7000abf250(c);
    c->v[0] = v0;
    c->v[1] = v1;
    c->x[8] = x8;
    c->x[9] = x9;
    c->x[10] = x10;
    c->x[11] = x11;
}
"""

OPENING_QUAD = r"""
#include <string.h>
static void xr_extend_opening_quad(uint64_t vertex) {
    // Match the original full-screen quad with two pixels of edge padding.
    if (LD64(vertex) != 0 ||
        LD64(vertex + 56) != UINT64_C(0x0000000044f04000) ||
        LD64(vertex + 112) != UINT64_C(0x4487400044f04000) ||
        LD64(vertex + 168) != UINT64_C(0x4487400000000000))
        return;
    unsigned width, height;
    xr_resolution_output(&width, &height);
    if (width <= 1920 && height <= 1080) return;
    float right = (float)width + 2.0f, bottom = (float)height + 2.0f;
    uint32_t right_bits, bottom_bits;
    memcpy(&right_bits, &right, sizeof right_bits);
    memcpy(&bottom_bits, &bottom, sizeof bottom_bits);
    ST32(vertex + 56, right_bits);
    ST32(vertex + 112, right_bits);
    ST32(vertex + 116, bottom_bits);
    ST32(vertex + 172, bottom_bits);
}
"""

def replace(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Unexpected Kingdom Battle 1.9.589692 lift at {old.strip()[:80]}")
    return source.replace(old, new, 1)


def before_lr(source, lr, statement):
    lines = [line for line in source.splitlines() if f"c->x[30] = {lr}ull;" in line]
    if len(lines) != 1:
        raise ValueError(f"Unexpected Kingdom Battle 1.9.589692 callsite {lr}")
    return replace(source, lines[0], statement + "\n" + lines[0])


def edit_fn(source, symbol, edit):
    anchor = f"\nvoid {symbol}(Cpu *c) {{"
    start = source.index(anchor)
    end = source.index("\nvoid ", start + 1)
    return source[:start] + edit(source[start:end]) + source[end:]


def transform(unit, source):
    helper = '#include "xr_snowdrop_resolution.h"\n'
    if unit == "main_0074":
        def measure(fn):
            fn = before_lr(fn, "0x7000c14220", "    xr_apply_scene_scale(c);")
            return before_lr(fn, "0x7000c14500",
                             "    xr_resolution_record((unsigned)c->x[25], (unsigned)c->x[26]);")
        source = edit_fn(source, "f_7000c141cc", measure)
        helper += SCALE_WRITER
    elif unit == "main_0075":
        source = edit_fn(source, "f_7000c55924", lambda fn: replace(
            fn, "    c->x[1] = (uint32_t)(0u + (uint32_t)x8 * (uint32_t)x9);",
            "    if (x8 == 4 && LD32(x19 + 0x3c004ull) == 6) xr_extend_opening_quad(x19);\n"
            "    c->x[1] = (uint32_t)(0u + (uint32_t)x8 * (uint32_t)x9);"))
        helper += OPENING_QUAD
    elif unit == "main_0093":
        source = edit_fn(source, "f_7000f5a308", lambda fn: replace(
            fn, "    c->x[1] = (uint64_t)(udiv64(x10, x9));\n    c->x[0] = (uint64_t)(x8 + 0x30ull);",
            """    // Preserve the original growth step and size metadata for the larger limit.
    unsigned xr_width, xr_height;
    xr_resolution_boot(&xr_width, &xr_height);
    if (xr_width == 3840 && xr_height == 2160 && LD32(x8) == 5 && x10 == 300ull * 1024 * 1024)
        x10 = 900ull * 1024 * 1024;
    c->x[1] = (uint64_t)(udiv64(x10, x9));
    c->x[0] = (uint64_t)(x8 + 0x30ull);"""))
    elif unit == "main_0100":
        source = edit_fn(source, "f_7001098344", lambda fn: replace(
            fn, "    { uint64_t ea = sp_ + 0x80ull; ST32(ea, (uint32_t)x8); }",
            """    unsigned xr_width, xr_height;
    xr_resolution_boot(&xr_width, &xr_height);
    if (xr_width > 1920) {
        c->x[9] = xr_width;
        x8 = xr_height;
    }
    { uint64_t ea = sp_ + 0x80ull; ST32(ea, (uint32_t)x8); }"""))
    else:
        raise ValueError(unit)
    return replace(source, '#include "simd.h"\n', '#include "simd.h"\n' + helper)


def stage(gen, out, write, quote):
    """Compile only local overlays and link them ahead of the guest archive."""
    edges, objects = [], []
    local = out / "xr-snowdrop"
    local.mkdir(parents=True, exist_ok=True)
    for unit in UNITS:
        src = local / (unit + ".c")
        obj = local / (unit + ".o")
        write(src, transform(unit, (gen / "main" / src.name).read_text(encoding="utf-8")))
        edges.append(f"build {quote(obj)}: cc_gen {quote(src)}")
        objects.append(quote(obj))
    return edges, objects
