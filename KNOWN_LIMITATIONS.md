# Known limitations

- Custom Xbox and PlayStation glyphs remain deferred; only original Nintendo glyphs are used. Physical controller layout remains selectable.
- 60 FPS is experimental. Unit tests verify guest patch switching (30→60→30) and frame pacing, and the user validated the two modes on the Beta.2 base.
- The title intro camera framing issue after Versus or Donkey Kong DLC is explicitly deferred.
- DLC campaign completion has not been validated for every DLC.
- Under Proton, setup needs Proton 11 or newer. Proton 10 does not implement `ucrtbase.crealf`, which the bundled numpy calls while it loads.
