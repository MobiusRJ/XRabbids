# GitHub publication checklist

This document prepares local files for a manual GitHub release. Archive generation never creates a release, commits, pushes, or uploads.

1. Review the three Windows ZIPs, the two Linux archives, `SHA256SUMS-Release-v0.2.6.txt`, `SHA256SUMS-Release-v0.2.6-Linux.txt`, `README.md`, and `RELEASE_NOTES_v0.2.6.md` together.
2. Attach `XRabbids-0.2.6-Package.zip` and `XRabbids-0.2.6-Windows-x64.zip` for Windows users. Windows-x64 is the portable RecompLauncher package: `recomplauncher.json` must be directly at ZIP root, and it must not contain the interactive Setup.exe.
3. The 0.2.6 Linux package build and CI checks passed in Actions run `52191985320` for commit `6f33e8dd3233135e938f7189305340b31f3c8ce9`. Attach `XRabbids-0.2.6-Linux-x86_64.AppImage` and `XRabbids-0.2.6-Linux-x86_64.tar.xz` as GitHub release assets only. Do not list or attach them to RecompLauncher. Label them experimental and state clearly that Linux/SteamOS/Steam Deck installation and gameplay have not been tested by the maintainer.
4. Attach `XRabbids-0.2.6-Source.zip` as a source archive. To reproduce a Windows build workspace, extract Package first and overlay Source at the same directory root; Source intentionally omits the redistributable tool bundle.
5. Attach both checksum files. The general list covers the three Windows ZIPs and the two Linux archives; the Linux-only list is also supplied for users downloading only Linux assets.
6. Keep third-party licenses and notices. The XRabbids MIT license covers only original contributions with no other identified holder/license and grants no rights to the game or third-party material.
7. Do not include ROMs, NSP/XCI, keys, saves, generated guest/shader data, Vulkan caches, extracted/derived SDF or DDS, or locally extracted game icons.

## Linux experimental package

The AppImage and portable tar.xz are built by `.github/workflows/linux-package-build.yml`. CI package and installer checks do not verify installation with user game files, Vulkan gameplay on physical Linux hardware, SteamOS, or Steam Deck. A volunteer validation remains necessary before describing Linux compatibility as tested.
