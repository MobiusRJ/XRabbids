"""Compare existing input cache entries to a private Snowdrop inventory; read-only."""
import argparse,pathlib,struct,hashlib,json
p=argparse.ArgumentParser();p.add_argument('cache',type=pathlib.Path);p.add_argument('inventory',type=pathlib.Path);p.add_argument('--limit',type=int,default=4000);a=p.parse_args();keys=set(json.loads(a.inventory.read_text())['stages']);stages={0:'vs',4:'ps',5:'cs'};total=match=0
for f in a.cache.glob('*.in'):
 with f.open('rb') as s:
  h=s.read(24)
  if len(h)!=24:continue
  _,_,stage,length,c1,n=struct.unpack('<6I',h)
  if stage not in stages or n>4096 or length>10_000_000:continue
  s.seek(24+n);ctl=s.read(0x880);code=s.read(length)
 if len(ctl)!=0x880 or len(code)!=length or ctl[:4]!=bytes.fromhex('34127698') or struct.unpack_from('<I',ctl,0x20)[0]!=0x838:continue
 total+=1;match+=hashlib.sha256(stages[stage].encode()+ctl[:0x838]+code).hexdigest() in keys
 if total>=a.limit:break
print('cache entries:',total,'inventory matches:',match)
