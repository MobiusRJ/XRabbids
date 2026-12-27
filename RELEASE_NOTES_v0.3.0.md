## XRabbids 0.3.0

### Highlights

- Corrected the excessive color saturation that appeared in non-playable story scenes at 4K.
- Shader and pipeline preparation uses persistent caches created locally by each installation. The release does not include prebuilt game shader or Vulkan pipeline caches, so first-use stalls may still occur. No general performance gain is claimed for a clean installation.
- Added experimental Linux x86-64 downloads: an AppImage and a portable `.tar.xz` archive.
- Kept the internal render resolution options through 4K. At 1440p and 4K, 3D render scale is limited to 100% to avoid the allocation failures seen above that limit.

### Linux package status

Requirements: x86-64-v3 CPU, Vulkan 1.3, and Linux kernel 6.7 or later. The Linux package passed the applicable build and packaging checks in GitHub Actions. The maintainer has not tested installation with game files, Vulkan gameplay on Linux hardware, SteamOS, or Steam Deck. These downloads are experimental and are available **only on GitHub**. They are **not distributed through RecompLauncher**. Do not interpret the CI result as tested Linux or Steam Deck compatibility.

### Windows and RecompLauncher

`XRabbids-0.3.0-Windows-x64.zip` is the Windows-only portable RecompLauncher package. It contains `recomplauncher.json` at its root and does not include the interactive setup executable. The separate Package ZIP contains the Windows installer.

### Known limitations

- Returning to the main menu after Versus or Donkey Kong Adventure can still show incorrect title camera framing.
- The 60 FPS mode remains experimental, and occasional frame drops may occur.
- Full campaign completion has not been validated for every DLC.

Bring your own compatible game files and keys. Public archives contain no game files, keys, saves, caches, or extracted/derived assets.
