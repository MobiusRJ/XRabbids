"""Local XC3 translator candidate. No game data, downloads or cache sharing."""
import hashlib, json, pathlib, struct, subprocess, tempfile, zipfile
XC3_SHA='c2aeb1e4ecc8726e29cb3afdb20044a3c7d7adecd4159666d8cc30f1b1246e0b'

def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for block in iter(lambda:f.read(1048576),b''):h.update(block)
    return h.hexdigest()

def prepare(source, destination):
    if sha(source)!=XC3_SHA:raise ValueError('ZIP XC3 nao corresponde ao pacote 0.2.20 homologado')
    destination=destination.resolve()
    destination.mkdir(parents=True,exist_ok=True)
    # Use the project-owned translator source so fixes to NVN handle decoding are
    # actually used. Reuse the executable only when its source identity matches.
    import importlib.util, sys
    builder=pathlib.Path(__file__).resolve().parent/'totk-pc-recomp-0.5.1'/'tools'/'build_xlate.py'
    spec=importlib.util.spec_from_file_location('xr_build_xlate',builder)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    ident=module.identity();exe=destination/'totk_xlate.exe';idfile=destination/'totk_xlate.id'
    if not exe.is_file() or not idfile.is_file() or idfile.read_text(encoding='ascii').strip()!=ident:
        subprocess.run([sys.executable,str(builder),'--out',str(destination)],check=True,cwd=builder.parent.parent)
    if not exe.is_file() or not idfile.is_file() or idfile.read_text(encoding='ascii').strip()!=ident:
        raise ValueError('Tradutor local nao corresponde aos fontes atuais')
    h=exe.read_bytes();off=int.from_bytes(h[60:64],'little')
    if h[:2]!=b'MZ' or h[off:off+6]!=b'PE\0\0\x64\x86' or h[off+24:off+26]!=b'\x0b\x02':raise ValueError('Tradutor nao e PE x86-64')
    return exe,ident

def smoke(exe, env, fragment_code, log):
    """Check protocol, output header and reflection using upstream synthetic Maxwell PS.
    This is NOT full SPIR-V validation nor a game shader compatibility claim.
    """
    with tempfile.TemporaryDirectory(prefix='xr_shader_') as tmp:
        p=pathlib.Path(tmp);code=p/'ps.bin';code.write_bytes(fragment_code());out=p/'out';out.mkdir()
        job={'key':'const_ps','stage':'ps','code':str(code),'debug':False,'fout':{'0':'float'}}
        requests=[json.dumps({'job':job,'out':str(out)}),'this is not json',json.dumps({'job':dict(job,key='again'),'out':str(out)})]
        cp=subprocess.run([str(exe),'--serve'],input='\n'.join(requests)+'\n',capture_output=True,text=True,encoding='utf-8',errors='replace',cwd=exe.parent,env=env,timeout=60)
        log('Tradutor stdout: '+cp.stdout[:8000]);log('Tradutor stderr: '+cp.stderr[:8000]);log('Tradutor exit: '+str(cp.returncode))
        replies=cp.stdout.splitlines()
        if cp.returncode or len(replies)!=3 or replies[0]!='ok const_ps' or not replies[1].startswith('fail ') or replies[2]!='ok again':raise RuntimeError('Protocolo --serve do tradutor falhou')
        sizes=[]
        for key in ('const_ps','again'):
            spv=(out/(key+'.spv')).read_bytes();res=json.loads((out/(key+'.res.json')).read_text(encoding='utf-8-sig'))
            if len(spv)<20 or len(spv)%4 or struct.unpack_from('<I',spv)[0]!=0x07230203:raise ValueError('Saida SPIR-V invalida')
            if res.get('key')!=key or res.get('stage')!='ps' or not all(isinstance(res.get(k),list) for k in ('cbufs','sbufs','textures','images','tex_queried','img_queried')):raise ValueError('Reflexao do tradutor incompativel')
            sizes.append(len(spv))
        return {'passed':True,'spirv_bytes':sizes,'scope':'synthetic fragment, protocol, SPIR-V header and reflection; no full validation'}
