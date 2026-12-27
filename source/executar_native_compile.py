"""P2.1a: compile the local generated guest C into native objects; do not run guest code."""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import argparse, concurrent.futures, hashlib, json, os, pathlib, re, shutil, subprocess, sys, time
from compiler_tools import candidates
ROOT=pathlib.Path(__file__).resolve().parent
RT=ROOT/'totk-pc-recomp-0.5.1/runtime'
EXPECTED={'main':(131182,173,0x7000000000,63795200), 'subsdk0':(17184,62,0x7003e00000,14204928), 'sdk':(28228,32,0x7004c00000,11046912)}
FLAGS=['-O1','-fno-strict-aliasing','-Wno-return-type','-Wno-unused-label','-fvisibility=hidden','-march=x86-64-v3']
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()
def write_json(p,v):
    t=p.with_suffix(p.suffix+'.tmp');t.write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8');t.replace(p)
def run(cmd,env,cwd=None,timeout=None):
    return subprocess.run([str(x) for x in cmd],env=env,cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',timeout=timeout)
def path_input(s): return pathlib.Path(os.path.expandvars(s.strip().strip('"'))).expanduser().resolve()
def load_units(gen,smoke):
    layout=json.loads((gen/'layout.json').read_text()); actual=[(x['name'],int(x['base'],16),int(x['size'],16)) for x in layout]
    if actual!=[(m,v[2],v[3]) for m,v in EXPECTED.items()]: raise ValueError('layout.json diferente do perfil Kingdom Battle homologado')
    units=[];counts={}
    for m,(fn,n,base,size) in EXPECTED.items():
        d=gen/m;mf=json.loads((d/'manifest.json').read_text());stats=mf['stats'];chunks=mf['chunks'];count=mf['function_count']
        if mf['module']!=m or int(mf['base'],16)!=base or mf['table']!=m+'_table.c' or stats['unsupported'] or stats['patched_sites'] or count!=stats['emitted_functions']: raise ValueError('Manifesto incompatível: '+m)
        if not smoke and (count!=fn or len(chunks)!=n): raise ValueError('Geracao integral necessaria: '+m)
        if smoke and (count!=100 or len(chunks)!=1): raise ValueError('Amostra esperada: '+m)
        if chunks!=[f'{m}_{i:04d}.c' for i in range(len(chunks))]: raise ValueError('Lista de blocos inesperada: '+m)
        info={x['file']:x for x in mf['chunk_info']}
        if set(info)!=set(chunks) or sum(x['functions'] for x in info.values())!=count: raise ValueError('Contagem inconsistente: '+m)
        for name in chunks+[mf['table']]:
            p=d/name
            if not p.is_file(): raise FileNotFoundError(p)
            if name in info and p.stat().st_size!=info[name]['bytes']: raise ValueError('Tamanho divergente: '+str(p))
            units.append((m,p))
        table=(d/mf['table']).read_text(encoding='utf-8')
        if not re.search(rf'\b{m}_fn_count\s*=\s*{count}\s*;',table): raise ValueError('Tabela inconsistente: '+m)
        counts[m]={'functions':count,'chunks':len(chunks),'units':len(chunks)+1}
    return units,counts

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--gen');ap.add_argument('--compiler');ap.add_argument('--jobs',type=int);ap.add_argument('--out',type=pathlib.Path);ap.add_argument('--sysroot',type=pathlib.Path,help='Linux target sysroot; omitted on Windows and native Linux development');ap.add_argument('--sysroot-id',default='',help='pinned sysroot manifest identity for safe incremental reuse');ap.add_argument('--smoke',action='store_true',help='local development only: 100 functions/module')
    a=ap.parse_args();out=(a.out or ROOT/'build_native').resolve();out.mkdir(parents=True,exist_ok=True)
    report={'stage':'P2.1a','scope':'generated guest C compilation and static archive only; no runtime link or guest execution','mode':'smoke' if a.smoke else 'full','compile_passed':False,'archive_verified':False,'native_link_validated':False,'runtime_validated':False,'compiler_candidates':[],'units':[]};start=time.monotonic();rc=1
    with (out/'native_compile.log').open('w',encoding='utf-8') as log:
        def say(s): print(s,flush=True);log.write(s+'\n');log.flush()
        try:
            gen=path_input(a.gen if a.gen is not None else input('Pasta generated_full da P1.1: ')); report['generated']=str(gen)
            if gen==out or gen in out.parents or out in gen.parents: raise ValueError('Use pasta de saida separada do codigo gerado')
            units,report['modules']=load_units(gen,a.smoke);report['expected_units']=len(units)
            raw=a.compiler if a.compiler is not None else input('Pasta LLVM-MinGW ou clang.exe (Enter para detectar): ').strip();cc=None
            for p in candidates(raw):
                p=p.resolve();report['compiler_candidates'].append(str(p))
                if not p.is_file():continue
                env=dict(os.environ);env['PATH']=str(p.parent)+os.pathsep+env.get('PATH','')
                try: probe=run([p,'-dumpmachine'],env,timeout=30)
                except OSError as e: say(str(e));continue
                target=probe.stdout.strip()
                if probe.returncode or not target.startswith('x86_64') or (os.name=='nt' and not ('mingw' in target or 'windows-gnu' in target)): continue
                cc=p;break
            if cc is None: raise RuntimeError('Clang x86-64 adequado nao encontrado')
            ar=cc.parent/('llvm-ar.exe' if os.name=='nt' else 'llvm-ar')
            if not ar.is_file(): raise RuntimeError('llvm-ar ausente na pasta do Clang')
            target_flags=[]
            if a.sysroot:
                if os.name=='nt':raise ValueError('--sysroot is supported only on Linux hosts')
                sysroot=a.sysroot.resolve()
                if not sysroot.is_dir():raise FileNotFoundError(f'Linux sysroot missing: {sysroot}')
                target_flags=['--target=x86_64-linux-gnu',f'--sysroot={sysroot}']
            compile_flags=FLAGS+target_flags
            report.update(compiler=str(cc),compiler_target=target,compiler_version=run([cc,'--version'],env,timeout=30).stdout,flags=compile_flags)
            jobs=a.jobs
            if jobs is None:
                j=input('Workers de compilacao (Enter = 8): ').strip();jobs=int(j or '8')
            if not 1<=jobs<=32: raise ValueError('Workers devem estar entre 1 e 32')
            report['jobs']=jobs
            if shutil.disk_usage(out).free<2*1024**3 and not a.smoke: raise RuntimeError('Menos de 2 GiB livres; libere espaco antes de compilar')
            # Cache is scoped to this build directory. Include all runtime/generated headers and tool binary/version.
            header_hashes={label+'/'+p.relative_to(base).as_posix():digest(p) for label,base in (('runtime',RT),('generated',gen)) for p in sorted(base.rglob('*.h'))}
            # Stable across installer locations: compiler bytes, target, flags and headers decide reuse.
            compiler_parts={name:digest(cc.parent/name) for name in ('clang-23.exe','libLLVM-23.dll') if (cc.parent/name).is_file()}
            key_version='xr-guest-v3-linux' if target_flags else 'xr-guest-v2'
            key_data=[key_version,digest(cc),compiler_parts,report['compiler_version'].splitlines()[0],target,compile_flags,header_hashes]
            if target_flags:key_data.append(a.sysroot_id)
            key=hashlib.sha256(json.dumps(key_data,sort_keys=True).encode()).hexdigest()
            report['build_key']=key
            legacy_key=None
            try:
                previous=json.loads((out/'native_compile.json').read_text(encoding='utf-8'))
                old_cc=pathlib.Path(previous['compiler'])
                # Committed alpha.1 and alpha.2 used the same guest runtime
                # headers. Reconstruct the old key with its recorded paths.
                old_rt=old_cc.parents[3]/'source/totk-pc-recomp-0.5.1/runtime'
                old_gen=pathlib.Path(previous['generated'])
                old_headers={}
                for relative,value in header_hashes.items():
                    label,name=relative.split('/',1)
                    old_headers[str((old_rt if label=='runtime' else old_gen)/name)]=value
                old_version=previous['compiler_version']
                # The first alpha.1 predates this header. Only gfx_shader.c
                # includes it, so either historical header set is compatible.
                early_headers={name:value for name,value in old_headers.items()
                               if name!=str(old_rt/'xr_shader_control.h')}
                if previous['flags']==compile_flags and old_version.splitlines()[0]==report['compiler_version'].splitlines()[0]:
                    for candidate_headers in (old_headers,early_headers):
                        if target_flags:
                            candidate_data=[key_version,digest(cc),compiler_parts,old_version.splitlines()[0],target,compile_flags,candidate_headers,a.sysroot_id]
                            candidate=hashlib.sha256(json.dumps(candidate_data,sort_keys=True).encode()).hexdigest()
                        else:
                            candidate=hashlib.sha256(json.dumps([str(old_cc),digest(cc),old_version,target,FLAGS,candidate_headers],sort_keys=True).encode()).hexdigest()
                        if previous['build_key']==candidate:
                            legacy_key=candidate
                            break
            except (OSError, ValueError, KeyError, IndexError, TypeError):
                pass
            say(f'Compilando {len(units)} unidades, {jobs} workers, {target}; sem executar o jogo.')
            (out/'obj').mkdir(exist_ok=True);(out/'unit_logs').mkdir(exist_ok=True)
            archive=out/'libmoria_guest.a';archive.unlink(missing_ok=True)
            def valid_obj(p):
                if not p.is_file():return False
                with p.open('rb') as f:b=f.read(20)
                return len(b)==20 and (b[:2]==b'\x64\x86' or (b[:4]==b'\x00\x00\xff\xff' and b[6:8]==b'\x64\x86') if os.name=='nt' else b[:6]==b'\x7fELF\x02\x01' and b[18:20]==b'\x3e\x00')
            def compile_unit(item):
                m,src=item;name=src.stem+'.o';obj=out/'obj'/name;meta=obj.with_suffix('.json');lg=out/'unit_logs'/(src.stem+'.log');t=time.monotonic();sh=digest(src)
                entry={'module':m,'source':src.name,'object':name,'source_sha256':sh}
                if valid_obj(obj) and meta.is_file():
                    try:
                        old=json.loads(meta.read_text());oh=digest(obj)
                        if old.get('key') in (key,legacy_key) and old.get('key') and old.get('source')==sh and old.get('object')==oh:
                            if old['key']!=key:write_json(meta,{'key':key,'source':sh,'object':oh})
                            return dict(entry,status='reused',sha256=oh,bytes=obj.stat().st_size,seconds=round(time.monotonic()-t,2))
                    except (ValueError,OSError):pass
                obj.unlink(missing_ok=True);meta.unlink(missing_ok=True);tmp=obj.with_suffix('.tmp.o');tmp.unlink(missing_ok=True)
                cmd=[cc,*compile_flags,'-I',RT,'-I',gen,'-c',src,'-o',tmp]
                try:
                    p=run(cmd,env,timeout=1800);lg.write_text(subprocess.list2cmdline([str(x) for x in cmd])+'\n'+p.stdout,encoding='utf-8');entry['exit_code']=p.returncode
                    if p.returncode or not valid_obj(tmp):raise RuntimeError('compilacao falhou ou objeto invalido')
                    if digest(src)!=sh:raise RuntimeError('fonte alterada durante compilacao')
                    tmp.replace(obj);oh=digest(obj);write_json(meta,{'key':key,'source':sh,'object':oh});return dict(entry,status='compiled',sha256=oh,bytes=obj.stat().st_size,seconds=round(time.monotonic()-t,2))
                except Exception as e:
                    tmp.unlink(missing_ok=True);return dict(entry,status='failed',error=str(e),log=str(lg),seconds=round(time.monotonic()-t,2))
            with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
                # Bounded submission; stop new work after first failure, preserve successful objects.
                it=iter(units);pending={pool.submit(compile_unit,x):x for x in [next(it) for _ in range(min(jobs,len(units))) ]};failed=False
                while pending:
                    done,_=concurrent.futures.wait(pending,return_when=concurrent.futures.FIRST_COMPLETED)
                    for f in done:
                        item=pending.pop(f)
                        try:r=f.result()
                        except Exception as e:r={'module':item[0],'source':item[1].name,'status':'failed','error':str(e)}
                        report['units'].append(r);failed|=r['status']=='failed'
                        say(f'[{len(report["units"])}/{len(units)}] {r["module"]}/{r["source"]}: {r["status"]} ({r.get("seconds",0)}s)'+(' '+r.get('error','') if r['status']=='failed' else ''))
                    write_json(out/'native_compile.json',report)
                    if not failed:
                        for _ in done:
                            x=next(it,None)
                            if x is not None:pending[pool.submit(compile_unit,x)]=x
            report['compiled_units']=sum(x['status']=='compiled' for x in report['units']);report['reused_units']=sum(x['status']=='reused' for x in report['units']);report['failed_units']=sum(x['status']=='failed' for x in report['units']);report['compile_passed']=len(report['units'])==len(units) and not report['failed_units']
            if not report['compile_passed']:raise RuntimeError('Compilacao incompleta; consulte unit_logs e repita depois da correcao')
            names=[s.stem+'.o' for _,s in units]; tmp=out/'libmoria_guest.tmp.a';tmp.unlink(missing_ok=True)
            say('Criando biblioteca estatica com llvm-ar...');p=run([ar,'rcs',tmp,*names],env,cwd=out/'obj',timeout=300);say(p.stdout);report['archive_exit_code']=p.returncode
            if p.returncode:raise RuntimeError('Falha ao criar biblioteca estatica')
            p=run([ar,'t',tmp],env,timeout=120);members=p.stdout.splitlines();report['archive_member_count']=len(members)
            if p.returncode or members!=names:raise RuntimeError('Membros da biblioteca divergem dos objetos esperados')
            tmp.replace(archive);report.update(archive_verified=True,archive_bytes=archive.stat().st_size,archive_sha256=digest(archive));rc=0;say('PASS: objetos nativos compilados e biblioteca estatica verificada. Runtime ainda nao ligado.')
        except (Exception,KeyboardInterrupt) as e:report['error']=str(e);say('ERRO: '+str(e))
        finally:
            report['elapsed_seconds']=round(time.monotonic()-start,2);write_json(out/'native_compile.json',report);say(f'Relatorios em {out}')
    return rc
if __name__=='__main__':raise SystemExit(main())
