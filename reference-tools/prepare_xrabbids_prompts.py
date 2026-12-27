"""Build local Nintendo/Xbox/PlayStation prompt overlays from Snowdrop SDF assets.

Only ASTC blocks and the Snowdrop file containing the button DDS payloads are written to
the install staging area. No game art is embedded in the installer or source package.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from tegra_swizzle import block_height_mip0, deswizzle_block_linear, mip_block_height, swizzle_block_linear
from snowdrop_prompt_assets import dds_info, decode_top as decode_asset_top, encode_icon, repack_button_group
from snowdrop_sdf import SdfToc
from prompt_typography_masks import prompt_typography_mask

try:
    import compression.zstd as zstd
except ImportError:  # Python 3.13 development environment
    from backports import zstd

ROM_PATH = 'moria/sdf/nx/data/sdf-A-0208.sdfdata'
TOC_PATH = 'moria/sdf/nx/data/sdf.sdftoc'
GAME_ID = '010067300059A000'
RAW_SIZE = 23040
MIP_SIZES = (16384, 4096, 1024, 512, 512, 512)
FOLDERS = {
    ('xbox', 'nintendo'): 'romfs-patches-xbox',
    ('xbox', 'xbox'): 'romfs-patches-xbox-label',
    ('playstation', 'nintendo'): 'romfs-patches-playstation',
    ('playstation', 'xbox'): 'romfs-patches-playstation-xbox',
}

# SHA-256 of each uncompressed ASTC payload, used only to find the corresponding local
# SDF chunk. They are fingerprints, not embedded game content.
ASSET_SHA = {
    'ui-button_a.dds': '2ed8486ce475a9bd20f66812e92ecd28a20e2e1179234a47e7c5d0142beae58a',
    'ui-button_b.dds': 'c42e4140ca99a1bca62358ed4ab1ec68cd4767815c83b91a78b1de08dd34ba3b',
    'ui-button_x.dds': 'dd9f6acb25a4aff08f1146a930c532a47c534a937e16adb658a12ca7e8f89bd7',
    'ui-button_y.dds': '3359b377a06a5c6fd2a15bc5ec3c2cc8e82bfd1994bd55e2244ea846a208b6f3',
    'ui-button_a-disabled.dds': 'c695da1dd70db71916e7d9647ac54eb0ad4855a81c3e2028f29c8b1b08984950',
    'ui-button_b-disabled.dds': 'c9abd74951f29c5a876422a845191387f9046bf9788fec4a6f975181b8af24d1',
    'ui-button_x-disabled.dds': '0548ee260e553a894e8eb48b96536694da44826bbe14f58652a717f6330aa75f',
    'ui-button_y-disabled.dds': '5bdd84c0b375fc8ed1aff916126373c9340133f3da95422288990c61e1e3e461',
    'ui-button_l.dds': '4e5971f6c7734673fb95e7391b5473e014f8bd87d5c5a4f66250a49b1de65b29',
    'ui-button_r.dds': 'c6f69c5aeffb8f4856d20881794ba11a77c5cd659bac52ea877450aa7045a821',
    'ui-button_zl.dds': '9d9965c96d2d767d38499add7cc39faa40eb1871c78c3d7dcaa0129202b131cc',
    'ui-button_zr.dds': '6ed096eb113540a08a1bc766188e9288a0770fec838613405da0c0ec8fe4772e',
    'ui-button_l-disabled.dds': 'e507248a10f18d40025ff5066740fc942cfd6c5970490bd162fb083cef4755ab',
    'ui-button_r-disabled.dds': 'bb4f6987fc294f07044d9b81c1af3289afe219361a6fa0cdebedfd91836445a6',
    'ui-button_zl-disabled.dds': 'e9abd0616366f23ddf5eec54d5d9c9d7e3ddc56f2bfddccfee4e448000a32a28',
    'ui-button_zr-disabled.dds': 'edb47d4577fc2e27538c0d2518e2361f61c0f6702c6e509d8af0b8068d64b282',
    'ui-button_plusbutton.dds': 'd367978e4d4773ee2c208db26c87b1fa927c9c1113064b91420d36aacb0cc727',
    'ui-button_minusbutton.dds': '60af3432b16b6f2cb66f22e53b93e28e82b78cf0896d8369c0fb6b8007e40151',
    'ui-button_plusbutton-disabled.dds': 'b751c210c4ef1cee51d535d6c73684aba0f29f3edd8f717f078bea530874de19',
    'ui-button_minusbutton-disabled.dds': '48e6fac9bd7ebdbfcc4e60b888308be4df0f8a4f3dc5b78877c5faf7faa70fb0',
}

# 5x7 uppercase lettering. The small labels keep their native blue disk and white ink.
FONT = {
    'A': ('01110','10001','10001','11111','10001','10001','10001'), 'B': ('11110','10001','10001','11110','10001','10001','11110'),
    'C': ('01111','10000','10000','10000','10000','10000','01111'), 'D': ('11110','10001','10001','10001','10001','10001','11110'),
    'E': ('11111','10000','10000','11110','10000','10000','11111'), 'F': ('11111','10000','10000','11110','10000','10000','10000'),
    'G': ('01111','10000','10000','10111','10001','10001','01111'), 'H': ('10001','10001','10001','11111','10001','10001','10001'),
    'I': ('111','010','010','010','010','010','111'), 'J': ('00111','00010','00010','00010','00010','10010','01100'),
    'K': ('10001','10010','10100','11000','10100','10010','10001'), 'L': ('10000','10000','10000','10000','10000','10000','11111'),
    'M': ('10001','11011','10101','10101','10001','10001','10001'), 'N': ('10001','11001','10101','10011','10001','10001','10001'),
    'O': ('01110','10001','10001','10001','10001','10001','01110'), 'P': ('11110','10001','10001','11110','10000','10000','10000'),
    'Q': ('01110','10001','10001','10001','10101','10010','01101'), 'R': ('11110','10001','10001','11110','10100','10010','10001'),
    'S': ('01111','10000','10000','01110','00001','00001','11110'), 'T': ('11111','00100','00100','00100','00100','00100','00100'),
    'U': ('10001','10001','10001','10001','10001','10001','01110'), 'V': ('10001','10001','10001','10001','10001','01010','00100'),
    'W': ('10001','10001','10001','10101','10101','10101','01010'), 'X': ('10001','10001','01010','00100','01010','10001','10001'),
    'Y': ('10001','10001','01010','00100','00100','00100','00100'), '1': ('00100','01100','00100','00100','00100','00100','01110'),
    '2': ('01110','10001','00001','00010','00100','01000','11111'),
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p-a), abs(p-b), abs(p-c)
    return a if pa <= pb and pa <= pc else b if pb <= pc else c


def png_read(data: bytes):
    if data[:8] != b'\x89PNG\r\n\x1a\n': raise ValueError('astcenc did not emit PNG')
    p=8; w=h=depth=ctype=None; chunks=[]
    while p<len(data):
        n=struct.unpack_from('>I',data,p)[0]; kind=data[p+4:p+8]; body=data[p+8:p+8+n]; p+=12+n
        if kind==b'IHDR': w,h,depth,ctype,comp,filt,inter=struct.unpack('>IIBBBBB',body)
        elif kind==b'IDAT': chunks.append(body)
        elif kind==b'IEND': break
    if (depth,ctype)!=(8,6) or inter: raise ValueError('expected non-interlaced RGBA8 PNG')
    bpp=4; stride=w*bpp; src=zlib.decompress(b''.join(chunks)); rows=[]; off=0; prev=bytearray(stride)
    for _ in range(h):
        ft=src[off]; off+=1; row=bytearray(src[off:off+stride]); off+=stride
        for i in range(stride):
            a=row[i-bpp] if i>=bpp else 0; b=prev[i]; c=prev[i-bpp] if i>=bpp else 0
            if ft==1: row[i]=(row[i]+a)&255
            elif ft==2: row[i]=(row[i]+b)&255
            elif ft==3: row[i]=(row[i]+((a+b)//2))&255
            elif ft==4: row[i]=(row[i]+paeth(a,b,c))&255
            elif ft!=0: raise ValueError('unsupported PNG filter')
        rows.append(row); prev=row
    return w,h,rows


def png_chunk(kind: bytes, payload: bytes) -> bytes:
    return struct.pack('>I',len(payload))+kind+payload+struct.pack('>I',zlib.crc32(kind+payload)&0xffffffff)


def png_write(w,h,rows):
    raw=b''.join(b'\0'+bytes(row) for row in rows)
    return b'\x89PNG\r\n\x1a\n'+png_chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,6,0,0,0))+png_chunk(b'IDAT',zlib.compress(raw,9))+png_chunk(b'IEND',b'')


def label_mask(w,h,text,max_scale=7.4):
    text=text.upper(); scale=min(max_scale,86.0/max(1,len(text)*6-1)); scale4=max(1,int(scale*4+0.5))
    cell=scale4/4; total=(len(text)*6-1)*cell; x0=(w-total)/2; y0=(h-7*cell)/2
    mask=bytearray(w*h)
    for j,ch in enumerate(text):
        rows=FONT.get(ch)
        if not rows: continue
        for y,line in enumerate(rows):
            for x,on in enumerate(line):
                if on!='1':continue
                left=x0+j*6*cell+x*cell; top=y0+y*cell
                for py in range(max(0,int(top)),min(h,int(top+cell+0.999))):
                    for px in range(max(0,int(left)),min(w,int(left+cell+0.999))):
                        # Four subpixel tests reduce stair stepping on the small font.
                        covered=0
                        for sy in (0.125,0.375,0.625,0.875):
                            for sx in (0.125,0.375,0.625,0.875): covered += left<=px+sx<left+cell and top<=py+sy<top+cell
                        if covered: mask[py*w+px]=max(mask[py*w+px],covered*255//16)
    return mask


_VECTOR_GLYPHS={
    'A':(((0,6),(1,0),(3,0),(4,6)),((0.7,3.7),(3.3,3.7))),
    'B':(((0,0),(3,0),(4,1),(4,2),(3,3),(0,3)),((0,3),(3,3),(4,4),(4,5),(3,6),(0,6)),((0,0),(0,6))),
    'E':(((0,0),(0,6)),((0,0),(4,0)),((0,3),(3.4,3)),((0,6),(4,6))),
    'L':(((0,0),(0,6),(4,6)),),
    'R':(((0,0),(0,6)),((0,0),(3,0),(4,1),(4,2),(3,3),(0,3)),((2,3),(4,6))),
    'S':(((4,0),(1,0),(0,1),(0,2),(1,3),(3,3),(4,4),(4,5),(3,6),(0,6)),),
    'T':(((0,0),(4,0)),((2,0),(2,6))),
    'X':(((0,0),(4,6)),((4,0),(0,6))),
    'Y':(((0,0),(2,3),(4,0)),((2,3),(2,6))),
    'Z':(((0,0),(4,0),(0,6),(4,6)),),
    '1':(((1,1),(2,0),(2,6)),((0,6),(4,6))),
    '2':(((0,1),(1,0),(3,0),(4,1),(4,2),(0,6),(4,6)),),
    '3':(((0,0),(3,0),(4,1),(4,2),(3,3),(2,3)),((3,3),(4,4),(4,5),(3,6),(0,6))),
}


def vector_label_mask(w,h,text,height_px=34,stroke_px=4.2,x_scale=1.0,y_scale=1.0):
    """Small smooth, heavy sans-like labels for shoulders and pressed sticks."""
    text=text.upper()
    if not text or any(ch not in _VECTOR_GLYPHS for ch in text):
        raise ValueError(f'unsupported vector prompt label {text!r}')
    if x_scale<=0 or y_scale<=0:raise ValueError('prompt label axis scales must be positive')
    scale=height_px/6.0;advance=5.0*scale;total=(len(text)-1)*advance+4*scale
    x0=(w-total*x_scale)/2.0;y0=(h-height_px*y_scale)/2.0
    radius=stroke_px/(2.0*scale);mask=bytearray(w*h);samples=(0.125,0.375,0.625,0.875)
    def near(x,y,a,b):
        dx=b[0]-a[0];dy=b[1]-a[1];den=dx*dx+dy*dy
        t=max(0.0,min(1.0,((x-a[0])*dx+(y-a[1])*dy)/den if den else 0.0))
        return ((x-a[0]-t*dx)**2+(y-a[1]-t*dy)**2)**0.5<=radius
    for py in range(h):
        for px in range(w):
            count=0
            for sy in samples:
                for sx in samples:
                    found=False
                    for j,ch in enumerate(text):
                        ox=x0+j*advance*x_scale
                        gx=(px+sx-ox)/(scale*x_scale);gy=(py+sy-y0)/(scale*y_scale)
                        for poly in _VECTOR_GLYPHS[ch]:
                            if any(near(gx,gy,a,b) for a,b in zip(poly,poly[1:])):
                                found=True;break
                        if found:break
                    count+=found
            if count:mask[py*w+px]=count*255//16
    return mask


def shape_mask(w,h,shape,scale=1.0):
    mask=bytearray(w*h); samples=(0.125,0.375,0.625,0.875)
    def segdist(x,y,a,b):
        dx=b[0]-a[0];dy=b[1]-a[1];t=max(0,min(1,((x-a[0])*dx+(y-a[1])*dy)/(dx*dx+dy*dy)));return ((x-a[0]-t*dx)**2+(y-a[1]-t*dy)**2)**.5
    for py in range(h):
        for px in range(w):
            n=0
            for sy in samples:
                for sx in samples:
                    x=px+sx;y=py+sy;x=w/2+(x-w/2)/scale;y=h/2+(y-h/2)/scale;cx=x-w/2;cy=y-h/2
                    if shape in ('menu','options'):
                        inside=(47<=x<=81 and (39<=y<=45 or 60<=y<=66 or 81<=y<=87))
                    elif shape=='view':
                        inside=((38<=x<=72 and 39<=y<=76 and min(abs(x-38),abs(x-72),abs(y-39),abs(y-76))<=4) or
                                (56<=x<=90 and 53<=y<=90 and min(abs(x-56),abs(x-90),abs(y-53),abs(y-90))<=4))
                    elif shape=='share':
                        inside=((42<=x<=85 and 62<=y<=88 and min(abs(x-42),abs(x-85),abs(y-62),abs(y-88))<=4) or
                                min(segdist(x,y,(64,68),(64,38)),segdist(x,y,(64,38),(49,53)),segdist(x,y,(64,38),(79,53)))<=4)
                    elif shape=='circle': inside=22<=(cx*cx+cy*cy)**.5<=32
                    elif shape=='cross': inside=min(segdist(x,y,(40,40),(88,88)),segdist(x,y,(88,40),(40,88)))<=8.0
                    elif shape=='square': inside=31<=x<=97 and 31<=y<=97 and min(abs(x-31),abs(x-97),abs(y-31),abs(y-97))<=5.0
                    else:
                        pts=((64,29),(97,91),(31,91));inside=min(segdist(x,y,pts[i],pts[(i+1)%3]) for i in range(3))<=5.0
                    n+=inside
            if n:mask[py*w+px]=n*255//16
    return mask


def original_glyph_pixels(rows,w,h,radius_limit=50):
    bg=tuple(rows[20][(w//2)*4:(w//2)*4+4]);points=[]
    for y in range(h):
        for x in range(w):
            r,g,b,a=rows[y][x*4:x*4+4];radius=((x-w/2)**2+(y-h/2)**2)**.5
            if radius<radius_limit and a>100 and r>bg[0]+8 and g>bg[1]-24 and b>bg[2]-24:
                points.append((x,y,(r,g,b,a)))
    if len(points)<30:raise ValueError('original button glyph mask not found')
    return bg,points


def original_prompt_glyph_pixels(rows,w,h):
    """Select only the old central letters; the disconnected white DDS outline stays untouched."""
    bg=tuple(rows[20][(w//2)*4:(w//2)*4+4]);remaining=set()
    for y in range(h):
        for x in range(w):
            r,g,b,a=rows[y][x*4:x*4+4]
            if a>100 and r>bg[0]+8 and g>bg[1]-24 and b>bg[2]-24:
                remaining.add((x,y))
    selected=[]
    while remaining:
        todo=[remaining.pop()];component=[]
        while todo:
            x,y=todo.pop();component.append((x,y))
            for dy in (-1,0,1):
                for dx in (-1,0,1):
                    if not dx and not dy:continue
                    point=(x+dx,y+dy)
                    if point in remaining:
                        remaining.remove(point);todo.append(point)
        xs=[x for x,_ in component];ys=[y for _,y in component]
        bounds=(min(xs),min(ys),max(xs),max(ys))
        # Snowdrop's white outside contour is one component touching the edge region. The
        # original letters are smaller, centered components; only those are erased.
        if (bounds[0]>=12 and bounds[1]>=18 and bounds[2]<=115 and bounds[3]<=109 and
                bounds[2]-bounds[0]+1<=100 and bounds[3]-bounds[1]+1<=92):
            selected.extend((x,y,tuple(rows[y][x*4:x*4+4])) for x,y in component)
    if len(selected)<30:raise ValueError('central button lettering could not be separated from the DDS contour')
    return bg,selected


def fitted_prompt_typography_mask(w,h,text,x_scale=1.0,y_scale=1.35):
    """Resample the supplied antialiased label mask into the original DDS button viewport."""
    sw,sh,source=prompt_typography_mask(text)
    dw=max(1,round(sw*x_scale));dh=max(1,round(sh*y_scale))
    if dw>w-24 or dh>h-24:
        raise ValueError(f'{text}: fitted prompt lettering leaves insufficient contour margin')
    x0=(w-dw)//2;y0=(h-dh)//2;mask=bytearray(w*h)
    for y in range(dh):
        sy=(y+0.5)*sh/dh-0.5;ylo=max(0,min(sh-1,int(sy)));yhi=min(sh-1,ylo+1);fy=max(0.0,min(1.0,sy-ylo))
        for x in range(dw):
            sx=(x+0.5)*sw/dw-0.5;xlo=max(0,min(sw-1,int(sx)));xhi=min(sw-1,xlo+1);fx=max(0.0,min(1.0,sx-xlo))
            a=source[ylo*sw+xlo]*(1-fx)+source[ylo*sw+xhi]*fx
            b=source[yhi*sw+xlo]*(1-fx)+source[yhi*sw+xhi]*fx
            mask[(y0+y)*w+x0+x]=round(a*(1-fy)+b*fy)
    return mask


def paint_icon(png: bytes, mark: str, disabled=False, scale=1.0, erase_radius=None,
               label_x_scale=1.0,label_y_scale=1.0,use_prompt_typography=False,
               preserve_prompt_outline=False) -> bytes:
    w,h,rows=png_read(png)
    # Keep the original disk and alpha; replace only the white/gray glyph in its center.
    if erase_radius is None:
        # Letter glyphs in the shoulder-shaped DDS can extend farther than the face-button letters.
        erase_radius=50 if mark in ('circle','cross','triangle','square','menu','view','options','share') else 62
    if preserve_prompt_outline:
        bg,candidates=original_prompt_glyph_pixels(rows,w,h)
    else:
        bg,candidates=original_glyph_pixels(rows,w,h,erase_radius)
    ink=tuple(sorted(c[2][k] for c in candidates)[len(candidates)//2] for k in range(3))+(255,)
    for x,y,(r,g,b,a) in candidates:
        i=x*4; rows[y][i:i+4]=bytes(bg)
    if mark in ('circle','cross','triangle','square','menu','view','options','share'):
        mask=shape_mask(w,h,mark,scale)
    elif use_prompt_typography:
        mask=fitted_prompt_typography_mask(w,h,mark,label_x_scale,label_y_scale)
    else:
        mask=vector_label_mask(w,h,mark,height_px=64*scale,stroke_px=11.5*scale,
                               x_scale=label_x_scale,y_scale=label_y_scale)
    for i,v in enumerate(mask):
        if not v:continue
        y,x=divmod(i,w);q=x*4;alpha=v
        for k in range(3): rows[y][q+k]=(ink[k]*alpha+rows[y][q+k]*(255-alpha)+127)//255
        rows[y][q+3]=max(rows[y][q+3],alpha)
    return png_write(w,h,rows)


def shoulder_trigger_label_scales(asset: str) -> tuple[float,float]:
    """Fit bumper and trigger labels to their original DDS viewport without changing its silhouette."""
    base=asset
    if base.endswith('-disabled.dds'):
        base=base[:-len('-disabled.dds')]+'.dds'
    if base in ('ui-button_l.dds','ui-button_r.dds','ui-button_zl.dds','ui-button_zr.dds'):
        # Keep the supplied typography width and stretch it vertically to match the hand-fitted
        # shoulder/trigger examples. The original continuous white outer contour is retained.
        return (1.0,1.35)
    return (1.0,1.0)


def paint_stick_icon(png: bytes, mark: str) -> bytes:
    """Replace only the centered L/R inside Snowdrop's original thumbstick ring."""
    w,h,rows=png_read(png)
    if (w,h)!=(128,128):raise ValueError('thumbstick prompt is not 128x128')
    interior=[]
    for y in range(43,86):
        for x in range(43,86):
            r,g,b,a=rows[y][x*4:x*4+4]
            if a>220 and ((x-64)**2+(y-64)**2)<22*22:interior.append((r,g,b))
    if len(interior)<100:raise ValueError('thumbstick interior background is not identifiable')
    from collections import Counter
    background=Counter(interior).most_common(1)[0][0]
    pixels=[]
    for y in range(h):
        for x in range(w):
            if ((x-64)**2+(y-64)**2)>=21*21:continue
            q=x*4;r,g,b,a=rows[y][q:q+4]
            if a>80 and max(abs(r-background[0]),abs(g-background[1]),abs(b-background[2]))>28:
                pixels.append((x,y,(r,g,b)))
    if len(pixels)<20:raise ValueError('thumbstick centre glyph was not found')
    ink=tuple(sorted(px[2][k] for px in pixels)[len(pixels)//2] for k in range(3))
    for x,y,_ in pixels:
        q=x*4;rows[y][q:q+4]=bytes((*background,255))
    mask=vector_label_mask(w,h,mark,height_px=24.0,stroke_px=5.5)
    for i,v in enumerate(mask):
        if not v:continue
        y,x=divmod(i,w);q=x*4
        for k in range(3):rows[y][q+k]=(ink[k]*v+rows[y][q+k]*(255-v)+127)//255
        rows[y][q+3]=max(rows[y][q+3],v)
    return png_write(w,h,rows)


def paint_icon_suffix(png: bytes, suffix: str) -> bytes:
    """Keep Snowdrop's original L/R glyph and add a compact B/1 marker for bumpers."""
    w,h,rows=png_read(png);mask=bytearray(w*h);glyph={'B':('110','101','110','101','110'),
        '1':('010','110','010','010','111')}[suffix];cell=2
    for gy,line in enumerate(glyph):
        for gx,on in enumerate(line):
            if on=='1':
                for yy in range(cell):
                    for xx in range(cell):mask[(42+gy*cell+yy)*w+54+gx*cell+xx]=255
    _,points=original_glyph_pixels(rows,w,h)
    ink=tuple(sorted(c[2][k] for c in points)[len(points)//2] for k in range(3))
    for y in range(h):
        for x in range(w):
            if not mask[y*w+x]:continue
            # A compact superscript keeps the native L/R artwork and its original style visible.
            dx=x+24;dy=y+13
            if dx>=w or dy>=h:continue
            i=dx*4
            for k in range(3):rows[dy][i+k]=ink[k]
            rows[dy][i+3]=255
    return png_write(w,h,rows)


def copy_face_glyph(destination_png: bytes, source_png: bytes, scale=0.50) -> bytes:
    """Transfer the original Nintendo letter pixels, proportionally inset for the fixed target SDF chunk."""
    w,h,dst=png_read(destination_png);sw,sh,src=png_read(source_png)
    if (w,h)!=(sw,sh):raise ValueError('face-button PNG dimensions differ')
    bg,dest_pixels=original_glyph_pixels(dst,w,h);background=bytes(bg);_,source_pixels=original_glyph_pixels(src,w,h)
    dest_pixels=[(x,y,bytes(pixel)) for x,y,pixel in dest_pixels]
    source_pixels=[(x,y,bytes(pixel)) for x,y,pixel in source_pixels]
    for x,y,_ in dest_pixels:dst[y][x*4:x*4+4]=background
    lookup={(x,y):pixel for x,y,pixel in source_pixels}
    for y in range(h):
        for x in range(w):
            sx=round(64+(x-64)/scale);sy=round(64+(y-64)/scale)
            pixel=lookup.get((sx,sy))
            if pixel:dst[y][x*4:x*4+4]=pixel
    return png_write(w,h,dst)


def copy_face_astc_blocks(destination: bytes, donor: bytes, astcenc: Path, temp: Path) -> bytes:
    """Swap Nintendo's original face-letter blocks between same-sized DDS images, for all six mips."""
    d_png=png_read(decode_top(destination,astcenc,temp))[2]
    s_png=png_read(decode_top(donor,astcenc,temp))[2]
    def bbox(rows):
        pts=[]
        for y in range(128):
            for x in range(128):
                r,g,b,a=rows[y][x*4:x*4+4];radius=((x-64)**2+(y-64)**2)**.5
                if radius<43 and a>100 and r>g-70 and g>b-100 and g>140:pts.append((x,y))
        if len(pts)<30:raise ValueError('original face-button letter mask not found')
        return (min(x for x,_ in pts),min(y for _,y in pts),max(x for x,_ in pts),max(y for _,y in pts))
    db,sb=bbox(d_png),bbox(s_png);x0=min(db[0],sb[0]);y0=min(db[1],sb[1]);x1=max(db[2],sb[2]);y1=max(db[3],sb[3])
    out=bytearray();cursor=0;bh0=block_height_mip0(32)
    for mip in range(6):
        size=max(1,128>>mip);blocks=(size+3)//4;bh=mip_block_height(blocks,bh0)
        ds=destination[cursor:cursor+MIP_SIZES[mip]];ss=donor[cursor:cursor+MIP_SIZES[mip]];cursor+=MIP_SIZES[mip]
        dl=bytearray(deswizzle_block_linear(blocks,blocks,ds,bh,16));sl=deswizzle_block_linear(blocks,blocks,ss,bh,16)
        bx0=(x0>>mip)//4;bx1=min(blocks-1,(x1>>mip)//4);by0=(y0>>mip)//4;by1=min(blocks-1,(y1>>mip)//4)
        for by in range(by0,by1+1):
            for bx in range(bx0,bx1+1):
                off=(by*blocks+bx)*16;dl[off:off+16]=sl[off:off+16]
        out.extend(swizzle_block_linear(blocks,blocks,bytes(dl),bh,16))
    if len(out)!=RAW_SIZE:raise ValueError('face glyph block swap did not preserve the six-mip ASTC payload size')
    return bytes(out)


def mip_down(w,h,rows):
    nw,nh=max(1,w//2),max(1,h//2);out=[]
    for y in range(nh):
        row=bytearray(nw*4)
        for x in range(nw):
            for c in range(4):
                vals=[rows[min(h-1,y*2+dy)][(min(w-1,x*2+dx))*4+c] for dy in (0,1) for dx in (0,1)]
                row[x*4+c]=(sum(vals)+2)//4
        out.append(row)
    return nw,nh,out


def encode_png(png: bytes, astcenc: Path, temp: Path, original_raw: bytes, quality='-medium', preserve_lower=False) -> bytes:
    w,h,rows=png_read(png)
    if (w,h)!=(128,128):raise ValueError(f'expected 128x128 icon, got {w}x{h}')
    if len(original_raw)!=RAW_SIZE:raise ValueError('original ASTC payload size is invalid')
    old_png=png_read(decode_top(original_raw,astcenc,temp))[2]
    changed=[(x,y) for y in range(h) for x in range(w)
             if rows[y][x*4:x*4+4]!=old_png[y][x*4:x*4+4]]
    if not changed:raise ValueError('symbol edit did not change any decoded pixels')
    x0=min(x for x,_ in changed);x1=max(x for x,_ in changed)
    y0=min(y for _,y in changed);y1=max(y for _,y in changed)
    payload=bytearray();bh0=block_height_mip0(32)
    source_offset=0
    for mip in range(6):
        size=max(1,128>>mip)
        if preserve_lower and mip:
            payload.extend(original_raw[source_offset:source_offset+MIP_SIZES[mip]])
            source_offset+=MIP_SIZES[mip];w,h,rows=mip_down(w,h,rows)
            continue
        inp=temp/f'in-{mip}.png';astc=temp/f'out-{mip}.astc'
        inp.write_bytes(png_write(w,h,rows))
        subprocess.run([str(astcenc),'-cs',str(inp),str(astc),'4x4',quality],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        blob=astc.read_bytes();linear=blob[16:];blocks=(size+3)//4
        if len(linear)!=blocks*blocks*16:raise ValueError('ASTC encoder produced an unexpected mip size')
        bh=mip_block_height(blocks,bh0);old_swizzled=original_raw[source_offset:source_offset+MIP_SIZES[mip]]
        old_linear=deswizzle_block_linear(blocks,blocks,old_swizzled,bh,16)
        source_offset+=MIP_SIZES[mip]
        # Re-encode only ASTC blocks touched by the new glyph. Retaining untouched native blocks keeps the
        # replacement visually faithful and within the fixed Zstd chunk allocation in the SDFData archive.
        bx0=max(0,(x0>>mip)//4);bx1=min(blocks-1,(x1>>mip)//4)
        by0=max(0,(y0>>mip)//4);by1=min(blocks-1,(y1>>mip)//4)
        merged=bytearray(old_linear)
        for by in range(by0,by1+1):
            for bx in range(bx0,bx1+1):
                block=(by*blocks+bx)*16;merged[block:block+16]=linear[block:block+16]
        payload.extend(swizzle_block_linear(blocks,blocks,bytes(merged),bh,16))
        w,h,rows=mip_down(w,h,rows)
    if len(payload)!=RAW_SIZE:raise ValueError(f'ASTC payload has {len(payload)} bytes, expected {RAW_SIZE}')
    return bytes(payload)


def decode_top(raw: bytes, astcenc: Path, temp: Path) -> bytes:
    if len(raw)!=RAW_SIZE:raise ValueError('button SDF chunk does not contain a 128x128x6 ASTC payload')
    blocks=32;bh0=block_height_mip0(blocks);linear=deswizzle_block_linear(blocks,blocks,raw[:MIP_SIZES[0]],mip_block_height(blocks,bh0),16)
    header=bytes.fromhex('13aba15c')+bytes([4,4,1,128,0,0,128,0,0,1,0,0])
    astc=temp/'base.astc';png=temp/'base.png';astc.write_bytes(header+linear)
    subprocess.run([str(astcenc),'-ds',str(astc),str(png)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    return png.read_bytes()


def padded_zstd(data: bytes, capacity: int) -> bytes:
    frames=[zstd.compress(data,level=level) for level in (19,22)]
    try:
        for strategy in (zstd.Strategy.btultra2,zstd.Strategy.btultra,zstd.Strategy.btopt):
            for search in (20,24,26):
                frames.append(zstd.compress(data,options={zstd.CompressionParameter.compression_level:22,
                    zstd.CompressionParameter.strategy:strategy,zstd.CompressionParameter.search_log:search}))
    except AttributeError:
        pass
    sizes=sorted(set(len(frame) for frame in frames))
    for frame in sorted(frames,key=len):
        if len(frame)+8>capacity:continue
        remain=capacity-len(frame)-8
        out=frame+struct.pack('<I',0x184D2A50)+struct.pack('<I',remain)+bytes(remain)
        if zstd.decompress(out)!=data:raise ValueError('padded SDF Zstd frame did not round-trip')
        return out
    raise ValueError(f'updated ASTC chunk does not fit original {capacity}-byte SDF chunk (Zstd sizes {sizes})')


def scan_frames(data: bytes):
    found={};p=0
    while True:
        p=data.find(b'\x28\xb5\x2f\xfd',p)
        if p<0:break
        start=p;p+=1
        try:
            length=zstd.get_frame_size(data[start:])
            if length<1 or start+length>len(data):continue
            raw=zstd.decompress(data[start:start+length]);digest=sha(raw)
            if digest in ASSET_SHA.values():
                if digest in found:raise ValueError('duplicate matching button payload in SDF archive')
                found[digest]=(start,length,raw)
        except (ValueError,zstd.ZstdError):continue
    missing=set(ASSET_SHA.values())-set(found)
    if missing:raise ValueError(f'button assets do not match this game archive ({len(missing)} required SDF chunks missing)')
    return found


def merged_frame_raw(data: bytes, frame):
    start,capacity,_=frame
    raw=zstd.decompress(data[start:start+capacity])
    if len(raw)!=RAW_SIZE:raise ValueError('modded button SDF chunk has an incompatible decoded size')
    return raw


def copy_rom_file(romfs_dir: Path, index: dict, name: str, destination: Path):
    entry=next((e for e in index['files'] if e['path']==name),None)
    if not entry:raise ValueError(f'RomFS index has no {name}')
    image=romfs_dir/'romfs.bin'
    with image.open('rb') as src,destination.open('wb') as out:
        src.seek(entry['offset']);remaining=entry['size']
        while remaining:
            b=src.read(min(1<<20,remaining))
            if not b:raise ValueError(f'truncated RomFS while reading {name}')
            out.write(b);remaining-=len(b)
    return entry


def selected_mod_bases(mods_dir: Path | None, ini: Path | None, rom_path: str):
    if not mods_dir or not mods_dir.is_dir():return []
    disabled=set();order=[]
    if ini and ini.is_file():
        section=''
        for line in ini.read_text(encoding='utf-8-sig',errors='replace').splitlines():
            s=line.strip()
            if s.startswith('[') and s.endswith(']'):section=s[1:-1].lower();continue
            if '=' not in s:continue
            k,v=(x.strip() for x in s.split('=',1))
            if section=='mods' and k.lower() in ('mods_disabled','totk_mods_disabled'):
                disabled={x.strip().casefold() for x in v.split('|') if x.strip()}
            if section=='mods' and k.lower() in ('mods_order','totk_mods_order'):
                order=[x.strip().casefold() for x in v.split('|') if x.strip()]
    candidates=[]
    for root in sorted((p for p in mods_dir.iterdir() if p.is_dir()),key=lambda p:p.name.casefold()):
        if root.name.casefold() in disabled:continue
        paths=(root/'romfs',root/'romfslite',root/'atmosphere'/'contents'/GAME_ID/'romfs',
               root/'contents'/GAME_ID/'romfs',root/GAME_ID/'romfs')
        for mod_root in paths:
            p=mod_root/Path(*rom_path.split('/'))
            if p.is_file():candidates.append((root.name,p));break
    if not candidates:return []
    def rank(item):
        name=item[0].casefold()
        return (order.index(name) if name in order else len(order),name)
    # Runtime order lists the winning mod first. Apply the lowest-priority copy first so the winner's
    # changed bytes take precedence when two mods edit the same ranges in this SDFData container.
    return sorted(candidates,key=rank,reverse=True)


def merge_mod_sdf(base: bytes, paths: list[Path]) -> bytes:
    mods=[path.read_bytes() for _mod_name,path in paths]
    if not mods:return base
    # A translation can add SDF table records, so its authoritative ToC may legitimately have a
    # different length from the original. A single resized replacement is safe as the starting
    # table/container for the button edit. If several active mods resize the same file, their
    # independent edits cannot be inferred from byte offsets; accept only byte-identical copies.
    if any(len(mod)!=len(base) for mod in mods):
        if all(mod==mods[0] for mod in mods[1:]):return mods[0]
        raise ValueError('multiple active SDF mods resize the same container differently; refusing an unsafe merge')
    merged=bytearray(base)
    for mod in mods:
        # RomFS mods replace the whole SDFData file. Merge only the ranges changed from the original so
        # independent Zstd chunks from a translation and another mod survive together.
        for off in range(0,len(base),1<<20):
            end=min(len(base),off+(1<<20));original=base[off:end];candidate=mod[off:end]
            if original==candidate:continue
            for i,(old,new) in enumerate(zip(original,candidate)):
                if old!=new:merged[off+i]=new
    return bytes(merged)


def _read_entry_bytes(romfs_dir: Path, index: dict, name: str, destination: Path) -> tuple[bytes, dict]:
    entry = copy_rom_file(romfs_dir, index, name, destination)
    return destination.read_bytes(), entry


def _entry_map(toc: SdfToc) -> dict[str, object]:
    prefix = 'moria/baked/art/ui/button/'
    found = {}
    for entry in toc.entries:
        if entry.part == 208 and entry.name.startswith(prefix):
            short = entry.name[len(prefix):]
            if short in found:
                raise ValueError(f'duplicate button asset in SDF table: {short}')
            found[short] = entry
    return found


def _raw_asset(data: bytes, entry, zstd) -> bytes:
    packed = data[entry.offset:entry.offset + entry.stored_size]
    if len(packed) != entry.stored_size:
        raise ValueError(f'{entry.name}: SDF chunk is truncated')
    raw = zstd.decompress(packed)
    if len(raw) != entry.decoded_size:
        raise ValueError(f'{entry.name}: decoded size disagrees with SDF table')
    return raw


def _swap_face_set(data: bytes, entries: dict, changed: dict, astcenc: Path, work_dir: Path) -> None:
    pairs = (('ui-button_a.dds', 'ui-button_b.dds'), ('ui-button_x.dds', 'ui-button_y.dds'),
             ('ui-button_a-disabled.dds', 'ui-button_b-disabled.dds'),
             ('ui-button_x-disabled.dds', 'ui-button_y-disabled.dds'))
    for left, right in pairs:
        a, b = entries[left], entries[right]
        araw, braw = _raw_asset(data, a, zstd), _raw_asset(data, b, zstd)
        changed[a.name] = copy_face_astc_blocks(araw, braw, astcenc, work_dir)
        changed[b.name] = copy_face_astc_blocks(braw, araw, astcenc, work_dir)


def generate(romfs_dir: Path, output_root: Path, astcenc: Path, mods_dir: Path | None=None,
             ini: Path | None=None, work_dir: Path | None=None):
    romfs_dir=romfs_dir.resolve();output_root=output_root.resolve();astcenc=astcenc.resolve()
    if not astcenc.is_file():raise ValueError(f'ARM astcenc is missing: {astcenc}')
    index=json.loads((romfs_dir/'index.json').read_text(encoding='utf-8'))
    work_dir=(work_dir or Path(tempfile.mkdtemp(prefix='xr-snowdrop-prompts-'))).resolve()
    work_dir.mkdir(parents=True,exist_ok=True)
    data_base, data_entry = _read_entry_bytes(romfs_dir,index,ROM_PATH,work_dir/'source.sdfdata')
    toc_base, toc_entry = _read_entry_bytes(romfs_dir,index,TOC_PATH,work_dir/'source.sdftoc')
    data_mods=selected_mod_bases(mods_dir,ini,ROM_PATH)
    toc_mods=selected_mod_bases(mods_dir,ini,TOC_PATH)
    # Active translation bytes in both SDF files are merged before the prompt edit. The merge is range based
    # and refuses differently sized files, so independent language and glyph chunks can coexist.
    merged_data=merge_mod_sdf(data_base,data_mods)
    merged_toc_blob=merge_mod_sdf(toc_base,toc_mods)
    toc=SdfToc(merged_toc_blob)
    entries=_entry_map(toc)
    must_have=('ui-button_a.dds','ui-button_b.dds','ui-button_x.dds','ui-button_y.dds',
        'ui-button_a-disabled.dds','ui-button_b-disabled.dds','ui-button_x-disabled.dds','ui-button_y-disabled.dds',
        'ui-button_l.dds','ui-button_r.dds','ui-button_zl.dds','ui-button_zr.dds',
        'ui-button_plusbutton.dds','ui-button_minusbutton.dds',
        'ui-button_l-disabled.dds','ui-button_r-disabled.dds','ui-button_zl-disabled.dds',
        'ui-button_zr-disabled.dds','ui-button_plusbutton-disabled.dds','ui-button_minusbutton-disabled.dds',
        'icon_for_gamepa_stick_l.dds','icon_for_gamepa_stick_r.dds',
        'icon_for_gamepa_stick_l-disabled.dds','icon_for_gamepa_stick_r-disabled.dds')
    missing=[name for name in must_have if name not in entries]
    if missing:raise ValueError(f'SDF table lacks required prompt assets: {", ".join(missing)}')
    # Validate ASTC format/mips before creating any package. In this build DXGI 142 is ASTC 5x5 UNORM;
    # the header/length check below independently confirms the Tegra-swizzled byte layout.
    raw_assets={name:_raw_asset(merged_data,entries[name],zstd) for name in must_have}
    infos={name:dds_info(toc,entries[name],raw_assets[name]) for name in must_have}
    if (infos['icon_for_gamepa_stick_l.dds'].block_w,infos['icon_for_gamepa_stick_l.dds'].block_h)!=(5,5):
        raise ValueError('analog-stick prompt is not the measured ASTC 5x5 asset')

    labels={
        'xbox':{'ui-button_l.dds':'LB','ui-button_r.dds':'RB','ui-button_zl.dds':'LT','ui-button_zr.dds':'RT',
                'ui-button_plusbutton.dds':'menu','ui-button_minusbutton.dds':'view',
                'icon_for_gamepa_stick_l.dds':'LS','icon_for_gamepa_stick_r.dds':'RS'},
        'playstation':{'ui-button_l.dds':'L1','ui-button_r.dds':'R1','ui-button_zl.dds':'L2','ui-button_zr.dds':'R2',
                       'ui-button_plusbutton.dds':'options','ui-button_minusbutton.dds':'share',
                       'icon_for_gamepa_stick_l.dds':'L3','icon_for_gamepa_stick_r.dds':'R3'},
    }
    for style in ('xbox','playstation'):
        for name,label in list(labels[style].items()):
            disabled=name.replace('.dds','-disabled.dds')
            if disabled in entries:labels[style][disabled]=label
    out={}
    original_hashes={}
    with (romfs_dir/'romfs.bin').open('rb') as stream:
        for name,entry in ((ROM_PATH,data_entry),(TOC_PATH,toc_entry)):
            h=hashlib.sha256();stream.seek(entry['offset']);remaining=entry['size']
            while remaining:
                b=stream.read(min(1<<20,remaining))
                if not b:raise ValueError(f'RomFS truncated while hashing {name}')
                h.update(b);remaining-=len(b)
            original_hashes[name]=h.hexdigest()
    for (style,layout),folder in FOLDERS.items():
        changed={}
        if style=='xbox' and layout=='nintendo':
            # The controller-layout preference is independent of icon style. Only native Nintendo glyph
            # content is remapped between the two physical face-button layouts; its original artwork is copied.
            _swap_face_set(merged_data,entries,changed,astcenc,work_dir)
        if style=='playstation':
            mapping=({'ui-button_a.dds':'circle','ui-button_b.dds':'cross','ui-button_x.dds':'triangle','ui-button_y.dds':'square'}
                     if layout=='nintendo' else {'ui-button_a.dds':'cross','ui-button_b.dds':'circle',
                                                'ui-button_x.dds':'square','ui-button_y.dds':'triangle'})
            for name,shape in mapping.items():
                for asset in (name,name.replace('.dds','-disabled.dds')):
                    raw=raw_assets[asset];info=infos[asset]
                    png=decode_asset_top(raw,info,astcenc,work_dir)
                    edited=paint_icon(png,shape,scale=1.0)
                    changed[entries[asset].name]=encode_icon(edited,raw,info,astcenc,work_dir,png_read,png_write,'-medium')
        if style in labels:
            for name,label in labels[style].items():
                if name not in entries:raise ValueError(f'{style}: required button asset is missing: {name}')
                raw=raw_assets[name];info=infos[name]
                png=decode_asset_top(raw,info,astcenc,work_dir)
                if name.startswith('icon_for_gamepa_stick_'):
                    edited=paint_stick_icon(png,label)
                else:
                    # Smooth, bold strokes match the guide while fitting two-character labels
                    # inside the original blue face. Bumpers and triggers preserve the supplied
                    # label width and use a vertical stretch for their dedicated viewports.
                    sx,sy=shoulder_trigger_label_scales(name)
                    use_reference_typography=name in (
                        'ui-button_l.dds','ui-button_r.dds','ui-button_zl.dds','ui-button_zr.dds',
                        'ui-button_l-disabled.dds','ui-button_r-disabled.dds',
                        'ui-button_zl-disabled.dds','ui-button_zr-disabled.dds')
                    edited=paint_icon(png,label,scale=0.82 if len(label)<=2 else 1.0,
                                      label_x_scale=sx,label_y_scale=sy,
                                      use_prompt_typography=use_reference_typography,
                                      preserve_prompt_outline=use_reference_typography)
                changed[entries[name].name]=encode_icon(edited,raw,info,astcenc,work_dir,png_read,png_write,'-medium')
        variant,variant_toc,repack=repack_button_group(merged_data,toc,changed,zstd)
        folder_path=output_root/folder
        for name,data in ((ROM_PATH,variant),(TOC_PATH,variant_toc)):
            target=folder_path/Path(*name.split('/'))
            target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
        manifest=folder_path/'manifest.tsv'
        rows=[f'{name}\t{len(data)}\t{sha(data)}\t{original_hashes[name]}'
              for name,data in ((ROM_PATH,variant),(TOC_PATH,variant_toc))]
        sources=[]
        for rel, selected in ((ROM_PATH,data_mods),(TOC_PATH,toc_mods)):
            sources.extend(f'# xrabbids-sdf-mod\t{rel}\t{sha_file(path)}' for _mod_name,path in selected)
        manifest.write_text('\n'.join(rows+sources)+'\n',encoding='ascii',newline='\n')
        out[folder]={'files':2,'overlay_sha256':{ROM_PATH:sha(variant),TOC_PATH:sha(variant_toc)},
                     'base_sha256':original_hashes,'merged_mods':sorted({name for name,_path in data_mods+toc_mods}),
                     'fallback_assets':[],'repacked_button_group':repack,
                     'modified_assets':[Path(name).name for name in sorted(changed)]}
    validate(output_root,index)
    return out


def validate(root: Path,index: dict):
    for folder in FOLDERS.values():
        path=root/folder/'manifest.tsv'
        if not path.is_file():raise ValueError(f'{folder}: manifest.tsv missing')
        rows=[line.split('\t') for line in path.read_text(encoding='ascii').splitlines() if line and not line.startswith('#')]
        if len(rows)!=2 or any(len(row)!=4 for row in rows):raise ValueError(f'{folder}: manifest must list the SDF data and table')
        names=set()
        for name,size,overlay_hash,original_hash in rows:
            e=next((x for x in index['files'] if x['path']==name),None)
            data=(root/folder/Path(*name.split('/'))).read_bytes()
            if name not in (ROM_PATH,TOC_PATH) or name in names:raise ValueError(f'{folder}: unexpected or duplicate manifest path {name}')
            names.add(name)
            if not e or len(data)!=int(size) or sha(data)!=overlay_hash:raise ValueError(f'{folder}: overlay manifest integrity failed for {name}')
            if len(original_hash)!=64 or len(overlay_hash)!=64:raise ValueError(f'{folder}: SHA-256 field is invalid')
        if names!={ROM_PATH,TOC_PATH}:raise ValueError(f'{folder}: manifest omits an SDF dependency')


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--romfs',type=Path,required=True);ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--astcenc',type=Path,required=True);ap.add_argument('--mods',type=Path);ap.add_argument('--ini',type=Path)
    ap.add_argument('--work',type=Path)
    a=ap.parse_args()
    result=generate(a.romfs,a.out,a.astcenc,a.mods,a.ini,a.work)
    if a.work:
        a.work.mkdir(parents=True,exist_ok=True)
        (a.work/'prepare-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
