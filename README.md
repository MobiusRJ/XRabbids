# XRabbids 0.2.1

XRabbids is a native Windows x86-64 recompilation of *Mario + Rabbids Kingdom Battle*, based on TOTK Recomp and Vulkan. It targets original game version **1.9.589692**.

## For players

Run `XRabbids-0.2.1-Setup.exe` for a clean install, update, or repair. The setup accepts a base NSP/XCI and update NSP, or extracted ExeFS/RomFS folders. It can also import four independent optional DLCs: each slot accepts its matching DLC NSP (with the user's keys) or an extracted RomFS folder. Existing unselected DLCs, saves, settings, mods, translation, and compatible caches are preserved. The game and keys are not included.

The game offers 30 FPS using the original game timing and 60 FPS using the existing experimental 60 FPS patch. The player can choose Nintendo, Xbox, or PlayStation button prompts independently from the physical controller layout. Prompt overlays are generated on the user's computer during Prepare from the user's own game files; no extracted or derived game assets are shipped. The master volume's displayed 100% is the higher baseline validated for this build.

The areas retested showed a substantial performance improvement and noticeably fewer stutters. Occasional frame drops can still occur. Returning to the title after Versus or Donkey Kong Adventure can still show incorrect camera framing.

## RecompLauncher

`XRabbids-0.2.1-Windows-x64.zip` is the portable RecompLauncher build. It has `recomplauncher.json` directly at the archive root and contains no interactive Setup.exe. Its manifest uses the Mario + Rabbids base/update Title IDs and four separate optional DLC inputs. It supports clean install and update in its own `game/` directory while retaining the existing installation state and user content.

## Release archives

- **Package** (`XRabbids-0.2.1-Package.zip`) contains the interactive setup and redistributable build/runtime dependencies for end users. It excludes game data, keys, saves, caches, and locally derived assets.
- **Source** (`XRabbids-0.2.1-Source.zip`) contains code, scripts, documentation, project artwork, and license notices. It omits executable dependency bundles. To create a build workspace, unpack Package and overlay Source at the same directory root.
- **Windows-x64** is the portable RecompLauncher package described above; it does not include the interactive setup.

The installer treats extraction of the original game icon as best-effort. If Control NCA conversion fails, it logs a short, redacted warning, uses a valid local icon or XRabbids fallback, and continues installation. This is a Proton compatibility improvement, not a claim of native or complete Steam Deck support.

See `docs/DEVELOPING.md` for build instructions and `docs/PUBLISHING.md` for the manual GitHub publication checklist. No archive-generation step publishes or uploads files.

## Project identity and license scope

The included MIT license applies only to original XRabbids contributions that have no other identified copyright holder or license. Third-party code retains its own licenses and notices. The license grants no rights to the game, its trademarks, characters, code, or assets, nor to any other third-party material. Public archives contain the XRabbids project artwork only, never the locally extracted game icon.
