"""Pack the user's extracted Kingdom Battle directory for the existing indexed reader.
No decryption or modification of the source files. Cache lives in build_runtime.
"""
import hashlib, json, os, pathlib, shutil

ROOT = pathlib.Path(__file__).resolve().parent
INVENTORY = ROOT / 'profiles' / 'kingdom_battle_romfs_inventory.json'

def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(8<<20),b''): h.update(chunk)
    return h.hexdigest()

def prepare(source, cache, inventory=INVENTORY, *, expected_sha=None):
    source=source.resolve(); cache=cache.resolve()
    if source==cache or source in cache.parents or cache in source.parents:
        raise ValueError('RomFS original e cache devem ficar em pastas separadas')
    expected=json.loads(inventory.read_text(encoding='utf-8'))
    files=sorted(expected,key=lambda e:e['path'].encode())
    if len({e['path'] for e in files})!=len(files):raise ValueError('Inventario duplicado')
    snapshot=[]
    for e in files:
        name=e['path']; rel=pathlib.PurePosixPath(name)
        if rel.is_absolute() or '..' in rel.parts or '\\' in name or ':' in name:raise ValueError('Caminho invalido: '+name)
        f=source.joinpath(*rel.parts)
        if not f.is_file() or not f.resolve().is_relative_to(source):raise ValueError('Arquivo RomFS ausente ou fora da raiz: '+name)
        s=f.stat()
        if s.st_size!=e['size']:raise ValueError('Tamanho RomFS divergente: '+name)
        snapshot.append([name,s.st_size,s.st_mtime_ns,s.st_ctime_ns])
    cache.mkdir(parents=True,exist_ok=True)
    image=cache/'romfs.bin'; manifest=cache/'index.json'; stamp=cache/'source.json'
    total=sum(e['size'] for e in files)
    try:
        old=json.loads(stamp.read_text(encoding='utf-8')); m=json.loads(manifest.read_text(encoding='utf-8'))
        if old=={'source':str(source),'files':snapshot,'manifest_sha256':sha(manifest)} and image.stat().st_size==total and m['romfs_size']==total and len(m['files'])==len(files) and sha(image)==m['romfs_sha256'] and (expected_sha is None or m['romfs_sha256']==expected_sha):
            return m,True
    except (OSError,ValueError,KeyError):pass
    if shutil.disk_usage(cache).free<total+(64<<20):raise ValueError('Espaco insuficiente para cache RomFS: '+str(total))
    tmp=cache/'romfs.bin.partial'; h=hashlib.sha256(); rows=[]; offset=0
    try:
        with tmp.open('wb') as dst:
            for i,e in enumerate(files):
                p=source.joinpath(*pathlib.PurePosixPath(e['path']).parts); n=0
                with p.open('rb') as f:
                    for chunk in iter(lambda:f.read(8<<20),b''):
                        dst.write(chunk);h.update(chunk);n+=len(chunk)
                s=p.stat()
                if n!=e['size'] or [e['path'],s.st_size,s.st_mtime_ns,s.st_ctime_ns]!=snapshot[i]:raise ValueError('RomFS alterado durante copia: '+e['path'])
                rows.append({'path':e['path'],'offset':offset,'size':n});offset+=n
                if (i+1)%500==0:print(f'RomFS cache: {i+1}/{len(files)} arquivos',flush=True)
        if offset!=total:raise ValueError('Tamanho final divergente')
        for i,e in enumerate(files):
            s=(source/e['path']).stat()
            if [e['path'],s.st_size,s.st_mtime_ns,s.st_ctime_ns]!=snapshot[i]:raise ValueError('RomFS alterado durante copia: '+e['path'])
        digest=h.hexdigest()
        if expected_sha is not None and digest!=expected_sha:
            raise ValueError('RomFS incompatível ou alterado: o SHA-256 difere da versão 1.9.589692.')
        m={'status':'pass','romfs_size':total,'romfs_sha256':digest,'files':rows}
        stamp.unlink(missing_ok=True);tmp.replace(image)
        manifest.write_text(json.dumps(m,ensure_ascii=False),encoding='utf-8')
        stamp.write_text(json.dumps({'source':str(source),'files':snapshot,'manifest_sha256':sha(manifest)},ensure_ascii=False),encoding='utf-8')
        return m,False
    finally:tmp.unlink(missing_ok=True)
