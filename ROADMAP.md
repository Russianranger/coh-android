# Roadmap

Updated 2026-12-25, for COH Atlas Gameplay 14.0.21.

The project is a single-player City of Heroes on the AYN Thor: one optimized,
self-contained game on one device. A server for other players is not a goal.

## Goals and where each stands

| Goal | Done when | Where it stands |
|---|---|---|
| Complete solo game | A new hero reaches level 50 on the device using only what the device serves: contacts, door missions, story arcs, trainers, stores and enhancements | Zones, travel, fighting and saving work. Missions are still a test option; one was played to its end on the device (2026-12-03). No hero has been played up through contacts and story arcs yet. |
| Fast | Start to playing under 5 min; zoning under 30 s; a zone or a mission starts in under 1 min; 30 FPS or more in every zone, with 60 FPS at 1280×720 as the target | Start to playing took 2 min 49 s to 5 min 9 s in the sessions of 12-22, 12-23 and 12-25. Picking a hero in a zone that was not prepared cost 42 to 55 s. A zone server started beside the starting game took 58 to 99 s. The game holds its 40 or 60 FPS cap in Atlas Park and Mercy Island; most other zones are unmeasured. |
| Stable on the device | A 2-hour session ends without a low-memory close or heat throttling, well under 16 GB, with the processor below 60 °C | The longest recent session is 39 min (12-22). The last low-memory close was on 12-19, entering a base; the change made for it in 14.0.17 has not been seen at work. At 40 FPS the processor runs at about 58 °C with peaks of 66 to 68 °C (12-22, 12-23). |
| Safe characters | Every save is checked; a backup can be saved to phone storage and restored on a fresh install; one install holds several heroes | Saves are checked and one install holds several heroes. There is no backup: uninstalling the app deletes every hero. |
| Maintainable | A clean checkout rebuilds any release with one CI chain; the test suites pass; one roadmap and one status file are current | See Housekeeping below. |
| Customizable | A new power (data) and a new mechanic (code) reach the device through one build, in a versioned data pack the app checks, with a CI test that uses the change | The Primalist archetype (data) and the server and client patches (code) go through the one chain. There is no versioned data pack and no CI test that adds a power. |

## What is left

1. **Character backup and restore.** The smallest item, and it protects every hero.
2. **Complete solo game.**
   - Missions as a normal option instead of a test.
   - Door lists for all 66 zones: today a contact can only send a hero to mission doors in
     zones that have already run on the device.
   - Navigation data for the 16 mission maps that have none, and for bases.
   - A hero played up through contacts and story arcs, to find what breaks.
3. **Speed.** A hero in a zone that is not prepared; the zone start beside the starting
   game; frame rates measured in the other zones.
4. **Stability.** A 2-hour session; the low-memory change for bases seen at work; the
   processor below 60 °C.
5. **Customization.** A versioned data pack the app checks, and a CI test that adds a power.
6. **Small items.** Traders for event salvage, attuned and special enhancements and team
   inspirations; the left stick typing W, A, S, D into chat.
7. **A second device, the AYN Odin 3.** Researched on 2026-12-26; this branch (`odin3`) holds the
   first development, with no release of the app and nothing run on the device:
   [docs/odin3_compatibility_handoff.md](docs/odin3_compatibility_handoff.md). The released app's
   hardware renderer accepts only the Thor's GPU, so an Odin 3 would get the software renderer.
   Built here and checked as far as that goes without the device: a driver package for its GPU,
   and the changes Android 15 asks for. A test APK from this branch is kept as the pre-release
   `odin3-test-apk-2026-12-26`, which is not the latest release. Next: the device.

## Housekeeping

Done on 2026-12-25 and 26:

- Everything is on `main`, which had not moved since 2026-09-25.
- 122 old releases were deleted from a reviewed list; seven stay (see the README).
- The 180 workflow files of the two earlier development tracks are in `archive/`, where
  they cannot start.
- The test sheets are under `docs/thor-tests/`; the README and this file describe the
  present, and their October versions are in `docs/history/`.
- 30 old branches that `main` wholly contained were deleted from a reviewed list; 35
  branches remain.
- A build chain at the cleaned repository passed without publishing (build, one runtime
  stage, the APK as a dry run; 2026-12-26). It used the build caches, so the restore of
  the game data from its release file was not exercised.

Left:

- The app's large test suite (`tools/android/interactive`): 101 failures and 71 errors, in 37
  test files that no build runs. They have not been sorted into repair or remove.
- 31 branches with commits of their own (27 of them `codex/` experiments).
- `STATUS.md` in a shorter form.

## Not in scope

Other players, and the services that exist only for them (global chat, arena, base raids).
