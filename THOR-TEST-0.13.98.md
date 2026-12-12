# Thor test: COH Atlas Gameplay 0.13.98 (ARM64 client): leaving a finished mission

0.13.98 answers your report of 2026-12-02 from 0.13.97: "I was able to do the
mission, nav data worked and npcs and pet were able to move, but after doing
mission objectives and leaving, it crashed to the launcher menu immediately".

## What your export showed

- **The navigation data worked as you saw.** Operative Kuzmin's map got its
  data when the mission started (879 navigation points, installed in 0.14 s)
  and its server printed "loading beacons.. done". This is the first report
  of enemies and a pet finding their way inside a mission.
- **The import on Android worked**: the app reports pack 1.2.0 complete, no
  part missing.
- **The session ended by our own mistake, not by a crash of the game.** A
  mission that is over is shut down by its server the moment the last player
  leaves. In your export that server printed "Mission Completed" and quit
  cleanly at 21:12:41.2; Mercy Island was already loading your hero at
  21:12:41.4; and at 21:12:42.9 our session, which watches the server of the
  map you are in and had not yet registered your arrival in the zone, took
  the exit for a failure and stopped everything.
- CI did not catch this because its mission test only left missions that
  were not finished, and an unfinished mission keeps its server.
- The mission started on a freshly started server (30 s) and not on the
  spare: you went through the door 28 s after entering Mercy Island, before
  the spare had been started.

## What changed

- **Finishing a mission and leaving no longer ends the session.** When the
  server of a mission you are in exits cleanly, the session waits for your
  arrival in a zone (up to five minutes, not counting the time a zone needs
  to start) instead of failing. Any other server exit fails as before.
- **CI's mission test now finishes its mission before leaving**
  (`/completemission`, then `/exitmission`) and requires that the session
  goes on.
- Nothing else changed. The navigation pack is unchanged (1.2.0): there is
  nothing new to download or import.

## What CI showed, and what only the Thor can show

Shown on the CI machine (it plays the app's part with a script; the Android
app itself does not run there):

- **A finished mission on the waiting spare server** (run 47006807606): the
  hero entered an office mission (ready 2.3 s after the request, navigation
  data installed and loaded), the mission was completed by command and he
  left. Its server shut down while the session still counted him inside;
  the session went on, his arrival in the zone was seen 8.2 s later, and
  the save and logout that followed were verified.
- **The same on a freshly started server** (run 47011513110, and before the
  build run 46974448234): the same order of events; the arrival was seen
  79.6 s after the server left. This CI setup notices arrivals that late
  (it did before this change too); the old code would have stopped the
  session within a couple of seconds. It is the reason the wait is five minutes
  and not two.
- **The usual check**: a new hero, reopen, save and logout (run 47001921559).
Not shown in CI:

- **A mission finished by play.** CI ends its mission with a command, not by
  completing objectives. The server's shutdown on leaving is the same code
  path, and the report shows it happened, but rewards, the exit prompt and
  the contact's follow-up were not looked at.
- **A hero inside a large map**, what enemies do there, and the memory such
  a mission needs: as in the 0.13.97 sheet, still open.
- **Your hero's state after the stop on December 2.** The session was stopped
  before a save was confirmed. The game saves a hero when it hands him from
  one server to the next, so the finished mission is probably kept, but
  your export cannot show it. Please tell me what you find.

Only the Thor can show:

- that you can finish a mission, leave, and keep playing in the zone;
- whether the mission you finished on December 2 is still finished;
- that a second mission in the same launch starts and ends the same way.

## Steps (update in place: no uninstall; nothing to import)

1. Install 0.13.98 over the installed version.
2. **Setup** tab: tap **Set up / update runtime**, wait for **Runtime ready**.
   The navigation line should read "Navigation maps 1.2.0 verified": your
   export shows the pack complete, with both mission parts imported.
3. **Options** tab: tap **Restore recommended options**. The options then are:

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

4. **Launch A: finish a mission and leave.** Options: tick **Start mission
   maps**. **Play**, enter with Ralakar.
   - First look at your mission list: is Operative Kuzmin's mission still
     finished, or is it open again?
   - Take a mission (the next one from the contact, or the same one if it is
     open again), complete its objectives, and leave through the exit.
   - Expected: you arrive in the zone and can keep playing. Walk around for
     a minute; talk to the contact.
   - If you have time: take a second mission in the same launch, finish it
     and leave again.
   - **Save character / log out**, **Finish**, export.
5. **Launch B: a mission on a large map**, if you have one (outdoors behind
   its door, a mayhem or safeguard mission): as in the 0.13.97 sheet. Note
   how long it takes to open and whether the app stays up. Export.
6. **Options** tab: **Restore recommended options** when done.

If the app closes to the Android home screen at any time: open it again,
**Setup** tab: **Recover interrupted reports**, **Play** tab: **Reports /
export**, export what was recovered.

## Still open

- **16 mission maps** have no navigation data (0.13.97 sheet): 15 use a
  piece the game data lacks, 1 failed its repeat check. The fix for the 15
  needs its own generator build; tell me if you want it.
- **Large mission maps**: no hero has been inside one yet.
- **A session that ends while the hero is inside a mission or a base**: not
  examined.
- **Supergroup bases**: no navigation data.
- **The Commands tab, your own login, quick login, deleting a hero, bases**:
  as in the 0.13.95 sheet; I have no Thor report on them yet.
- **Android closing the app at the character list** (0.13.85 once, 0.13.89
  once). Not prevented. It loses no saved data; starting again works.
- Not supported: two heroes in one launch (save, **Finish**, then **Play**
  again).

## Report

The exports and what you saw. Fields I will read:

- Each mission: `character_zoning.stock_travel.mission_maps.starts[]`
  (`navigation.status`, `navigation.series`, `beacons`), and for the leaving:
  `mission_maps.returns`, `mission_maps.ended[]` (the mission's server and
  its exit code) and `mission_maps.server_left_first[]` (`returned`,
  `seconds_until_arrival`: how long after the server left your arrival in
  the zone was seen).
- `operation.log`: `mission_server_left`, `guest_memory_sample`; `lifecycle`
  (`trim_memory`), `android_process_exit_history`.
- If a session still ends when you leave a mission: the last lines of
  `operation.log` and the two `character-zoning-generation-*-console-tail.txt`
  files tell me which server did what.

Details: `HANDOFF-X86.md`, section "0.13.98 (113)".

CI at `8d1d58216`: build 46981906569; runtime 47001921559 (zone server
373.5 s / 23.7 s); finished mission with the spare 47006807606; finished
mission 47011513110; APK 47016527937 (93,991,512 bytes, sha256
`cd43efea572096b1c301ca2e1f8c3bf6b9e424f20477c819ece743ab469d049b`, signer
unchanged; downloaded and hashed; 54 guest files equal the commit; the
navigation descriptor in it is 1.2.0's). The base probe and the account
probe were not run for this version.
