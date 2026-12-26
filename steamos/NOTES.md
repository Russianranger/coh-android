# SteamOS: how the test package works

For whoever works on this next. Branch `steamos`, started 2026-12-25 from `main`
(4e9bc5214, release 14.0.21). **Everything new is in `steamos/`** and one workflow
file; nothing of the Thor's build, patches or guest scripts is changed, so `main`
can be merged in at any time.

## The parts

| Part | Where it comes from |
|---|---|
| PC client | `upstream/` + `armport/patches` (152) + `steamos/patches` (4), built by `build_client.sh` with the pinned llvm-mingw 20250910. The built files are in `client/`. |
| DbServer, zone server, database driver, schema, Cg programs, client bins, the headless player | out of the released APK 14.0.21 (`game-package-trusted`, `dbserver-schema`, `psqlodbc_x86.msi`, `armport-client.zip`). DbServer is `startup-dbserver.exe`, the one that asks for maps by file, with **one number changed** by `setup.py` (below, *Bases*). |
| `libc++.dll`, `libunwind.dll` | llvm-mingw's own (LLVM, Apache-2.0 with exceptions) |
| Game data | the four public packs `coh-assets-v1.0.0`, unchanged |
| Path maps | the three public packs `coh-navigation-maps-v1.2.0`, unchanged; they stay packed |
| Door list | `server/doors.db.xz`, made here with `tests/tour.py` |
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
- `0004`: for a hand-held that runs its own servers.
  - *Sleep.* Wine's performance counter is `CLOCK_BOOTTIME`: it goes on while the Deck
    sleeps. After more than a minute asleep the first look found a server that had been
    silent for too long, and the game went to its login screen. Time in which the game
    itself did not run no longer counts (`COH_SLEEP_V1` in the log).
  - *A server that ended.* The launcher leaves a file named after the port in
    `run/ended` (`COH_ENDED_SERVERS`). The game looks there when its server has been
    silent for five seconds, and need not wait the stock 60 s.
  - *Login again.* Quick login runs once more after a hero has played, so a lost
    connection and "Quit to Login" lead to the hero list without a keyboard.

The build leaves no machine paths in the program: the same sources give the same
file, so CI can compare its own build with the one in `client/`.

The client starts with `-nopopups`: heroes here have access level 9, and then every
flaw in the game's data opens a Windows dialog in the middle of a loading screen.

## A session (`coh/session.py`)

Database, then DbServer, then one zone server loaded ahead, then the client; the other
way round at the end, after no hero is left in the servers' memory
(`-dbquery -getstatus 3 <id>` answers `invalid container request`).

- The servers' Wine folder has no screen (`Graphics=null`); no X server is started.
- Every program runs in its own session with its output in a file, so a closed
  terminal does not kill the database. SIGHUP, Ctrl+C and errors all save first.
- On a stop the client gets WM_CLOSE. It then tells the server and the save is
  immediate; a killed client keeps its hero in the zone for about 100 s.
- Leftovers of a killed launcher are stopped at the next start.
- PostgreSQL's socket sits in `run/` (0700) without a password; the game's role has
  a random one over 127.0.0.1.

## Zones and missions (`coh/zones.py`)

DbServer runs with `COH_WINE_DB_MANUAL_ATLAS`, `_EXTERNAL_MAPS`, `_EXTERNAL_MAPS_DIR`
and `_IDLE_WAIT_MS=15` (`patches/external-maps`). For each map it needs it writes
`run/maps/map-<id>-<cookie>.json`; the launcher starts a server for it. The same for a
zone, a mission (`maps/missions/...` with its info) and a supergroup's base
(`Base(supergroupid=N,userid=0)`). Arenas and personal bases are refused:
`MapServer -dbquery -delink N` gives the map back and the hero stays where it is.

- **One server is always loaded ahead** (`ARMPORT_SPARE_FILE`, `patches/mapserver-zone-travel`):
  map 0 until the file says `ARMPORT_SPARE_ASSIGN_V1 map_id=N cookie=C`. With it a zone
  opens in 1 to 4.5 s and a mission in about 1 s here, without it in 6 to 9 s.
- `ARMPORT_DEFER_ZONE_LOADS=1`: path maps and ragdolls load behind the loading screen.
- At most three servers, the spare among them; the spare needs 3.5 GB of free memory, and
  below 1.2 GB only the hero's own maps stay. It is loaded 8 s after the hero has arrived. A
  zone left behind closes after 20 s, once DbServer says that the hero is not in it nor on
  the way.
- In a mission the zone outside stays open. An unfinished mission stays 15 minutes, because
  a defeated hero wakes up in the hospital and goes back. A finished one ends by itself.
- A zone server that dies is reported, and the zone opens again when the hero comes back.
  A map that dies while the hero is on the way into it would leave the game on its loading
  screen for ever; then the zone behind is closed too and the game is back at the hero list.
- Ports go round (7001 to 7099) so that `run/ended/<port>` stays true for a while.

`weeklyTF.cfg` must exist or DbServer stops at the first map (`weeklyTFcfg.c:120`); the
launcher writes the Thor app's text.

### Path maps (`coh/paths.py`)

Villains, pets and citizens need a graph for each map: 66 zones and 2,520 missions, 7.3 GB
unpacked. They stay in the packs in `downloads/`; setup writes an index
(`game/paths.json`) and the launcher takes out the one for a map before its server opens.

### The door list

DbServer knows the doors of a zone only after that zone has run. A mission is then always put
into the present zone, and a saved one gets another door at login. **The Thor app has this
too.** The package brings the mission doors and contacts of all zones (6,267 of 24,795 doors)
and writes them to `server/db/Doors.db` at every start; DbServer adds the rest as zones run.

`COH_HOME=~/coh-steamos python3 steamos/tests/tour.py zones` visits all zones with the headless
player and writes a new list.

### Bases, and a flaw in the servers under Wine

**`netio_send.c` cannot take a partial send** ("TCP sent a partial packet! The packet code can't
deal with this yet"). Windows takes a packet whole or not at all; Linux takes what fits. The code
then sends the whole packet again, so the other side reads garbage from there on, sees a
"disconnect" and closes. DbServer gives zones 1 MB of buffer, other maps 64 KB (`dbinit.c`,
`registerDbClient`); a base is sent the door list like a zone and reads nothing for 0.2 s after
its "ready". With the full list about half of all bases closed at once. `setup.py` changes that
one number in DbServer (64 KB to 1 MB). The right place is the source: send only the rest of the
packet, or at least the large buffer for bases. **The Thor app can meet this as well**, the more
zones its DbServer has seen.

A base also asks "prgbcnmasterv01", a computer Cryptic had, for a path map, and the name lookup
stops its server for 25 s. `-beaconusemasterserver 127.0.0.1` makes that fail at once.

## The folders

`game/client/data` and `game/server/data` are two trees built from the packs in
place (`coh/unpack.py`). Files both need are one file with two hard links, read-only.
Names are matched without regard to case, first layer wins. The servers also need every
`.geo` file of the client (406 of them are nowhere else), or walls are missing in the
collision. `saves/` holds the database and its key and is never touched by an update.

## The report

Frame rate for each place on its own, how long each place took to open, load, what went
wrong. The first ten seconds in a place do not count, nor does sleep.

## What was tested, 2026-12-25 and 26

On a cloud PC (two Xeon cores, no graphics chip, software drawing at 2 to 8 fps), inside a
current Arch Linux userland (glibc 2.44, Python 3.14, PipeWire), as an ordinary user.

With the headless player: all 66 zones open, the hero arrives, every path map loads (median
7.7 s, at most 11.5 s without a server loaded ahead); 40 different mission maps entered and left
(median 6.2 s); the last zone is there again after a restart.

With the real client:

- the tram from Atlas Park to Kings Row; a mission in Pocket D taken in Atlas Park;
- the first story contact (Matthew Habashy): two tasks of his arc, clue and experience;
- missions through their door, defeat, hospital, back into the same mission, finished, reward,
  out with the Exit button;
- quit inside a mission: the next start is in the zone, the mission is still there;
- a new hero in the Galaxy City tutorial, a new villain in Mercy Island;
- a supergroup base, entered again and again with a fresh server each time;
- nine zones one after the other in one session: the game stays at 1.9 GB, a zone server at 1.8;
- a killed zone server: back at the hero list after 7 s, the zone opens again;
- sleep, by freezing every process for 65 s to 20 minutes, also with the game awake a second
  before its servers: the game goes on;
- a power cut in the middle of a session (the test computer was restarted): the database repairs
  itself, all heroes are there, in the right zone;
- "Quit to Login Screen" (straight to the hero list), "Quit to Character Select", "Quit to
  Desktop", Ctrl+C from a loading screen, a closed terminal, a killed launcher, two starts at once;
- no network at all, with all effects, in a window of 800x600; music and sound through PipeWire.

Installation from nothing: 5 min 10 s, a gigabyte of downloads among it. Update of test 1: 3 min
56 s, heroes kept.

An earlier measurement of the same client with drawing switched off gave 160-170 fps in
the Atlas plaza with the Thor's graphics profile: about 1,900 draws and 90,000 triangles a
frame, 134 % of a core. That core scores 3,798 in 7-Zip's single-thread test.

Not tested: a real Deck or any graphics chip, Gaming Mode, a real sleep, controllers, long
sessions, task forces and trials, seamless Praetorian zone borders.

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
- The headless player crashes on the way into a base and on the way out of one mission map
  (`.../captain_nolan/old_apartments.txt`). The real client does neither.
- When a window opens for the first time, the whole HUD was black in one screenshot, one frame
  long. Not looked into; watch for a flash on a real screen.

## Next

1. The Deck's report: frame rate zone by zone, load, heat.
2. What the released servers can already do and the package does not switch on: the auction
   house (`COH_WINE_DB_LOCAL_MARKET`), solo task forces, teammates, unlocked content
   (`android/guest/local_character_server.py` has the names).
3. A Steam Input layout for the binds in `armport/app/consoleport-default-keybinds.txt`.
4. A launcher with a window, and Gaming Mode.
