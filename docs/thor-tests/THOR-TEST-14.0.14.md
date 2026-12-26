# Thor test: COH Atlas Gameplay 14.0.14 (ARM64 client): the base saves, pinch zoom on the map, Kings Row logins

14.0.14 answers your report of 2026-12-17 on 14.0.13 and what its exports
showed. It installs over 14.0.13 (version code 129). The zone server, the
guest scripts and the app changed; the game client behaves as in 14.0.13.

## Your report

- **"It did not save the added room."** Not the prestige: the zone server
  logged the Studio as bought. The game writes a base to the database on an
  edit only when ten minutes have passed since its last write, or when the
  base's server shuts down in the ordinary way. Your first edit wrote it; the
  room came 13 seconds later and waited; then the app stopped that server
  abruptly to make room for the next zone. The base is now written at every
  edit.
- **Prestige showing 20,000 against 81,250, all in green.** That is the
  game's own rule: for a hero with access level, building is free and the
  balance is never charged. Your heroes have access level so that the
  Commands tab works. Nothing changed here; say if you want prices enforced.
- **Pinch and zoom on the second-screen map.** Two fingers zoom, up to 8
  times, about the point between them; one finger drags the zoomed map; a
  double tap shows the whole map again. A new zone starts whole.

## What the exports showed besides

- **A hero saved in Kings Row logged in the old way** (72 to 103 s for its
  server): the route was decided a moment too early in the session. It now
  uses the shared set at login too.
- **The read-back after the game's own Quit did not run.** Your quit was
  detected as "window disappeared", a path I had not hooked. Every way the
  game can close now goes through it.
- **The app marked your main session "not accepted"** although it passed and
  saved. The game's window title ended in "*" that session, and the app's
  check did not allow that one character. It does now. This is the one cause
  I found; if a session is refused again, the export will show it.
- **Android sent a "memory critical" warning with 8 GB free.** Such a warning
  is now acted on only with less than 7 GB available; otherwise it is
  recorded and nothing is given up. (The two closes in December came at
  about 5 GB, so those would still be acted on.)

## What 14.0.13 measured on your Thor

Skyway City to Kings Row 19 s with a warm spare (249 s on 14.0.11); into the
base 11 and 17 s; a zone with no spare free 42 to 43 s. Kings Row's
navigation data checked out on the real files and loaded in both of its
servers. Available memory never under 5.2 GB.

## What CI showed, and what only the Thor can show

- **Everything builds**, the zone server with the base-save change included
  (build 50055334115).
- **Two heroes with both switches** (50074271790) and **mission, controller
  and screen** (50084751492) passed on the first try.
- **New hero, reopen, save and logout: one of two runs failed.** The first
  (50093121898) stopped in the character creator: the test's own script did
  not reach the costume page after the body page. Nothing this release
  changed runs there, but I have not explained it. The second (50097990265),
  same build, passed.
- **The released file** matches the commit (54 guest files equal), signer
  unchanged; its zone server package names the base-save patch; the real
  Kings Row check passes on the scripts taken out of it (17 tests).
- **Desktop tests** (all pass): the app's real acceptance check takes a
  title ending in "*" and refuses anything else after it; the memory rule at
  7,983 MiB and below the bound; the Kings Row route before the travel layer
  is up; the read-back for both ways the game's closing is detected.

Not shown anywhere: a base edit that survives its server; the pinch zoom; a
login in Kings Row on the shared set; the read-back after Quit against a
real database.

## Steps (update in place: no uninstall; nothing to import)

1. Install 14.0.14 over 14.0.13.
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

   **Then tick these again** (Restore recommended options unticks them):
   **Start mission maps**, **Unlock all content**, **Primalist archetype**,
   **Supergroup bases**. Leave **Keep the zone you just left loaded**
   unticked.

5. **Play** with the hero saved in Kings Row. How long from Enter Game
   until you stand there? Do enemies move?
6. Second screen, **Map**: pinch to zoom in, drag, double tap. Does the
   marker stay on your position while zoomed? Change zone: does the new map
   start whole?
7. Go into the supergroup base, add a room, leave the editor and the base,
   travel to another zone, wait a minute, and come back into the base. Is
   the room there?
8. **Save character / log out**, **Finish**, **Play** again, enter the
   base. Is the room still there? Does the app say the session was accepted?
9. End a session with the game's own **Quit**, and export everything.

## Still open

- Base prices are not enforced (see above): your call.
- The app closing on 2026-12-14 and 2026-12-15 ("low memory"): not explained;
  it has not happened since 14.0.10.
- 14.0.6 ring arranger, 14.0.8 asset checklist, 14.0.9 accolades at level 3:
  not reported on yet.
- The left stick still types W, A, S and D into an open chat line.

## Report

The exports, and what you saw at steps 5 to 9. Lines I will read: the
supergroup log's `Base:Save` after each `Base:Room:Buy`, `kings_row_tree` in
the login session, `client_quit_save`, the app's acceptance result, the
`memory_pressure` rows.

CI at `7872f889b`: build 50055334115; switches 50074271790; mission and
controller 50084751492; runtime 50093121898 (failed) and 50097990265
(passed); APK 50105808317 (94,155,352 bytes, sha256
`253cb83387e10f5b63b14e6b402fbf561abe62a1c4e6d6c7406b64cfc0f7b9aa`, signer
unchanged; downloaded and hashed).
