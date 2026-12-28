"""Start the locally built game using persistent caches and save backups."""
import ctypes,datetime,hashlib,json,os,pathlib,shutil,subprocess,sys
from installer.ini import xr_game_ini
ROOT=pathlib.Path(__file__).resolve().parent
def main():
    audio_trace='--audio-trace' in sys.argv[1:]
    unknown=[arg for arg in sys.argv[1:] if arg!='--audio-trace']
    if unknown: raise ValueError('Argumento desconhecido: '+unknown[0])
    lock_handle=None
    if os.name=='nt':
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.CreateMutexW.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_wchar_p]
        kernel.CreateMutexW.restype=ctypes.c_void_p
        name='Local\\XRabbids-'+hashlib.sha256(str(ROOT).casefold().encode()).hexdigest()
        mutex=kernel.CreateMutexW(None,False,name)
        if not mutex: raise OSError('Não foi possível proteger o perfil de save.')
        if ctypes.get_last_error()==183: raise RuntimeError('Esta instalação do XRabbids já está em execução.')
    else:
        import fcntl
        lock_handle=(ROOT/'.xrabbids.lock').open('a+b')
        try:fcntl.flock(lock_handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc:raise RuntimeError('Esta instalação do XRabbids já está em execução.') from exc
    if (ROOT/'work/update-journal/journal.json').is_file():
        setup='XRabbids-Setup.exe' if os.name=='nt' else 'XRabbids setup'
        raise RuntimeError(f'Uma atualização foi interrompida. Abra {setup} e selecione esta instalação para recuperar os arquivos.')
    cfg=json.loads((ROOT/'installation.json').read_text(encoding='utf-8'))
    # Installations may be moved: prefer the local copies over historical paths.
    if (ROOT/'exefs').is_dir(): cfg['exefs']=str(ROOT/'exefs')
    if (ROOT/'romfs-cache').is_dir(): cfg['romfs_cache']=str(ROOT/'romfs-cache')
    profile=ROOT/'profile';profile.mkdir(exist_ok=True)
    (ROOT/'mods').mkdir(exist_ok=True)
    backup=ROOT/'backups'/datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    if any(profile.iterdir()): shutil.copytree(profile,backup)
    env={k:v for k,v in os.environ.items() if not k.startswith(('TOTK_','VK_LAYER_','VK_LOADER_','VK_VALIDATION_')) and k!='VK_INSTANCE_LAYERS'}
    tool=ROOT/'runtime/shader-tool'/('totk_xlate.exe' if os.name=='nt' else 'totk_xlate')
    env.update({'PATH':str(ROOT/'app')+os.pathsep+env.get('PATH',''),
       'TOTK_GPU':'vulkan','TOTK_XLATE':str(tool),'TOTK_XLATE_ID':(tool.parent/'totk_xlate.id').read_text().strip(),
       'TOTK_SHADER_CACHE':str(ROOT/'cache/shaders'),'TOTK_PIPELINE_CACHE':str(ROOT/'cache/pipeline-cache.bin'),'TOTK_PROFILE_DIR':str(profile),'TOTK_MODS_DIR':str(ROOT/'mods'),
       'TOTK_XR_DLC_DIR':str(ROOT/'dlc'),'TOTK_XR_PROMPTS_DIR':str(ROOT/'prompts'),
       'TOTK_XR_GAMEPLAY':'1','TOTK_XR_EXPERIMENTAL_60FPS':'1',
       'TOTK_XR_LONG_VISUAL':'1','TOTK_XR_CONTINUE_AFTER_3600':'1',
       'TOTK_SCENE_UPSCALER':'off','TOTK_BIND_SKIP':'1','TOTK_BIND_INC':'0','TOTK_REPLAY_WORKERS':'0',
       'TOTK_XR_TEX_ALIAS_SHAPE':'1','TOTK_XR_SAMPLE_FORMATS':'1',
       'TOTK_XR_STORAGE_TEXEL_FORMATS':'1','TOTK_XR_STENCIL_SWIZZLE':'1',
       'TOTK_XR_REPACK_RENDER_ALIASES':'1',
       # Moria volume uploads require the tested shadow-storage path for the CPU-delta fix.
       'TOTK_XR_VOLUME_CPU_DELTA':'1','TOTK_VK_NO_HOST_IMPORT':'1'})
    if os.name=='nt':env.update({'DOTNET_ROOT':str(ROOT/'runtime/dotnet'),'DOTNET_ROOT_X64':str(ROOT/'runtime/dotnet'),'DOTNET_MULTILEVEL_LOOKUP':'0'})
    if audio_trace: env['TOTK_TRACE']='audio'
    ini=ROOT/'app/totk.ini'
    old_ini=ini.read_text(encoding='utf-8-sig') if ini.exists() else ''
    new_ini=xr_game_ini(old_ini)
    if new_ini!=old_ini or not ini.exists():
        tmp=ini.with_name('totk.ini.tmp')
        tmp.write_text(new_ini,encoding='utf-8',newline='\n')
        os.replace(tmp,ini)
    with (ROOT/'game.log').open('w',encoding='utf-8') as log:
        game=ROOT/'app'/('XRabbids.exe' if os.name=='nt' else 'XRabbids')
        return subprocess.call([str(game),'--moria-visual','--exefs',cfg['exefs'],'--romfs',cfg['romfs_cache'],'--profile',str(profile)],cwd=ROOT/'app',env=env,stdout=log,stderr=subprocess.STDOUT)
if __name__=='__main__':
    try: sys.exit(main())
    except Exception as e:
        if os.name=='nt':ctypes.windll.user32.MessageBoxW(None,str(e),'XRabbids',0x10)
        else:print(f'XRabbids: {e}',file=sys.stderr)
        sys.exit(1)
