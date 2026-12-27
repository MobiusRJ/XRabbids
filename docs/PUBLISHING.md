# GitHub publication checklist

This document prepares local files for a manual GitHub release. Archive generation never creates a release, commits, pushes, or uploads.

1. Review `XRabbids-0.2.1-Package.zip`, `XRabbids-0.2.1-Source.zip`, `XRabbids-0.2.1-Windows-x64.zip`, `SHA256SUMS-Release-v0.2.1.txt`, and `RELEASE_NOTES_v0.2.1.md` together.
2. Attach Package and Windows-x64 as release assets. Windows-x64 is portable RecompLauncher: `recomplauncher.json` must be directly at ZIP root, and the archive must not contain the interactive Setup.exe.
3. Attach Source as a release asset or link it from the release page. To reproduce a build workspace, extract Package first and overlay Source at the same directory root; the Source archive intentionally omits the redistributable tool bundle.
4. Optionally attach the standalone setup executable from Package and the SHA256 list. State that users must provide their own compatible game files and keys.
5. Keep third-party license and notice files. The XRabbids MIT license covers only original contributions with no other identified holder/license and does not grant rights to the game or third-party material.
6. Preserve the camera framing limitation in the notes. Do not describe occasional frame drops as eliminated.
7. Do not include ROMs, NSP/XCI, keys, saves, generated guest/shaders, Vulkan caches, extracted/derived SDF or DDS, or locally extracted game icons in public files.

## Linux experimental package

The Linux AppImage and portable tar.xz are built by `.github/workflows/linux-package-build.yml` and uploaded as a short-lived Actions artifact for review. They are not emitted by the Windows release generator and must not be called tested Linux/SteamOS support before a volunteer validates installation and gameplay. The Linux package must keep `recomplauncher.json` at its root and provide its Linux `prepare.program` and `start.program`; the Windows `.cmd` entries remain available in the Windows-x64 archive. If attached to the 0.3.0 GitHub release, include `SHA256SUMS-Release-v0.3.0-Linux.txt` and state that the installer needs the user's own game files. Keep the “experimental; not maintainer-tested on Linux/SteamOS” limitation visible.
