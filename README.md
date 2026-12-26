# XRabbids 0.2.1

XRabbids is a native Windows x86-64 recompilation of *Mario + Rabbids Kingdom Battle*, based on TOTK Recomp and Vulkan. This release targets original game version **1.9.589692**.

## Requirements

- Windows x86-64 with AVX2 and FMA support.
- Vulkan 1.3 compatible graphics hardware and drivers.
- Your own compatible game files. Game files and encryption keys are not included.

## For players

Download and extract `XRabbids-0.2.1-Package.zip`, then run `XRabbids-0.2.1-Setup.exe` from the extracted package. The setup supports clean installs, updates, and repairs.

For an encrypted NSP/XCI install, provide your base game, the compatible update NSP, and your own keys. Alternatively, provide extracted ExeFS/RomFS folders. The setup also accepts four independent optional DLC inputs. Each slot accepts its matching DLC NSP with your own keys or an extracted RomFS folder. DLCs you do not select, along with existing saves, settings, mods, translations, and compatible caches, are preserved during updates and repairs.

### Internal render resolution

Under **Settings → Display → Game resolution**, choose 1080p, 1440p, or 4K. The internal 3D resolution is separate from the window size and is shown separately in the performance overlay. Restart the game after changing the game resolution.

For native 4K, choose **3840 × 2160** and set **3D render scale** to **100%**. The 3D render scale is capped at 100% for 1440p and 4K, and at 125% for 1080p. Older settings above these limits are reduced at startup. RenderDoc captures confirmed 4K geometry and composition in battle, with the HUD correctly positioned.

4K uses more memory than lower resolutions. Performance depends on the user's hardware, and occasional frame drops can still occur.

### Frame rate, controls, and audio

The game offers the original 30 FPS mode and an experimental 60 FPS mode. The 30 FPS option uses the game's original timing; the 60 FPS option uses the existing 60 FPS patch.

Nintendo, Xbox, and PlayStation button prompts are available. Their visual style can be selected independently from the physical controller layout. Prompt assets are generated locally during setup from the game files you provide; no extracted or derived game assets are included in the release archives.

The default master volume is higher while the menu still displays 100%. Very high system or speaker volume can still cause distortion.

The areas retested showed fewer stutters. Occasional frame drops can still occur, and results may vary by system.

## Known issue

Returning to the main menu after Versus or Donkey Kong Adventure can still show incorrect title camera framing.

## RecompLauncher

`XRabbids-0.2.1-Windows-x64.zip` is the portable package for RecompLauncher. It has `recomplauncher.json` at the archive root and does not contain the interactive setup executable.

The manifest provides the Mario + Rabbids base game and update inputs, plus four independent optional DLC inputs. The package supports clean installs and updates in its own `game/` directory while retaining existing installation state and user content.

## Release archives

- **Package** — `XRabbids-0.2.1-Package.zip`: interactive setup and redistributable runtime/build dependencies for end users. It does not include game data, keys, saves, or locally extracted game assets.
- **Windows-x64** — `XRabbids-0.2.1-Windows-x64.zip`: portable RecompLauncher package, with `recomplauncher.json` at the archive root and no interactive setup executable.
- **Source** — `XRabbids-0.2.1-Source.zip`: source code, scripts, documentation, project artwork, and license notices. It omits executable dependency bundles. To prepare a build workspace, extract Package and overlay Source at the same directory root.
- **Checksums** — `SHA256SUMS-Release-v0.2.1.txt`: SHA-256 hashes for the three ZIP archives.

If extraction or conversion of the original game icon fails, the installer logs a redacted warning, uses valid local XRabbids artwork or the project fallback, and continues. This improves installer compatibility under Proton; it is not a claim of native SteamOS support or complete Steam Deck compatibility.

See `docs/DEVELOPING.md` for build instructions and `docs/PUBLISHING.md` for the manual GitHub release checklist.

## Project identity and license scope

The included MIT license applies only to original XRabbids contributions that have no other identified copyright holder or license. Third-party code retains its own licenses and notices. The license grants no rights to the game, its trademarks, characters, code, or assets, or to any other third-party material. Public archives contain XRabbids project artwork only, never the locally extracted game icon.
