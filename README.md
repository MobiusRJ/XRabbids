# XRabbids 0.1.0

XRabbids is a native Windows x86-64 recompilation of *Mario + Rabbids Kingdom Battle*, built on TOTK Recomp and Vulkan. This release targets original game version **1.9.589692**.

## For players

Run `XRabbids-0.1.0-Setup.exe`. Choose either NSP/XCI files or extracted ExeFS/RomFS folders. The optional DLC field accepts DLC NSPs in NSP/XCI mode (requires the user's keys), or extracted DLC folders in ExeFS/RomFS mode (no keys). Existing DLC indices not supplied remain preserved. The setup supports clean installs, updates, and repairs while preserving saves, settings, mods, translation, and compatible caches. The user supplies all game files; this project does not distribute them.

The release supports the original Nintendo button glyphs and physical controller layout selection. The custom Xbox/PlayStation prompt overlays remain deferred and disabled. The 30/60 FPS modes and the installer/import paths were validated by the user on the 0.1.0 base. The title camera framing issue after returning from Versus or Donkey Kong Adventure remains a known limitation.

## Release archives

- **Package** (`XRabbids-0.1.0-Package.zip`): setup and redistributable runtime/build dependencies with their notices, for end users. It contains no game data or keys.
- **Source** (`XRabbids-0.1.0-Source.zip`): project code, scripts, documentation, project identity assets and license/notices for developers. It omits executable dependency bundles. To prepare a build workspace, extract Package first and overlay Source at the same directory root. This reproduces the tool files expected by the included scripts; it does not include user game data, generated guest files, caches, or locally extracted game artwork.

See `docs/DEVELOPING.md` for tool versions and reproducible build steps. See `docs/PUBLISHING.md` for the GitHub release checklist.

## Project identity and MIT scope

The included MIT license applies only to original XRabbids contributions that have no different identified copyright holder or license. Third-party components retain their own licenses and notices. The MIT license grants no rights to the game, its trademarks, characters, code, or assets, nor to any other third-party material. Project artwork is the XR monogram supplied for this release; locally extracted game icons are not included in either archive.
