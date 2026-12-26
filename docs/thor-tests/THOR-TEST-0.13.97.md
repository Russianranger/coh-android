# Thor test: COH Atlas Gameplay 0.13.97 (ARM64 client): navigation data for the large mission maps

0.13.97 answers "Start the large maps now" (2026-12-01). If you have not
tested 0.13.96 yet, skip it: this version holds everything in it.

## What changed

- **The large mission maps have navigation data: 274 of the 276.** These are
  the outdoor missions, the large story-arc maps, the safeguard and mayhem
  missions and the trial maps. With the 2,246 smaller maps of 0.13.96 that is
  **2,520 of the game's 2,536 mission maps**.
- **16 maps have none** and start as before, without pathing:
  - 15 use a piece that the game data itself does not contain, and the
    generator will not make navigation over a map with a hole in it. New in
    this run: the mayhem missions of Peregrine Island and Talos Island (a pier
    piece). From 0.13.96: eight Rikti cave layouts (`smoothcaves-rikti` 30:
    02; 45: 02, 03, 04, 07; 60: 01, 02, 03), the Rikti task force map
    `apocalypse`, `mansion_lobby_01`, Croatoa's `witchlair`,
    `freak_olympic_awards` and the trial map `iom_baf`;
  - 1 (`tunnels_hostage`, Praetoria) gave a different result when checked a
    second time.
- **It comes as one more part of the navigation map pack** (version 1.2.0):
  `COH-Navigation-Maps-1.2.0-Part-3.zip`, 978 MB. Parts 1 and 2 hold the same
  files as before: the zone part stays imported, and so does Part-2 if you
  imported it for 0.13.96. If you did not, you need Part-2 (757 MB) as well.
  The app names the files it still needs.
- It cost much less than I told you: about 10 hours of CI, not 30, and 1 GB
  to download, not 4 to 7. My estimate came from the largest of the smaller
  maps and was wrong for the set as a whole.
- Nothing else in the app changed since 0.13.96.
- **Supergroup bases have no navigation data** (a base is built from the
  database, not from a map file).

## What CI showed, and what only the Thor can show

Shown on the CI machine (it plays the app's part with a script; the Android
app itself does not run there):

- **Each of the 274 maps was made and checked on its own** (run 46694687415,
  64 jobs of four or five maps, a quarter of an hour to 3.8 hours each): the game's own
  server code built the navigation data, then a second, fresh server process
  loaded the map, compared its collision checksum with the data, read the
  data back and found routes. 10.7 million navigation points; the smallest
  map has 82, the largest 548,029 (118 MB of data, 2.2 hours to make).
- **A mission taken by the waiting spare server, with pack 1.2.0** (run
  46825166709): an office mission. The game side asked the new part first,
  then found the map in Part-2; its data was installed in 0.15 s, the server
  printed "loading beacons.. done", the mission was ready 2.5 s after the
  request and the hero stood in it 7.4 s after. He left again and the save
  was verified.
- **A mission on a freshly started server** (run 46829641623): another
  office layout, the same result; server start to ready 77 s.
- **The usual check**: a new hero, reopen, save and logout (run 46820233697).
- **The game side's handling of the new part**, in tests on a desktop
  machine: while Part-3 is missing, maps of Part-2 keep their data and a map
  of Part-3 reports "part not imported"; with it imported, a large map's
  data is found and installed.
- The published APK and pack were downloaded and checked: every file of pack
  1.1.0 is in 1.2.0 unchanged, the APK's game-side files are the files of
  this commit, and the pack description inside the APK is the published one.
  That the app asks only for the new part rests on this and on the test of
  0.13.96 (the app recognizes an imported file by its content); it was not
  run again with this pack.

Not shown in CI:

- **A hero inside any large map.** CI's test mission is always an office
  (a map of Part-2). The large maps were each loaded and checked by the
  generator, not entered by a hero. So whether the app finds and installs a
  Part-3 map at a mission start is shown only by the desktop tests.
- **What enemies and pets do with the data.** CI checks that the mission's
  server loaded it; nobody fights there.
- **Memory and loading time with a large mission map.** A mission on one of
  these maps needs a server about as big as a zone's, beside the zone you
  came from. I have no measurement of that on the Thor; you reported in
  0.13.82 that a third zone server comes close to the device's limit. Watch
  whether the app stays up when you enter one.
- **Importing the parts on Android** and the status lines in steps 3 and 4.

One job of the generation run failed before making anything: its download
of the zone data arrived damaged. Its re-run passed, four of four maps.
GitHub then listed duplicate, never-started records for that job, and the
pack build would have left those four maps out; I changed it to count a job
that passed whatever else is listed for it. The published pack has all 274.

Only the Thor can show:

- that the import works and the lines read as written;
- that enemies and pets find their way in an indoor mission and in an
  outdoor one;
- how a large mission map behaves in memory and how long it takes to open.

## Steps (update in place: no uninstall; what you imported stays imported)

1. Install 0.13.97 over the installed version.
2. Download from the release **coh-navigation-maps-v1.2.0**:
   - `COH-Navigation-Maps-1.2.0-Part-3.zip` (978 MB);
   - `COH-Navigation-Maps-1.2.0-Part-2.zip` (757 MB) only if you did not
     import Part-2 of pack 1.1.0.
   You do not need Part-1.
3. **Setup** tab: tap **Set up / update runtime**, wait for **Runtime ready**.
   The navigation line then reads: "Navigation maps 1.2.0 · imported parts
   are in use; still to import: " and the file name(s).
4. **Setup** tab: **Import asset or map pack part**, choose a file; repeat
   for the second file if you have two. Expected at the end: "Navigation
   maps 1.2.0 verified". You can delete the downloaded files afterwards.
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

6. **Launch A: an indoor mission.** Options: tick **Start mission maps**.
   **Play**, enter with Ralakar, go into a door mission (Operative Kuzmin's,
   or any you have).
   - Expected: enemies walk and run toward you around corners and furniture
     instead of standing still or sliding straight at you; a pet follows you
     through doors.
   - Stay a few minutes, fight a group or two, then leave by the mission door.
   - **Save character / log out**, **Finish**, export.
7. **Launch B: a mission on a large map**, if you have one: a mission that
   takes place outdoors behind its door, a mayhem or safeguard mission, or
   an outdoor story mission. Same steps. Please note how long the mission
   takes to open and whether the app stays up. Export.
8. **Options** tab: **Restore recommended options** when done.

If the app closes to the Android home screen at any time: open it again,
**Setup** tab: **Recover interrupted reports**, **Play** tab: **Reports /
export**, export what was recovered.

## Still open

- **16 mission maps** have no navigation data (listed under "What changed").
  For the 15 with a missing piece, the game's server starts the map with
  that piece left out; the generator can be made to do the same and say so
  in the report. That needs its own generator build and a short run, and
  would be a small fourth part. Not started; tell me if you want it.
- **Supergroup bases**: no navigation data.
- **The Commands tab, your own login, quick login, deleting a hero, bases**:
  as in the 0.13.95 sheet; I have no Thor report on them yet.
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
  `error`), `navigation.series` (`b` for a large map), `navigation.combat_beacons`,
  and `beacons` (`loaded` or `not_loaded`: what the mission's server said).
- The mission server's console (`character-zoning-generation-*-console-tail.txt`):
  "loading beacons.. done" in place of "Beacon file not loaded for map".
- The pack: `navigation_map_pack` in the app report (`complete`,
  `missing_parts`, `partial`).
- Any launch: `operation.log` (`guest_memory_sample`), `lifecycle`
  (`trim_memory`), `android_process_exit_history`.

Details: `HANDOFF-X86.md`, section "0.13.97 (112)".

CI at `4ea9f94a6`: generation 46694687415 (276 attempted, 274 passed, 2
failed, 0 not attempted; batch 21 on its second attempt); pack 46808367434
(1.2.0: Part-1 1,440,504,511 bytes and Part-2 794,037,558 bytes, the same
objects as 1.1.0; Part-3 1,025,772,390 bytes, sha256
`d172672ff6d4ee6462bfd7cbfa9ffdbbdeb6bf8b73b47e88a956538f64f7f32b`); build
46809519405; runtime 46820233697; mission with the spare 46825166709;
mission 46829641623; APK 46834768904 (93,991,512 bytes, sha256
`656bde7912d6c6876aec5237a010b83ad9487e2c801b91c6d95d6fcafedf77e7`, signer
unchanged; downloaded and hashed; 54 guest files equal the commit). The base
probe and the account probe were not run for this version.
