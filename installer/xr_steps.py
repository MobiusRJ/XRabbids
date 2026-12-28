"""XRabbids adaptations of the TOTK installer steps; no game files are bundled."""
import contextlib,hashlib,json,os,pathlib,shutil,struct,subprocess,sys,tempfile
from .runner import InstallError, Step
from .transaction import recover, replace_files
from .build_launcher import build as build_game_launcher
from .local_icon import upgrade_legacy_icon, valid_icon
from .ini import xr_game_ini
from .game_import import (extract_control_icon, find_extracted_dlc_folders, import_base_update,
                          import_dlcs, import_extracted_dlc_inputs, import_extracted_dlcs)
ROOT=pathlib.Path(__file__).resolve().parent.parent
SRC=ROOT/'source'
WIN=os.name=='nt'
EXE_SUFFIX='.exe' if WIN else ''
GAME_EXE='XRabbids'+EXE_SUFFIX
PYTHON=ROOT/'bundle/python'/('python.exe' if WIN else 'bin/python3')
CC=ROOT/'bundle/llvm/bin'/('x86_64-w64-mingw32-clang.exe' if WIN else 'clang')
AR=CC.parent/('llvm-ar.exe' if WIN else 'llvm-ar')
NINJA=ROOT/'bundle/bin'/('ninja.exe' if WIN else 'ninja')
HOSTCHECK=ROOT/'bundle/bin'/('xr-hostcheck.exe' if WIN else 'xr-hostcheck')
XLATE=ROOT/'bundle/shader-tool'/('totk_xlate.exe' if WIN else 'totk_xlate')
ASTCENC=ROOT/'bundle/bin'/('astcenc-avx2.exe' if WIN else 'astcenc-avx2')
GAME_LIBS=('SDL3.dll','libopus-0.dll','libiconv-2.dll') if WIN else ('libSDL3.so.0',)
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(SRC))
import preflight,romfs_pack,jump_overlay,executar_sdk_constructors as sdk,executar_native_compile as native
from verificar_integral import summarize

def digest(p):return native.digest(pathlib.Path(p))
def fingerprint(*parts):return hashlib.sha256(json.dumps(parts,sort_keys=True,default=str).encode()).hexdigest()
def tracked_files(root, paths):
    return {p.relative_to(root).as_posix():digest(p) for p in sorted(paths) if p.is_file()}

def extract_control_icon_best_effort(base,keys,dest,work,log):
    """Extracting the user-specific artwork is optional; never fail an otherwise valid install for it."""
    try:
        info=extract_control_icon(base,keys,dest,work)
    except Exception as exc:
        # Keep the log useful on Proton without copying local paths or key-related diagnostics into it.
        log('Ícone original indisponível; o instalador continuará com ícone local válido ou arte do XRabbids. '
            f'({type(exc).__name__})')
        return None
    if info:
        log('Ícone extraído localmente do Control NCA para esta recompilação.')
    return info

def upgrade_legacy_icon_best_effort(icon_path,log):
    """A legacy icon conversion is also optional; preserve the file and allow the normal fallback path."""
    try:
        return upgrade_legacy_icon(icon_path)
    except Exception as exc:
        log('Falha ao normalizar o ícone local; o instalador continuará com o ícone existente ou a arte do XRabbids. '
            f'({type(exc).__name__})')
        return False

def lift_inputs():
    return [SRC/'moria.py',*sorted((SRC/'totk-pc-recomp-0.5.1/recomp').glob('*.py'))]

def lift_hashes(c):
    gen=generated(c)
    units,_=native.load_units(gen,False)
    tracked=[p for _,p in units]+list(gen.rglob('*.h'))+[gen/'layout.json']
    tracked += [gen/m/'manifest.json' for m in native.EXPECTED]
    if any(not p.is_file() for p in tracked):raise ValueError('Artefatos guest incompletos.')
    return tracked_files(gen,tracked)
def run(ctx,step,command,cwd=None,env=None):
    env=env or dict(os.environ,PATH=os.pathsep.join((str(CC.parent),str(PYTHON.parent),os.environ.get('PATH',''))))
    p=subprocess.Popen([str(x) for x in command],cwd=cwd or SRC,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
    try:
        for line in p.stdout:
            ctx.reporter.log(line.rstrip())
            import re
            m=re.search(r'\[(\d+)/(\d+)\]|emitted (\d+)/(\d+)|(\d+) of (\d+) (?:pairs|variants)',line)
            if m:
                phase=('translate' if 'pairs' in line else 'pipeline') if step=='prepare' else 'work'
                ctx.reporter.progress(step,phase,int(m.group(1) or m.group(3) or m.group(5)),int(m.group(2) or m.group(4) or m.group(6)),'units')
        if p.wait():raise RuntimeError(f'{step}: processo falhou; veja o log')
    except BaseException:
        if p.poll() is None:p.terminate();p.wait()
        raise

def paths(ctx):
    base=ctx.dest/'exefs'
    romfs=pathlib.Path(ctx.options.update).resolve() if ctx.options.update else None
    return base,romfs
def host_info():
    env={k:v for k,v in os.environ.items() if not k.startswith(('VK_LAYER_','VK_LOADER_','VK_VALIDATION_')) and k!='VK_INSTANCE_LAYERS'}
    exe=HOSTCHECK;manifest=json.loads((ROOT/'bundle-manifest.json').read_text(encoding='utf-8'))
    if not exe.is_file() or digest(exe)!=manifest.get(exe.relative_to(ROOT).as_posix()):raise ValueError('Verificador de hardware ausente ou corrompido.')
    p=subprocess.run([str(exe)],env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30)
    if p.returncode:raise ValueError('Falha ao verificar processador e Vulkan.')
    h=json.loads(p.stdout)
    if not h.get('x86_64_v3'):raise ValueError('Este build requer processador com AVX2 e FMA (x86-64-v3).')
    if not h.get('loader') or not any(d.get('api',[0,0])[:2]>=[1,3] for d in h.get('devices',[])):raise ValueError('Vulkan 1.3 não disponível.')
    return h

def pipeline_cache_matches(path,devices):
    try:
        with path.open('rb') as stream:
            size,version,vendor,device,uuid=struct.unpack('<IIII16s',stream.read(32))
        return size>=32 and size<path.stat().st_size and version==1 and any(
            (vendor,device,uuid.hex())==(d.get('vendor'),d.get('device'),d.get('pipeline_uuid'))
            for d in devices)
    except (OSError,struct.error):
        return False
def cache(ctx):return ctx.dest/'romfs-cache'
def local_romfs_valid(path):
    try:
        image=path/'romfs.bin';index=json.loads((path/'index.json').read_text(encoding='utf-8'))
        if image.stat().st_size!=preflight.ROMFS_BYTES or digest(image)!=preflight.ROMFS_SHA256:return False
        if index.get('romfs_size')!=preflight.ROMFS_BYTES or index.get('romfs_sha256')!=preflight.ROMFS_SHA256:return False
        entries=[];offset=0
        for e in index['files']:
            if e['offset']!=offset:return False
            entries.append({'path':e['path'],'size':e['size']});offset+=e['size']
        canonical=json.dumps(entries,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode('utf-8')
        return offset==preflight.ROMFS_BYTES and hashlib.sha256(canonical).hexdigest()==preflight.ROMFS_INVENTORY_SHA256
    except (OSError,ValueError,KeyError,TypeError):return False
def genroot(ctx):return ctx.dest/'work/generation'
def generated(ctx):return genroot(ctx)/'generated_full'
def native_dir(ctx):return ctx.dest/'work/native'
def app(ctx):return ctx.dest/'work/staged-app'
class Check(Step):
    id='check';always=True
    def run(self,ctx):
        exefs,romfs=paths(ctx);dest=ctx.dest
        recover(dest)
        sources=[pathlib.Path(p).resolve() for p in (ctx.options.base,ctx.options.update,
                  getattr(ctx.options,'keys',None),getattr(ctx.options,'dlc_dir',None),
                  *(getattr(ctx.options,f'dlc{i}',None) for i in range(1,5))) if p]
        launcher_dest=bool(getattr(ctx.options,'recomplauncher',False) and dest.parent==ROOT and dest.name=='game')
        if any(dest==p or dest in p.parents or (p in dest.parents and not (launcher_dest and p==ROOT)) for p in (*sources,ROOT)):raise ValueError('Escolha um destino separado do setup e das pastas originais.')
        if not getattr(ctx.options,'base',None) and not getattr(ctx.options,'update',None):
            local_markers=(dest/'xrabbids-install.json',dest/'installation.json')
            local_data=any(p.is_file() for p in local_markers)
            local_data |= any(p.is_dir() and any(p.iterdir()) for p in (exefs,cache(ctx)))
            if not local_data:
                raise InstallError('check.inputs_needed')
        manifest=json.loads((ROOT/'bundle-manifest.json').read_text(encoding='utf-8'))
        for name,h in manifest.items():
            p=ROOT.joinpath(*pathlib.PurePosixPath(name).parts)
            if not p.is_file() or digest(p)!=h:raise ValueError('Ferramenta ausente ou corrompida: '+name)
        base=pathlib.Path(ctx.options.base).resolve() if ctx.options.base else None
        update=pathlib.Path(ctx.options.update).resolve() if ctx.options.update else None
        keys=pathlib.Path(ctx.options.keys).resolve() if getattr(ctx.options,'keys',None) else None
        direct=bool(base and update and base.is_file() and update.is_file() and keys and keys.is_file())
        if direct and (not exefs.is_dir() or not local_romfs_valid(cache(ctx))):
            ctx.reporter.log('Importando NSP base e update para a instalação local.')
            result=import_base_update(base,update,keys,dest,ctx.temp,ctx.reporter)
            ctx.reporter.log('NSP validados: Title ID %s, jogo %s, ExeFS %s, RomFS %d arquivos.' %
                             (result['title_id'],result['version'],result['exefs_sha256'][:16],result['romfs_files']))
        dlc_dir=pathlib.Path(ctx.options.dlc_dir).resolve() if getattr(ctx.options,'dlc_dir',None) else None
        selected_dlc_inputs={i:pathlib.Path(value).resolve() for i in range(1,5)
                             if (value:=getattr(ctx.options,f'dlc{i}',None)) is not None}
        if dlc_dir and selected_dlc_inputs:
            raise ValueError('Use either the shared DLC folder or the independent DLC slots, not both.')
        if dlc_dir:
            if not dlc_dir.is_dir():raise ValueError('A pasta selecionada para as DLCs não existe.')
            packages=sorted(dlc_dir.glob('*.nsp'))
            extracted=find_extracted_dlc_folders(dlc_dir,allow_empty=True)
            if packages and extracted:
                raise ValueError('Selecione somente NSPs de DLC ou pastas de DLC extraídas, não os dois formatos juntos.')
            if packages:
                if keys is None or not keys.is_file():raise ValueError('DLCs em NSP exigem prod.keys. Selecione-a no método NSP/XCI.')
                import_dlcs(packages,keys,dest,ctx.temp,ctx.reporter)
            elif extracted:
                import_extracted_dlcs(dlc_dir,dest,ctx.reporter)
            else:
                raise ValueError('A pasta precisa conter NSPs de DLC ou subpastas extraídas 1–4 / Title IDs AOC.')
        if selected_dlc_inputs:
            nsp_inputs=[]
            nsp_indices=[]
            folder_inputs={}
            for index,path in sorted(selected_dlc_inputs.items()):
                if path.is_file():
                    if path.suffix.casefold()!='.nsp':
                        raise ValueError(f'DLC {index} must be an NSP file or an extracted RomFS folder.')
                    nsp_inputs.append(path);nsp_indices.append(index)
                elif path.is_dir():
                    folder_inputs[index]=path
                else:
                    raise ValueError(f'DLC {index} input does not exist or is not accessible.')
            if nsp_inputs:
                if keys is None or not keys.is_file():
                    raise ValueError('Selected DLC NSP files require the user\'s prod.keys file.')
                import_dlcs(nsp_inputs,keys,dest,ctx.temp,ctx.reporter,expected_indices=nsp_indices)
            if folder_inputs:
                import_extracted_dlc_inputs(folder_inputs,dest,ctx.reporter)
        # Re-extract the local game icon from the user's base package in this build run, immediately before
        # compilation. Never put Control NCA artwork in the project tree or release archives.
        icon_path=dest/'user-assets/game-icon.ico'
        before=digest(icon_path) if valid_icon(icon_path) else None
        if WIN and base and base.is_file() and keys and keys.is_file():
            extract_control_icon_best_effort(base,keys,dest,ctx.temp/'compile-icon',ctx.reporter.log)
        if upgrade_legacy_icon_best_effort(icon_path,ctx.reporter.log):
            metadata=icon_path.with_name('game-icon-source.json')
            try:
                source=json.loads(metadata.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                source=None
            if isinstance(source, dict) and source.get('ico_sha256') == before:
                source['ico_sha256']=digest(icon_path)
                staged=metadata.with_suffix('.tmp')
                staged.write_text(json.dumps(source,indent=2)+'\n',encoding='utf-8')
                staged.replace(metadata)
            ctx.reporter.log('Ícone local convertido para o formato de ícones pequenos do Windows.')
        after=digest(icon_path) if valid_icon(icon_path) else None
        if after is None:
            ctx.reporter.log('Ícone original indisponível. O launcher usará a arte do XRabbids.')
        if before != after:
            ctx.keys.clear()
            ctx.plan(set(ctx.forced)|{'compile'})
            ctx.reporter.emit('plan',run=[s.id for s in ctx.steps if ctx.runs[s.id]],
                              skip={s.id:ctx.reasons[s.id] for s in ctx.steps if not ctx.runs[s.id]})
        try:preflight.validate_exefs(exefs,ctx.reporter.log)
        except (OSError,ValueError):
            original=pathlib.Path(ctx.options.base).resolve() if ctx.options.base and not direct else None
            if original is None:
                try:
                    recorded=json.loads((dest/'installation.json').read_text(encoding='utf-8')).get('exefs')
                    if recorded:original=pathlib.Path(recorded).resolve()
                except (OSError,ValueError):pass
            if original is None or original==exefs:raise ValueError('ExeFS local ausente ou corrompido. Selecione novamente o ExeFS original para repará-lo.') from None
            try:
                preflight.validate_exefs(original,ctx.reporter.log)
            except (OSError,ValueError) as exc:
                raise ValueError(f'ExeFS local indisponível. Selecione o ExeFS original válido. {exc}') from exc
            exefs.mkdir(parents=True,exist_ok=True)
            for name in preflight.EXEFS_HASHES:
                if (exefs/name).is_file() and digest(exefs/name)==preflight.EXEFS_HASHES[name]:
                    continue
                tmp=exefs/(name+'.partial');shutil.copyfile(original/name,tmp)
                if digest(tmp)!=preflight.EXEFS_HASHES[name]:raise ValueError('ExeFS mudou durante a cópia: '+name)
                tmp.replace(exefs/name)
        ctx.local_romfs_valid=local_romfs_valid(cache(ctx))
        if not ctx.local_romfs_valid:
            if romfs is None:raise ValueError('RomFS local ausente ou corrompido. Selecione novamente o RomFS original para repará-lo.')
            entries=preflight.build_inventory(romfs)
            if shutil.disk_usage(dest).free < sum(e['size'] for e in entries)+(10<<30):raise ValueError('Espaço insuficiente no destino para preparar o RomFS.')
            inv=dest/'work/romfs-inventory.json';inv.parent.mkdir(parents=True,exist_ok=True)
            temp=inv.with_suffix('.tmp');temp.write_text(json.dumps(entries,ensure_ascii=False),encoding='utf-8');temp.replace(inv)
        ctx.state['version']='1.9.589692';ctx.state['inputs']={'base':{'path':str(exefs)},'update':{'path':str(cache(ctx))}}
        if getattr(ctx.options,'lang',None):ctx.state['lang']=ctx.options.lang
class Extract(Step):
    id='extract';always=True
    def key(self,c):return fingerprint('romfs-v4-owned',preflight.ROMFS_SHA256,preflight.ROMFS_INVENTORY_SHA256)
    def current(self,c,r):return (cache(c)/'romfs.bin').is_file() and (cache(c)/'index.json').is_file() and (cache(c)/'source.json').is_file()
    def run(self,c):
        if c.local_romfs_valid:return {'sha256':preflight.ROMFS_SHA256,'bytes':preflight.ROMFS_BYTES,'reused':True}
        with contextlib.redirect_stdout(sys.stderr):
            m,_=romfs_pack.prepare(paths(c)[1],cache(c),c.dest/'work/romfs-inventory.json',
                                   expected_sha=preflight.ROMFS_SHA256)
        return {'sha256':m['romfs_sha256'],'bytes':m['romfs_size']}
class Lift(Step):
    id='lift'
    def key(self,c):
        # Keep the established alpha.2 fingerprint for installs with manifests.
        return fingerprint('lift-v1',c.keys['extract'],*[digest(x) for x in lift_inputs()])
    def current(self,c,r):
        try:
            return (lift_hashes(c)==r['file_hashes'] and
                    summarize(json.loads((genroot(c)/'diagnostico.json').read_text(encoding='utf-8')))['generation_complete'])
        except (OSError,ValueError,KeyError):return False
    def run(self,c):
        # Alpha.1's standalone setup kept per-unit source hashes and the
        # original ExeFS fingerprint, but did not emit the install manifest.
        legacy=hashlib.sha256()
        for path in lift_inputs():
            legacy.update(path.relative_to(SRC).as_posix().encode())
            legacy.update(bytes.fromhex(digest(path)))
        if not c.record(self.id) and legacy.hexdigest()=='8e07103b1a1d2b8e4831f7eb004f61e3d575c2a650b596eb38918c773a6e61b5':
            try:
                report=json.loads((native_dir(c)/'native_compile.json').read_text(encoding='utf-8'))
                generation=json.loads((genroot(c)/'diagnostico.json').read_text(encoding='utf-8'))
                hashes=lift_hashes(c)
                sources={f"{u['module']}/{u['source']}":u['source_sha256'] for u in report['units']}
                actual={name:value for name,value in hashes.items() if name.endswith('.c')}
                if report['compile_passed'] and sources==actual and generation['sha256']==preflight.EXEFS_HASHES and summarize(generation)['generation_complete']:
                    c.reporter.log('Geração guest anterior verificada pelos hashes do relatório local.')
                    return {'file_hashes':hashes}
            except (OSError,ValueError,KeyError,TypeError):
                pass
        run(c,self.id,[PYTHON,SRC/'moria.py','--exefs',paths(c)[0],'--out',genroot(c),'--full','--jobs','2'])
        result=summarize(json.loads((genroot(c)/'diagnostico.json').read_text(encoding='utf-8')))
        if not result['generation_complete'] or result['requires_unsupported_review']:raise ValueError('Geração guest incompleta.')
        return {'functions':result['totals']['functions'],'file_hashes':lift_hashes(c)}
class Compile(Step):
    id='compile'
    def key(self,c):
        runtime=SRC/'totk-pc-recomp-0.5.1/runtime'
        inputs=tracked_files(runtime,(p for p in runtime.rglob('*') if p.suffix in ('.c','.cpp','.h','.ico','.rc','.manifest','.inc')))
        user_icon=c.dest/'user-assets/game-icon.ico'
        local_icon_hash=digest(user_icon) if valid_icon(user_icon) else digest(runtime/'xrabbids.ico')
        manifest=json.loads((ROOT/'bundle-manifest.json').read_text(encoding='utf-8'))
        ninja_name=NINJA.relative_to(ROOT).as_posix()
        tools={name:sha for name,sha in manifest.items() if name.startswith(('bundle/llvm/','bundle/runtime/deps/')) or name==ninja_name}
        scripts=[SRC/n for n in ('executar_native_compile.py','executar_sdk_constructors.py','jump_overlay.py','xr_snowdrop_overlays.py')]
        scripts += [runtime.parent/'tools'/n for n in ('build_game.py','romfs_index.py')]
        icon_scripts=[ROOT/'installer'/name for name in ('local_icon.py','game_import.py','icon_to_png.ps1')]
        return fingerprint('compile-v7-linux-native-control-nca-icon',c.keys['lift'],c.layout.release,inputs,local_icon_hash,tools,
                           tracked_files(SRC,scripts),tracked_files(ROOT,icon_scripts))
    def current(self,c,r):
        p=c.dest/'app'/GAME_EXE
        index=c.dest/'app/romfs-index.bin'
        return p.is_file() and index.is_file() and sdk.native_x64(p) and digest(p)==r.get('sha256') and digest(index)==r.get('index_sha256')
    def run(self,c):
        exefs,_=paths(c);gen=generated(c);out=native_dir(c);out.mkdir(parents=True,exist_ok=True);cc=CC;jobs=max(1,min(6,(os.cpu_count() or 2)//2))
        sysroot=getattr(c.layout,'sysroot',None) if not WIN else None
        if sysroot and not pathlib.Path(sysroot).is_dir():raise ValueError('Sysroot Linux do bundle está ausente ou incompleto.')
        sysroot_files=sorted((name,sha) for name,sha in json.loads((ROOT/'bundle-manifest.json').read_text(encoding='utf-8')).items()
                             if name.startswith('bundle/llvm/sysroot/'))
        sysroot_id=fingerprint(sysroot_files) if sysroot else ''
        native_args=[PYTHON,SRC/'executar_native_compile.py','--gen',gen,'--compiler',cc,'--out',out,'--jobs',str(jobs)]
        if sysroot:native_args += ['--sysroot',sysroot,'--sysroot-id',sysroot_id]
        run(c,self.id,native_args)
        info=json.loads((out/'native_compile.json').read_text());units,_=native.load_units(gen,False)
        env=dict(os.environ,PATH=str(cc.parent)+os.pathsep+os.environ.get('PATH',''))
        target_flags=[] if WIN else ['--target=x86_64-linux-gnu']+([f'--sysroot={pathlib.Path(sysroot).resolve()}'] if sysroot else [])
        overlay,_=jump_overlay.prepare(exefs,gen,out/'libmoria_guest.a',out,cc,AR,env,jobs,units,info['build_key'],c.reporter.log,target_flags,sysroot_id)
        build=app(c);build.mkdir(parents=True,exist_ok=True)
        user_icon=c.dest/'user-assets/game-icon.ico'
        exe,_=sdk.plan(gen,overlay,build,cc,c.layout.deps,NINJA,jobs,cache(c),sysroot=sysroot,sysroot_id=sysroot_id,
                       local_icon=user_icon if WIN and valid_icon(user_icon) else None)
        run(c,self.id,[NINJA,'-f',build/'build.ninja','-j',str(jobs)],SRC/'totk-pc-recomp-0.5.1')
        if not sdk.native_x64(exe):raise ValueError('Executável nativo x86-64 inválido.')
        shutil.copy2(exe,build/GAME_EXE)
        if not WIN:(build/GAME_EXE).chmod(0o755)
        index=build/'romfs-index.bin'
        if not index.is_file():raise ValueError('Índice do RomFS não foi gerado.')
        return {'sha256':digest(build/GAME_EXE),'index_sha256':digest(index)}
class Prepare(Step):
    id='prepare'
    def key(self,c):
        shaders=ROOT/'reference-tools'
        runtime=SRC/'totk-pc-recomp-0.5.1/runtime'
        gpu_inputs=[p for p in runtime.glob('*') if p.name.startswith(('vk_', 'gfx_shader', 'nvn_')) and p.suffix in ('.c','.cpp','.h')]
        gpu_inputs += list((runtime/'shaders').rglob('*'))
        manifest=json.loads((ROOT/'bundle-manifest.json').read_text(encoding='utf-8'))
        translator={name:sha for name,sha in manifest.items() if name.startswith(('bundle/shader-tool/','bundle/dotnet/'))}
        c.shader_devices=host_info()['devices']
        shader_scripts=[p for p in shaders.glob('*.py') if p.name not in {
            'prepare_prompts.py','prepare_xrabbids_prompts.py','snowdrop_prompt_assets.py','snowdrop_sdf.py','tegra_swizzle.py'}]
        shader_runtime=tracked_files(runtime,gpu_inputs)
        # VolumeDelta changes CPU staging copies; it does not alter translated shader code or Vulkan pipeline ABI.
        # Map this exact source pair to alpha.2's texture source hash so compatible shader/pipeline caches survive.
        if shader_runtime.get('vk_texture.c')=='d9aa8d9c0ed00f56d0002c846918a6155bdda4e0de69b70817965a4ba3189711':
            shader_runtime['vk_texture.c']='763aaa4bde0e68857c2f5ec1e9ae5918f44e5d96e8d24063aeac7dbffb2869d1'
        c.shader_key=fingerprint('xr-shaders-v1',c.keys['extract'],tracked_files(shaders,shader_scripts),
                                 shader_runtime,translator,c.shader_devices)
        launcher=ROOT/'bundle/bin/xrabbids-game-launcher.exe' if WIN else None
        game_icon=c.dest/'user-assets/game-icon.ico'
        launcher_sources=([ROOT/'installer/game-launcher/game_launcher.c',
                          ROOT/'installer/game-launcher/game_launcher.rc',
                          ROOT/'installer/build_launcher.py',ROOT/'installer/local_icon.py',
                          ROOT/'installer/game_import.py',ROOT/'installer/__init__.py',ROOT/'installer/ini.py']
                         if WIN else [ROOT/'run_game.py',ROOT/'installer/xr_steps.py',
                                      ROOT/'installer/__init__.py',ROOT/'installer/ini.py'])
        local_icon_hash=digest(game_icon) if valid_icon(game_icon) else 'project-fallback'
        prompt_tools=[shaders/'prepare_xrabbids_prompts.py',shaders/'prompt_typography_masks.py',
                      shaders/'snowdrop_prompt_assets.py',
                      shaders/'snowdrop_sdf.py',shaders/'tegra_swizzle.py',shaders/'TEGRA-SWIZZLE-MIT-LICENSE.txt']
        prompt_encoder=ASTCENC
        mods_inputs=[]
        mods=c.dest/'mods'
        if mods.is_dir():
            suffixes=(pathlib.PurePosixPath('romfs/moria/sdf/nx/data/sdf-A-0208.sdfdata').parts,
                      pathlib.PurePosixPath('romfs/moria/sdf/nx/data/sdf.sdftoc').parts)
            for p in mods.rglob('*'):
                if not p.is_file() or p.name not in ('sdf-A-0208.sdfdata','sdf.sdftoc'):continue
                parts=p.relative_to(mods).as_posix().split('/')
                if any(tuple(parts[-len(suffix):])==suffix and ('romfs' in parts or 'romfslite' in parts)
                       for suffix in suffixes):
                    mods_inputs.append(p)
        ini_file=c.dest/'app/totk.ini'
        ini_text=ini_file.read_text(encoding='utf-8-sig') if ini_file.is_file() else ''
        ini_sha=hashlib.sha256(xr_game_ini(ini_text).encode('utf-8')).hexdigest()
        return fingerprint('prepare-v8-local-snowdrop-prompts',c.shader_key,c.keys['compile'],digest(ROOT/'installer/xr_steps.py'),
                           digest(ROOT/'run_game.py'),
                            digest(launcher) if launcher and launcher.is_file() else 'native-launcher-script',
                           tracked_files(ROOT,launcher_sources),tracked_files(c.dest,mods_inputs),ini_sha,
                           tracked_files(ROOT,prompt_tools),digest(prompt_encoder) if prompt_encoder.is_file() else 'missing-astcenc',
                           local_icon_hash,manifest)

    def shaders_current(self,c,r):
        if not r or r.get('shader_key')!=c.shader_key:return False
        prepared=c.dest/'cache/shader-prepared.bin'
        pack=c.dest/'cache/shaders/shader-cache.pack'
        pipeline=c.dest/'cache/pipeline-cache.bin'
        return (pipeline_cache_matches(pipeline,c.shader_devices) and prepared.is_file() and pack.is_file()
                and digest(prepared)==r.get('prepared_sha256') and digest(pack)==r.get('pack_sha256'))
    def current(self,c,r):
        if c.will_run('compile'):return False
        if not (c.dest/'app/totk.ini').is_file():return False
        managed=r.get('managed_sha256')
        if not isinstance(managed,dict) or not managed:return False
        for name,expected in managed.items():
            relative=pathlib.PurePosixPath(name)
            if relative.is_absolute() or '..' in relative.parts:return False
            p=c.dest.joinpath(*relative.parts)
            if not p.is_file() or digest(p)!=expected:return False
        return self.shaders_current(c,r)
    def run(self,c):
        sys.path.insert(0,str(ROOT/'reference-tools'))
        import prepare_shaders,pack_shader_cache,prepare_xrabbids_prompts
        stage=pathlib.Path(tempfile.mkdtemp(prefix='xr-prepare-',dir=c.dest/'work'))
        stage_cache=c.dest/'work/shader-prepare'/c.shader_key
        old=c.record(self.id)
        keep_shaders=self.shaders_current(c,old)
        if keep_shaders:
            c.reporter.log('Caches de shaders e pipelines compatíveis: preservados.')
        else:
            stage_cache.mkdir(parents=True,exist_ok=True)
        if not keep_shaders and not c.will_run('compile'):
            app(c).mkdir(parents=True,exist_ok=True)
            for name in (GAME_EXE,'romfs-index.bin'):
                source=c.dest/'app'/name
                if not source.is_file():raise ValueError('Arquivo do aplicativo ausente: '+name)
                shutil.copy2(source,app(c)/name)
        dlls=GAME_LIBS
        if not keep_shaders:
            for name in dlls:
                source=ROOT/'bundle/bin'/name
                if source.is_file():shutil.copy2(source,app(c)/name)
        shutil.copy2(ROOT/'run_game.py',stage/'run_game.py')
        installer_pkg=stage/'installer'
        installer_pkg.mkdir(parents=True,exist_ok=True)
        shutil.copy2(ROOT/'installer/__init__.py',installer_pkg/'__init__.py')
        shutil.copy2(ROOT/'installer/ini.py',installer_pkg/'ini.py')
        ini_file=c.dest/'app/totk.ini'
        original_ini=ini_file.read_text(encoding='utf-8-sig') if ini_file.is_file() else ''
        normalized_ini=xr_game_ini(original_ini)
        prompt_ini=ini_file
        if not ini_file.is_file() or normalized_ini!=original_ini:
            prompt_ini=stage/'app/totk.ini'
            prompt_ini.parent.mkdir(parents=True,exist_ok=True)
            prompt_ini.write_text(normalized_ini,encoding='utf-8',newline='\n')
        files=[];managed={}
        def add(source,relative):
            target=c.dest/relative
            sha=digest(source)
            if relative.parts[0]!='cache':managed[relative.as_posix()]=sha
            if not target.is_file() or sha!=digest(target):files.append((source,relative))

        for folder in ('python','shader-tool','dotnet','licenses'):
            bundle=ROOT/'bundle'/folder
            for source in bundle.rglob('*'):
                if source.is_file():add(source,pathlib.Path('runtime')/folder/source.relative_to(bundle))
        for f,name in ((SRC/'totk-pc-recomp-0.5.1/LICENSE','TOTK-LICENSE.txt'),(ROOT/'TOTK-0.5.2-LICENSE.txt','TOTK-installer-LICENSE.txt'),(ROOT/'NXNative-LICENSE.txt','NXNative-LICENSE.txt'),(SRC/'totk-pc-recomp-0.5.1/tools/vendor/ryujinx/LICENSE.txt','Ryujinx-LICENSE.txt'),(SRC/'totk-pc-recomp-0.5.1/tools/xlate/LICENSE','Translator-LICENSE.txt'),(SRC/'totk-pc-recomp-0.5.1/runtime/third_party/imgui/LICENSE.txt','ImGui-LICENSE.txt'),(SRC/'totk-pc-recomp-0.5.1/runtime/third_party/FidelityFX/LICENSE.txt','FidelityFX-runtime-LICENSE.txt'),(SRC/'totk-pc-recomp-0.5.1/runtime/ui/fonts/LICENSE-Roboto.txt','Roboto-LICENSE.txt'),(SRC/'totk-pc-recomp-0.5.1/tools/vendor/ryujinx/src/Spv.Generator/LICENSE','Spv-Generator-LICENSE.txt')):add(f,pathlib.Path('runtime/licenses')/name)
        for directory in ('profile','cache','mods','dlc','prompts'):
            (c.dest/directory).mkdir(exist_ok=True)
        # Build the four visual-style/physical-layout combinations from this install's RomFS cache and enabled mods.
        # The source package carries only the encoder and scripts; generated Snowdrop assets remain install-local.
        prompt_root=stage/'prompts'
        prompt_work=c.dest/'work/prompt-prepare'
        prompt_encoder=ASTCENC
        if not prompt_encoder.is_file():raise ValueError('ARM astcenc is missing; prompt overlays were not prepared.')
        prompt_cmd=[PYTHON,ROOT/'reference-tools/prepare_xrabbids_prompts.py',
                    '--romfs',cache(c),'--out',prompt_root,'--astcenc',prompt_encoder,
                    '--mods',c.dest/'mods','--ini',prompt_ini,'--work',prompt_work]
        try:
            run(c,self.id,prompt_cmd,ROOT,dict(os.environ,PATH=str(PYTHON.parent)+os.pathsep+os.environ.get('PATH','')))
            prompt_summary=json.loads((prompt_work/'prepare-result.json').read_text(encoding='utf-8'))
            if len(prompt_summary)!=4 or any(
                    item.get('files')!=2 or item.get('fallback_assets') or
                    item.get('repacked_button_group',{}).get('entries')!=39 or
                    item.get('repacked_button_group',{}).get('packed_bytes',1)>
                    item.get('repacked_button_group',{}).get('range_bytes',0) or
                    item.get('repacked_button_group',{}).get('slack_bytes',-1)<0
                    for item in prompt_summary.values()):
                raise ValueError('Xbox/PlayStation prompt packages are incomplete; Prepare stopped before replacing installed files.')
            for name,item in prompt_summary.items():
                group=item['repacked_button_group']
                c.reporter.log('Prompts %s: SDF data and table validated; %d bytes packed in a %d-byte safe range '
                        '(%d free; %s).%s' %
                        (name,group['packed_bytes'],group['range_bytes'],group['slack_bytes'],
                         'relocated to an unreferenced SDF gap' if group.get('relocated') else 'kept in its original range',
                         ' Merged mods: '+', '.join(item['merged_mods']) if item.get('merged_mods') else ''))
        finally:
            # The work folder contains temporary decoded textures from local game files.
            shutil.rmtree(prompt_work,ignore_errors=True)
        (stage/'installation.json').write_text(json.dumps({'version':c.layout.release,'game_version':'1.9.589692','exefs':str(paths(c)[0]),'romfs_cache':str(cache(c))},indent=2),encoding='utf-8')
        if WIN:
            (stage/'Jogar_XRabbids.bat').write_text('@echo off\r\n"%~dp0runtime\\python\\pythonw.exe" "%~dp0run_game.py"\r\n',encoding='ascii')
            (stage/'Jogar_FMV_Audio_Diagnostic.bat').write_text('@echo off\r\n"%~dp0runtime\\python\\pythonw.exe" "%~dp0run_game.py" --audio-trace\r\n',encoding='ascii')
            launcher=ROOT/'bundle/bin/xrabbids-game-launcher.exe'
            if not launcher.is_file():raise ValueError('Launcher nativo do XRabbids ausente.')
            launcher_info=build_game_launcher(ROOT,c.dest,stage/GAME_EXE,launcher)
        else:
            launch_text='#!/bin/sh\nset -eu\nHERE="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"\nexec "$HERE/runtime/python/bin/python3" "$HERE/run_game.py" "$@"\n'
            diag_text=launch_text.replace('"$HERE/run_game.py" "$@"','"$HERE/run_game.py" --audio-trace "$@"')
            (stage/'Jogar_XRabbids.sh').write_text(launch_text,encoding='utf-8')
            (stage/'Jogar_FMV_Audio_Diagnostic.sh').write_text(diag_text,encoding='utf-8')
            (stage/'Jogar_XRabbids.sh').chmod(0o755)
            (stage/'Jogar_FMV_Audio_Diagnostic.sh').chmod(0o755)
            launcher_info={'sha256':digest(stage/GAME_EXE),'icon':'project-fallback'}
        if launcher_info.get('icon')=='control-nca':
            (stage/'user-assets').mkdir(parents=True,exist_ok=True)
            shutil.copy2(c.dest/'user-assets/game-icon.ico',stage/'user-assets/game-icon.ico')
            local_icon_manifest={'source':'Control NCA', 'source_sha256':None,
                                 'ico_sha256':launcher_info['icon_sha256'],
                                 'launcher_sha256':launcher_info['sha256']}
            icon_source= c.dest/'user-assets/game-icon-source.json'
            try:
                source_data=json.loads(icon_source.read_text(encoding='utf-8'))
                if source_data.get('ico_sha256')==launcher_info['icon_sha256']:
                    local_icon_manifest['source_sha256']=source_data.get('source_sha256')
                    shutil.copy2(icon_source,stage/'user-assets/game-icon-source.json')
            except (OSError,ValueError,TypeError):
                pass
            icon_manifest=stage/'user-assets/game-icon.json'
            icon_manifest.parent.mkdir(parents=True,exist_ok=True)
            icon_manifest.write_text(json.dumps(local_icon_manifest,indent=2)+'\n',encoding='utf-8')
        if keep_shaders:
            result={name:old[name] for name in ('programs','variants','prepared_sha256','pack_sha256')}
        else:
            result=self.prepare_cache(c,stage_cache,prepare_shaders,pack_shader_cache)
            for source in stage_cache.rglob('*'):
                if source.is_file() and source.name in (
                    'seed-answers.bin','seed-programs.bin','shader-prepared.bin','shader-cache.pack','pipeline-cache.bin'
                ):
                    add(source,pathlib.Path('cache')/source.relative_to(stage_cache))
        main_launcher='Jogar_XRabbids.bat' if WIN else 'Jogar_XRabbids.sh'
        diag_launcher='Jogar_FMV_Audio_Diagnostic.bat' if WIN else 'Jogar_FMV_Audio_Diagnostic.sh'
        result.update(shader_key=c.shader_key,launcher_sha256=digest(stage/main_launcher))
        result['game_launcher_sha256']=launcher_info['sha256']
        result['audio_diagnostic_launcher_sha256']=digest(stage/diag_launcher)
        for source in stage.rglob('*'):
            if source.is_file() and source.name!='prepare-result.json':add(source,source.relative_to(stage))
        for name in (GAME_EXE,'romfs-index.bin'):
            source=(app(c) if c.will_run('compile') else c.dest/'app')/name
            add(source,pathlib.Path('app')/name)
        for name in dlls:
            source=ROOT/'bundle/bin'/name
            if source.is_file():add(source,pathlib.Path('app')/name)
        result['managed_sha256']=managed
        replace_files(c.dest,files)
        if os.name == 'nt' and any(relative == pathlib.Path('XRabbids.exe') for _, relative in files):
            import ctypes
            notify = ctypes.windll.shell32.SHChangeNotify
            notify.argtypes = (ctypes.c_long, ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_void_p)
            notify.restype = None
            notify(0x2000, 0x0005, str(c.dest/'XRabbids.exe'), None)  # SHCNE_UPDATEITEM, SHCNF_PATHW
        if (not keep_shaders and stage_cache.resolve().is_relative_to(c.dest.resolve()) and
                stage_cache.resolve().parent==(c.dest/'work/shader-prepare').resolve()):
            shutil.rmtree(stage_cache,ignore_errors=True)
        if (stage.resolve().is_relative_to(c.dest.resolve()) and stage.parent.resolve()==(c.dest/'work').resolve()
                and stage.name.startswith('xr-prepare-')):
            shutil.rmtree(stage,ignore_errors=True)
        return result

    def prepare_cache(self,c,stage_cache,prepare_shaders,pack_shader_cache):
        try:
            inventory=prepare_shaders.write_seeds(cache(c),stage_cache,
                lambda n,total:c.reporter.progress(self.id,'inventory',n,total,'files'))
        except SystemExit as e:
            raise ValueError('Erro ao ler dados de shaders do RomFS: '+str(e)) from None
        c.reporter.log('Snowdrop seed: %d programs' % inventory['programs'])
        shaders=stage_cache/'shaders';shaders.mkdir(exist_ok=True)
        env={k:v for k,v in os.environ.items() if not k.startswith(('TOTK_','VK_LAYER_','VK_LOADER_','VK_VALIDATION_')) and k!='VK_INSTANCE_LAYERS'}
        translator=XLATE
        # Leave TOTK_PREWARM_XLATE unset so the runtime uses its default: half the usable CPUs, capped at 16.
        env.update({'PATH':str(app(c))+os.pathsep+env.get('PATH',''), 'TOTK_GPU':'vulkan', 'TOTK_XLATE':str(translator), 'TOTK_XLATE_ID':(translator.parent/'totk_xlate.id').read_text().strip(),
            'TOTK_SHADER_CACHE':str(shaders), 'TOTK_PIPELINE_CACHE':str(stage_cache/'pipeline-cache.bin')})
        if WIN:env.update({'DOTNET_ROOT':str(ROOT/'bundle/dotnet'),'DOTNET_ROOT_X64':str(ROOT/'bundle/dotnet'),'DOTNET_MULTILEVEL_LOOKUP':'0'})
        run(c,self.id,[app(c)/GAME_EXE,'--prepare-shaders'],app(c),env)
        prepared=stage_cache/'shader-prepared.bin'
        if not prepared.is_file() or prepared.stat().st_size<=16:raise RuntimeError('Preparação dos shaders não produziu variantes.')
        pipeline=stage_cache/'pipeline-cache.bin'
        if not pipeline_cache_matches(pipeline,c.shader_devices):raise RuntimeError('Preparação não gravou um cache Vulkan compatível.')
        n,new,skipped,size=pack_shader_cache.pack(shaders,keep=False,progress=lambda phase,n,total:c.reporter.progress(self.id,'pack',n,total,'files'))
        pack=shaders/'shader-cache.pack'
        if skipped or not n or not pack.is_file():raise RuntimeError('Compactação do cache de shaders falhou.')
        return {'programs':inventory['programs'],'prepared_sha256':digest(prepared),'pack_sha256':digest(pack),'variants':inventory['variants']}
def all_steps():return [Check(),Extract(),Lift(),Compile(),Prepare()]
