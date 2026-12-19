"""Collect bounded, reduced-size previews from the upstream vk_dump facility.
Raw GPU image statistics are kept separately; preview pixels are not raw GPU values.
"""
import re, struct, zlib, hashlib
from visual_audit import decode_png

DUMP_FRAME=300
PREVIEW_EDGE=320
PREVIEW_BUDGET=24*1024*1024
MAX_TEXT=32*1024*1024


def png_chunk(tag,data):
    return struct.pack('>I',len(data))+tag+data+struct.pack('>I',zlib.crc32(tag+data))


def preview(path):
    w,h,raw=decode_png(path)
    # Point sampling preserves the input range; never interpret this thumbnail as full image statistics.
    scale=max(1,max(w,h)/PREVIEW_EDGE)
    nw,nh=max(1,int(w/scale)),max(1,int(h/scale))
    stride=1+w*4
    xs=[min(w-1,int((x+.5)*w/nw)) for x in range(nw)]
    data=bytearray()
    for y in range(nh):
        start=min(h-1,int((y+.5)*h/nh))*stride+1
        data.append(0)
        for x in xs:data.extend(raw[start+4*x:start+4*x+4])
    out=b'\x89PNG\r\n\x1a\n'+png_chunk(b'IHDR',struct.pack('>IIBBBBB',nw,nh,8,6,0,0,0))+png_chunk(b'IDAT',zlib.compress(data,6))+png_chunk(b'IEND',b'')
    return out,[w,h],[nw,nh]


def collect(run_dir, log_path):
    dump=run_dir/'render_targets'; previews=run_dir/'previews';previews.mkdir(exist_ok=True)
    result={'requested_frame':DUMP_FRAME,'dump_finished':False,'raw_stats_present':False,'pass_log_present':False,'previews':[],'omitted':[],'raw_png_count':0}
    if log_path.is_file():
        with log_path.open(encoding='utf-8',errors='replace') as f:
            for line in f:
                if re.search(r'vk_dump: frame 300: \d+ passes and dispatches',line):result['dump_finished']=True
    for name,key in [('images.txt','raw_stats_present'),('passes.txt','pass_log_present')]:
        p=dump/name;result[key]=p.is_file() and 0<p.stat().st_size<=MAX_TEXT
    # Prioritize render targets and storage images over sampled textures, and untonemapped before previews.
    def priority(p):
        return (not bool(re.search(r'_(?:t[0-7]|td|img\d+)_',p.name)),p.name.endswith('_tm.png'),p.name)
    files=sorted(dump.glob('pass_*.png'),key=priority) if dump.is_dir() else []
    result['raw_png_count']=len(files);total=0
    for p in files:
        if total>=PREVIEW_BUDGET:
            result['omitted'].append({'file':p.name,'reason':'preview budget'});continue
        try:
            data,dims,small=preview(p)
            if total+len(data)>PREVIEW_BUDGET:
                result['omitted'].append({'file':p.name,'reason':'preview budget'});continue
            (previews/p.name).write_bytes(data);total+=len(data)
            result['previews'].append({'file':p.name,'original_dimensions':dims,'preview_dimensions':small,'sha256':hashlib.sha256(data).hexdigest()})
        except (OSError,ValueError,zlib.error,struct.error) as e:result['omitted'].append({'file':p.name,'reason':str(e)})
    result['preview_bytes']=total
    result['diagnostic_complete']=result['dump_finished'] and result['raw_stats_present'] and result['pass_log_present'] and any(re.search(r'_(?:t[0-7]|td|img\d+)_',row['file']) for row in result['previews'])
    return result


def bundle_files(run_dir, report):
    for name,key in [('images.txt','raw_stats_present'),('passes.txt','pass_log_present')]:
        if report.get(key):yield run_dir/'render_targets'/name,'render_targets/'+name
    for row in report.get('previews',[]):
        name=row['file'];yield run_dir/'previews'/name,'render_targets/previews/'+name
