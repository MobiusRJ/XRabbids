"""P3.3b: focused depth comparison; full prior suite remains opt-in."""
import argparse, hashlib, json, os, pathlib, shutil, subprocess, sys, time, zipfile
from visual_audit import SAMPLES, inspect_captures, inspect_png

LONG_ORDINALS=(1,30,120,300,600,900,1200,1800,2400,3000,3600)
LONG_SAMPLES=tuple(f"visual_{n:04d}.png" for n in LONG_ORDINALS)

def inspect_long_captures(out):
    rows=[]
    for ordinal,name in zip(LONG_ORDINALS,LONG_SAMPLES):
        path=out/name
        row={"frame":ordinal,"file":name,"available":path.is_file()}
        if row["available"]:
            try:row.update(inspect_png(path),valid=True)
            except Exception as e:row.update(valid=False,error=str(e))
        rows.append(row)
    return rows
import render_audit
from executar_native_compile import digest, load_units, write_json, path_input, FLAGS, EXPECTED
ROOT=pathlib.Path(__file__).resolve().parent
UP=ROOT/'totk-pc-recomp-0.5.1'
sys.path.insert(0,str(UP/'tools'))
import build_game as bg
import romfs_index
import romfs_pack
import compatibility_audit
import jump_overlay
import shader_tool
from xlate_smoke import fragment_code
HASHES={'main':'319269b5d29ff8dc0bd0ca39b547799d041a74584e84804da2e4fc12534da4e2','main.npdm':'100775f74ee526e2148abc69e6921b9b9bc2f29f45d01d0c763b0465ffb488ad','rtld':'f9557d1e40f6d3a9649d2aaa896b22510538886e32aeb78dce4a6fc4ba6a2b8a','sdk':'ecc77a8571601d90fbfde6e29ff315373883a3b189c94d5262c89c3d453d4400','subsdk0':'80f0d0e5d0509dbe51416873f93c918b96510ac1dc6e4efff02c57d8970511bd'}
REQ=['include/vulkan/vulkan.h','include/vma/vk_mem_alloc.h','include/SDL3/SDL.h','include/opus/opus.h','include/vpx/vpx_decoder.h','include/zstd.h','lib/libopus.dll.a','lib/libSDL3.dll.a','lib/libvpx.a','lib/libvulkan-1.dll.a','lib/libzstd.a']

def deps_from_zip(zpath, dest):
    # Only third-party development dependencies, ninja and associated notices. No XC3 runtime or game code.
    dest.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(zpath) as z:
        prefixes={n.split('/runtime/deps/')[0] for n in z.namelist() if '/runtime/deps/include/vulkan/vulkan.h' in n}
        if len(prefixes)!=1: raise ValueError('ZIP nao contem um unico kit runtime/deps do XC3')
        prefix=prefixes.pop()+'/'
        for member in z.infolist():
            if not member.filename.startswith(prefix) or member.is_dir():continue
            s=member.filename[len(prefix):]
            if s.startswith('runtime/deps/'): rel=s[len('runtime/'):]
            elif s in ('bin/ninja.exe','bin/SDL3.dll','bin/libopus-0.dll','bin/libiconv-2.dll'): rel=s
            elif s.startswith('licenses/'): rel=s
            else:continue
            parts=pathlib.PurePosixPath(rel).parts
            if not parts or any(x in ('..','.') or ':' in x or '\\' in x for x in parts):raise ValueError('Caminho inseguro no ZIP')
            p=dest.joinpath(*parts);p.parent.mkdir(parents=True,exist_ok=True)
            with z.open(member) as f,p.open('wb') as g: shutil.copyfileobj(f,g)
    missing=[x for x in REQ if not (dest/'deps'/x).is_file()]
    if not (dest/'bin/ninja.exe').is_file():missing.append('bin/ninja.exe')
    if missing:raise FileNotFoundError('Dependencias ausentes: '+', '.join(missing))
    return dest/'deps',dest/'bin/ninja.exe'

def ensure_toolkit(zpath, dest):
    stamp=dest/'moria_toolkit.json'
    zh=digest(zpath)
    try:
        old=json.loads(stamp.read_text(encoding='utf-8'))
        if old['zip_sha256']==zh and old['files'] and all((dest/p).is_file() and digest(dest/p)==h for p,h in old['files'].items()) and all((dest/'deps'/p).is_file() for p in REQ) and (dest/'bin/ninja.exe').is_file():
            return dest/'deps',dest/'bin/ninja.exe',True
    except (OSError,ValueError,KeyError):pass
    dep,ninja=deps_from_zip(zpath,dest)
    write_json(stamp,{'zip_sha256':zh,'files':{p.relative_to(dest).as_posix():digest(p) for p in dest.rglob('*') if p.is_file() and p!=stamp}})
    return dep,ninja,False

def plan(gen,archive,out,cc,dep,ninja,jobs,romfs_cache,local_icon=None,sysroot=None,sysroot_id=''):
    bg.CLANG=cc;bg.TOOLCHAIN_BIN=cc.parent;bg.DEPS=dep;bg.NINJA=ninja
    win=os.name=='nt'
    bg.AR=cc.parent/('llvm-ar.exe' if win else 'llvm-ar')
    bg.WINDRES=cc.parent/'llvm-windres.exe' if win else None
    bg.RUNTIME=UP/'runtime';bg.EXE='MoriaRecomp-sdk-constructors'+('.exe' if win else '')
    target_flags=[] if win else ['--target=x86_64-linux-gnu']
    if sysroot and not win:target_flags.append(f'--sysroot={pathlib.Path(sysroot).resolve()}')
    bg.RT_FLAGS[:]=[*target_flags,'-O2','-g','-Wall','-fno-strict-aliasing','-march=x86-64-v3',
                    *(['-D_WIN32_WINNT=0x0A00'] if win else []),
                    '-DRT_CPU_LEVEL=3','-DMORIA_KINGDOM_BATTLE','-DMORIA_LINK_ONLY','-DMORIA_SDK_PROBE']
    if not win and sysroot_id:
        if not re.fullmatch(r'[0-9a-f]{64}',sysroot_id):raise ValueError('Identidade do sysroot Linux inválida')
        bg.RT_FLAGS.append(f'-DXR_LINUX_SYSROOT_ID=0x{sysroot_id[:16]}ULL')
    bg.LINK_FLAGS[:]=([*target_flags,'-fuse-ld=lld','-Wl,--stack,16777216','-Wl,--no-gc-sections'] if win else
                      [*target_flags,'-fuse-ld=lld','-no-pie','-Wl,-z,noexecstack',"'-Wl,-rpath,$$ORIGIN'",'-Wl,--no-gc-sections'])
    layout=bg.read_layout(gen)
    release_version=(ROOT.parent/'VERSION').read_text(encoding='utf-8-sig').strip()
    bg.write_if_changed(out/'modules.c',bg.module_glue(
        layout,[x[0] for x in layout],HASHES,
        {'exefs':pathlib.Path('exefs'),'romfs':pathlib.Path('romfs'),'profile':pathlib.Path('profile')},
        'kingdom_battle',port_version_value=release_version))
    romfs_index.write(romfs_cache,out)
    # Runtime source list; the checked guest archive includes the locally built jump overlay.
    text,objs,exe=bg.ninja_file(gen,out,{},jobs)
    marker='build '+bg.ninja_path(exe)+': link '
    lines=text.splitlines()
    if local_icon is not None:
        runtime=bg.RUNTIME
        original_rc=runtime/'totk.rc'
        manifest=runtime/'totk.manifest'
        staged_rc=out/'xr-local-icon.rc'
        resource=original_rc.read_text(encoding='utf-8')
        resource=resource.replace('"xrabbids.ico"',f'"{local_icon.as_posix()}"')
        resource=resource.replace('"totk.manifest"',f'"{manifest.as_posix()}"')
        bg.write_if_changed(staged_rc,resource)
        old=f': rc {bg.ninja_path(original_rc)} | {bg.ninja_path(manifest)} {bg.ninja_path(runtime/"xrabbids.ico")}'
        new=f': rc {bg.ninja_path(staged_rc)} | {bg.ninja_path(manifest)} {bg.ninja_path(local_icon)}'
        if sum(line.endswith(old) for line in lines)!=1:
            raise RuntimeError('Regra de recurso Windows inesperada')
        lines=[line.removesuffix(old)+new if line.endswith(old) else line for line in lines]
    overlay_objects = []
    if (gen / "main/main_0074.c").is_file():
        from xr_snowdrop_overlays import stage
        edges, overlay_objects = stage(gen, out, bg.write_if_changed, bg.ninja_path)
        lines.extend(edges)
    found=0
    for i,line in enumerate(lines):
        if line.startswith(marker):lines[i]=' '.join([line,*overlay_objects,bg.ninja_path(archive)]);found+=1
    if found!=1:raise RuntimeError('Regra de link upstream inesperada')
    for obj in objs['runtime']:obj.parent.mkdir(parents=True,exist_ok=True)
    bg.write_if_changed(out/'build.ninja','\n'.join(lines)+'\n')
    return exe,len(objs['runtime'])

def pe64(p):
    with p.open('rb') as f:
        h=f.read(64)
        if len(h)<64 or h[:2]!=b'MZ':return False
        f.seek(int.from_bytes(h[60:64],'little'));h=f.read(26)
        return h[:4]==b'PE\0\0' and h[4:6]==b'\x64\x86' and h[24:26]==b'\x0b\x02'

def native_x64(p):
    p=pathlib.Path(p)
    if os.name=='nt':return pe64(p)
    try:
        with p.open('rb') as f:h=f.read(20)
        return len(h)==20 and h[:6]==b'\x7fELF\x02\x01' and h[18:20]==b'\x3e\x00' and h[16:18] in (b'\x02\x00',b'\x03\x00')
    except OSError:return False

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--native');ap.add_argument('--xc3-zip');ap.add_argument('--jobs',type=int);ap.add_argument('--out');ap.add_argument('--exefs');ap.add_argument('--romfs',required=True);a=ap.parse_args()
    out=path_input(a.out) if a.out else ROOT/'build_runtime';out.mkdir(parents=True,exist_ok=True)
    for name in ('loader_probe.log','sdk_probe.log','second_callback.log','constructors_probe.log','nnmain_probe.log','nvn_probe.log','nvn_objects_probe.log','vulkan_probe.log','draw_probe.log','present_probe.log','first_present.png','visual_probe.log','render_probe.log','render_audit.json','long_visual_probe.log','long_visual_audit.json',*SAMPLES):(out/name).unlink(missing_ok=True)
    long_dir=out/'long_visual_probe';long_dir.mkdir(exist_ok=True)
    for name in LONG_SAMPLES:(long_dir/name).unlink(missing_ok=True)
    for name in ('depth_ab_audit.json','depth_ab_baseline.log','depth_ab_depth_always.log'):(out/name).unlink(missing_ok=True)
    (out/'sdk_constructors.json').unlink(missing_ok=True)
    (out/'compatibility_audit.json').unlink(missing_ok=True)
    (out/'compatibility_findings.json').unlink(missing_ok=True)
    (out/'jump_overlay_audit.json').unlink(missing_ok=True)
    (out/'MoriaRecomp_diagnostico.zip').unlink(missing_ok=True)  # obsolete diagnostic filename
    (out/'XRabbids_diagnostico.zip').unlink(missing_ok=True)
    targeted=os.environ.get('XR_FULL_REGRESSION')!='1'
    r={'stage':'P3.3b','revision':'depth-ab','runtime_revision':'P3.3b depth-ab','project':'XRabbids','scope':'two isolated 900-present runs with original versus forced depth compare; diagnostic only' if targeted else 'full prior regression suite','full_regression_requested':not targeted,'native_link_validated':False,'runtime_validated':False,'guest_execution_confirmed':False,'second_callback_confirmed':False,'constructors_confirmed':False,'nnmain_entry_confirmed':False,'nnmain_body_requested':False,'nnmain_body_executed':None};t=time.monotonic();rc=1
    with (out/'sdk_constructors_build.log').open('w',encoding='utf-8') as log:
        def say(s):print(s,flush=True);log.write(str(s)+'\n');log.flush()
        def call(cmd,env,cwd=UP):
            say(subprocess.list2cmdline([str(x) for x in cmd]))
            with subprocess.Popen([str(x) for x in cmd],cwd=cwd,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace') as p:
                for line in p.stdout:say(line.rstrip('\r\n'))
                return p.wait()
        try:
            if os.name!='nt':raise RuntimeError('Esta etapa de integracao e para Windows x86-64')
            default=ROOT/'build_native'
            raw=a.native if a.native is not None else input(f'Pasta build_native da P2.1a (Enter: {default}): ')
            native=path_input(raw) if raw.strip() else default.resolve()
            if out==native or native in out.parents or out in native.parents:raise ValueError('Use pasta de saida separada da P2.1a')
            prev=json.loads((native/'native_compile.json').read_text(encoding='utf-8-sig'));archive=native/'libmoria_guest.a'
            if not(prev['compile_passed'] and prev['archive_verified'] and prev['mode']=='full' and prev['archive_member_count']==270 and prev['flags']==FLAGS):raise ValueError('P2.1a integral nao validada')
            if digest(archive)!=prev['archive_sha256'] or archive.stat().st_size!=prev['archive_bytes']:raise ValueError('SHA-256 da biblioteca diverge da P2.1a')
            r['archive_sha256']=prev['archive_sha256'];r['archive_bytes']=prev['archive_bytes'];r['archive_verified']=True
            gen=path_input(prev['generated']);units,_=load_units(gen,False)
            prev_units={(u['module'],u['source']):u for u in prev['units']}
            if len(prev_units)!=270 or any(digest(p)!=prev_units[(m,p.name)]['source_sha256'] for m,p in units):raise ValueError('Fontes geradas divergentes da P2.1a')
            oldrt=native.parent/'totk-pc-recomp-0.5.1'/'runtime'
            def headers(base):return {str(p.relative_to(base)):digest(p) for p in base.rglob('*.h')}
            if not oldrt.is_dir() or headers(oldrt)!=headers(UP/'runtime'):raise ValueError('Headers do runtime divergentes da P2.1a; preserve a pasta original')
            cc=path_input(prev['compiler']);env=dict(os.environ);env['PATH']=str(cc.parent)+os.pathsep+env.get('PATH','')
            probe=subprocess.run([str(cc),'--version'],env=env,capture_output=True,text=True,check=True)
            if probe.stdout!=prev['compiler_version']:raise ValueError('Compilador mudou desde a P2.1a')
            # Reconstruct the P2.1a build key from its original inputs, not this package's paths.
            header_hashes={str(p):digest(p) for base in (oldrt,gen) for p in sorted(base.rglob('*.h'))}
            key=hashlib.sha256(json.dumps([str(cc),digest(cc),prev['compiler_version'],prev['compiler_target'],FLAGS,header_hashes],sort_keys=True).encode()).hexdigest()
            if key!=prev['build_key']:raise ValueError('Build key diverge: compilador ou headers originais alterados desde a P2.1a')
            r['build_key_verified']=True
            ar=cc.parent/'llvm-ar.exe';members=subprocess.check_output([str(ar),'t',str(archive)],env=env,text=True).splitlines()
            if members!=[p.stem+'.o' for _,p in units]:raise ValueError('Membros da biblioteca incorretos')
            r['compiler']=str(cc);r['guest_original_objects_preserved']=270
            default=ROOT/'Game'/'exefs'
            raw=a.exefs if a.exefs is not None else input(f'ExeFS original (Enter: {default}): ')
            exefs=path_input(raw) if raw.strip() else default.resolve()
            for name,expected in HASHES.items():
                if digest(exefs/name)!=expected:raise ValueError('ExeFS hash divergente: '+name)
            r['exefs_verified']=True
            if not 1<= (a.jobs or 8) <=32:raise ValueError('Workers fora do intervalo 1-32')
            linked_archive,overlay=jump_overlay.prepare(exefs,gen,archive,out,cc,ar,env,a.jobs or 8,units,prev['build_key'],say)
            r['jump_overlay']=overlay;r['linked_archive_sha256']=overlay['archive_sha256']
            r['guest_objects_reused']=overlay['linked_original_units_reused']
            write_json(out/'jump_overlay_audit.json',overlay)
            defaultzip=pathlib.Path.home()/'Downloads'/'XC3-Setup-0.2.20-windows.zip'
            if not defaultzip.is_file():defaultzip=ROOT.parent/'XC3-Setup-0.2.20-windows.zip'
            raw=a.xc3_zip if a.xc3_zip is not None else input(f'ZIP original XC3-Setup-0.2.20-windows.zip (Enter: {defaultzip}): ')
            zpath=path_input(raw) if raw.strip() else defaultzip.resolve()
            if not zpath.is_file():raise FileNotFoundError(str(zpath))
            dep,ninja,kit_reused=ensure_toolkit(zpath,out/'toolkit');r['dependency_source']=str(zpath);r['dependency_source_sha256']=digest(zpath);r['toolkit_reused']=kit_reused
            jobs=a.jobs or int(input('Workers do runtime (Enter = 8): ').strip() or '8')
            if not 1<=jobs<=32:raise ValueError('Workers fora do intervalo 1-32')
            if bg.stale_shaders(UP/'runtime'):raise ValueError('Headers SPIR-V upstream desatualizados')
            cache=out/'romfs_cache'
            manifest,reused=romfs_pack.prepare(path_input(a.romfs),cache)
            r.update(romfs_files=len(manifest['files']),romfs_bytes=manifest['romfs_size'],romfs_sha256=manifest['romfs_sha256'],romfs_cache_reused=reused)
            say(f'RomFS local: {r["romfs_files"]} arquivos, cache reaproveitado={reused}')
            exe,count=plan(gen,linked_archive,out,cc,dep,ninja,jobs,cache);r['runtime_units']=count;r['jobs']=jobs
            base=[ninja,'-f',out/'build.ninja','-j',str(jobs)]
            say(f'Compilando {count} unidades do runtime; reaproveitando {r["guest_objects_reused"]} objetos guest originais + overlay jump.')
            # A single Ninja target builds dirty objects and links; avoids a second invocation.
            r['build_exit_code']=call(base+[bg.flag_path(exe)],env)
            r['runtime_compile_exit_code']=0 if r['build_exit_code']==0 else None
            r['link_exit_code']=0 if r['build_exit_code']==0 else None
            if r['build_exit_code'] or not pe64(exe):raise RuntimeError('Compilacao/ligacao falhou ou PE x86-64 invalido; envie sdk_constructors_build.log')
            r.update(native_link_validated=True,exe=str(exe),exe_bytes=exe.stat().st_size,exe_sha256=digest(exe))
            for dll in (out/'toolkit/bin').glob('*.dll'):shutil.copy2(dll,out/dll.name)
            say('Executando apenas verificacao das tabelas (sem ExeFS, RomFS ou chamadas guest).')
            r['host_check_exit_code']=call([exe,'--moria-link-check'],env,cwd=out)
            if r['host_check_exit_code']:raise RuntimeError('Teste host das tabelas falhou')
            r['host_check_passed']=True
            # Isolated profile, no existing save, no ROMFS. Never expose general boot mode.
            profile=out/'diagnostic_profile';profile.mkdir(exist_ok=True)
            missing=out/'romfs_not_mounted'
            if missing.exists():raise ValueError('Pasta de RomFS diagnostico deve estar ausente')
            probe_env={k:v for k,v in env.items() if not k.upper().startswith('TOTK_')}
            probe_env.update(TOTK_TRACE='svc,host,ipc',TOTK_GPU='null',TOTK_REEXEC='0',TOTK_DISCORD_RPC='0')
            shader_env={}
            def probe(mode,filename,markers,extra_env=None,run_dir=None,timeout_override=None,profile_dir=None):
                live=mode in ('--moria-nnmain','--moria-nvn','--moria-nvn-objects','--moria-vulkan','--moria-draw','--moria-present','--moria-visual')
                args=[str(exe),mode,'--exefs',str(exefs),'--romfs',str(cache if live else missing),'--profile',str(profile_dir or profile)]
                child_env=dict(probe_env)
                if live:child_env.update(TOTK_TRACE='host,ipc,fs,gfx' if mode in ('--moria-nvn-objects','--moria-vulkan','--moria-draw','--moria-present','--moria-visual') else 'host,ipc,fs' if mode=='--moria-nvn' else 'svc,host,ipc,fs',TOTK_ROMFS_VERIFY='full')
                if mode in ('--moria-vulkan','--moria-draw','--moria-present','--moria-visual'):
                    child_env.update(TOTK_GPU='vulkan',TOTK_HDR='0',TOTK_SCENE_UPSCALER='off',TOTK_DLAA='0',TOTK_FRAME_GEN='off',TOTK_REPLAY_ASYNC='0',TOTK_REC_ASYNC='0',TOTK_REPLAY_CHUNKS='0',TOTK_REPLAY_WORKERS='0',TOTK_FPS60='0',TOTK_FPS_LIMIT='30',TOTK_FXAA='0',TOTK_REFLEX='off',TOTK_SYNC_AHEAD='0',TOTK_VK_VALIDATION='1')
                if mode in ('--moria-draw','--moria-present','--moria-visual'):child_env.update(shader_env)
                if extra_env:child_env.update(extra_env)
                limit=180 if mode in ('--moria-vulkan','--moria-draw','--moria-present','--moria-visual') else 90 if mode in ('--moria-nvn','--moria-nvn-objects') else 180 if live else 120 if mode=='--moria-sdk-constructors' else 90
                if timeout_override is not None:limit=timeout_override
                say(subprocess.list2cmdline(args))
                say(f'Teste {mode}: limite {limit}s. Logs em {filename}.')
                if mode in ('--moria-draw','--moria-present','--moria-visual'):
                    label='INTERATIVO 13/13' if child_env.get('TOTK_XR_LONG_VISUAL')=='1' else 'REGRESSAO (nao interagir)'
                    say(f'ATENCAO: {label}. Janela XRabbids pode nao aparecer, piscar ou ficar preta; nao feche o CMD. Este probe termina automaticamente em ate {limit}s.')
                started=time.monotonic();timed_out=False
                with (out/filename).open('wb') as f:
                    with subprocess.Popen(args,cwd=run_dir or out,env=child_env,stdout=f,stderr=subprocess.STDOUT) as child:
                        try:
                            while True:
                                remaining=limit-(time.monotonic()-started)
                                if remaining<=0:
                                    if child.poll() is None:
                                        timed_out=True;child.kill();child.wait()
                                    break
                                try:child.wait(timeout=min(15,remaining));break
                                except subprocess.TimeoutExpired:
                                    say(f'{mode}: {int(time.monotonic()-started)}/{limit}s; log {(out/filename).stat().st_size/1048576:.1f} MiB; teste em andamento.')
                        except BaseException:
                            if child.poll() is None:child.kill();child.wait()
                            raise
                        code=None if timed_out else child.returncode
                if timed_out:say(f'TIMEOUT: {mode} atingiu {limit}s; processo encerrado. Consolidando diagnostico.')
                from collections import deque
                tail=deque(maxlen=40); seen=dict.fromkeys(markers,False)
                with (out/filename).open(encoding='utf-8',errors='replace') as f:
                    for line in f:
                        tail.append(line.rstrip())
                        for m in markers:
                            if line.strip() in (m,"[host] "+m):seen[m]=True
                for line in tail:say(line)
                return {'exit_code':code,'timeout':code is None,'markers':seen,'passed':code==0 and all(seen.values())}
            if targeted:
                r['depth_ab']={}
                say('Diagnostico direcionado: sem repetir os 13 testes anteriores.')
                say('Duas janelas, cada uma ate 900 apresentacoes ou 180s. Nao interagir.')
                if shutil.disk_usage(out).free < 4*1024**3:raise RuntimeError('Diagnostico A/B requer pelo menos 4 GiB livres')
                say('Preflight do tradutor XC3 (limite 60s).')
                xlate,xlate_sha=shader_tool.prepare(zpath,out/'shader_tool')
                r['shader_translator']={'source':'XC3 0.2.20 local setup','path':str(xlate),'sha256':xlate_sha,'preflight_passed':False}
                r['shader_translator']['preflight']=shader_tool.smoke(xlate,probe_env,fragment_code,say)
                r['shader_translator']['preflight_passed']=True
                shader_env.update(TOTK_XLATE=str(xlate),TOTK_XLATE_ID=xlate_sha,TOTK_SHADER_CACHE=str(out/'shader-cache-xc3-fix8'))
                markers=['MORIA_LOADER_PASS', 'MORIA_DISPATCH_PASS', 'MORIA_SDK_ATTEMPT', 'MORIA_FIRST_CALLBACK_PASS', 'MORIA_SECOND_CALLBACK_PASS', 'MORIA_CONSTRUCTORS_PASS', 'MORIA_NNMAIN_ENTRY_PASS', 'MORIA_NNMAIN_BODY_ATTEMPT', 'MORIA_FS_ALLOCATOR_ENTER', 'MORIA_FS_ALLOCATOR_RETURN', 'MORIA_SOCKET_OFFLINE_READY', 'MORIA_FIRST_ROMFS_READ_PASS', 'MORIA_AOC_EMPTY_COUNT', 'MORIA_VI_SCALING_PASS', 'MORIA_NVN_BOOTSTRAP_ENTER', 'MORIA_NVN_BOOTSTRAP_RESOLVED', 'MORIA_NVN_DEVICE_INIT_PASS', 'MORIA_NVN_QUEUE_INIT_PASS', 'MORIA_VULKAN_READY', 'MORIA_VULKAN_SUBMIT_PASS', 'MORIA_HID_ACTIVATION_PASS', 'MORIA_VULKAN_DRAW_PASS', 'MORIA_FIRST_PRESENT_ACCEPTED', 'MORIA_VULKAN_PRESENT_PASS', 'MORIA_EXTENDED_PRESENT_PASS']
                for label,force in (('baseline','0'),('depth_always','1')):
                    say('============================================================')
                    say(('A/2 - profundidade original' if force=='0' else 'B/2 - comparacao de profundidade ALWAYS (apenas diagnostico)')+'; nao pressione teclas.')
                    run_dir=out/('depth_ab_'+label)
                    # Only this probe's outputs; never touch shared caches, guest objects or normal profile.
                    if run_dir.exists():shutil.rmtree(run_dir)
                    run_dir.mkdir()
                    (run_dir/'render_targets').mkdir(); (run_dir/'previews').mkdir()
                    play_profile=run_dir/'profile';play_profile.mkdir()
                    pipeline_cache=run_dir/'pipeline-cache.bin'
                    if (out/'pipeline-cache.bin').is_file():shutil.copy2(out/'pipeline-cache.bin',pipeline_cache)
                    extra={'TOTK_DUMP':'300','TOTK_DUMP_DIR':'render_targets','TOTK_DUMP_SKIP_RUNS':'0','TOTK_DUMP_UBO':'16','TOTK_XR_DEPTH_AB':force,'TOTK_PIPE_MEMO':'0','TOTK_BIND_INC':'0','TOTK_PIPE_PREBUILD':'0','TOTK_PIPELINE_CACHE':str(pipeline_cache)}
                    row={'force_depth_compare_always':force=='1','probe':None}
                    r['depth_ab'][label]=row
                    filename='depth_ab_'+label+'.log'
                    (out/filename).unlink(missing_ok=True)
                    try:
                        row['probe']=probe('--moria-visual',filename,markers,extra_env=extra,run_dir=run_dir,profile_dir=play_profile)
                    finally:
                        row['render_audit']=render_audit.collect(run_dir,out/filename)
                        row['capture_analysis']=inspect_captures(run_dir)
                        row['override_samples']=[]
                        if (out/filename).is_file():
                            with (out/filename).open(encoding='utf-8',errors='replace') as f:
                                for line in f:
                                    if 'XR_DEPTH_AB_OVERRIDE ' in line and len(row['override_samples'])<32:row['override_samples'].append(line.strip())
                        write_json(out/'depth_ab_audit.json',r['depth_ab'])
                complete=all(row['probe'] and row['probe']['passed'] and row['render_audit']['diagnostic_complete'] for row in r['depth_ab'].values())
                applied=bool(r['depth_ab']['depth_always']['override_samples']) and not r['depth_ab']['baseline']['override_samples']
                r['depth_ab_complete']=complete and applied
                if not r['depth_ab_complete']:raise RuntimeError('Comparacao A/B incompleta; diagnostico parcial preservado')
                rc=0;say('Comparacao concluida; imagens e estados devem ser analisados, isto nao homologa menu/gameplay.')
            else:
                r['loader_probe']=probe('--moria-loader','loader_probe.log',['MORIA_LOADER_PASS','MORIA_DISPATCH_PASS'])
                if not r['loader_probe']['passed']:raise RuntimeError('Carregador real nao passou; envie loader_probe.log')
                try:
                    audit=compatibility_audit.inventory(exefs,out/'loader_probe.log')
                    write_json(out/'compatibility_audit.json',audit)
                    r['compatibility_import_entries']=audit['import_entries']
                    r['compatibility_audit_generated']=True
                    say(f"Inventario de compatibilidade: {audit['import_entries']} importacoes; ausencia de hook nao significa falha.")
                except Exception as e:
                    r['compatibility_audit_generated']=False
                    r['compatibility_audit_error']=str(e)
                    say('Aviso: inventario estatico indisponivel: '+str(e))
                r['guest_attempted']=True
                r['sdk_probe']=probe('--moria-sdk-start','sdk_probe.log',['MORIA_LOADER_PASS','MORIA_DISPATCH_PASS','MORIA_SDK_ATTEMPT','MORIA_FIRST_CALLBACK_PASS'])
                r['guest_execution_confirmed']=r['sdk_probe']['markers']['MORIA_FIRST_CALLBACK_PASS']
                if not r['sdk_probe']['passed']:raise RuntimeError('Primeiro callback nao confirmado; envie sdk_probe.log')
                common=['MORIA_LOADER_PASS','MORIA_DISPATCH_PASS','MORIA_SDK_ATTEMPT','MORIA_FIRST_CALLBACK_PASS','MORIA_SECOND_CALLBACK_PASS']
                r['second_probe']=probe('--moria-sdk-second','second_callback.log',common)
                r['second_callback_confirmed']=r['second_probe']['passed']
                if not r['second_callback_confirmed']:raise RuntimeError('Segundo callback nao confirmado; envie second_callback.log')
                r['constructors_probe']=probe('--moria-sdk-constructors','constructors_probe.log',common+['MORIA_CONSTRUCTORS_PASS','MORIA_NNMAIN_ENTRY_PASS'])
                r['constructors_confirmed']=r['constructors_probe']['markers']['MORIA_CONSTRUCTORS_PASS']
                r['nnmain_entry_confirmed']=r['constructors_probe']['passed']
                if not r['nnmain_entry_confirmed']:raise RuntimeError('Construtores/entrada nnMain nao confirmados; envie constructors_probe.log')
                r['nnmain_body_executed']=False
                r['nnmain_body_requested']=True
                r['nnmain_probe']=probe('--moria-nnmain','nnmain_probe.log',common+['MORIA_CONSTRUCTORS_PASS','MORIA_NNMAIN_ENTRY_PASS','MORIA_NNMAIN_BODY_ATTEMPT','MORIA_FS_ALLOCATOR_ENTER','MORIA_FS_ALLOCATOR_RETURN','MORIA_SOCKET_OFFLINE_READY','MORIA_FIRST_ROMFS_READ_PASS'])
                r['nnmain_body_attempted']=r['nnmain_probe']['markers']['MORIA_NNMAIN_BODY_ATTEMPT']
                r['first_romfs_read_confirmed']=r['nnmain_probe']['markers']['MORIA_FIRST_ROMFS_READ_PASS']
                r['socket_offline_ready']=r['nnmain_probe']['markers']['MORIA_SOCKET_OFFLINE_READY']
                r['fs_allocator_entered']=r['nnmain_probe']['markers']['MORIA_FS_ALLOCATOR_ENTER']
                r['fs_allocator_returned']=r['nnmain_probe']['markers']['MORIA_FS_ALLOCATOR_RETURN']
                r['nnmain_body_executed']=True if r['fs_allocator_entered'] or r['first_romfs_read_confirmed'] else None
                if not r['nnmain_probe']['passed']:raise RuntimeError('Primeira leitura RomFS nao confirmada; envie nnmain_probe.log')
                say('PASS: regressao da primeira leitura RomFS; agora continuar ate NVN.')
                r['nvn_probe']=probe('--moria-nvn','nvn_probe.log',common+['MORIA_CONSTRUCTORS_PASS','MORIA_NNMAIN_ENTRY_PASS','MORIA_NNMAIN_BODY_ATTEMPT','MORIA_FS_ALLOCATOR_ENTER','MORIA_FS_ALLOCATOR_RETURN','MORIA_SOCKET_OFFLINE_READY','MORIA_FIRST_ROMFS_READ_PASS','MORIA_AOC_EMPTY_COUNT','MORIA_VI_SCALING_PASS','MORIA_NVN_BOOTSTRAP_ENTER','MORIA_NVN_BOOTSTRAP_RESOLVED'])
                r['aoc_empty_count_confirmed']=r['nvn_probe']['markers']['MORIA_AOC_EMPTY_COUNT']
                r['vi_scaling_confirmed']=r['nvn_probe']['markers']['MORIA_VI_SCALING_PASS']
                r['nvn_bootstrap_entered']=r['nvn_probe']['markers']['MORIA_NVN_BOOTSTRAP_ENTER']
                r['nvn_bootstrap_resolved']=r['nvn_probe']['markers']['MORIA_NVN_BOOTSTRAP_RESOLVED']
                if not r['nvn_probe']['passed']:raise RuntimeError('Checkpoint NVN nao confirmado; envie nvn_probe.log')
                say('PASS: NVN bootstrap; continuar ate device e queue.')
                r['nvn_objects_probe']=probe('--moria-nvn-objects','nvn_objects_probe.log',list(r['nvn_probe']['markers'])+['MORIA_NVN_DEVICE_INIT_PASS','MORIA_NVN_QUEUE_INIT_PASS'])
                r['nvn_device_initialized']=r['nvn_objects_probe']['markers']['MORIA_NVN_DEVICE_INIT_PASS']
                r['nvn_queue_initialized']=r['nvn_objects_probe']['markers']['MORIA_NVN_QUEUE_INIT_PASS']
                if not r['nvn_objects_probe']['passed']:raise RuntimeError('Checkpoint device/queue nao confirmado; envie nvn_objects_probe.log')
                say('PASS: NVN device/queue null; agora testar Vulkan real.')
                r['vulkan_probe']=probe('--moria-vulkan','vulkan_probe.log',list(r['nvn_objects_probe']['markers'])+['MORIA_VULKAN_READY','MORIA_VULKAN_SUBMIT_PASS'])
                r['vulkan_initialized']=r['vulkan_probe']['markers']['MORIA_VULKAN_READY']
                r['vulkan_recorded_submit_completed']=r['vulkan_probe']['markers']['MORIA_VULKAN_SUBMIT_PASS']
                if not r['vulkan_probe']['passed']:raise RuntimeError('Checkpoint Vulkan nao confirmado; envie XRabbids_diagnostico.zip')
                say('PASS: primeira submissao Vulkan; agora testar desenhos reais do jogo.')
                say('Preflight do tradutor Maxwell -> SPIR-V (XC3 0.2.20; limite 60s).')
                xlate,xlate_sha=shader_tool.prepare(zpath,out/'shader_tool')
                r['shader_translator']={'source':'XC3 0.2.20 local setup','path':str(xlate),'sha256':xlate_sha,'preflight_passed':False}
                r['shader_translator']['preflight']=shader_tool.smoke(xlate,probe_env,fragment_code,say)
                r['shader_translator']['preflight_passed']=True
                shader_env.update(TOTK_XLATE=str(xlate),TOTK_XLATE_ID=xlate_sha,TOTK_SHADER_CACHE=str(out/'shader-cache-xc3-fix8'))
                say('PASS: tradutor respondeu e produziu SPIR-V sintetico; compatibilidade dos shaders do jogo ainda em teste.')
                r['draw_probe']=probe('--moria-draw','draw_probe.log',list(r['vulkan_probe']['markers'])+['MORIA_HID_ACTIVATION_PASS','MORIA_VULKAN_DRAW_PASS'])
                r['hid_activation_confirmed']=r['draw_probe']['markers']['MORIA_HID_ACTIVATION_PASS']
                with (out/'draw_probe.log').open(encoding='utf-8',errors='replace') as audio_log:
                    r['audio_out_opened']=any(line.strip()=='[host] MORIA_AUDIO_OUT_OPEN_PASS' for line in audio_log)
                with (out/'draw_probe.log').open(encoding='utf-8',errors='replace') as lang_log:
                    r['language_code_conversions']=sum(line.strip()=='[host] MORIA_LANGUAGE_CODE_PASS' for line in lang_log)
                with (out/'draw_probe.log').open(encoding='utf-8',errors='replace') as audren_log:
                    r['audren_rev4_update_confirmed']=any(line.strip()=='[host] MORIA_AUDREN_REV4_UPDATE_PASS' for line in audren_log)
                with (out/'draw_probe.log').open(encoding='utf-8',errors='replace') as jump_log:
                    r['guest_longjmp_resumes']=sum(line.strip()=='[host] MORIA_GUEST_LONGJMP_RESUMED' for line in jump_log)
                with (out/'draw_probe.log').open(encoding='utf-8',errors='replace') as display_log:
                    r['display_version_confirmed']=any(line.strip()=='[host] MORIA_DISPLAY_VERSION_PASS' for line in display_log)
                with (out/'draw_probe.log').open(encoding='utf-8',errors='replace') as ssl_log:
                    r['ssl_offline_initialized']=any(line.strip()=='[host] MORIA_SSL_OFFLINE_READY' for line in ssl_log)
                r['vulkan_game_draw_completed']=r['draw_probe']['markers']['MORIA_VULKAN_DRAW_PASS'] and r['draw_probe']['passed']
                if not r['draw_probe']['passed']:raise RuntimeError('Checkpoint de desenho Vulkan nao confirmado; envie XRabbids_diagnostico.zip')
                say('PASS: desenho Vulkan; agora testar tres apresentacoes reais. Pode abrir/fechar rapidamente ou ficar preta ate timeout.')
                r['present_probe']=probe('--moria-present','present_probe.log',list(r['draw_probe']['markers'])+['MORIA_FIRST_PRESENT_ACCEPTED','MORIA_VULKAN_PRESENT_PASS'])
                r['vulkan_game_present_accepted']=r['present_probe']['passed']
                shot=out/'first_present.png'
                r['first_present_capture']=False
                if shot.is_file():
                    with shot.open('rb') as f:
                        header=f.read(24)
                        f.seek(-12,os.SEEK_END) if shot.stat().st_size>=36 else f.seek(0)
                        end=f.read(12)
                    if len(header)==24 and header[:8]==b'\x89PNG\r\n\x1a\n' and header[12:16]==b'IHDR' and end==b'\x00\x00\x00\x00IEND\xaeB`\x82' and all(int.from_bytes(header[i:i+4],'big')>0 for i in (16,20)):
                        r['first_present_capture']=True
                        r['capture_dimensions']=[int.from_bytes(header[16:20],'big'),int.from_bytes(header[20:24],'big')]
                if not r['present_probe']['passed']:raise RuntimeError('Checkpoint de apresentacao Vulkan nao confirmado; envie XRabbids_diagnostico.zip')
                say('PASS: tres apresentacoes aceitas. Teste visual adicional: ate 900 frames, ou 180s; janela pode ficar preta inicialmente. Nao feche o CMD.')
                r['visual_probe']=probe('--moria-visual','visual_probe.log',list(r['present_probe']['markers'])+['MORIA_EXTENDED_PRESENT_PASS'])
                r['visual_capture_analysis']=inspect_captures(out)
                r['extended_present_completed']=r['visual_probe']['passed']
                if not r['visual_probe']['passed']:raise RuntimeError('Teste visual prolongado nao concluiu; capturas parciais preservadas no ZIP')
                say('PASS: 900 apresentacoes aceitas. Iniciando segunda execucao visual para capturar os render targets internos no frame 300.')
                if shutil.disk_usage(out).free < 2*1024**3:raise RuntimeError('Diagnostico de render targets requer pelo menos 2 GiB livres')
                run_dir=out/'render_probe';run_dir.mkdir(exist_ok=True)
                for sub in ('render_targets','previews'):
                    d=run_dir/sub
                    if d.is_dir():
                        for p in d.iterdir():
                            if p.is_file() and (p.name in ('images.txt','passes.txt','bufs.txt') or p.name.startswith(('pass_','sh_')) and p.suffix in ('.png','.spv')):p.unlink()
                    else:d.mkdir()
                for name in SAMPLES:(run_dir/name).unlink(missing_ok=True)
                try:
                    r['render_probe']=probe('--moria-visual','render_probe.log',list(r['visual_probe']['markers']),extra_env={'TOTK_DUMP':str(render_audit.DUMP_FRAME),'TOTK_DUMP_DIR':'render_targets','TOTK_DUMP_SKIP_RUNS':'0','TOTK_DUMP_UBO':'16'},run_dir=run_dir)
                finally:
                    r['render_audit']=render_audit.collect(run_dir,out/'render_probe.log')
                    write_json(out/'render_audit.json',r['render_audit'])
                if not r['render_probe']['passed'] or not r['render_audit']['diagnostic_complete']:raise RuntimeError('Dump interno nao concluiu integralmente; diagnostico parcial preservado')
                say('PASS: render targets internos capturados. Iniciando teste interativo separado: 3600 apresentacoes ou 300s.')
                if shutil.disk_usage(out).free < 2*1024**3:raise RuntimeError('Teste interativo requer pelo menos 2 GiB livres')
                say('============================================================')
                say('TESTE INTERATIVO 13/13 - ESTA E A ULTIMA JANELA')
                say('Titulo: XRabbids - TESTE INTERATIVO 13/13 - PRESSIONE E')
                say('Aguarde o ceu aparecer, foque a janela do jogo e pressione E')
                say('por cerca de um segundo, depois solte. Mesmo sem texto na tela.')
                say('Nao pressione E nas janelas marcadas REGRESSAO. Limite: 300s.')
                say('============================================================')
                r['interactive_prompt_shown']=True
                if os.name=='nt':
                    try:
                        import winsound
                        winsound.MessageBeep(winsound.MB_ICONASTERISK)
                    except (ImportError,RuntimeError,OSError):
                        pass
                play_profile=out/'play_probe_profile';play_profile.mkdir(exist_ok=True)
                try:
                    r['long_visual_probe']=probe('--moria-visual','long_visual_probe.log',list(r['visual_probe']['markers'])+['XR_LONG_VISUAL_PASS'],extra_env={'TOTK_XR_LONG_VISUAL':'1'},run_dir=long_dir,timeout_override=300,profile_dir=play_profile)
                finally:
                    r['long_visual_capture_analysis']=inspect_long_captures(long_dir)
                    write_json(out/'long_visual_audit.json',r['long_visual_capture_analysis'])
                    events=[]
                    path=out/'long_visual_probe.log'
                    if path.is_file():
                        with path.open(encoding='utf-8',errors='replace') as f:
                            for line in f:
                                if ('XR_INPUT_A ' in line or 'XR_OPUS_' in line) and len(events)<256:events.append(line.strip())
                    r['interactive_audio_input_events']=events
                if not r['long_visual_probe']['passed']:raise RuntimeError('Teste interativo nao alcancou 3600 apresentacoes; capturas parciais e log preservados')
                rc=0;say('PASS: 3600 apresentacoes aceitas; menu e gameplay ainda requerem verificacao visual e de controles.')
        except (Exception,KeyboardInterrupt,SystemExit) as e:r['error']=str(e);say('ERRO: '+str(e))
        finally:
            r['compute_texel_probe']={}
            for name in ('draw_probe.log','present_probe.log','visual_probe.log','render_probe.log','long_visual_probe.log'):
                samples={'real_samples':[], 'fallback_samples':[]}
                path=out/name
                if path.is_file():
                    try:
                        with path.open(encoding='utf-8',errors='replace') as f:
                            for line in f:
                                for tag,key in (('XR_TEXEL_REAL ','real_samples'),('XR_TEXEL_FALLBACK ','fallback_samples')):
                                    if tag in line and len(samples[key])<64:samples[key].append(line.strip())
                    except OSError as e:samples['read_error']=str(e)
                    r['compute_texel_probe'][name]=samples
            r['volume_probe']={}
            for name in ('draw_probe.log','present_probe.log','visual_probe.log','render_probe.log','long_visual_probe.log'):
                path=out/name
                if path.is_file():
                    samples={tag:[] for tag in ('XR_VOLUME_REGISTER','XR_VOLUME_ALIAS_REJECT','XR_VOLUME_RESOLVE','XR_VOLUME_VIEW_REJECT')}
                    try:
                        with path.open(encoding='utf-8',errors='replace') as f:
                            for line in f:
                                for tag,lines in samples.items():
                                    if tag+' ' in line and len(lines)<64:lines.append(line.strip())
                    except OSError as e:r.setdefault('volume_probe_errors',{})[name]=str(e)
                    r['volume_probe'][name]=samples
            try:write_json(out/'compatibility_findings.json',compatibility_audit.findings(out))
            except Exception as e:r['compatibility_findings_error']=str(e);say('Aviso: '+str(e))
            r['elapsed_seconds']=round(time.monotonic()-t,2);write_json(out/'sdk_constructors.json',r);say(f'Relatorios: {out}')
    print('Compactando os logs desta execucao. Aguarde o caminho do ZIP.',flush=True)
    bundle=out/'XRabbids_diagnostico.zip'
    temp=bundle.with_suffix('.tmp')
    with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for name in ('sdk_constructors.json','sdk_constructors_build.log','python_dependencies.log','compatibility_audit.json','compatibility_findings.json','jump_overlay_audit.json','loader_probe.log','sdk_probe.log','second_callback.log','constructors_probe.log','nnmain_probe.log','nvn_probe.log','nvn_objects_probe.log','vulkan_probe.log','draw_probe.log','present_probe.log','first_present.png','visual_probe.log','render_probe.log','render_audit.json','long_visual_probe.log','long_visual_audit.json',*SAMPLES):
            if (out/name).is_file():z.write(out/name,name)
        for name in LONG_SAMPLES:
            if (long_dir/name).is_file():z.write(long_dir/name,'long_visual/'+name)
        for path,name in render_audit.bundle_files(out/'render_probe',r.get('render_audit',{})):
            if path.is_file():z.write(path,name)
        if (out/'depth_ab_audit.json').is_file():z.write(out/'depth_ab_audit.json','depth_ab_audit.json')
        for label,row in r.get('depth_ab',{}).items():
            run_dir=out/('depth_ab_'+label)
            filename='depth_ab_'+label+'.log'
            if (out/filename).is_file():z.write(out/filename,filename)
            for name in SAMPLES:
                if (run_dir/name).is_file():z.write(run_dir/name,label+'/presented/'+name)
            for path,name in render_audit.bundle_files(run_dir,row.get('render_audit',{})):
                if path.is_file():z.write(path,label+'/'+name)
    temp.replace(bundle)
    print('Envie somente: '+str(bundle),flush=True)
    return rc
if __name__=='__main__':raise SystemExit(main())
