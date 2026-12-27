# City of Heroes on the AYN Thor

A single-player City of Heroes that runs entirely on one Android handheld, the AYN Thor.
The game client, the game's own database server and zone servers, and a PostgreSQL
database all run on the device. There are no other players and no game server to connect to.

**Current version: COH Atlas Gameplay 14.0.21** (version code 136, 2026-12-25), on the
[latest release](https://github.com/Russianranger/coh-android/releases/latest).

This is one person's project. It is built for, and has only been tested on, the AYN Thor.

## What it does today

- A hero is created in the game's own creator, played, saved and reopened. One install
  holds several heroes.
- Any of the 66 static zones can be started, and the game's own doors, tunnels and
  monorail move a hero between them. Atlas Park and Mercy Island are the zones played
  most on the device.
- Door missions, a supergroup base of your own, a local auction house with NPC traders,
  solo task forces, recruited teammates and the Primalist archetype are options, most of
  them still marked as tests.
- A controller layout, a second screen with the hero's powers, and reports that can be
  exported after every session.

What is measured, what is not, and what is left: [ROADMAP.md](ROADMAP.md).

## Install

1. Download `COH-Atlas-Gameplay-14.0.21.apk` from the
   [latest release](https://github.com/Russianranger/coh-android/releases/latest) and
   install it.
2. Download the four ZIP files of the asset pack (Base, Reference, Zones and Audio, 4.8 GB)
   from [`coh-assets-v1.0.0`](https://github.com/Russianranger/coh-android/releases/tag/coh-assets-v1.0.0).
   In the app, on the **Setup** tab, press **Import asset or map pack part** for each of
   them. Keep the files: a reinstall needs them again.
3. Optional: import the three parts of the navigation map pack (3.3 GB) from
   [`coh-navigation-maps-v1.2.0`](https://github.com/Russianranger/coh-android/releases/tag/coh-navigation-maps-v1.2.0)
   with the same button. With it, pets and NPCs can walk to a target in 64 zones and
   2,520 mission maps.
4. Press **Set up / update runtime** on the same tab. The first time it downloads about
   640 MB.
5. On the **Play** tab, press **Play**, sign in as COHLOCAL (the game stays offline) and
   create a hero. The first start after an install or an update takes longer than later
   ones.

A newer version installs over the one before it and keeps the saved heroes and the
imported packs. Uninstalling the app deletes every saved hero; there is no backup a
player can make yet.

Each release has a test sheet under [docs/thor-tests/](docs/thor-tests/) that says what
changed and what to try.

## How it works

| Layer | What runs there |
|---|---|
| Android app (`android/interactive`, Java) | Menu, options, input, the second screen, reports; it starts and supervises everything below |
| Guest (`android/guest`, `armport/app`, Python) | A Debian ARM64 userland under PRoot: PostgreSQL, and the scripts that start, watch and stop the servers and the client |
| Servers (x86 Windows programs) | The game's DbServer and one MapServer per zone, run by Wine with FEX |
| Client (ARM64 Windows program) | The game client, built in CI from the source under `upstream/` with the patches in `armport/patches` |

The game source under `upstream/` is never edited. Every change to it is a patch or an
overlay: `armport/patches` for the ARM64 client (edited with `armport/scripts/patchwork.py`),
and `patches/` and `database/` for the x86 programs.

## Repository layout

| Path | Contents |
|---|---|
| `upstream/` | The imported game source and its data text, unchanged |
| `armport/` | Client patches, build and test scripts, the APK builder, the unit tests |
| `android/` | The app's Java sources and the guest scripts |
| `patches/`, `database/` | Patches and overlays for the x86 programs (the servers, the earlier x86 client); the PostgreSQL backend |
| `tools/` | Build helpers and the app's large test suite (`tools/android/interactive`) |
| `assets/` | Manifests and receipts of the game data the build uses |
| `docs/` | Design notes, evidence, the test sheets, older documents (`docs/history`) |
| `archive/` | The 180 workflow files of two earlier development tracks, kept but inactive |
| `native-android/` | A native client experiment, frozen since 2026-10-21 |
| `integrations/` | Reference material for the ConsolePort-style controller layout |

## How a release is built

Everything is built by GitHub Actions; nothing is built on a PC. One chain of workflows
under `.github/workflows` makes a release:

1. `armport-build.yml` builds the client and the zone server and runs each of them.
2. `armport-app-runtime.yml` runs the app's guest with the real servers and the real
   client, four times with different options: the single-player features, a mission, the
   runtime the APK ships, and a switch between two heroes.
3. `armport-thor-apk.yml` builds the APK, first as a dry run, then signed and published.

`armport-external-maps-dbserver.yml` builds the DbServer, `armport-pinned-inputs.yml`
copies build inputs into a release, `armport-zone-beacons.yml` makes the navigation map
pack, and `armport-release-cleanup.yml` and `armport-branch-cleanup.yml` remove old
releases and old branches from reviewed lists (each is a dry run unless told otherwise).
The other five `armport-*` workflows are single-purpose tools that last ran in October
and November 2026. This branch (`odin3`) adds three: `armport-odin3-gpu.yml` builds the
driver package for the Adreno 8xx, `armport-odin3-android.yml` runs the app's Java on an
Android 15 emulator, and `armport-odin3-test-release.yml` stores a test APK as a
pre-release that is never the latest release.

### Releases that must not be deleted

The build takes files from these releases, most of them by file id:

| Release | Why |
|---|---|
| `coh-atlas-gameplay-v0.13.36` | Every APK is built on top of this version's APK |
| `pipeline-inputs-v1` | The pinned build inputs (`armport/ci-inputs/pins.json`), the signing key among them |
| "Reviewed reference assets" (a draft) | The build restores its game data from it |
| `coh-assets-v1.0.0`, `coh-navigation-maps-v1.2.0` | The packs the app imports |

One release is not read by the build: `odin3-test-apk-2026-12-26`, a pre-release that holds
the Odin 3 test APK (docs/odin3_compatibility_handoff.md).

The build also takes its Wine runtime from two releases of another repository,
`Russianranger/lsb-android`: `runtime-fex-v3` and `runtime-probe-v1`
(`android/runtime-lock.json`).

## Tests

```
python3 -m unittest discover -s armport/tests -p 'test_*.py'
python3 -m unittest discover -s tools/android -p 'test_*.py'
python3 -m pytest -q tools/android/interactive
```

The first two pass. The third is the app's large suite; it has known failures that are
being sorted out (see [ROADMAP.md](ROADMAP.md)).

## Documents

- [STATUS.md](STATUS.md): the state of the work, with the evidence for each statement.
- [HANDOFF-X86.md](HANDOFF-X86.md): the engineering log, one section per release.
- [ROADMAP.md](ROADMAP.md): the goals, where each stands, what is left.
- [docs/thor-tests/](docs/thor-tests/): the test sheet of every release.
- [docs/history/](docs/history/): this file and the roadmap as they stood in October 2026.
- [docs/odin3_compatibility_handoff.md](docs/odin3_compatibility_handoff.md): research on running the
  app on the AYN Odin 3, and what this branch (`odin3`) has built and checked for it. Nothing has run
  on that device yet, and no release of the app was made from this branch; its test APK is the
  pre-release `odin3-test-apk-2026-12-26`.

## Source and provenance

The game source is the OuroDev-derived Issue 24 source import from
`Thunderspies/CityOfHeroes` at commit `0b75ade0c801735e10c5798f641948a45cc50488`,
with its companion data text under `upstream/i24`. See
[docs/SOURCE_PROVENANCE.md](docs/SOURCE_PROVENANCE.md), [source-target.json](source-target.json),
[upstream-lock.json](upstream-lock.json) and
[android/THIRD_PARTY_NOTICES.md](android/THIRD_PARTY_NOTICES.md).
