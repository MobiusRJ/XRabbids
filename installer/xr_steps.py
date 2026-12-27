"""XRabbids adaptations of the TOTK installer steps; no game files are bundled."""
import contextlib,hashlib,json,os,pathlib,shutil,struct,subprocess,sys,tempfile
from .runner import Step
from .transaction import recover, replace_files
from .build_launcher import build as build_game_launcher
from .local_icon import upgrade_legacy_icon, valid_icon
from .game_import import (extract_control_icon, find_extracted_dlc_folders, import_base_update,
                          import_dlcs, import_extracted_dlcs)
ROOT=pathlib.Path(__file__).resolve().parent.parent
SRC=ROOT/'source'
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(SRC))
import preflight,romfs_pack,jump_overlay,executar_sdk_constructors as sdk,executar_native_compile as native
from verificar_integral import summarize

def digest(p):return native.digest(pathlib.Path(p))
def fingerprint(*parts):return hashlib.sha256(json.dumps(parts,sort_keys=True,default=str).encode()).hexdigest()
def tracked_files(root, paths):
    return {p.relative_to(root).as_posix():digest(p) for p in sorted(paths) if p.is_file()}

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
    env=env or dict(os.environ,PATH=str(ROOT/'bundle/llvm/bin')+os.pathsep+os.environ.get('PATH',''))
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
    exe=ROOT/'bundle/bin/xr-hostcheck.exe';manifest=json.loads((ROOT/'bundle-manifest.json').read_text(encoding='utf-8'))
    if not exe.is_file() or digest(exe)!=manifest.get('bundle/bin/xr-hostcheck.exe'):raise ValueError('Verificador de hardware ausente ou corrompido.')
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
def check_numpy(python=sys.executable):
    # The lift needs numpy. Its load calls ucrtbase's crealf, which Wine/Proton 10 does not implement: Wine ends the
    # process there, so only a child process can find out.
    p=subprocess.run([str(python),'-c','import numpy'],stdin=subprocess.DEVNULL,capture_output=True,
                     encoding='utf-8',errors='replace',timeout=120)
    if p.returncode:
        detail=(p.stderr.strip() or p.stdout.strip() or f'code {p.returncode}').splitlines()[-1]
        raise RuntimeError('The bundled numpy does not start on this system. On Linux, use Proton 11 or newer '
                           f'(Proton 10 lacks a function it needs). {detail}')
class Check(Step):
    id='check';always=True
    def run(self,ctx):
        exefs,romfs=paths(ctx);dest=ctx.dest
        recover(dest)
        sources=[pathlib.Path(p).resolve() for p in (ctx.options.base,ctx.options.update,
                  getattr(ctx.options,'keys',None),getattr(ctx.options,'dlc_dir',None)) if p]
        if any(dest==p or dest in p.parents or p in dest.parents for p in (*sources,ROOT)):raise ValueError('Escolha um destino separado do setup e das pastas originais.')
        manifest=json.loads((ROOT/'bundle-manifest.json').read_text(encoding='utf-8'))
        for name,h in manifest.items():
            p=ROOT.joinpath(*pathlib.PurePosixPath(name).parts)
            if not p.is_file() or digest(p)!=h:raise ValueError('Ferramenta ausente ou corrompida: '+name)
        check_numpy()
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
        # Re-extract the local game icon from the user's base package in this build run, immediately before
        # compilation. Never put Control NCA artwork in the project tree or release archives.
        icon_path=dest/'user-assets/game-icon.ico'
        before=digest(icon_path) if valid_icon(icon_path) else None
        if base and base.is_file() and keys and keys.is_file():
            icon_info=extract_control_icon(base,keys,dest,ctx.temp/'compile-icon')
            if icon_info:
                ctx.reporter.log('Ícone extraído localmente do Control NCA para esta recompilação.')
        if upgrade_legacy_icon(icon_path):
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
        run(c,self.id,[ROOT/'bundle/python/python.exe',SRC/'moria.py','--exefs',paths(c)[0],'--out',genroot(c),'--full','--jobs','2'])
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
        tools={name:sha for name,sha in manifest.items() if name.startswith(('bundle/llvm/','bundle/runtime/deps/')) or name=='bundle/bin/ninja.exe'}
        scripts=[SRC/n for n in ('executar_native_compile.py','executar_sdk_constructors.py','jump_overlay.py')]
        scripts += [runtime.parent/'tools'/n for n in ('build_game.py','romfs_index.py')]
        icon_scripts=[ROOT/'installer'/name for name in ('local_icon.py','game_import.py','icon_to_png.ps1')]
        return fingerprint('compile-v6-control-nca-icon',c.keys['lift'],c.layout.release,inputs,local_icon_hash,tools,
                           tracked_files(SRC,scripts),tracked_files(ROOT,icon_scripts))
    def current(self,c,r):
        p=c.dest/'app/XRabbids.exe'
        index=c.dest/'app/romfs-index.bin'
        return p.is_file() and index.is_file() and sdk.pe64(p) and digest(p)==r.get('sha256') and digest(index)==r.get('index_sha256')
    def run(self,c):
        exefs,_=paths(c);gen=generated(c);out=native_dir(c);out.mkdir(parents=True,exist_ok=True);cc=ROOT/'bundle/llvm/bin/x86_64-w64-mingw32-clang.exe';jobs=max(1,min(6,(os.cpu_count() or 2)//2))
        run(c,self.id,[ROOT/'bundle/python/python.exe',SRC/'executar_native_compile.py','--gen',gen,'--compiler',cc,'--out',out,'--jobs',str(jobs)])
        info=json.loads((out/'native_compile.json').read_text());units,_=native.load_units(gen,False)
        env=dict(os.environ,PATH=str(cc.parent)+os.pathsep+os.environ.get('PATH',''))
        overlay,_=jump_overlay.prepare(exefs,gen,out/'libmoria_guest.a',out,cc,cc.parent/'llvm-ar.exe',env,jobs,units,info['build_key'],c.reporter.log)
        build=app(c);build.mkdir(parents=True,exist_ok=True)
        user_icon=c.dest/'user-assets/game-icon.ico'
        exe,_=sdk.plan(gen,overlay,build,cc,ROOT/'bundle/runtime/deps',ROOT/'bundle/bin/ninja.exe',jobs,cache(c),
                       local_icon=user_icon if valid_icon(user_icon) else None)
        run(c,self.id,[ROOT/'bundle/bin/ninja.exe','-f',build/'build.ninja','-j',str(jobs)],SRC/'totk-pc-recomp-0.5.1')
        if not sdk.pe64(exe):raise ValueError('Executável inválido.')
        shutil.copy2(exe,build/'XRabbids.exe')
        index=build/'romfs-index.bin'
        if not index.is_file():raise ValueError('Índice do RomFS não foi gerado.')
        return {'sha256':digest(build/'XRabbids.exe'),'index_sha256':digest(index)}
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
        shader_scripts=[p for p in shaders.glob('*.py') if p.name!='prepare_prompts.py']
        shader_runtime=tracked_files(runtime,gpu_inputs)
        # VolumeDelta changes CPU staging copies; it does not alter translated shader code or Vulkan pipeline ABI.
        # Map this exact source pair to alpha.2's texture source hash so compatible shader/pipeline caches survive.
        if shader_runtime.get('vk_texture.c')=='d9aa8d9c0ed00f56d0002c846918a6155bdda4e0de69b70817965a4ba3189711':
            shader_runtime['vk_texture.c']='763aaa4bde0e68857c2f5ec1e9ae5918f44e5d96e8d24063aeac7dbffb2869d1'
        c.shader_key=fingerprint('xr-shaders-v1',c.keys['extract'],tracked_files(shaders,shader_scripts),
                                 shader_runtime,translator,c.shader_devices)
        launcher=ROOT/'bundle/bin/xrabbids-game-launcher.exe'
        game_icon=c.dest/'user-assets/game-icon.ico'
        launcher_sources=[ROOT/'installer/game-launcher/game_launcher.c',
                          ROOT/'installer/game-launcher/game_launcher.rc',
                          ROOT/'installer/build_launcher.py',ROOT/'installer/local_icon.py',
                          ROOT/'installer/game_import.py']
        local_icon_hash=digest(game_icon) if valid_icon(game_icon) else 'project-fallback'
        mods_inputs=[]
        mods=c.dest/'mods'
        if mods.is_dir():
            suffix=pathlib.PurePosixPath('romfs/moria/sdf/nx/data/sdf-A-0208.sdfdata').parts
            for p in mods.rglob('sdf-A-0208.sdfdata'):
                if not p.is_file():continue
                parts=p.relative_to(mods).as_posix().split('/')
                if tuple(parts[-len(suffix):])==suffix and ('romfs' in parts or 'romfslite' in parts):
                    mods_inputs.append(p)
        ini_file=app(c)/'totk.ini'
        if ini_file.is_file():mods_inputs.append(ini_file)
        return fingerprint('prepare-v7-beta2-local-control-icon',c.shader_key,c.keys['compile'],digest(ROOT/'run_game.py'),
                           digest(launcher) if launcher.is_file() else 'missing-game-launcher',
                           tracked_files(ROOT,launcher_sources),tracked_files(c.dest,mods_inputs),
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
        import prepare_shaders,pack_shader_cache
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
            for name in ('XRabbids.exe','romfs-index.bin'):
                source=c.dest/'app'/name
                if not source.is_file():raise ValueError('Arquivo do aplicativo ausente: '+name)
                shutil.copy2(source,app(c)/name)
        dlls=('SDL3.dll','libopus-0.dll','libiconv-2.dll')
        if not keep_shaders:
            for name in dlls:
                source=ROOT/'bundle/bin'/name
                if source.is_file():shutil.copy2(source,app(c)/name)
        shutil.copy2(ROOT/'run_game.py',stage/'run_game.py')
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
        # Beta.1 keeps Nintendo's original symbols. Do not generate or stage experimental prompt overlays.
        # Runtime deliberately ignores the legacy preference and any packages left by earlier installs.
        (stage/'installation.json').write_text(json.dumps({'version':c.layout.release,'game_version':'1.9.589692','exefs':str(paths(c)[0]),'romfs_cache':str(cache(c))},indent=2),encoding='utf-8')
        (stage/'Jogar_XRabbids.bat').write_text('@echo off\r\n"%~dp0runtime\\python\\pythonw.exe" "%~dp0run_game.py"\r\n',encoding='ascii')
        (stage/'Jogar_FMV_Audio_Diagnostic.bat').write_text('@echo off\r\n"%~dp0runtime\\python\\pythonw.exe" "%~dp0run_game.py" --audio-trace\r\n',encoding='ascii')
        launcher=ROOT/'bundle/bin/xrabbids-game-launcher.exe'
        if not launcher.is_file():raise ValueError('Launcher nativo do XRabbids ausente.')
        launcher_info=build_game_launcher(ROOT,c.dest,stage/'XRabbids.exe',launcher)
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
        result.update(shader_key=c.shader_key,launcher_sha256=digest(stage/'Jogar_XRabbids.bat'))
        result['game_launcher_sha256']=launcher_info['sha256']
        result['audio_diagnostic_launcher_sha256']=digest(stage/'Jogar_FMV_Audio_Diagnostic.bat')
        for source in stage.rglob('*'):
            if source.is_file() and source.name!='prepare-result.json':add(source,source.relative_to(stage))
        for name in ('XRabbids.exe','romfs-index.bin'):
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
        translator=ROOT/'bundle/shader-tool/totk_xlate.exe'
        env.update({'PATH':str(app(c))+os.pathsep+env.get('PATH',''), 'DOTNET_ROOT':str(ROOT/'bundle/dotnet'), 'DOTNET_ROOT_X64':str(ROOT/'bundle/dotnet'),
            'DOTNET_MULTILEVEL_LOOKUP':'0', 'TOTK_GPU':'vulkan', 'TOTK_XLATE':str(translator), 'TOTK_XLATE_ID':(translator.parent/'totk_xlate.id').read_text().strip(),
            'TOTK_SHADER_CACHE':str(shaders), 'TOTK_PIPELINE_CACHE':str(stage_cache/'pipeline-cache.bin'), 'TOTK_PREWARM_XLATE':'4'})
        run(c,self.id,[app(c)/'XRabbids.exe','--prepare-shaders'],app(c),env)
        prepared=stage_cache/'shader-prepared.bin'
        if not prepared.is_file() or prepared.stat().st_size<=16:raise RuntimeError('Preparação dos shaders não produziu variantes.')
        pipeline=stage_cache/'pipeline-cache.bin'
        if not pipeline_cache_matches(pipeline,c.shader_devices):raise RuntimeError('Preparação não gravou um cache Vulkan compatível.')
        n,new,skipped,size=pack_shader_cache.pack(shaders,keep=False,progress=lambda phase,n,total:c.reporter.progress(self.id,'pack',n,total,'files'))
        pack=shaders/'shader-cache.pack'
        if skipped or not n or not pack.is_file():raise RuntimeError('Compactação do cache de shaders falhou.')
        return {'programs':inventory['programs'],'prepared_sha256':digest(prepared),'pack_sha256':digest(pack),'variants':inventory['variants']}
def all_steps():return [Check(),Extract(),Lift(),Compile(),Prepare()]
