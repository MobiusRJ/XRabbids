# XRabbids 0.2.6

XRabbids is an unofficial native recompilation of *Mario + Rabbids Kingdom Battle*, based on TOTK Recomp and Vulkan. It targets the original game version **1.9.589692**.

## Requirements

- Windows x86-64 with AVX2 and FMA support, or the experimental Linux x86-64 package described below.
- Vulkan 1.3 compatible graphics hardware and drivers.
- Your own compatible game files. Game files, encryption keys, saves, and caches are not included.

## For players

On Windows, download and extract `XRabbids-0.2.6-Package.zip`, then run `XRabbids-0.2.6-Setup.exe`. Setup supports clean installs, updates, and repairs. For an encrypted NSP/XCI install, provide your base game, compatible update NSP, and your own keys. You can instead provide extracted ExeFS/RomFS folders. Four independent optional DLC inputs are available. Existing saves, settings, mods, translations, and unselected DLCs are preserved during updates and repairs.

### Internal render resolution

Under **Settings → Display → Game resolution**, choose 1080p, 1440p, or 4K. The internal 3D resolution is separate from the window size and appears separately in the performance overlay. Restart the game after changing it. For 4K, choose **3840 × 2160** and leave **3D render scale** at **100%**; scales above 100% are capped at 1440p and 4K to avoid excessive allocation. Higher resolutions use more memory, and performance depends on the system.

### Frame rate, controls, and audio

The game offers the original 30 FPS mode and an experimental 60 FPS mode. Nintendo, Xbox, and PlayStation button prompts are available. Their visual style is independent of the physical controller layout. Prompt artwork is generated locally during setup from the game files you provide; no extracted or derived game assets are included in the release archives.

The default master volume uses the higher level validated for this build while the menu displays 100%.

Shader and pipeline preparation uses the runtime's persistent local caches. The public package does not include prebuilt game shader or Vulkan pipeline caches, so first-use stalls may still occur and no general performance gain is promised for a clean installation. Occasional frame drops can still occur.

### Experimental Linux x86-64 package

The Linux AppImage and portable `.tar.xz` are available **only as GitHub release downloads**. They are **not offered through RecompLauncher**. Requirements: an x86-64-v3 CPU, Vulkan 1.3, and Linux kernel 6.7 or later. The 0.2.6 package is being rebuilt in CI; checks do not establish gameplay, and this is still an experimental, untested distribution: the maintainer has not tested installation with game files, Vulkan gameplay on a physical Linux system, SteamOS, or Steam Deck. A CI result does not establish Linux gameplay or Steam Deck compatibility. Use your own compatible game files; none are included.

## Known limitations

- Returning to the main menu after Versus or Donkey Kong Adventure can still show incorrect title camera framing.
- The 60 FPS mode remains experimental. Occasional frame drops can occur.
- Full campaign completion has not been validated for every DLC.
- Linux installation and gameplay have not been tested by the maintainer. The Linux distribution is experimental and is not a claim of SteamOS or Steam Deck compatibility.
- The Windows installer can run through Proton and continues if original-icon extraction fails by using XRabbids fallback artwork. This does not establish native Linux support or complete Steam Deck compatibility.

## RecompLauncher

`XRabbids-0.2.6-Windows-x64.zip` is the **Windows-only** portable RecompLauncher package. It has `recomplauncher.json` at the archive root and does not include the interactive setup executable. Its manifest provides the base game and update inputs plus four independent optional DLC inputs. Linux packages are distributed only on GitHub and are not part of the RecompLauncher listing.

## Release archives

- **Package** — `XRabbids-0.2.6-Package.zip`: Windows setup and redistributable build/runtime dependencies. It excludes game data, keys, saves, caches, and locally derived game assets.
- **Source** — `XRabbids-0.2.6-Source.zip`: source code, scripts, documentation, project artwork, and license notices. It omits executable dependency bundles. To prepare a build workspace, extract Package and overlay Source at the same directory root.
- **Windows-x64** — `XRabbids-0.2.6-Windows-x64.zip`: portable Windows RecompLauncher package; no interactive setup executable.
- **Linux x86-64** — `XRabbids-0.2.6-Linux-x86_64.AppImage` and `XRabbids-0.2.6-Linux-x86_64.tar.xz`: experimental GitHub-only downloads, not RecompLauncher packages and not validated on Linux/SteamOS by the maintainer.
- **Checksums** — `SHA256SUMS-Release-v0.2.6.txt` covers the three Windows ZIPs and two Linux archives. `SHA256SUMS-Release-v0.2.6-Linux.txt` covers the Linux archives.
- **Release notes** — `RELEASE_NOTES_v0.2.6.md` is ready to paste into GitHub.

If extraction or conversion of the original game icon fails, the installer logs a warning, uses XRabbids fallback artwork, and continues. This improves installer behavior under Proton; it is not native Linux support.

See `docs/DEVELOPING.md` for build instructions and `docs/PUBLISHING.md` for the manual GitHub release checklist. Archive generation does not publish, commit, push, or upload files.

## Project identity and license scope

The included MIT license applies only to original XRabbids contributions that have no other identified copyright holder or license. Third-party code retains its own licenses and notices. The license grants no rights to the game, its trademarks, characters, code, or assets, or to any other third-party material. Public archives contain XRabbids project artwork only, never a locally extracted game icon.

