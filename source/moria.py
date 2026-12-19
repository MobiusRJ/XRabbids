#!/usr/bin/env python3
"""MoriaRecomp P1.1: local ExeFS validation and unpatched C generation, not a game runner."""
import argparse, bisect, hashlib, json, pathlib, struct, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parent
BASE = ROOT / 'totk-pc-recomp-0.5.1'
EXPECTED = {
 'main':'319269b5d29ff8dc0bd0ca39b547799d041a74584e84804da2e4fc12534da4e2',
 'main.npdm':'100775f74ee526e2148abc69e6921b9b9bc2f29f45d01d0c763b0465ffb488ad',
 'rtld':'f9557d1e40f6d3a9649d2aaa896b22510538886e32aeb78dce4a6fc4ba6a2b8a',
 'sdk':'ecc77a8571601d90fbfde6e29ff315373883a3b189c94d5262c89c3d453d4400',
 'subsdk0':'80f0d0e5d0509dbe51416873f93c918b96510ac1dc6e4efff02c57d8970511bd'}

def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--exefs',required=True,type=pathlib.Path)
 p.add_argument('--out',type=pathlib.Path,default=ROOT/'build')
 p.add_argument('--full',action='store_true',help='Generate all discovered functions instead of 100/module; requires substantial disk and RAM')
 p.add_argument('--jobs',type=int,default=2)
 args=p.parse_args(); src=args.exefs.resolve(); out=args.out.resolve()
 if args.jobs<1: p.error('--jobs must be positive')
 if out==src or src in out.parents: p.error('output must be outside ExeFS')
 if not src.is_dir(): p.error('ExeFS directory missing')
 for name, expected in EXPECTED.items():
  f=src/name
  if not f.is_file(): p.error(f'missing {name}')
  if hashlib.sha256(f.read_bytes()).hexdigest()!=expected: p.error(f'SHA-256 mismatch: {name}; expected the validated P0.1 build')
 sys.path.insert(0,str(BASE/'recomp'))
 from nso import Nso
 from layout import layout
 from module import Module
 from gen import discover, Emitter, chunk_text
 out.mkdir(parents=True,exist_ok=True)
 report={'stage':'P1.1' if args.full else 'P1.0','mode':'full' if args.full else 'smoke','sha256':EXPECTED,'modules':[],'targets':[]}
 npdm=(src/'main.npdm').read_bytes()
 report['npdm']={'priority':npdm[14],'core':npdm[15],'stack_size':struct.unpack_from('<I',npdm,28)[0]}
 for name,base,size in layout(src):
  n=Nso(src/name)
  report['modules'].append({'name':name,'base':hex(base),'size':size,'build_id':n.build_id,'dynamic_symbols':len(n.syms),'relocations':len(n.relocs),'dt_init':hex(n.dyn.get(12,0)),'init_array_entries':n.dyn.get(27,0)//8,'needed':n.needed})
  if name=='main':
   m=Module(name,src/name,base); s,_=discover(m); starts=[int(m.lo+x*4) for x in s]; emitter=Emitter(m,set(starts)); seen=set(); target_dir=out/'targets';target_dir.mkdir(exist_ok=True)
   for off in (0x17eaa30,0x17eaaac,0x1103128):
    addr=base+off; i=bisect.bisect_right(starts,addr)-1; a=starts[i]; b=starts[i+1] if i+1<len(starts) else m.hi
    report['targets'].append({'offset':hex(off),'address':hex(addr),'function_start':hex(a-base),'function_end':hex(b-base),'words':[f'{m.word(addr+j*4):08x}' for j in range(4)]})
    if a not in seen:
     text=chunk_text(name,len(seen),emitter,[(a,b)]);(target_dir/f'main_{a-base:08x}.c').write_text(text,encoding='utf-8');seen.add(a)
   report['target_unsupported']=dict(emitter.unsupported)
   del m, emitter, starts, s
 gen=out/('generated_full' if args.full else 'generated_smoke')
 cmd=[sys.executable,str(BASE/'recomp/gen.py'),'--exefs',str(src),'--out',str(gen),'--jobs',str(args.jobs)]
 if not args.full: cmd+=['--limit','100']
 with (out/'generation.log').open('w',encoding='utf-8') as log:
  proc=subprocess.Popen(cmd,cwd=BASE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',bufsize=1)
  for line in proc.stdout: print(line,end='',flush=True);log.write(line);log.flush()
  rc=proc.wait()
 report['generator_exit_code']=rc
 for module in report['modules']:
  mf=gen/module['name']/'manifest.json'
  if rc==0 and mf.is_file():
   d=json.loads(mf.read_text());module['generation_stats']=d['stats'];module['unsupported_census']=d.get('unsupported_census',{})
 (out/'diagnostico.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
 print('Diagnostic:',out/'diagnostico.json');return rc
if __name__=='__main__': raise SystemExit(main())
