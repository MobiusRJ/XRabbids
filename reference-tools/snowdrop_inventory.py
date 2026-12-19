"""Kingdom Battle BERG inventory, readers from NXNative (MIT, seedds 2026)."""
import hashlib,json,re,struct,zlib
from pathlib import Path
from shader_binary import CS_MAGIC,CTL_MAGIC,GFX_MAGIC,check,nvn2_ctl,nvn2_stage,red,sph_stage,zstd_mod
ZSTD_MAGIC=bytes.fromhex("28b52ffd")
SNOWDROP_RECORD=rb"[\xc5\xc6]\x00\xcd\xab"
SNOWDROP_CACHE=b"\xd4\x00\xcd\xab"
ZLIB_HEADERS=re.compile(b"|".join(re.escape(bytes((cmf,flg))) for cmf in range(8,0x79,16) for flg in range(256) if not flg&32 and (cmf*256+flg)%31==0))
SNOWDROP_LZ4_MAGIC=b"\x91\xd9\xcd\xbb"
SNOWDROP_LZ4_HEADER=struct.Struct("<4s4I")
SNOWDROP_BLOCK=0x10000

def glslc_stage(ctl, code):
    """A GLSLC output's stage, from its code area's header (graphics: the SPH's stage bits), or compute when the code has no header and the control's thread group (+0x748) is filled"""
    if nvn2_ctl(ctl): return nvn2_stage(ctl, code)
    headerless_cs = code[:4] not in (CS_MAGIC, GFX_MAGIC) and len(ctl) >= 0x754 and all(struct.unpack_from('<3I', ctl, 0x748))
    return 'cs' if code[:4] == CS_MAGIC or headerless_cs else sph_stage(code) if code[:4] == GFX_MAGIC and len(code) >= 0x34 else None

def snowdrop_wrapped(d, label):
    """Shader cache records can themselves be SDF zstd chunks. Peek at the decoded header of each frame, and finish only frames starting with a cache record, not other assets.
    Incremental input keeps false frame magics and a large enclosing slice from causing an unbounded copy of all trailing bytes."""
    zstd = zstd_mod()
    for m in re.finditer(re.escape(ZSTD_MAGIC), d):
        h = pos = m.start(); dec = zstd.ZstdDecompressor(); head = b''
        try:
            while len(head) < 20 and not dec.eof:
                chunk = d[pos:pos + 0x20000] if dec.needs_input else b''
                if dec.needs_input and not chunk: break
                pos += len(chunk); head += dec.decompress(chunk, 20 - len(head))
        except zstd.ZstdError: continue   # a magic inside another compressed asset
        if len(head) != 20 or not re.match(SNOWDROP_RECORD, head): continue
        parts = [head]
        try:
            while not dec.eof:
                chunk = d[pos:pos + 0x20000] if dec.needs_input else b''
                if dec.needs_input and not chunk: red(f'{label} Snowdrop chunk @{h:#x}: truncated frame')
                pos += len(chunk); parts.append(dec.decompress(chunk))
        except zstd.ZstdError as e: red(f'{label} Snowdrop chunk @{h:#x}: {e}')
        yield h, pos - len(dec.unused_data), b''.join(parts)

def snowdrop_objects(raw, where):
    """The shader objects of one decoded Snowdrop cache record: each GLSLC control section sits immediately before its code area; control +0x20 and +0x704 give their lengths"""
    out = []
    for cm in re.finditer(re.escape(CTL_MAGIC), raw):
        c = cm.start()
        if c + 0x708 > len(raw): continue
        nc, nk = struct.unpack_from('<I', raw, c + 0x20)[0], struct.unpack_from('<I', raw, c + 0x704)[0]
        if nc < 0x760 or nc & 3 or nk < 0x34 or c + nc + nk > len(raw): continue
        ctl, code = raw[c:c + nc], raw[c + nc:c + nc + nk]
        st = glslc_stage(ctl, code)
        if st and not check(where, st, ctl, code): out.append((f'{where}:{c:#x}', st, ctl, code))
    return out

def snowdrop_zlib(d, label):
    """Older SDF data slices (South Park: The Fractured But Whole, SDF version 22) store each shader cache file (camel/shadercache/nx/*.mcache) as a bare zlib stream,
    without the 20-byte c5 / c6 record header: the data slice holds only the stream, at the offset its table of contents gives. Its decoded head is a 0xabcd00d4 record, and the shader objects
    inside have the same layout as in the c5 / c6 records. Find each stream by its zlib header (CMF / FLG check) and a peek at the first decoded bytes, then decode it in full: the
    base game's slice sdf-A-0200 holds 1,994 of them, matching the game's own _DataPartList.txt. A file over 64 KB is a run of 64 KB streams, decoded one after another up to the length in its head. A cheap peek rejects the other assets; bytes inside a decoded record are skipped by position"""
    out, mv, end = [], memoryview(d), 0
    for m in ZLIB_HEADERS.finditer(d):
        h = m.start()
        if h < end or h + 26 > len(d): continue
        dec = zlib.decompressobj()
        try: head = dec.decompress(mv[h:h + 256], 20)
        except zlib.error: continue
        if len(head) < 20 or head[:4] != SNOWDROP_CACHE or head[8:12] != bytes(4) or head[12:16] != head[16:20]: continue   # +4: the record's kind (0x13c, 0x65, ...)
        nraw = struct.unpack_from('<I', head, 12)[0] + 20   # the length after the 20-byte header
        parts, got, pos = [], 0, h
        while got < nraw:   # a file over 64 KB is stored as consecutive zlib streams of 64 KB each (the list's Block column)
            size = min(nraw - got, 0x10000)
            dec, lim = zlib.decompressobj(), min(pos + size + 0x500, len(d))
            try: part = dec.decompress(mv[pos:lim], size + 1)
            except zlib.error as e: red(f'{label} Snowdrop zlib record @{h:#x}, block @{pos:#x}: {e}')
            if len(part) != size or not dec.eof: red(f'{label} Snowdrop zlib record @{h:#x}: block @{pos:#x} did not finish at {size} raw bytes')
            parts.append(part); got += size; pos = lim - len(dec.unused_data)
        end = pos
        out += snowdrop_objects(b''.join(parts), f'{label}#SDFZLIB@{h:#x}')
    return out

def lz4_sequence_length(d, pos, n):
    if n == 15:
        while True:
            extra = d[pos]; pos += 1; n += extra
            if extra != 255: break
    return n, pos

def snowdrop_lz4_block(d, pos, size, *, prefix=False):
    """Decode one raw LZ4 block and return its end, or decode just enough to check a cache header."""
    out = bytearray()
    while True:
        token = d[pos]; pos += 1
        literals, pos = lz4_sequence_length(d, pos, token >> 4)
        remaining = size - len(out)
        if pos + literals > len(d) or (literals > remaining and not prefix):
            raise ValueError('literal run exceeds the block')
        out.extend(d[pos:pos + min(literals, remaining)])
        pos += literals
        if len(out) == size: return pos, bytes(out)

        distance = d[pos] | d[pos + 1] << 8; pos += 2
        if not 0 < distance <= len(out): raise ValueError('invalid match distance')
        length, pos = lz4_sequence_length(d, pos, token & 15)
        length += 4
        remaining = size - len(out)
        if length >= remaining and not prefix: raise ValueError('block ends in a match')
        length = min(length, remaining)
        start = len(out) - distance
        match = out[start:start + min(distance, length)]
        out.extend(match * (length // len(match)))
        out.extend(match[:length % len(match)])
        if len(out) == size: return pos, bytes(out)

def snowdrop_lz4_shaders(d, label):
    """SDF v23 cache files are raw LZ4 blocks of at most 64 KiB decoded, with no lengths between blocks.
    The first block puts the cache magic in its initial literal run. The decoded 20-byte header gives the full record length.
    Decode the header before trusting its size, then continue one block at a time and skip candidates inside the stored record.
    """
    out, end = [], 8
    for m in re.finditer(re.escape(SNOWDROP_LZ4_MAGIC), d):
        start = m.start() - 1
        if start < end or not 4 <= d[start] >> 4 < 15: continue
        try: _, header = snowdrop_lz4_block(d, start, SNOWDROP_LZ4_HEADER.size, prefix=True)
        except (IndexError, ValueError): continue   # a literal magic inside an unrelated asset
        magic, _, zero, body, reserved = SNOWDROP_LZ4_HEADER.unpack(header)
        if magic != SNOWDROP_LZ4_MAGIC or zero or reserved or body < 0x760: continue
        where = f'{label}#SNOWDROP@{start:#x}'
        size = body + SNOWDROP_LZ4_HEADER.size
        if size > min(16 << 20, (len(d) - start) * 255): red(f'{where}: invalid LZ4 cache length {size}')
        parts, end = [], start
        try:
            for offset in range(0, size, SNOWDROP_BLOCK):
                end, block = snowdrop_lz4_block(d, end, min(SNOWDROP_BLOCK, size - offset))
                parts.append(block)
        except (IndexError, ValueError) as e: red(f'{where}: incomplete LZ4 cache block at {end:#x}: {e}')
        out.extend(snowdrop_objects(b''.join(parts), where))
    return out

def snowdrop_shaders(d, label, wrapped=True):
    """Snowdrop's BERG data slices: compressed shader records have a 20-byte header {0xabcd00c5 / 0xabcd00c6, flags, 0, raw length, stored length}, then zlib / zstd data.
    Kingdom Battle uses c5 with zlib (0x838-byte controls, including headerless compute), sometimes inside another zstd chunk; Sparks of Hope uses c6 with zstd. Their shader section layout is the same.
    The shader object inside keeps each control section immediately before its code area; its own +0x20 and +0x704 give their lengths. Both sections are byte-packed, without alignment.
    Sparks of Hope's base shader slice has 17,931 records with 18,016 stages (85 hold a second stage), and its update slice adds 443 records. Other assets use bare zstd frames or
    uncompressed data without this header. Some cache records are wrapped in zstd chunks; only decoded frames starting with the cache header are shader assets. Shader programs hold one stage; pairs are selected at draw time.
    Scan by the record header and peek at decoded chunk headers, not by slice names: compressed bytes can contain a coincidental frame header, which is not another asset."""
    chunks = list(snowdrop_wrapped(d, label)) if wrapped else []
    out = [] if not wrapped else snowdrop_zlib(d, label); ci = 0
    if wrapped and d[:8] == b'BERG\x17\0\0\0': out.extend(snowdrop_lz4_shaders(d, label))
    for m in re.finditer(SNOWDROP_RECORD, d):
        h = m.start()
        while ci < len(chunks) and h >= chunks[ci][1]: ci += 1
        if ci < len(chunks) and h >= chunks[ci][0]: continue   # literal bytes inside a zstd block are not a separately stored record
        if h + 24 > len(d): continue
        zstd = d[h] == 0xc6
        if zstd:
            if d[h + 20:h + 24] != ZSTD_MAGIC: continue
        elif d[h + 20] & 0xf != 8 or int.from_bytes(d[h + 20:h + 22], 'big') % 31: continue
        nraw, nstored = struct.unpack_from('<II', d, h + 12)
        if not nstored or h + 20 + nstored > len(d): red(f'{label} Snowdrop record @{h:#x}: stored bytes out of bounds')
        stored = d[h + 20:h + 20 + nstored]
        raw = zstd_mod().decompress(stored) if zstd else zlib.decompress(stored)
        if len(raw) != nraw: red(f'{label} Snowdrop record @{h:#x}: expected {nraw} raw bytes, got {len(raw)}')
        out += snowdrop_objects(raw, f'{label}#SNOWDROP@{h:#x}')
    for h, _, raw in chunks:
        out += snowdrop_shaders(raw, f'{label}#SDFZSTD@{h:#x}', wrapped=False)
    return out

def programs(romfs,progress=lambda *args:None):
    romfs=Path(romfs)
    if (romfs/'romfs.bin').is_file() and (romfs/'index.json').is_file():
        index=json.loads((romfs/'index.json').read_text(encoding='utf-8'))
        rows=[e for e in index['files'] if e['path'].lower().endswith('.sdfdata')]
        seen=set()
        with (romfs/'romfs.bin').open('rb') as image:
            for i,e in enumerate(rows,1):
                image.seek(e['offset']);head=image.read(min(4,e['size']))
                if head==b'BERG':
                    data=head+image.read(e['size']-len(head))
                    if len(data)!=e['size']:raise ValueError('Arquivo truncado no RomFS: '+e['path'])
                    for where,stage,ctl,code in snowdrop_shaders(data,e['path']):
                        key=hashlib.sha256(stage.encode()+ctl+code).hexdigest()
                        if key not in seen:
                            seen.add(key)
                            yield key,stage,where,ctl,code
                progress(i,len(rows))
        return
    files=[]
    for p in Path(romfs).rglob("*"):
        if p.is_file() and p.suffix.lower()==".sdfdata":
            with p.open("rb") as f: head=f.read(4)
            if head==b"BERG": files.append(p)
    seen=set()
    for i,p in enumerate(sorted(files),1):
        for where,stage,ctl,code in snowdrop_shaders(p.read_bytes(),p.name):
            key=hashlib.sha256(stage.encode()+ctl+code).hexdigest()
            if key not in seen:
                seen.add(key)
                yield key,stage,where,ctl,code
        progress(i,len(files))

def inventory(romfs,out,progress=lambda *args:None):
    records={}
    for key,stage,where,ctl,code in programs(romfs,progress):
        records[key]={"stage":stage,"source":where,"control_bytes":len(ctl),"code_bytes":len(code)}
    files={v['source'].split('#')[0] for v in records.values()}
    result={"format":1,"game":"1.9.589692","berg_files_with_shaders":len(files),"stages":records}
    Path(out).write_text(json.dumps(result,indent=1),encoding="utf-8")
    return result
