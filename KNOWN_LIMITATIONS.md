# Known limitations

- The title camera framing may be incorrect when returning to the main menu after Versus or Donkey Kong Adventure. This issue is deferred and unchanged in 0.2.1.
- 60 FPS remains experimental. Frame pacing and patch selection are covered by existing focused tests; individual drops can still occur.
- Retested areas showed substantially fewer stutters, but occasional frame drops remain possible and behavior can vary by system, driver, and gameplay area.
- DLC recognition and import are implemented for the supported four slots. Full campaign completion has not been validated for every DLC.
- Xbox and PlayStation prompt assets are generated locally from the user's game files. The public archives contain no extracted or derived game assets; first-time preparation therefore requires valid local game content and the required encoder dependency.
- The Windows installer can be run through Proton and now continues if original-icon extraction fails, using a fallback. This does not establish native SteamOS support or full compatibility with every Proton configuration.
- The runtime targets Windows x86-64 with AVX2/FMA and Vulkan 1.3.
