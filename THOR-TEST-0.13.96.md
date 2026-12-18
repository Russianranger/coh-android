# Thor test: COH Atlas Gameplay 0.13.96 (ARM64 client): navigation data for mission maps

0.13.96 answers your report of 2026-11-30: "The mission maps are missing beacon
data". Your export showed it exactly: Operative Kuzmin's mission loaded in about
five seconds and ran, and its server said "Beacon file not loaded", so nothing
in it could find a path.

## What changed

- **Mission maps have navigation data.** The game data holds 2,536 mission
  maps. This release covers the 2,260 smaller ones: the indoor
  maps (offices, caves, sewers, warehouses, labs, bases of the enemy groups,
  the story arcs' interiors) and the smaller outdoor ones. **2,246 of
  them have navigation data.** 14 do not and start as before, without pathing:
  - 13 use a room piece that the game data itself does not contain, and the
    generator will not make navigation over a map with a hole in it: eight
    Rikti cave layouts (`smoothcaves-rikti` 30: 02; 45: 02, 03, 04, 07; 60:
    01, 02, 03), the Rikti task force map `apocalypse`, `mansion_lobby_01`,
    Croatoa's `witchlair`, `freak_olympic_awards` and the trial map `iom_baf`;
  - 1 (`tunnels_hostage`, Praetoria) gave a different result when checked a
    second time, so it was left out.
- **The other 276 mission maps are not in this release.** They are the big
  ones: outdoor missions (134), large story-arc maps (115), safeguard and
  mayhem missions (19) and trial maps (8). Most are the size of a zone or of
  a large piece of one. They start as before, without pathing. See "Your decision" at the end.
- **It comes as a new part of the navigation map pack** (version 1.1.0):
  one file, `COH-Navigation-Maps-1.1.0-Part-2.zip` (757 MB), imported once with the same
  button as the zone maps. The zone part you imported for 0.13.66 is unchanged
  and stays in use; you do not import it again.
- When a mission starts, the app checks that the mission's map files in your
  game data are the ones the navigation data was made from, and only then puts
  the data in place. If anything differs, the mission starts as before, without
  pathing, and the report says why.
- **Supergroup bases have no navigation data.** A base is built from the
  database, not from a map file, so it needs a different approach.
- Everything from 0.13.95 (the Commands tab), 0.13.94 (your own login, quick
  login, deleting a hero, supergroup bases) and 0.13.93 is in it.

## What CI showed, and what only the Thor can show

Shown on the CI machine (it plays the app's part with a script; the Android
app itself does not run there):

- **Every one of the 2,246 maps was made and checked on its own** (run
  46572957322, eight jobs, 2.3 to 4.4 hours each): the game's own server code
  built the navigation data for the map, then a second, fresh server process
  loaded the map, compared its collision checksum with the data, read the
  data back and found routes through it. 9.77 million navigation points in
  all; the smallest map has 62, the largest 232,287.
- **A mission taken by the waiting spare server, as on your Thor** (run
  46632492341): an office mission; the spare had been loaded for 51 seconds;
  the data for that map was installed at that moment (0.02 s), the server
  printed "loading beacons.. done", the mission was ready 2.3 s after the
  request and the hero stood in it 4.3 s after. He left again and the save
  was verified.
- **A mission on a freshly started server** (run 46637811301): another
  office layout, the same result; server start to ready 72 s.
- **The usual check**: a new hero, reopen, save and logout (run 46626425394).
- **The app's handling of the new part**, in tests on a desktop machine with
  the app's own pack code: with pack 1.0.0 imported, 1.1.0 asks only for
  Part-2; the zones keep their navigation in the meantime; importing Part-2
  completes the pack.
- The published APK and pack were downloaded and checked: the APK's
  game-side files are the files of this commit, and the pack description
  inside the APK is the published one.

Not shown in CI:

- **What enemies and pets do with the data.** CI checks that the mission's
  server loaded it; nobody fights there. Zones use the same mechanism, and
  there you saw pets move from 0.13.67 on.
- **A hero inside any map but an office.** CI's test mission is always one
  of the office layouts (three different ones over three runs). The other
  maps were each loaded and checked by the generator, not entered by a hero.
- **Operative Kuzmin's map in play.** Its data is in the pack (879
  navigation points), but CI has no Mercy Island to enter it from.
- **Importing a 757 MB part on Android**, and the status lines in steps 3
  and 4: desktop tests only.

Two CI runs failed while I was building this, before the runs above: one
ended at the logout with no save confirmed (46560073691; before any
mission, not seen again in the five runs since, cause unknown), and one
showed a mistake of mine (the mission code needed a file that CI's game
side does not have; fixed, 46564264423). The first 0.13.96 build stopped
once because a download of a build library failed; its repeat passed.

Only the Thor can show:

- that the import works and the lines read as written;
- that a mission's enemies and your pets now find their way;
- whether a mission still opens in about five seconds with the data
  installed at that moment.

## Steps (update in place: no uninstall; assets and the zone navigation part stay imported)

1. Install 0.13.96 over the installed version.
2. Download `COH-Navigation-Maps-1.1.0-Part-2.zip` from the release **coh-navigation-maps-v1.1.0**
   (757 MB). You do not need Part-1.
3. **Setup** tab: tap **Set up / update runtime**, wait for **Runtime ready**.
   The navigation line then reads: "Navigation maps 1.1.0 · imported parts
   are in use; still to import: COH-Navigation-Maps-1.1.0-Part-2.zip".
4. **Setup** tab: **Import asset or map pack part**, choose the file. Expected:
   "Navigation maps 1.1.0 verified".
5. **Options** tab: tap **Restore recommended options**. The options then are:

   Game login (new, above the lists; **Restore recommended options** does
   not touch it):
   - Login name and password: empty (COHLOCAL / offline) until you save one
   - Quick login: unticked until you tick it

   Checked - Recommended (19):
   - Use performance graphics
   - Fast mode (PRoot seccomp, experimental)
   - Share server data between zones (faster zone preparation)
   - Skip server-only folders in the client's file scan (faster client start)
   - Reuse the client's saved file list while the data is unchanged (faster client start)
   - Game audio (sound and music through Android)
   - Game's own zone travel (doors, tunnels, monorail; any zone)
   - Start my saved zone while the game starts (Reopen)
   - Keep a spare zone server loaded for travel (needs Fast server)
   - Fast server (untick for the 0.13.36 server)
   - Raise the frame cap to 60 FPS in the world
   - Lighter system-call monitor (untick for the 0.13.36 one)
   - Do not monitor ordinary socket traffic (needs Lighter system-call monitor)
   - Find files in any letter case in one step (needs Lighter system-call monitor)
   - Load zone server animations when first used (faster zone start)
   - Remember folder locations in the Wine server (faster file opening)
   - Reuse prepared collision meshes (faster zone start, needs Fast server)
   - Faster number emulation in zone servers (64-bit x87; faster zone start and travel)
   - Finish zone loading while the game loads the zone (needs Fast server)

   Your choice - Optional (1):
   - Keep the zone you just left loaded (about 1.2 GB more memory; needs the spare zone server)

   Unchecked - Test (4), each ticked only for the launch that names it:
   - Start mission maps (test; needs the game's own zone travel and the imported zone assets)
   - Unlock all content (test; store, veteran and pack rewards, locked power sets and archetypes; needs Fast server)
   - Primalist archetype (test; adds its name to the saved game once and stays on; older app versions will not open that saved game; needs Fast server)
   - Supergroup bases (test; create a supergroup and enter its base from the Commands tab; needs the game's own zone travel and the imported zone assets)

   Unchecked - Experimental (5):
   - Start King's Row in the background (zoning)
   - Lower the waiting zone server's priority (zoning, experimental)
   - Shared server memory (experiment: zone servers share game data)
   - Draw on the game's own thread (frame rate experiment)
   - Keep prepared zone object files (experimental, ARM64 client; faster zone loading)

6. **Launch A: a mission with navigation.** Options: tick **Start mission
   maps**. **Play**, enter with Ralakar, go into a mission (Operative Kuzmin's,
   or any door mission you have).
   - Expected: enemies walk and run toward you around corners and furniture
     instead of standing still or sliding straight at you; a pet follows you
     through doors.
   - Stay a few minutes, fight a group or two, then leave by the mission door.
     (**Exit base** on the Commands tab runs the same server command as
     leaving a mission, but I have only tested it from a base.)
   - **Save character / log out**, **Finish**, export.
7. **Launch B (if you have time): a second kind of map.** A cave, sewer or
   warehouse mission from a different contact, the same way. Export.
8. **Options** tab: **Restore recommended options** when done.

If the app closes to the Android home screen at any time: open it again,
**Setup** tab: **Recover interrupted reports**, **Play** tab: **Reports /
export**, export what was recovered.

## Still open

- **276 large mission maps** have no navigation data yet (see "Your
  decision").
- **14 smaller maps** have none (listed under "What changed"). For the 13
  with a missing room piece, the game's server starts the map with that
  piece left out; I can make the generator do the same and say so in the
  report. Not done yet.
- **Supergroup bases**: no navigation data (see above).
- **The Commands tab, your own login, quick login, deleting a hero**: as in the
  0.13.95 sheet; I have no Thor report on them yet.
- **The logout crash guard** from 0.13.95: still not seen at work.
- **Android closing the app at the character list** (0.13.85 once, 0.13.89
  once). Not prevented. It loses no saved data; starting again works.
- Not supported: two heroes in one launch (save, **Finish**, then **Play**
  again).

## Report

The exports and what you saw. Fields I will read:

- Each mission: `character_zoning.stock_travel.mission_maps.starts[]`:
  `navigation.status` (`installed_verified_graph`, `reused_verified_graph`,
  `no_graph_for_this_map`, `part_not_imported`, `not_installed` with its
  `error`), `navigation.combat_beacons`, and `beacons` (`loaded` or
  `not_loaded`: what the mission's server said).
- The mission server's console (`character-zoning-generation-*-console-tail.txt`):
  "loading beacons.. done" in place of "Beacon file not loaded for map".
- The pack: `navigation_map_pack` in the app report (`complete`,
  `missing_parts`, `partial`).
- Any launch: `operation.log` (`guest_memory_sample`), `lifecycle`
  (`trim_memory`), `android_process_exit_history`.

Details: `HANDOFF-X86.md`, section "0.13.96 (111)".

## Your decision: the 276 large maps

They can be done the same way. What it costs, estimated from the largest
maps of this run (20 to 49 MB of data and 12 to 58 minutes each):

- about **30 hours of CI** in one run (eight jobs at once, nothing else can
  run beside it, so no fixes or new builds during that time);
- about **4 to 7 GB more to download and keep on the Thor**, as three or
  four more parts. The zone part is 1.4 GB and this release's part 0.76 GB.

Options: all 276; only some groups (outdoor missions 134, large story-arc
maps 115, safeguard and mayhem 19, trial maps 8); or none for now. Tell me
which and I will start it.

CI at `78adbcbcb`: pilot 46552840398 (40 maps); generation 46572957322
(2,260 attempted, 2,246 passed, 14 failed, 0 not attempted); pack
46608790487 (1.1.0: Part-1 1,440,498,946 bytes, the zones, same objects as
1.0.0; Part-2 794,031,993 bytes, sha256
`91c65729844706477480cb71c6555730d06927e7789c57e23f022ccbbe839e4b`); build
46610149192 (second attempt); runtime 46626425394; mission with the spare
46632492341; mission 46637811301; APK 46643850043 (93,987,416 bytes, sha256
`a70431d985b6472a1fa7714cec2851221b6756cd213268584b1a80aaae9d67cc`, signer
unchanged; downloaded and hashed; 54 guest files equal the commit). Earlier
probes: 46560073691 (failed at logout), 46564264423 (failed: my mistake,
fixed), 46568415300 (passed with the pilot pack). The base probe and the
account probe were not run for this version.
