# GitHub publication checklist

This file describes manual publication steps; archive generation does not publish or contact external services.

1. Review the matching `XRabbids-0.1.0-Source.zip`, `XRabbids-0.1.0-Package.zip`, and `SHA256SUMS.txt`. Recreate SHA-256 sums if either archive changes.
2. Keep the Package ZIP as a GitHub Release asset. Do not commit release ZIPs, installers, dependency bundles, user game data, keys, saves, caches, generated guest/shaders, or locally extracted game icons to the repository.
3. Include the Source ZIP as a Release asset or link it from the release page. The source archive contains code, scripts, docs, project identity artwork and license/notices, but omits executable dependencies; explain the Package-first/Source-overlay procedure in README.
4. Include the setup executable and SHA256SUMS as release assets if desired. State that users must provide their own compatible game files and keys.
5. Preserve all third-party license and notice files. The XRabbids MIT license applies only to original contributions without another identified rights holder/license; it grants no rights to the game or other third-party content.
6. Use the changelog and known limitations included in the matching archives. The Versus/Donkey Kong return-to-title camera framing issue remains deferred.

No commit, push, Release creation, or upload is performed by the package-generation script.
