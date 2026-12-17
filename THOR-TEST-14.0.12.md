# Thor test: COH Atlas Gameplay 14.0.12 (ARM64 client): Kings Row, the trip that failed, the second screen

14.0.12 answers your reports of 2026-12-16 on 14.0.11 and the second review of
that session, all in one release as you asked. It installs over 14.0.11
(version code 127 after 126). The game client, the guest scripts and the app
changed; the zone server did not.

## Your reports

- **"The first attempt said map not available."** My bug in 14.0.11. To make
  room for Kings Row the supergroup base's server was stopped. 14.0.11 kept
  counting a stopped server until its process had gone (right), and then
  refused the new start because of it (wrong). The base had gone 3.3 seconds
  later. The trip now waits those seconds and starts.
- **"Second attempt took forever"** (249 seconds on the game's clock). Kings
  Row had its own set of server files, made when first asked for: 64 s to
  copy them, 50 s to check the navigation data, then a server that spent
  57 s reading powers the shared set already has prepared. The warm spare
  could not help: it runs on the shared set. Kings Row now uses the shared
  set like every other zone, so the spare can take it.
- **"Second screen map did not show."** Since 14.0.9 the panel looked for
  the game's files one folder above where the game writes them. It never saw
  the map, and in 14.0.11 its "panel is showing" marker went to the wrong
  folder too, so the game did nothing for it. Both now use the game's
  folder. The bounds fix of 14.0.11 gets its first real test now.

## From the second review

- **Each arrival gets its own "where is the hero" question** after 30
  seconds. It could be put off for two minutes, which left Skyway City and
  Kings Row both loaded at the end of your session.
- **A zone started at login for another hero** than the one you enter with
  is stopped as soon as your hero is in (it stayed two minutes).
- **Supergroup base:** the game logged "Error evaluating expression" 6,996
  times in one visit, for the 55 rooms and 16 plots whose rule is the single
  word "x". They are answered as before (they can be bought) without the
  error.
- **Quit from the game's own menu:** the hero is read back from the database
  before the servers stop, and the result is in the export. The session
  still ends as "client exited"; Save / Finish remains the checked way out.

## What you should know before testing

- **Kings Row on the shared set has run nowhere yet.** CI has no shared
  zone set. The navigation data is Kings Row's own, checked file by file in
  the shared set (every one of its 8,396 inputs hashed). If that check
  fails, Kings Row starts the old way, slowly but as before. If the check
  passes but the zone server itself rejects the data when loading, enemies
  and pets will not find paths on that one visit; the app notes it and goes
  back to the old way from the next start.
- **The first trip to Kings Row after this update is not the fast one.** The
  check hashes about 500 MB once (about 50 s on your last run). The app does
  it ahead of time while a spare waits, if you stay in a zone for a minute
  or two first. Later trips read a receipt.
- **Not done:** Kings Row's old path is unchanged (it is the fallback), and
  a zone-set preparation still holds everything else while it runs.

## What CI showed, and what only the Thor can show

- **Everything builds**, the client's two changed patches included (build
  49963744917).
- **The tested paths still play**, each on the first try: two heroes with
  both switches (49977106384), mission, controller and screen (49983092026),
  a new hero, reopen, save and logout (49987623962).
- **The released file** matches the commit (54 guest files equal), carries
  the game's new "panel seen" line and the app's marker, signer unchanged.
- **Desktop tests** (all pass): a trip waits for a zone that takes a moment
  to go and starts once with its own request; one that never goes is killed
  and the trip ends with its own reason; each arrival gets its question;
  Kings Row goes to the shared set only with its data verified there, and
  back to its own after a refusal; the data check accepts the other zones'
  known files and nothing unknown; the read-back after a menu quit.

Not shown anywhere: Kings Row on the shared set; a trip that waits for a
displaced zone (CI never has a third zone); the second screen; the login
zone stop; the base without its errors; a quit from the game's menu.

## Steps (update in place: no uninstall; nothing to import)

1. Install 14.0.12 over 14.0.11.
2. **Setup** tab: **Set up / update runtime**, wait for **Runtime ready**.
3. **Controller** tab: **Second-screen companion** ticked, as you had it.
4. **Options** tab: tap **Restore recommended options**. The options then are:

   Game login (above the lists; **Restore recommended options** does not touch it):
   - Login name and password: empty (COHLOCAL / offline) until you save one
   - Quick login: as you left it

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

   Under "Client and renderer": as you have it (1280 × 720).

5. **Play**, enter with Prima in Skyway City. Second screen, **Map**: does
   the map appear, with your marker? **Powers**: tap one. How long until it
   fires?
6. Stay two minutes, then go into the supergroup base and back out, and
   within 20 seconds of being back ask for **Kings Row** (what failed last
   time). Does it start on the first ask? How long until you stand there?
7. In Kings Row: do enemies walk and chase (their navigation data loaded)?
   Fight something.
8. Go back to Skyway City, wait a minute, and go to Kings Row once more.
   How long this time?
9. In the base: open the room list. Any error pop-ups?
10. End one session with the game's own **Quit**, and one with **Save
    character / log out** and **Finish**, and export both.

## Still open

- The app closing on 2026-12-14 and 2026-12-15 ("low memory"): not explained;
  it did not happen on 14.0.11.
- 14.0.6 ring arranger, 14.0.8 asset checklist, 14.0.9 accolades at level 3:
  not reported on yet.
- The left stick still types W, A, S and D into an open chat line.

## Report

The export, and what you saw at steps 5 to 10. Lines I will read:
`kings_row_tree` (route `zones` or `kings_row`, and why), `kings_row_beacons`,
`zone_start_waited_for_room`, `ARMPORT_COMPANION_WANTED_V1`,
`ARMPORT_COMPANION_MAP_V1`, `ARMPORT_COMPANION_COMMAND_V1`, `client_quit_save`,
`zone_stop_requested`, `zone_stopped`.

CI at `53ff686a3`: build 49963744917; switches 49977106384; mission and
controller 49983092026; runtime 49987623962; APK 49992715109 (94,155,352
bytes, sha256
`8581f2811862720f63f18089b944aa3939b037268ba2e247526bbf70291d4feb`, signer
unchanged; downloaded and hashed).
