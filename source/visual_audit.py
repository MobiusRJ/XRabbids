"""Bounded inspection of the runtime's own RGBA8, filter-zero PNG writer."""
import hashlib
import struct
import zlib

ORDINALS=(1,30,120,300,600,900)
SAMPLES=tuple(f'visual_{n:04d}.png' for n in ORDINALS)


def decode_png(path):
    if path.stat().st_size>150*1024*1024:
        raise ValueError('PNG exceeds diagnostic size limit')
    data=path.read_bytes()
    if data[:8]!=b'\x89PNG\r\n\x1a\n':raise ValueError('invalid PNG signature')
    pos=8;dims=None;compressed=[];ended=False
    while pos+12<=len(data):
        size,kind=struct.unpack_from('>I4s',data,pos)
        end=pos+12+size
        if end>len(data):raise ValueError('truncated PNG')
        body=data[pos+8:end-4]
        if zlib.crc32(kind+body)!=int.from_bytes(data[end-4:end],'big'):raise ValueError('PNG CRC mismatch')
        if kind==b'IHDR':
            if dims is not None or pos!=8 or size!=13:raise ValueError('invalid PNG header')
            w,h,depth,color,comp,flt,interlace=struct.unpack('>IIBBBBB',body)
            if not (0<w<=8192 and 0<h<=8192 and w*h<=32_000_000 and (depth,color,comp,flt,interlace)==(8,6,0,0,0)):
                raise ValueError('unsupported diagnostic PNG layout')
            dims=(w,h)
        elif kind==b'IDAT':compressed.append(body)
        elif kind==b'IEND':
            if size or end!=len(data):raise ValueError('invalid PNG end')
            ended=True;break
        pos=end
    if not dims or not compressed or not ended:raise ValueError('incomplete PNG')
    w,h=dims;stride=1+4*w;expected=stride*h
    d=zlib.decompressobj();raw=d.decompress(b''.join(compressed),expected+1)
    if len(raw)!=expected or not d.eof or d.unused_data or d.unconsumed_tail:raise ValueError('invalid PNG data length')
    if any(raw[::stride]):raise ValueError('unexpected PNG row filter')
    return w,h,raw


def inspect_png(path):
    w,h,raw=decode_png(path)
    stride=1+4*w
    data=path.read_bytes()
    nonblack=0;max_rgb=0
    try:import numpy as np
    except ImportError:np=None
    if np is not None:
        rgb=np.frombuffer(raw,dtype=np.uint8).reshape(h,stride)[:,1:].reshape(h,w,4)[:,:,:3]
        max_rgb=int(rgb.max());nonblack=int(np.count_nonzero(np.any(rgb!=0,axis=2)))
    else:
        for y in range(h):
            row=raw[y*stride+1:(y+1)*stride]
            rr,gg,bb=row[0::4],row[1::4],row[2::4]
            max_rgb=max(max_rgb,max(rr),max(gg),max(bb))
            nonblack+=sum(bool(a|b|c) for a,b,c in zip(rr,gg,bb))
    return {'dimensions':[w,h],'sha256':hashlib.sha256(data).hexdigest(),'nonblack_pixels':nonblack,'total_pixels':w*h,'max_rgb':max_rgb,'all_black':nonblack==0}


def inspect_captures(out):
    result=[]
    for ordinal,name in zip(ORDINALS,SAMPLES):
        path=out/name;row={'frame':ordinal,'file':name,'available':path.is_file()}
        if row['available']:
            try:row.update(inspect_png(path),valid=True)
            except (OSError,ValueError,zlib.error,struct.error) as e:row.update(valid=False,error=str(e))
        result.append(row)
    return result
