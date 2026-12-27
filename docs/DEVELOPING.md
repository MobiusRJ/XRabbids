# Developer build guide

## Supported release inputs

This source package tracks XRabbids `0.3.0`, based on the user-validated `beta2-test-install` state. Target: Windows x86-64 (AVX2/FMA, Vulkan 1.3). The original game version is 1.9.589692.

## Toolchain versions

- Bundled CPython 3.14.9
- Bundled LLVM/Clang 23.1.4, target x86_64-w64-windows-gnu
- Bundled Ninja 1.13.2
- Dependencies and their licenses are listed in `TOTK-THIRD-PARTY-NOTICES.md`, `CREDITS.md`, and `BASE_E_LICENCAS.md`.

The installer uses the bundled toolchain. No separate Python/LLVM installation is needed to run it.

## Build the setup and archives

From this directory, the bundled Python/LLVM tools are used by the focused checks and build commands below:

```powershell
$env:PATH = (Join-Path $PWD 'bundle/llvm/bin') + ';' + $env:PATH
python -m unittest discover -s tests -p 'test_install_modes.py'
```

The Source ZIP intentionally contains no executable dependency bundle. To recreate a build workspace, unpack `XRabbids-0.3.0-Package.zip` (which carries the redistributable tools and notices), then overlay the Source ZIP at the same root. Compile the setup and bundled fallback launcher with the commands below, then run `make_release_xr.py --output-dir distribution/0.3.0 --setup distribution/0.3.0/XRabbids-0.3.0-Setup.exe`. The generator writes manifests and ZIPs in that isolated output directory and verifies the generated SHA-256 list; it does not publish or upload anything. Do not distribute `work/`, local game assets, ExeFS/RomFS, NSP/XCI, keys, saves, caches or generated guest/shaders.

To compile the setup launcher itself, from the release root:

```powershell
$root = $PWD.Path
$llvm = Join-Path $root 'bundle/llvm/bin'
$env:PATH = $llvm + ';' + $env:PATH
$work = (New-Item -ItemType Directory -Force .\work\setup-build).FullName
$output = (New-Item -ItemType Directory -Force .\distribution\0.3.0).FullName
Push-Location "$root\assets"
try {
    & "$llvm\llvm-windres.exe" -O coff "$root\installer\launcher\launcher.rc" -o "$work\setup-res.o"
    if ($LASTEXITCODE) { throw 'Setup resource compilation failed' }
    & "$llvm\clang.exe" -O2 -mwindows -Wall '-Wl,-s' "$root\installer\launcher\launcher.c" "$work\setup-res.o" -o (Join-Path $output 'XRabbids-0.3.0-Setup.exe')
    if ($LASTEXITCODE) { throw 'Setup link failed' }
    & "$llvm\llvm-windres.exe" -O coff "$root\installer\game-launcher\game_launcher.rc" -o "$work\game-res.o"
    if ($LASTEXITCODE) { throw 'Game launcher resource compilation failed' }
    & "$llvm\clang.exe" -O2 -mwindows -municode '-Wl,-s' "$root\installer\game-launcher\game_launcher.c" "$work\game-res.o" -o "$root\bundle\bin\xrabbids-game-launcher.exe"
    if ($LASTEXITCODE) { throw 'Game launcher link failed' }
} finally { Pop-Location }
python .\make_release_xr.py --output-dir .\distribution\0.3.0 --setup (Join-Path $output 'XRabbids-0.3.0-Setup.exe')
```

The launcher starts the bundled `pythonw.exe -m installer.gui`; its PE icon and version resources come from the project RC and setup ICO.

## Linux x86-64 build status

The runtime sources include the Linux/SDL path inherited from TOTK Recomp. XRabbids now selects ELF/SDL/Linux tools, uses POSIX save/install locks and `.sh` launchers, and passes Linux target/sysroot flags through the guest and jump-overlay compile steps. `tools/build_linux_package_xr.py` reuses the pinned TOTK Linux toolchain/package build, adds XRabbids' host check and ARM astcenc, then creates an AppImage and portable tar.xz. The GitHub Actions job runs the bundle checks without generated guest C or user game files and runs existing installer-mode checks:

```sh
python tools/build_linux_package_xr.py --out build/linux-package --version 0.3.0
python -m unittest discover -s tests -p 'test_install_modes.py'
```

The package check does not compile the game guest or link the final game because that requires files supplied locally by the player. It does not prove physical-GPU Vulkan gameplay or SteamOS compatibility. The checked-in `bundle/` and `make_release_xr.py` remain Windows-only; Linux artifacts are made in an isolated output directory by the Linux builder and [linux-package-build.yml](../.github/workflows/linux-package-build.yml). Keep the package marked experimental until volunteers validate Linux and SteamOS separately. See [LINUX-NATIVE-SUPPORT.md](LINUX-NATIVE-SUPPORT.md).

## Build a local game executable

A local game build accepts a base NSP/XCI plus update NSP, or validated extracted ExeFS and RomFS folders. The folder method does not show or require prod.keys. For DLCs, NSP/XCI mode accepts a folder of DLC NSP packages and requires keys; folder mode accepts extracted DLC trees in subfolders 1–4 or named by supported AOC Title IDs, with no keys. Existing DLC indices not included in a folder import are preserved. In the GUI, select the installation method first; its fields open file pickers for NSP/XCI or folder pickers for ExeFS/RomFS. XCI is supported for the base game; update files must be NSP. The installer extracts the icon from the Control NCA into the installation's `user-assets/game-icon.ico`; the compile step embeds that ICO into the Windows resource of the generated application, using a resource script staged in the local installation. If the original icon cannot be extracted, the project icon is used as the local build fallback.

The guest is generated only when missing/invalid. Runtime objects and shader/pipeline caches are incremental and are invalidated by their input manifests. Never add local game assets or derived executables to the source ZIP.

## FPS verification

The menu offers 30 and 60. `runtime/frame_rate.c` switches the existing guest `fps60` patch off at 30 and on at 60 when `TOTK_FPS_LIMIT` changes; the original 30 FPS guest timing is preserved at 30. `nvn_api_obj.c` keeps presentation pacing aligned with that choice. Unit tests exercise 30→60→30 patch switching and presentation periods. Verify real cadence with the in-game overlay or `TOTK_TRACE=perf` while RenderDoc is closed; a game boot requires user supplied game files.

## Scope and known limits

- Versus/DK return-to-title camera framing issue is deferred.
- Xbox and PlayStation prompts are generated locally during Prepare from user-provided game assets. Prompt preference is independent of physical controller layout. No derived prompt data is included in public archives.
- The master-volume control now displays the validated higher baseline as 100%; this baseline can clip on some speakers at high device volume.
- 60 FPS is experimental. Existing focused tests cover guest patch switching and presentation periods; occasional frame drops remain possible.
- No game data, keys, saves, user settings, shader caches or generated guest are supplied.


The release source and package include the supplied XR monogram PNG and project ICOs. The game icon flow remains local: when available, the setup extracts the Control NCA icon for the user-generated game executable; that extracted image is excluded from public archives.

## RecompLauncher packaging

`make_release_xr.py --output-dir distribution/0.3.0 --setup distribution/0.3.0/XRabbids-0.3.0-Setup.exe` emits the Package, Source, and portable Windows-x64 ZIPs plus `SHA256SUMS-Release-v0.3.0.txt`. Package and Source have a versioned top-level folder; Windows-x64 is flat and has `recomplauncher.json` at its root, with no Setup.exe. Its prepare step imports base/update NSP/XCI or extracted ExeFS/RomFS, plus up to four independently selected DLC NSPs or extracted RomFS folders. DLC NSP Title IDs must match their selected slots. The generated install remains below RecompLauncher's install folder in `game/`; updates reuse the extracted user files. Do not set `keeps_copy` unless this generated-copy behavior is preserved.
