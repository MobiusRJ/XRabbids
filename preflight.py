"""Read-only validation of user-provided XRabbids inputs."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import sys

VERSION = (Path(__file__).resolve().parent/"VERSION").read_text(encoding="utf-8-sig").strip()
GAME_VERSION = "1.9.589692"
ROMFS_SHA256 = "a8eeca73e0536525afe7f18d5084c15d6c2db331f5d87a34f69f8cc7e94193af"
ROMFS_BYTES = 3028578345
ROMFS_INVENTORY_SHA256 = "a747be7bbdbb11dfd32e031ee14d087657b9d4f597e97c7d3882e24815ddc2b7"
EXEFS_HASHES = {
    "main": "319269b5d29ff8dc0bd0ca39b547799d041a74584e84804da2e4fc12534da4e2",
    "main.npdm": "100775f74ee526e2148abc69e6921b9b9bc2f29f45d01d0c763b0465ffb488ad",
    "rtld": "f9557d1e40f6d3a9649d2aaa896b22510538886e32aeb78dce4a6fc4ba6a2b8a",
    "sdk": "ecc77a8571601d90fbfde6e29ff315373883a3b189c94d5262c89c3d453d4400",
    "subsdk0": "80f0d0e5d0509dbe51416873f93c918b96510ac1dc6e4efff02c57d8970511bd",
}


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def build_inventory(romfs: Path) -> list:
    romfs=romfs.resolve(strict=True)
    if not romfs.is_dir(): raise ValueError("Selecione a pasta RomFS extraída.")
    entries=[]
    for path in romfs.rglob('*'):
        if path.is_symlink(): raise ValueError("RomFS contém um link: "+str(path))
        if path.is_file():
            rel=path.relative_to(romfs).as_posix()
            entries.append({"path":rel,"size":path.stat().st_size})
    entries.sort(key=lambda e:e['path'].encode())
    if len(entries)!=4004: raise ValueError(f"RomFS incompatível: encontrados {len(entries)} arquivos; esperados 4004.")
    if not (romfs/'moria/sdf/nx/data/sdf-B-1052.sdfdata').is_file():
        raise ValueError("RomFS incompatível: estrutura Snowdrop esperada ausente.")
    canonical=json.dumps(entries,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode('utf-8')
    if hashlib.sha256(canonical).hexdigest()!=ROMFS_INVENTORY_SHA256:
        raise ValueError("RomFS incompatível: caminhos ou tamanhos divergentes da versão homologada.")
    return entries

def validate_exefs(exefs: Path, progress=print) -> None:
    exefs=exefs.resolve(strict=True)
    if not exefs.is_dir(): raise ValueError("Selecione a pasta ExeFS extraída.")
    for index,(name,expected) in enumerate(EXEFS_HASHES.items(),1):
        path=exefs/name
        if not path.is_file() or digest(path)!=expected: raise ValueError(f"ExeFS incompatível ou ausente: {name}")
        progress(f"ExeFS {index}/{len(EXEFS_HASHES)}: {name}")

def validate(exefs: Path, romfs: Path, inventory=None, progress=print) -> dict:
    exefs, romfs = exefs.resolve(strict=True), romfs.resolve(strict=True)
    if not exefs.is_dir() or not romfs.is_dir(): raise ValueError("Selecione pastas ExeFS e RomFS extraídas.")
    validate_exefs(exefs,progress)
    entries=build_inventory(romfs)
    progress(f"RomFS: {len(entries)} arquivos inventariados localmente")
    return {"setup_version":VERSION,"game_version":GAME_VERSION,"exefs_sha256_verified":True,
            "romfs_file_count":len(entries),"romfs_validation":"inventory hash; content hash checked during Extract",
            "inventory":entries,"installation_complete":False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exefs", required=True, type=Path)
    parser.add_argument("--romfs", required=True, type=Path)
    args = parser.parse_args()
    try:
        result = validate(args.exefs, args.romfs)
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
        print(f"Erro: {error}", file=sys.stderr)
        return 1
    result.pop('inventory',None)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

