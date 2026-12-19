"""Prepare a local Snowdrop symbol overlay from an already adapted RomFS folder."""
import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

FOLDERS = {
    ('xbox', 'nintendo'): 'romfs-patches-xbox',
    ('xbox', 'xbox'): 'romfs-patches-xbox-label',
    ('playstation', 'nintendo'): 'romfs-patches-playstation',
    ('playstation', 'xbox'): 'romfs-patches-playstation-xbox',
}


def hash_bytes(stream, length):
    digest = hashlib.sha256()
    while length:
        chunk = stream.read(min(length, 1 << 20))
        if not chunk:
            raise ValueError('Arquivo truncado.')
        digest.update(chunk)
        length -= len(chunk)
    return digest.hexdigest()


def prepare(install, source, style, layout):
    install, source = install.resolve(), source.resolve()
    cache = install/'romfs-cache'
    index = json.loads((cache/'index.json').read_text(encoding='utf-8'))
    originals = {entry['path']: entry for entry in index['files']}
    files = sorted(path for path in source.rglob('*') if path.is_file())
    if not files:
        raise ValueError('A pasta não contém arquivos adaptados.')
    folder = FOLDERS[(style, layout)]
    output = install/'prompts'/folder
    if output.exists() or source.is_relative_to(output) or output.is_relative_to(source):
        raise ValueError(f'Escolha uma pasta de origem separada. O pacote de destino deve ser novo: {output}')
    entries = []
    with (cache/'romfs.bin').open('rb') as image:
        for path in files:
            relative = path.relative_to(source)
            name = relative.as_posix()
            if not path.resolve().is_relative_to(source) or any(c in name for c in '\t\r\n:'):
                raise ValueError(f'Caminho inválido: {name}')
            if name not in originals:
                raise ValueError(f'Arquivo não consta no RomFS instalado: {name}')
            entry = originals[name]
            image.seek(entry['offset'])
            original = hash_bytes(image, entry['size'])
            size = path.stat().st_size
            with path.open('rb') as stream:
                modified = hash_bytes(stream, size)
            entries.append((path, relative, size, modified, original))
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='xr-prompts-', dir=output.parent) as work:
        candidate = Path(work)/folder
        candidate.mkdir()
        for source_file, relative, size, modified, _ in entries:
            target = candidate/relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_file, target)
            with target.open('rb') as stream:
                if target.stat().st_size != size or hash_bytes(stream, size) != modified:
                    raise ValueError(f'O arquivo mudou durante a leitura: {relative}')
        (candidate/'manifest.tsv').write_text(
            ''.join(f'{rel.as_posix()}\t{size}\t{modified}\t{original}\n'
                    for _,rel,size,modified,original in entries), encoding='utf-8')
        candidate.rename(output)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('install', type=Path)
    parser.add_argument('romfs', type=Path)
    parser.add_argument('style', choices=('xbox', 'playstation'))
    parser.add_argument('layout', choices=('nintendo', 'xbox'))
    args = parser.parse_args()
    try:
        print(prepare(args.install,args.romfs,args.style,args.layout))
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1,f'{error}\n')


if __name__ == '__main__':
    main()
