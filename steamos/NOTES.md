# SteamOS: how the test package works

For whoever works on this next. Branch `steamos`, started 2026-12-25 from `main`
(4e9bc5214, release 14.0.21). **Everything new is in `steamos/`** and one workflow
file; nothing of the Thor's build, patches or guest scripts is changed, so `main`
can be merged in at any time.

## The parts

| Part | Where it comes from |
|---|---|
| PC client | `upstream/` + `armport/patches` (152) + `steamos/patches` (3), built by `build_client.sh` with the pinned llvm-mingw 20250910. The built files are in `client/`. |
| DbServer, zone server, database driver, schema, Cg programs, client bins | out of the released APK 14.0.21 (`game-package-trusted`, `dbserver-schema`, `psqlodbc_x86.msi`, `armport-client.zip`) |
| `libc++.dll`, `libunwind.dll` | llvm-mingw's own (LLVM, Apache-2.0 with exceptions) |
| Game data | the four public packs `coh-assets-v1.0.0`, unchanged |
| Wine | 11.0, 64-bit only (`wine-11.0-amd64-wow64`, Kron4ek); runs the 32-bit servers without 32-bit system libraries |
| PostgreSQL | 18.7 from npm (`@embedded-postgres/linux-x64`); brings its own libraries |

`pins.json` pins every download by size and SHA-256. `files.json` pins what
`install.sh` fetches from this branch; **run `make_manifest.py` after any change**
(a test fails otherwise).

## The client patches

- `0001`: 64-bit x86 takes the road of the ARM64 client: the same switches (HUD
  state, frame cap, fixed screen size, quick login), the same stand-ins for PhysX,
  Cg and nvDXT. Mostly `#if` lines, 28 files. ARM64 and i686 compile as before.
- `0002`: zlib from GitHub instead of googlesource.com; no CubeMapGen (the Release
  client never used it). Every source comes from GitHub now.
- `0003`: `COH_FRAME_TIMES_V1` lines (frame times per 5 s, zone or not, position)
  and a readable counter on screen.

The build leaves no machine paths in the program: the same sources give the same
file, so CI can compare its own build with the one in `client/`.

## A session (`coh/session.py`)

Database, then DbServer, then the zone server for map 1, then the client; the other
way round at the end, after no hero is left in the servers' memory
(`-dbquery -getstatus 3 <id>` answers `invalid container request`).

- The servers' Wine folder has no screen (`Graphics=null`); no X server is started.
- Every program runs in its own session with its output in a file, so a closed
  terminal does not kill the database. SIGHUP, Ctrl+C and errors all save first.
- On a stop the client gets WM_CLOSE. It then tells the server and the save is
  immediate; a killed client keeps its hero in the zone for about 100 s.
- Leftovers of a killed launcher are stopped at the next start.
- The zone server gets `ARMPORT_TRUSTED_BINS`, `_CREATION_SETS`, `_POWER_VENDOR`,
  `_LEVEL_COMMAND`, `_PHYSX_CACHE`, `-donotautogroup -notimeout` and the quick-start
  config, as in the app.
- PostgreSQL's socket sits in `run/` (0700) without a password; the game's role has
  a random one over 127.0.0.1.

## The folders

`game/client/data` and `game/server/data` are two trees built from the packs in
place (`coh/unpack.py`). Files both need are one file with two hard links, read-only.
Names are matched without regard to case, first layer wins. `saves/` holds the
database and its key and is never touched by an update.

## What was tested, 2026-12-25

On a cloud PC (two Xeon cores, no graphics chip, software drawing), inside a current
Arch Linux userland (glibc 2.44, Python 3.14, PipeWire), as an ordinary user:

- the whole installer from nothing, and again over an existing one;
- start, the ready-made hero, Atlas Park with citizens walking, quit, report;
- a hero made in the character creator, saved and listed at the next start;
- music and sound through PipeWire (recorded from a virtual speaker);
- a closed terminal, Ctrl+C, a killed launcher, a crashed zone server, two starts at once,
  a start right after a stop, Quit to Desktop from the game's menu;
- all effects on, full screen at 1280x800 and a window of 800x600;
- the tutorial, which has no map here: DbServer answers "No launchers are running" and the
  client returns to its login screen; the hero stays in the list.

Start times there: database 0-2 s, DbServer 19-22 s, Atlas Park 15-21 s (9.6 s by the
server's own clock), game to the hero list 21-24 s.

An earlier measurement of the same client with drawing switched off gave 160-170 fps in
the Atlas plaza with the Thor's graphics profile: about 1,900 draws and 90,000 triangles a
frame, 134 % of a core. That core scores 3,798 in 7-Zip's single-thread test.

Not tested: a real Deck or any graphics chip, Gaming Mode, sleep, controllers, the
tutorial and villain starts, any map but Atlas Park.

## Known traps

- PostgreSQL builds that use the system's `libxml2.so.2` do not start on current Arch:
  that library is `libxml2.so.16` there. The npm build carries its own.
- The zone server crashes at `READIES.INC` when `atlas-assets.zip` is missing from its
  data: that archive's names begin with `assets/`, not `data/`.
- Without `atlas-world-supplement` in the *server's* data the hero falls through a world
  without ground and sees only sky.
- `ARMPORT_SCREEN_FIXED` is for full screen only: a window's frame counts as another size and
  the game then complains about it.
- Port 6997 stays in TIME_WAIT for a minute after a stop; check for a listener, not for
  a free bind.

## Next

1. The Deck's report: frame rate, load, heat.
2. The app's own supervisor (`android/guest/local_character_server.py`,
   `character_zoning.py`) on x86-64, for zones, missions and the auction house. It checks
   for ARM64 programs, uses the Turnip profile and pins file hashes in about a dozen files.
3. A Steam Input layout for the binds in `armport/app/consoleport-default-keybinds.txt`.
4. A launcher with a window, and Gaming Mode.
