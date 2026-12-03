# ConsolePort-style controller layer (staged)

This is a staged integration of the owner's approved ConsolePort-style controller mockup: trigger sets, D-pad rings, cursor wake, a button HUD, `/interact_nearest` (client patch 0139) and a game HUD state file (client patch 0140).

Nothing here is part of the build until it is installed. The full handoff, with the design, defaults, risks, the device test and the verification log, is **[docs/consoleport_controller_handoff.md](../../docs/consoleport_controller_handoff.md)**.

```sh
python3 integrations/consoleport/install.py --check   # install into a temporary worktree and run the tests there
python3 integrations/consoleport/install.py           # install into this checkout (idempotent)
```

| Path | What |
|---|---|
| `android/java/…/Cp*.java` | the ten app classes (copied into `android/interactive/src/main/java/…`) |
| `patches/android-wiring.patch` | ClientActivity, ControllerManager, ClientCommands, InteractiveRfbClient, ClientRuntime, `build_thor_apk.py`, one existing test |
| `patches/guest-armport-interactive.patch` | the guest links `keybinds.txt` and names the HUD file |
| `client-patches/0139-…`, `0140-…` | appended to `armport/patches/series` |
| `tests/test_consoleport_java.py` | copied into `tools/android/interactive/`; runs before installation too |
| `reference/` | the approved mockup (Design canvas source); live copy: https://claude.ai/artifact/C6DMxV48wzCrJRutzfHY7X |
