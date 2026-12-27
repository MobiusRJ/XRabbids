# Changelog

## 0.3.0

- Corrected the excessive color saturation seen in non-playable story scenes at 4K; the affected scene output now uses the corrected color path.
- Shader and pipeline preparation uses local persistent caches. The release does not include prebuilt game shader or Vulkan pipeline caches, so first-use stalls may still occur; no general clean-install performance gain is claimed.
- Added experimental Linux x86-64 AppImage and portable archive downloads on GitHub. The package passed CI build and packaging checks, but has not been tested by the maintainer on Linux, SteamOS, or Steam Deck.
- Linux package requirements: x86-64-v3 CPU, Vulkan 1.3, and Linux kernel 6.7 or later.
- Kept RecompLauncher distribution Windows-only; Linux packages are not offered through RecompLauncher.
- Retained the internal-resolution selector through 4K and the safety cap of 100% 3D scale at 1440p and 4K.

## 0.2.1

- Added native Snowdrop game resolution options for 1080p, 1440p and 4K. The performance overlay now reports the guest scene size.
- Limited 3D scale to 100% at 1440p and 4K, and to 125% at 1080p. Saved values above those limits are reduced at startup.
- Increased the class 5 texture pool budget for 4K. The game resolution and 3D scale take effect after restarting.

## 0.2.0

- Based this release on the user-validated `beta2-test-install` build state; original game version remains 1.9.589692.
- Added four independent RecompLauncher DLC inputs. Each accepts its matching NSP or an extracted RomFS folder; NSP Title IDs are checked against the selected slot, and unselected installed DLCs remain preserved.
- Corrected RecompLauncher base/update Title IDs and aligned the source, Package, and portable Windows manifest from the single project `recomplauncher.json`.
- Kept the selected 30/60 FPS behavior, local Xbox/PlayStation prompt generation, and independence between physical layout and displayed prompt preference.
- Kept the tested audio gain baseline and startup performance preparation. The areas retested had substantially better performance and noticeably fewer stutters; occasional frame drops can remain.
- Made Control NCA icon extraction/conversion non-fatal: a short redacted warning is logged and a local/project fallback is used if conversion fails. This improves installer behavior under Proton without claiming native SteamOS support.
- Preserved PT-BR, DLC and folder/NSP import, VolumeDelta, Shadow Storage, and previously validated rendering/audio fixes.
- Known issue still deferred: title camera framing can be wrong after returning from Versus or Donkey Kong Adventure.

## 0.1.0 — public package refresh

- Updated the setup and project fallback icon to the supplied XR monogram. The original PNG is preserved in `assets/`; ICOs contain 16–256 px images with the original artwork contained without cropping.
- Added the MIT license for original XRabbids contributions only; preserved all third-party license files and notices.
- Clarified Package and Source contents, dependency overlay steps, user-supplied game data, and GitHub release procedure.

## 0.1.0

- Promoted the Beta.2 base after user validation of setup, NSP installation, icons and the 30/60 FPS selector.
- Unified the installer, launchers, window title, in-game version and package metadata at 0.1.0. The original game version remains 1.9.589692.

## 0.1.0-beta.2

- Converted locally extracted game icons below 256 px to Windows bitmap resources. Updates migrate the existing local icon without reimporting the game. The runtime resource is compiled from the installation's local ICO without writing it into the source tree.

- Updated the installed launcher artwork when reusing an existing installation without a local Control NCA icon. The fallback now uses the setup's project artwork, and the installer notifies the Windows shell after replacing the launcher.

- Setup r2 fixes update planning when it hashes installer scripts. The setup also includes Windows bitmap icon frames below 256 px and uses a fresh executable filename.

- Corrected the setup ICO frame order to the canonical 16→256 px sequence. The rebuilt PE and setup window now use the same nine images, including the small Explorer icon.
- Recompilation fingerprints the icon extraction and embedding code, so an existing install rebuilds when this pipeline changes. Selecting a base NSP/XCI and keys extracts `icon_AmericanEnglish.dat` from its Control NCA into local `user-assets` before compilation; that artwork is excluded from source and release packages.
- Preserved the Beta.1 source selector: base game accepts NSP/XCI or an ExeFS folder; update accepts NSP or a RomFS folder. The file picker now filters XCI out of the update field because updates must be NSP.
- Kept only 30 and 60 FPS in the menu. At 30, the existing runtime disables the guest `fps60` patch and uses the original 30 FPS cadence; at 60, it enables that patch. A regression test verifies switching 30→60→30 toggles the actual guest patch each time. Presentation pacing follows the selected rate.
- During local game compilation, embed the user's Control NCA icon into the generated game executable's Windows icon resource. The project-owned XRabbids icon remains the fallback and is used by the public setup.
- Integrated the Beta.1 hotfix's generated RomFS inventory into the importer and included the 17 required LLVM CRT objects in the package manifest and release ZIP.
- Kept the Beta.1 control agreement: custom button icons and helper messages stay hidden; experimental prompt overlays and package generation stay disabled; physical controller layout and Nintendo glyphs remain.
- Preserved Beta.1 graphics fixes, VolumeDelta, Shadow Storage, PT-BR, DLC handling, audio/FMVs, saves, mods, and prior runtime fixes.
- Known issue deferred: title intro/menu camera framing can be wrong after returning from Versus or Donkey Kong DLC.

## 0.1.0-beta.1

- Consolidated the last functional alpha.4 components.
- Kept physical controller layout selection and restored Nintendo glyphs as the only prompt artwork.
- Hid the custom button-icon preference and its status messages; disabled experimental prompt overlay loading and generation. Earlier experimental sources are preserved in a separate checkpoint.
- Unified product version to 0.1.0-beta.1 and kept original game version 1.9.589692 separate.
- Retained NSP/update/DLC import, BKTR merge, incremental install, local game icon extraction, VolumeDelta, Shadow Storage, graphics fixes, audio, experimental 60 FPS, mods, PT-BR, saves, and settings.

- Installer UI: replaced the cancel-to-switch flow with an explicit NSP/XCI versus ExeFS/RomFS method selector. Labels and file/folder pickers follow the selected method.

- Installer styling: aligned the source-method card and radio controls with the XRabbids navy-blue palette.
- Folder import hides the prod.keys input; the optional DLC path remains, with an inline note explaining when keys are required.
- Rebuilt the setup PE with the user-provided XRabbids icon at 9 resolutions (16–256 px); the same ICO is used by the setup window.

- DLC folder workflow: NSP/XCI mode accepts DLC NSP folders; ExeFS/RomFS mode accepts already-extracted DLC folders indexed 1–4 or by AOC Title ID, without keys. Existing unselected indices are preserved and unchanged folders are skipped by content hash.
