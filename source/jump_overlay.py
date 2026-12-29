"""Re-emit only SDK44 setjmp callers using local original ExeFS. Never overwrite the verified guest archive/sources."""
import bisect, hashlib, json, os, pathlib, re, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from executar_native_compile import digest, FLAGS, EXPECTED, write_json
ROOT=pathlib.Path(__file__).resolve().parent
UP=ROOT/'totk-pc-recomp-0.5.1'
RT=UP/'runtime'
SITES={
 'main':(0x1b5b158,[0xf0dea0,0xf0df6c,0x113be84,0x1147454,0x1397b28,0x13bf134]),
 'subsdk0':(0x748c30,[0x44d814,0x4589a4,0x49ee94,0x49ef90,0x49f654,0x49f6cc,0x4a0e9c,0x4a0f30,0x4a11f8,0x4a1230,0x4a1370,0x4a14ec,0x4a1610,0x4a195c,0x4a1bbc,0x4a1ee4,0x4a2124,0x4a2408,0x4a24f4]),
 'sdk':(0x3e9b50,[0x2e870,0x2efdc,0x1f8924,0x3e7184])}
LONGJMP=0x7004fa7c64
SETJMP=0x7004fa7ca4

def native_object_header_valid(header, windows=None):
    """Check the object header for the host ABI used by the native overlay."""
    if windows is None:windows=os.name=='nt'
    if windows:
        return header[:2]==b'\x64\x86' or (header[:4]==b'\x00\x00\xff\xff' and header[6:8]==b'\x64\x86')
    return len(header)>=20 and header[:6]==b'\x7fELF\x02\x01' and header[18:20]==b'\x3e\x00' and header[16:18]==b'\x01\x00'

def starts_from_table(p, name):
    text=p.read_text(encoding='utf-8'); match=re.search(rf'const uint64_t {name}_fn_addrs\[\]\s*=\s*\{{(.*?)\}};',text,re.S)
    if not match: raise ValueError('Tabela de funcoes ausente: '+name)
    starts=[int(x,16) for x in re.findall(r'0x([0-9a-f]+)(?:ull)?',match[1])]
    if len(starts)!=EXPECTED[name][0] or starts!=sorted(set(starts)): raise ValueError('Tabela de funcoes incompatível: '+name)
    return starts

def reemit(exefs, table_dir=None):
    """Return new entry source, targets per module, and audit. No game code distributed by this script."""
    sys.path.insert(0,str(UP/'recomp'))
    import gen as g
    from module import Module
    import numpy as np
    targets={}; bodies=[]; refs=set(); report=[]
    for name,(plt,offsets) in SITES.items():
        base=EXPECTED[name][2]; m=Module(name,exefs/name,base)
        if table_dir is None: # local verification from original executable
            starts,_=g.discover(m); starts=[m.lo+int(i)*4 for i in starts]
        else:starts=starts_from_table(table_dir/name/(name+'_table.c'),name)
        # Verify all direct branches to the setjmp PLT, and the PLT's GOT relocation.
        w=m.words; p=plt//4; a=int(w[p]); b=int(w[p+1]); imm=((a>>5)&0x7ffff)*4+((a>>29)&3); imm=(imm^0x100000)-0x100000
        got=(plt&~4095)+(imm<<12)+((b>>10)&4095)*8
        if (a&0x9f00001f)!=0x90000010 or (b&0xffc003ff)!=0xf9400211 or int(w[p+3])!=0xd61f0220 or not any(o==got and m.nso.syms[si][0]=='setjmp' for o,t,si,_ in m.nso.relocs if si):
            raise ValueError('PLT setjmp incompatível: '+name)
        idx=np.flatnonzero((w&0x7c000000)==0x14000000); imm=(w[idx]&0x3ffffff).astype('int64'); imm=(imm^0x2000000)-0x2000000
        actual=sorted(int(i)*4 for i in idx[(idx+imm)==plt//4])
        if actual!=sorted(offsets) or any(int(w[o//4])>>26!=0x25 for o in offsets): raise ValueError('Chamadas setjmp divergentes: '+name)
        if name=='sdk':
            if any(int(i)*4 not in offsets for i in idx[(idx+imm)==(SETJMP-base)//4]):raise ValueError('Chamadas diretas adicionais ao setjmp SDK')
            for symbol,expected in [('setjmp',SETJMP),('_setjmp',SETJMP),('longjmp',LONGJMP),('_longjmp',LONGJMP)]:
                if not any(s[0]==symbol and s[2] and base+s[3]==expected for s in m.nso.syms):raise ValueError('Export SDK jump incompatível')
            # Verify the complete 16+14-instruction ABI used by the runtime helper.
            words=[m.word(i) for i in range(LONGJMP,SETJMP+0x38,4)]
            sig=hashlib.sha256(b''.join(x.to_bytes(4,'little') for x in words)).hexdigest()
            if sig!='155c5e49db91d9983a0339236e00dfd1dffbd4e709d6884978984af02e7d90f9':raise ValueError('ABI SDK setjmp/longjmp divergente')
        grouped={}
        for off in offsets:
            a=base+off;k=bisect.bisect_right(starts,a)-1
            if k<0 or k+1>=len(starts) or a+4>=starts[k+1]:raise ValueError('Caller setjmp sem continuacao interna')
            grouped.setdefault((starts[k],starts[k+1]),[]).append(a)
        targets[name]=set()
        e=g.Emitter(m,set(starts),reg_locals=0,v_locals=0);e.xr_jump_cpu_only=True
        for (entry,end),sites in grouped.items():
            lines,r=e.function(entry,end); refs|=r
            if lines[0]!=f'void {g.fname(entry)}(Cpu *c) {{':raise ValueError('Caller tem fallback de labels nao suportado')
            body='\n'.join(lines)
            body=body.replace(lines[0],f'__attribute__((noinline,disable_tail_calls)) static void xr_body_{entry:x}(Cpu *c, XrJumpScope *scope) {{',1)
            body=body.replace(g.MUSTTAIL,'return')
            for site in sites:
                resume=g.hx(site+4); old=f'c->x[30] = {resume}; {g.fname(base+plt)}(c);'
                if body.count(old)!=1:raise ValueError('Chamada C setjmp nao localizada '+hex(site))
                body=body.replace(old,f'c->x[30] = {resume}; if (plat_jmp_save(xr_jump_prepare(scope, c, {resume})) == 0) {{ c->x[0] = 0; }} else {{ xr_jump_resumed(scope, c); }}',1)
            if '\x00' in body or 'musttail' in body:raise ValueError('Marcador inesperado na funcao gerada')
            body+=f'\nvoid {g.fname(entry)}(Cpu *c) {{ XrJumpScope *scope = xr_jump_enter(c, {g.hx(entry)}); xr_body_{entry:x}(c, scope); xr_jump_leave(scope); }}'
            bodies.append(body);targets[name].add(entry);report.append({'module':name,'entry':hex(entry),'end':hex(end),'sites':[hex(s) for s in sites]})
        if e.unsupported:raise ValueError('Instrucoes sem suporte nos callers setjmp')
        if name=='sdk':
            for address,fn in [(LONGJMP,'xr_guest_longjmp'),(SETJMP,'xr_uninstrumented_setjmp')]:
                if address not in starts:raise ValueError('Entrada SDK jump nao encontrada')
                bodies.append(f'void {g.fname(address)}(Cpu *c) {{ {fn}(c); }}');targets[name].add(address)
        del m,e
    refs.update(a for v in targets.values() for a in v)
    source='#include "cpu.h"\n#include "simd.h"\n#include "xr_jump.h"\n'+''.join(f'void {g.fname(a)}(Cpu *c);\n' for a in sorted(refs))+'\n'+'\n\n'.join(bodies)+'\n'
    return source,targets,report

def remove_entries(data,entries):
    """Keep all other locally generated code exactly as emitted. Match balanced braces (VLOCALS may append } on a line)."""
    tokens=re.compile(rb"/\*.*?\*/|//[^\n]*|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|[{}]",re.S)
    for address in sorted(entries):
        name=f'f_{address:x}'; pat=rb'(?m)^void '+name.encode()+rb'\(Cpu \*c\) \{'
        matches=list(re.finditer(pat,data))
        if len(matches)!=1:raise ValueError('Definicao gerada ausente ou duplicada: '+name)
        head=matches[0]; depth=0;end=None
        for tok in tokens.finditer(data,head.end()-1):
            if tok[0]==b'{':depth+=1
            elif tok[0]==b'}':
                depth-=1
                if depth==0:end=tok.end();break
        if end is None or data[end:end+1] not in (b'\n',b'\r',b''):raise ValueError('Limite C inesperado: '+name)
        data=data[:head.start()]+f'void {name}(Cpu *c);'.encode()+data[end:]
    return data

def prepare(exefs,gen,archive,out,cc,ar,env,jobs,units,original_key,say,target_flags=(),target_identity=''):
    dest=out/'jump_overlay';dest.mkdir(exist_ok=True)
    reportpath=dest/'overlay.json';overlay=dest/'libmoria_guest_jump.a'
    sourcepaths=[pathlib.Path(__file__),ROOT/'core/xr_jump.h',*sorted((UP/'recomp').glob('*.py'))]
    compile_flags=[*FLAGS,*target_flags]
    key_data=[original_key,digest(archive),[digest(p) for p in sourcepaths],str(cc),compile_flags]
    if target_flags:key_data.append(target_identity)
    key=hashlib.sha256(json.dumps(key_data,sort_keys=True).encode()).hexdigest()
    members=[p.stem+'.o' for _,p in units]
    try:
        old=json.loads(reportpath.read_text())
        if old['key']==key and digest(overlay)==old['archive_sha256'] and subprocess.check_output([str(ar),'t',str(overlay)],env=env,text=True).splitlines()==members+['xr_jump_entries.o']:
            say('XRabbids: overlay setjmp/longjmp verificado, sem recompilar.');return overlay,dict(old,cache_reused=True)
    except (OSError,ValueError,KeyError,subprocess.SubprocessError):pass
    original_sha=digest(archive)
    source,targets,sites=reemit(exefs,gen)
    found={n:set() for n in targets}; tasks=[]
    for name,p in units:
        if p.name.endswith('_table.c') or found[name]==targets[name]:continue
        raw=p.read_bytes()
        hit={a for a in targets[name]-found[name] if f'\nvoid f_{a:x}(Cpu *c) {{\n'.encode() in raw}
        if not hit:continue
        updated=remove_entries(raw,hit);found[name]|=hit
        path=dest/p.name;path.write_bytes(updated);tasks.append(path)
    if found!=targets:raise ValueError('Nem todas as funcoes jump foram localizadas nos C originais')
    path=dest/'xr_jump_entries.c';path.write_text(source,encoding='utf-8');tasks.append(path)
    say(f'XRabbids: {len(sites)} callers, {sum(len(s["sites"]) for s in sites)} sites setjmp; recompilando {len(tasks)-1} blocos originais + uma unidade de continuacoes.')
    def compile_one(src):
        obj=src.with_suffix('.o');tmp=src.with_suffix('.tmp.o');tmp.unlink(missing_ok=True)
        cmd=[str(cc),*compile_flags,'-I',str(RT),'-I',str(gen),'-I',str(ROOT/'core'),'-c',str(src),'-o',str(tmp)]
        log=src.with_suffix('.log');p=subprocess.run(cmd,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',timeout=1800)
        log.write_text(subprocess.list2cmdline(cmd)+'\n'+p.stdout,encoding='utf-8')
        if p.returncode or not tmp.is_file():raise RuntimeError('Falha no overlay: '+log.name+'\n'+p.stdout[-4000:])
        with tmp.open('rb') as f:h=f.read(20)
        if not native_object_header_valid(h):raise RuntimeError('Objeto overlay nativo x86-64 inválido para a plataforma')
        tmp.replace(obj);return obj
    with ThreadPoolExecutor(max_workers=min(jobs,len(tasks))) as pool:objs=list(pool.map(compile_one,tasks))
    temp=dest/'libmoria_guest_jump.tmp.a';temp.unlink(missing_ok=True);shutil.copyfile(archive,temp)
    subprocess.run([str(ar),'rcs',str(temp),*[str(p) for p in objs]],env=env,check=True,timeout=120)
    if subprocess.check_output([str(ar),'t',str(temp)],env=env,text=True).splitlines()!=members+['xr_jump_entries.o']:raise ValueError('Membros overlay divergentes')
    if digest(archive)!=original_sha:raise ValueError('Biblioteca original alterada durante overlay')
    temp.replace(overlay)
    rep={'key':key,'archive_sha256':digest(overlay),'original_archive_sha256':original_sha,'recompiled_original_chunks':len(tasks)-1,'new_units':1,'original_units_preserved':len(units),'linked_original_units_reused':len(units)-len(tasks)+1,'sites':sites,'objects':[p.name for p in objs],'cache_reused':False}
    write_json(reportpath,rep);return overlay,rep
