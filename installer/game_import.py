"""Mario + Rabbids NSP import adapter around the bundled reference extractors."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import struct
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent.parent
HACTOOL = ROOT / 'bundle' / 'bin' / ('hactool.exe' if os.name == 'nt' else 'hactool')
SRC = ROOT / 'source'
UPSTREAM = SRC / 'totk-pc-recomp-0.5.1'
TOOLS = UPSTREAM / 'tools'
VENDOR = TOOLS / 'vendor' / 'macnativegames'
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(VENDOR))
sys.path.insert(0, str(TOOLS))
import extract as game_extract
from extract_exefs import common_tickets, container_entries, load_keys, nca_ctr_key, nca_inventory, record_offset
from extract_update_romfs import index_romfs
from .local_icon import convert_control_image
import preflight
import romfs_pack

BASE_ID = '010067300059A000'
UPDATE_ID = '010067300059A800'


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(8 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def unpack_image(image: Path, tree: Path) -> int:
    rows = index_romfs(image)
    tree.mkdir(parents=True, exist_ok=True)
    with image.open('rb') as src:
        for row in rows:
            rel = PurePosixPath(row['path'])
            if rel.is_absolute() or any(part in ('', '.', '..') for part in rel.parts):
                raise ValueError('Unsafe path in merged RomFS index')
            target = tree.joinpath(*rel.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            src.seek(row['offset'])
            remaining = row['size']
            with target.open('wb') as out:
                while remaining:
                    chunk = src.read(min(8 << 20, remaining))
                    if not chunk:
                        raise ValueError('Truncated merged RomFS image')
                    out.write(chunk)
                    remaining -= len(chunk)
    return len(rows)


def extract_control_icon(base: Path, keys_path: Path, dest: Path, work: Path) -> dict | None:
    keys = load_keys(keys_path)
    with base.open('rb') as stream:
        _, entries = container_entries(stream, base.stat().st_size)
        tickets = common_tickets(stream, entries)
        records = nca_inventory(stream, entries, keys)
        controls = [(record, header) for record, header in records
                    if record['content_type'] == 2 and record['title_id'] == BASE_ID]
        if not controls:
            return None
        record, header = controls[0]
        title_key = nca_ctr_key(header, keys, tickets)
    from extract_exefs import read_nca_header
    with base.open('rb') as stream:
        header = read_nca_header(stream, record_offset(record), record['size'], keys)
    rights = header[0x230:0x240]
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='icon-private-', dir=work) as td:
        private = Path(td)
        hactool_keys = private / 'hactool.keys'
        game_extract.hactool_prod_keys(keys_path, hactool_keys)
        title_keys = private / 'title.keys'
        title_keys.write_text(f'{rights.hex()} = {title_key.hex()}\n', encoding='ascii')
        nca = private / 'control.nca'
        with base.open('rb') as src, nca.open('wb') as out:
            src.seek(record_offset(record))
            remaining = record['size']
            while remaining:
                chunk = src.read(min(8 << 20, remaining))
                if not chunk:
                    raise ValueError('Truncated Control NCA in base package')
                out.write(chunk)
                remaining -= len(chunk)
        outdir = private / 'control-romfs'
        env = dict(os.environ, MNG_TITLE_KEYS=str(title_keys))
        command = [str(HACTOOL), '-x', '-y', '--disablekeywarns', '--suppresskeys',
                   '-k', str(hactool_keys), f'--romfsdir={outdir}', str(nca)]
        result = subprocess.run(command, env=env, capture_output=True, text=True, encoding='utf-8', errors='replace')
        # hactool may echo key-shaped fields in diagnostics. Keep only a status line; never persist its raw output.
        if result.returncode:
            raise RuntimeError('Control NCA extraction failed (hactool exit %d)' % result.returncode)
        images = list(outdir.rglob('icon_AmericanEnglish.dat'))
        if not images:
            return None
        install_assets = dest / 'user-assets'
        ico = install_assets / 'game-icon.ico'
        info = convert_control_image(images[0], ico)
        public_meta = {'source': 'Control NCA', 'source_sha256': info['source_sha256'],
                       'ico_sha256': info['ico_sha256'], 'sizes': info['sizes']}
        (install_assets / 'game-icon-source.json').write_text(json.dumps(public_meta, indent=2) + '\n', encoding='utf-8')
        return public_meta


def import_base_update(base: Path, update: Path, keys: Path, dest: Path, temp: Path, reporter) -> dict:
    """Verify and import the supported base/update pair into private local installation storage."""
    base, update, keys, dest, temp = map(Path, (base, update, keys, dest, temp))
    for path, label in ((base, 'base NSP'), (update, 'update NSP'), (keys, 'prod.keys')):
        if not path.is_file():
            raise ValueError(f'Missing {label} file')
    free = shutil.disk_usage(dest).free
    required = (18 << 30) + base.stat().st_size + update.stat().st_size
    if free < required:
        raise ValueError('Not enough free space for the verified NSP merge and extraction')
    keys_data = load_keys(keys)
    if 'header_key' not in keys_data:
        raise ValueError('prod.keys does not contain the required header key')
    del keys_data
    stage = temp / 'nsp-import'
    stage.mkdir(parents=True, exist_ok=True)
    logdir = temp / 'logs'
    logdir.mkdir(parents=True, exist_ok=True)
    exefs_stage = stage / 'update-exefs'
    if exefs_stage.exists():
        shutil.rmtree(exefs_stage)
    game_extract.extract_exefs(update, keys, exefs_stage, logdir, update=True,
                               base_title_id=BASE_ID, update_title_id=UPDATE_ID)
    exefs = exefs_stage / 'exefs'
    preflight.validate_exefs(exefs, reporter.log)
    final_exefs = dest / 'exefs'
    replacement = dest / 'work' / 'nsp-import-exefs'
    if replacement.exists():
        shutil.rmtree(replacement)
    shutil.copytree(exefs, replacement)
    if final_exefs.exists():
        backup = dest / 'work' / 'exefs-before-nsp-import'
        if backup.exists():
            shutil.rmtree(backup)
        final_exefs.rename(backup)
    replacement.rename(final_exefs)

    raw_romfs = stage / 'merged-romfs'
    if raw_romfs.exists():
        shutil.rmtree(raw_romfs)
    game_extract.merge_update_romfs(base, update, keys, HACTOOL, raw_romfs, logdir,
                                    base_title_id=BASE_ID, update_title_id=UPDATE_ID)
    tree = stage / 'romfs-tree'
    if tree.exists():
        shutil.rmtree(tree)
    count = unpack_image(raw_romfs / 'romfs.bin', tree)
    entries = preflight.build_inventory(tree)
    inventory = stage / 'romfs-inventory.json'
    inventory.write_text(json.dumps(entries, ensure_ascii=False), encoding='utf-8')
    manifest, reused = romfs_pack.prepare(tree, dest / 'romfs-cache', inventory,
                                         expected_sha=preflight.ROMFS_SHA256)
    if not local_romfs_matches(dest / 'romfs-cache'):
        raise ValueError('Packed RomFS cache failed its integrity check')
    return {'title_id': BASE_ID, 'version': preflight.GAME_VERSION, 'exefs_sha256': sha256(final_exefs / 'main'),
            'romfs_sha256': manifest['romfs_sha256'], 'romfs_files': count, 'romfs_cache_reused': reused}


def local_romfs_matches(path: Path) -> bool:
    try:
        info = json.loads((path / 'index.json').read_text(encoding='utf-8'))
        return (info.get('romfs_sha256') == preflight.ROMFS_SHA256 and
                info.get('romfs_size') == preflight.ROMFS_BYTES and sha256(path / 'romfs.bin') == preflight.ROMFS_SHA256)
    except (OSError, ValueError, TypeError):
        return False


def import_dlcs(paths, keys_path: Path, dest: Path, temp: Path, reporter,
                expected_indices: list[int] | None = None) -> list[dict]:
    """Install the four standalone AOC Data NCAs into the runtime's index-addressed dlc/1..4 roots."""
    paths = [Path(p) for p in paths]
    if not paths:
        return []
    if expected_indices is not None and len(expected_indices) != len(paths):
        raise ValueError('DLC expected-index list does not match selected NSP inputs')
    keys_path, dest, temp = map(Path, (keys_path, dest, temp))
    keys = load_keys(keys_path)
    if 'header_key' not in keys:
        raise ValueError('prod.keys does not contain the required header key')
    results = []
    stage_root = temp / 'dlc-import'
    stage_root.mkdir(parents=True, exist_ok=True)
    root = dest / 'dlc'
    root.mkdir(parents=True, exist_ok=True)
    manifest_path = root / '.xrabbids-dlc.json'
    try:
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        if not isinstance(manifest.get('dlcs'), dict):
            manifest = {'format': 1, 'game_title_id': BASE_ID, 'dlcs': {}}
    except (OSError, ValueError, TypeError):
        manifest = {'format': 1, 'game_title_id': BASE_ID, 'dlcs': {}}
    for position, package in enumerate(paths):
        if not package.is_file():
            raise ValueError('A DLC input is not a file')
        with package.open('rb') as stream:
            kind, entries = container_entries(stream, package.stat().st_size)
            if kind != 'nsp':
                raise ValueError('DLC packages must be NSP files')
            records = nca_inventory(stream, entries, keys)
            candidates = [(r, h) for r, h in records if r['content_type'] == 5 and
                          BASE_ID <= r['title_id'] <= '010067300059BFFF']
            if len(candidates) != 1:
                raise ValueError('DLC NSP must contain exactly one Mario + Rabbids Data NCA')
            record, header = candidates[0]
            index = int(record['title_id'], 16) - int(BASE_ID, 16) - 0x1000
            if not 1 <= index <= 4:
                raise ValueError('DLC title ID is outside the four supported AOC indices')
            if expected_indices is not None and index != expected_indices[position]:
                raise ValueError(f'Selected DLC {expected_indices[position]} does not match its NSP title ID')
            stat = package.stat()
            existing = manifest['dlcs'].get(str(index), {})
            final = root / str(index)
            if (final.is_dir() and existing.get('source_name') == package.name and
                    existing.get('source_size') == stat.st_size and
                    existing.get('source_mtime_ns') == stat.st_mtime_ns):
                reporter.log(f'DLC AOC index {index} unchanged: existing files and manifest preserved.')
                results.append(existing)
                continue
            tickets = common_tickets(stream, entries)
            nca_ctr_key(header, keys, tickets)   # validate titlekek/key availability without logging key material
            rights = header[0x230:0x240]
            encrypted_title_key = tickets.get(rights)
            if rights != bytes(16) and encrypted_title_key is None:
                raise ValueError('DLC NSP does not provide a common ticket for its Data NCA')
        private = Path(tempfile.mkdtemp(prefix=f'aoc-{index}-', dir=stage_root))
        try:
            game_extract.hactool_prod_keys(keys_path, private / 'hactool.keys')
            if encrypted_title_key is not None:
                (private / 'title.keys').write_text(f'{rights.hex()} = {encrypted_title_key.hex()}\n', encoding='ascii')
            nca = private / 'content.nca'
            with package.open('rb') as src, nca.open('wb') as out:
                src.seek(record_offset(record))
                remaining = record['size']
                while remaining:
                    chunk = src.read(min(8 << 20, remaining))
                    if not chunk:
                        raise ValueError('Truncated DLC Data NCA')
                    out.write(chunk)
                    remaining -= len(chunk)
            extracted = private / 'romfs'
            env = dict(os.environ, MNG_TITLE_KEYS=str(private / 'title.keys'))
            command = [str(HACTOOL), '-x', '-y', '--disablekeywarns', '--suppresskeys',
                       '-k', str(private / 'hactool.keys'), f'--romfsdir={extracted}', str(nca)]
            result = subprocess.run(command, env=env, capture_output=True, text=True, encoding='utf-8', errors='replace')
            if result.returncode or game_extract.HACTOOL_HASH_FAIL.search(result.stdout + result.stderr):
                detail=game_extract.LONG_HEX.sub('<hex removed>',result.stdout+result.stderr)
                raise RuntimeError(f'DLC index {index}: hactool exit {result.returncode}; '
                                   + detail[-4000:].replace('\r',''))
            if not extracted.is_dir() or not any(p.is_file() for p in extracted.rglob('*')):
                raise ValueError(f'DLC index {index}: Data NCA yielded no RomFS files')
            report = {'index': index, 'title_id': record['title_id'], 'nca_sha256': None,
                      'source_name': package.name, 'source_size': stat.st_size,
                      'source_mtime_ns': stat.st_mtime_ns,
                      'files': sum(p.is_file() for p in extracted.rglob('*')),
                      'sdf_files': sum(p.is_file() and p.suffix.lower() in
                                       ('.sdf', '.sdfdata', '.sdftoc', '.sdfver')
                                       for p in extracted.rglob('*')),
                      'shader_files': sum(p.is_file() and p.suffix.lower() in ('.ber', '.barch', '.bntx')
                                          for p in extracted.rglob('*'))}
            report['nca_sha256'] = sha256(nca)
            final = root / str(index)
            replacement = root / f'.{index}.partial'
            if replacement.exists():
                shutil.rmtree(replacement)
            shutil.copytree(extracted, replacement)
            if final.exists():
                backup = root / f'.{index}.previous'
                if backup.exists():
                    shutil.rmtree(backup)
                final.rename(backup)
            replacement.rename(final)
            manifest['dlcs'][str(index)] = report
            tmp = manifest_path.with_suffix('.tmp')
            tmp.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
            tmp.replace(manifest_path)
            reporter.log(f'DLC AOC index {index} installed: {report["files"]} files, '
                         f'{report["sdf_files"]} SDF, {report["shader_files"]} shader-related files.')
            results.append(report)
        finally:
            shutil.rmtree(private, ignore_errors=True)
    return results


def _extracted_dlc_index(name: str) -> int | None:
    token = name.strip().upper().replace('-', '').replace('_', '')
    if token.startswith(('DLC', 'AOC')):
        token = token[3:]
    if token.isdecimal():
        index = int(token)
        return index if 1 <= index <= 4 else None
    if len(token) == 16 and token.startswith('010067300059B'):
        try:
            index = int(token, 16) - int(BASE_ID, 16) - 0x1000
        except ValueError:
            return None
        return index if 1 <= index <= 4 else None
    return None


def _is_link(path: Path) -> bool:
    return path.is_symlink() or bool(getattr(path, 'is_junction', lambda: False)())


def find_extracted_dlc_folders(source: Path, allow_empty: bool = False) -> dict[int, Path]:
    """Find index-addressed RomFS folders (1..4 or their AOC title IDs), including an optional dlc/ wrapper."""
    source = Path(source).resolve()
    if not source.is_dir():
        raise ValueError('A pasta selecionada para as DLCs extraídas não existe.')
    own_index = _extracted_dlc_index(source.name)
    roots = [source / 'dlc', source] if (source / 'dlc').is_dir() else [source]
    found: dict[int, Path] = {}
    if own_index is not None:
        roots = [source.parent]
        found[own_index] = source
    for root in roots:
        for child in sorted(root.iterdir(), key=lambda p: p.name.casefold()):
            if _is_link(child):
                raise ValueError('A entrada de uma DLC extraída não pode ser um link simbólico.')
            if not child.is_dir():
                continue
            index = _extracted_dlc_index(child.name)
            if index is None:
                continue
            if index in found and found[index] != child:
                raise ValueError(f'A pasta contém mais de uma DLC para o índice {index}.')
            found[index] = child
        if found:
            break
    if not found:
        if allow_empty:
            return {}
        raise ValueError('Selecione uma pasta com DLCs extraídas em subpastas 1–4 ou com os Title IDs AOC correspondentes.')
    for index, folder in found.items():
        if not any(p.is_file() for p in folder.rglob('*')):
            raise ValueError(f'A pasta da DLC {index} não contém arquivos RomFS.')
    return found


def _folder_digest(folder: Path) -> tuple[str, int, int]:
    digest = hashlib.sha256()
    count = total = 0
    for path in sorted(folder.rglob('*'), key=lambda p: p.relative_to(folder).as_posix().casefold()):
        if _is_link(path):
            raise ValueError('DLC extraída contém link simbólico; importação cancelada.')
        if not path.is_file():
            continue
        relative = path.relative_to(folder).as_posix()
        digest.update(relative.encode('utf-8') + b'\0')
        with path.open('rb') as stream:
            for chunk in iter(lambda: stream.read(8 << 20), b''):
                digest.update(chunk)
                total += len(chunk)
        count += 1
    return digest.hexdigest(), count, total


def import_extracted_dlcs(source: Path, dest: Path, reporter) -> list[dict]:
    """Install indexed DLC RomFS trees found under one shared parent folder, without keys."""
    return _import_extracted_dlc_folders(find_extracted_dlc_folders(source), dest, reporter)


def import_extracted_dlc_inputs(inputs: dict[int, Path], dest: Path, reporter) -> list[dict]:
    """Install independently selected RomFS folders into the DLC slots selected by the caller."""
    folders: dict[int, Path] = {}
    for raw_index, raw_folder in sorted(inputs.items()):
        index = int(raw_index)
        folder = Path(raw_folder)
        if not 1 <= index <= 4:
            raise ValueError('DLC input index must be between 1 and 4')
        if _is_link(folder):
            raise ValueError(f'DLC {index} input must not be a symbolic link or junction')
        folder = folder.resolve()
        if not folder.is_dir() or not any(p.is_file() for p in folder.rglob('*')):
            raise ValueError(f'DLC {index} extracted folder does not contain RomFS files')
        folders[index] = folder
    return _import_extracted_dlc_folders(folders, dest, reporter)


def _import_extracted_dlc_folders(folders: dict[int, Path], dest: Path, reporter) -> list[dict]:
    """Atomically install already-extracted DLC RomFS trees into dlc/1..4."""
    if not folders:
        return []
    dest = Path(dest).resolve()
    root = dest / 'dlc'
    root.mkdir(parents=True, exist_ok=True)
    work = dest / 'work'
    work.mkdir(parents=True, exist_ok=True)
    stage = work / 'dlc-folder-import'
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir()
    manifest_path = root / '.xrabbids-dlc.json'
    try:
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        if manifest.get('game_title_id') != BASE_ID or not isinstance(manifest.get('dlcs'), dict):
            manifest = {'format': 1, 'game_title_id': BASE_ID, 'dlcs': {}}
    except (OSError, ValueError, TypeError):
        manifest = {'format': 1, 'game_title_id': BASE_ID, 'dlcs': {}}

    updates = {}
    staged = {}
    required_bytes = 0
    for index, folder in sorted(folders.items()):
        tree_hash, count, total = _folder_digest(folder)
        if count == 0:
            raise ValueError(f'A pasta da DLC {index} não contém arquivos RomFS.')
        report = {'index': index, 'source_type': 'extracted-folder', 'source_name': folder.name,
                  'source_sha256': tree_hash, 'files': count, 'bytes': total,
                  'sdf_files': sum(p.is_file() and p.suffix.lower() in
                                   ('.sdf', '.sdfdata', '.sdftoc', '.sdfver') for p in folder.rglob('*'))}
        final = root / str(index)
        old = manifest['dlcs'].get(str(index), {})
        if final.is_dir() and old.get('source_type') == 'extracted-folder' and old.get('source_sha256') == tree_hash:
            reporter.log(f'DLC extraída {index} inalterada; arquivos e manifesto preservados.')
            continue
        required_bytes += total
        candidate = stage / str(index)
        shutil.copytree(folder, candidate)
        copied_hash, copied_count, copied_total = _folder_digest(candidate)
        if (copied_hash, copied_count, copied_total) != (tree_hash, count, total):
            raise ValueError(f'A DLC {index} mudou durante a cópia; versão existente preservada.')
        staged[index] = candidate
        updates[str(index)] = report

    free_bytes = shutil.disk_usage(dest).free
    if free_bytes < required_bytes:
        raise ValueError('Espaço livre insuficiente para importar as pastas de DLC selecionadas.')

    backups = {}
    published = []
    backup_root = work / 'dlc-folder-backups'
    backup_root.mkdir(exist_ok=True)
    try:
        for index, candidate in staged.items():
            final = root / str(index)
            replacement = root / f'.{index}.folder-import'
            if replacement.exists():
                shutil.rmtree(replacement)
            candidate.rename(replacement)
            if final.exists():
                backup = backup_root / f'{time.time_ns()}-{index}'
                final.rename(backup)
                backups[index] = backup
            replacement.rename(final)
            published.append(index)
        manifest['dlcs'].update(updates)
        tmp = manifest_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
        tmp.replace(manifest_path)
    except BaseException:
        for index in reversed(published):
            final = root / str(index)
            if final.exists():
                shutil.rmtree(final)
            if index in backups and backups[index].exists():
                backups[index].rename(final)
        for index, backup in backups.items():
            final = root / str(index)
            if not final.exists() and backup.exists():
                backup.rename(final)
        raise
    finally:
        shutil.rmtree(stage, ignore_errors=True)

    for index, report in sorted(updates.items(), key=lambda item: int(item[0])):
        reporter.log(f'DLC extraída {index} instalada: {report["files"]} arquivos, '
                     f'{report["sdf_files"]} SDF, SHA-256 {report["source_sha256"][:16]}.')
    return list(updates.values())
