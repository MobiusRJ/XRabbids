"""Compare NVN control tails in an existing XRabbids input cache, without modifying it."""
import argparse,collections,hashlib,pathlib,struct
p=argparse.ArgumentParser();p.add_argument('cache',type=pathlib.Path);p.add_argument('--limit',type=int,default=4000);a=p.parse_args()
count=zero=code=other=different=0;groups={}
for f in a.cache.glob('*.in'):
 with f.open('rb') as s:
  h=s.read(24)
  if len(h)!=24:continue
  _,_,stage,length,c1,answers=struct.unpack('<6I',h)
  if answers>4096:continue
  s.seek(24+answers);ctl=s.read(0x880);shader=s.read(0x48)
 if len(ctl)!=0x880 or ctl[:4]!=bytes.fromhex('34127698') or struct.unpack_from('<I',ctl,0x20)[0]!=0x838:continue
 count+=1;tail=ctl[0x838:];zero+=not any(tail);code+=tail==shader;other+=bool(any(tail) and tail!=shader)
 key=hashlib.sha256(ctl[:0x838]).digest();old=groups.setdefault(key,tail);different+=old!=tail
 if count>=a.limit:break
print('controls',count,'zero_tail',zero,'tail_equals_code',code,'other_tail',other,'same_control_different_tail',different)
