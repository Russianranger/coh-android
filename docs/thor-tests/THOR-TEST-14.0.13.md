# Thor test: COH Atlas Gameplay 14.0.13 (ARM64 client): 14.0.12 with its Kings Row fault fixed

**Skip 14.0.12.** A review found a fault in it before you tested, and 14.0.13
replaces it. It installs over 14.0.11 or 14.0.12 (version code 128). Only the
guest scripts changed since 14.0.12; the client, the app and the zone server
are 14.0.12's.

## What was wrong with 14.0.12

The step that checks Kings Row's navigation data failed with a Python error
the moment it was reached, on the new shared route and on the old one. A trip
to Kings Row would have failed, and with the spare zone server on, the app
runs that check ahead of time, so a session could have ended while you stood
in another zone. My mistake: one line that reused a function's name. My
tests replaced that step with a stand-in, so they passed.

## What 14.0.13 changes

- **The check works**, and the tests now run the real one on a small set of
  files: first use, later use from its receipt, a changed file, an unknown
  file, an interrupted check, in Kings Row's own set and in the shared one.
  They fail on 14.0.12's code.
- **A failure of that check can no longer end a session.** It is recorded and
  Kings Row starts the old way; the check ahead simply stops for the session.
- **A spare or a login zone asked to stop is followed until it has really
  gone**, also when the stop request itself fails or the zone was still
  starting. Nothing new starts beside it.
- **A Kings Row trip stops the idle zone first, then checks**, so both happen
  at once. The export now shows the time before the server started, and the
  ready time counted from the game's request.
- **Each Kings Row server gets its own verdict** on the navigation data (a
  second one's refusal was hidden by the first one's success).
- **Quit from the game's menu:** if the hero's rows are not complete yet,
  they are asked for again for up to 20 seconds.

Not done from the review: the wait for a stopping zone still holds other
work for its few seconds (it does watch for a cancel).

Everything 14.0.12 brought is in here; see `THOR-TEST-14.0.12.md` for those
explanations: the trip that waits for its slot, Kings Row on the shared zone
set, the second screen's folder, the base errors, the read-back after Quit.

## What you should know before testing

- **Kings Row on the shared set has still never run with the real game
  data.** It has run on a small test set only. If the check fails on the
  Thor, Kings Row starts the old slow way. If the check passes but the zone
  server rejects the data, enemies and pets will not path on that visit; the
  app notes it and uses the old way from the next start.
- **The first Kings Row check hashes about 500 MB once** (about 50 s). Stay
  in a zone a couple of minutes first and the app does it ahead of time.
- **Step 6 has no warm spare.** Coming straight out of the base, both server
  slots are in use, so Kings Row's server starts fresh. Step 8 is the case
  where a warm spare can take it. Expect step 8 to be the faster one.

## What CI showed, and what only the Thor can show

- **Everything builds**, and the build now runs the real Kings Row check
  among its tests (build 50004085959).
- **The tested paths still play**, each on the first try: two heroes with
  both switches (50019537277), mission, controller and screen (50027670299),
  a new hero, reopen, save and logout (50033916692).
- **The released file** matches the commit (54 guest files equal), signer
  unchanged. I took the scripts back out of the released file and ran the
  real-check tests on them: 17 pass. The faulty line is not in it.
- **Desktop tests** (all pass): the real check in both file sets; an
  unexpected error falls back and ends nothing; a spare that refuses to stop
  stays owned and no other starts; a login zone still starting is followed to
  its exit; the idle zone is stopped before the check; a second Kings Row
  server gets its own verdict; incomplete rows after Quit are asked for again.
- A new check over all the scripts for the kind of mistake 14.0.12 had finds
  it in 14.0.12 and nothing now.

Not shown anywhere: Kings Row on the shared set with real data; a trip with
a third zone; the second screen; the base without its errors; a quit from
the game's menu.

## Steps (update in place: no uninstall; nothing to import)

1. Install 14.0.13.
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

   **Then tick these again** (Restore recommended options unticks them, and
   the base and the comparison with 14.0.11 need them): **Start mission
   maps**, **Unlock all content**, **Primalist archetype**, **Supergroup
   bases**. Leave **Keep the zone you just left loaded** unticked.

5. **Play**, enter with Prima in Skyway City. Second screen, **Map**: does
   the map appear, with your marker? **Powers**: tap one. How long until it
   fires?
6. Stay at least two minutes (nothing should end the session). Then go into
   the supergroup base and back out, and within 20 seconds of being back ask
   for **Kings Row**. Does it start on the first ask? How long until you
   stand there?
7. In Kings Row: do enemies walk and chase? Does a pet follow? Fight
   something.
8. Go back to Skyway City, wait two minutes, and go to Kings Row once more.
   How long this time? Do enemies still move?
9. In the base: open the room list. Any error pop-ups?
10. In Kings Row: **Save character / log out**, **Finish**, then **Play**
    again and enter with the same hero (a start inside Kings Row).
11. End one session with the game's own **Quit**. Export every session.

## Still open

- The app closing on 2026-12-14 and 2026-12-15 ("low memory"): not explained;
  it did not happen on 14.0.11.
- 14.0.6 ring arranger, 14.0.8 asset checklist, 14.0.9 accolades at level 3:
  not reported on yet.
- The left stick still types W, A, S and D into an open chat line.

## Report

The exports, and what you saw at steps 5 to 11. Lines I will read:
`kings_row_tree` (route `zones` or `kings_row`, and why), `kings_row_beacons`,
`zone_start_waited_for_room`, the start rows' `before_launch_seconds` and
`ready_since_request_seconds`, `ARMPORT_COMPANION_WANTED_V1`,
`ARMPORT_COMPANION_MAP_V1`, `ARMPORT_COMPANION_COMMAND_V1`, `client_quit_save`,
`zone_stop_requested`, `zone_stopped`, `spare_stop_refused`.

CI at `10fb7862c`: build 50004085959; switches 50019537277; mission and
controller 50027670299; runtime 50033916692; APK 50040548563 (94,155,352
bytes, sha256
`b4e3cdc37be0b570a6127af035a880cd1b8083e703865402becad7507b4d2140`, signer
unchanged; downloaded and hashed).
