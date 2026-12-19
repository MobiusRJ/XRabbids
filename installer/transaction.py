"""Recoverable replacement of installer-managed files; never removes user data."""
import json
import os
import shutil
from pathlib import Path


def _write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    with tmp.open('w', encoding='utf-8') as stream:
        json.dump(obj, stream, ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def _target(root, relative):
    relative = Path(relative)
    if relative.is_absolute() or not relative.parts or '..' in relative.parts:
        raise ValueError('Caminho inválido no registro de recuperação.')
    target = root.joinpath(relative)
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError('Caminho de recuperação fora da instalação.')
    return target


def recover(root):
    root = Path(root)
    journal = root / 'work' / 'update-journal' / 'journal.json'
    if not journal.exists():
        return False
    data = json.loads(journal.read_text(encoding='utf-8'))
    if data.get('format') != 1 or not isinstance(data.get('entries'), list):
        raise ValueError('Registro de recuperação inválido; instalação preservada.')
    for entry in reversed(data['entries']):
        target = _target(root, entry['path'])
        if entry['existed']:
            backup = _target(journal.parent, entry['backup'])
            if not backup.is_file():
                raise ValueError('Backup de atualização ausente; instalação preservada.')
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + '.xr-restore')
            shutil.copy2(backup, tmp)
            os.replace(tmp, target)
        elif target.is_file():
            target.unlink()
    journal.unlink()
    return True


def replace_files(root, files):
    """Publish staged (source, relative destination) pairs or restore previous files."""
    root = Path(root)
    recover(root)
    directory = root / 'work' / 'update-journal'
    journal = directory / 'journal.json'
    data = {'format': 1, 'entries': []}
    try:
        for source, relative in files:
            source = Path(source)
            target = _target(root, relative)
            if not source.is_file():
                raise FileNotFoundError(source)
            existed = target.is_file()
            backup = 'backups/%08d' % len(data['entries'])
            if existed:
                saved = _target(directory, backup)
                saved.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, saved)
            data['entries'].append({'path': str(relative), 'existed': existed, 'backup': backup})
            _write(journal, data)
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + '.xr-new')
            shutil.copy2(source, tmp)
            os.replace(tmp, target)
        if journal.exists():
            journal.unlink()
    except BaseException:
        recover(root)
        raise
