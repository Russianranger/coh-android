# Thor test: COH Atlas Gameplay 14.0.11 (ARM64 client): the second screen's map and taps, and the review of 14.0.10

14.0.11 answers your report of 2026-12-16 on 14.0.10 and carries out the
review's recommendations. It installs over 14.0.10 (version code 126 after
125). The game client, the guest scripts and the app changed; the zone
server did not.

## Your two reports

- **"Map on second screen never loads."** The game wrote the map pictures
  (Atlas Park, and both halves of the next zone), but it sent the zone's
  bounds only for maps built from sections, and city zones have none. The
  panel waits for the bounds before it draws. The bounds now come from the
  zone itself.
- **"Powers on second screen activate with a delay."** A tap was typed into
  the game as a chat command, key by key, through the screen link. A tap now
  goes into a small file that the game reads five times a second and runs
  directly. Expect under a quarter of a second; it is not instant.
- **"CPU usage is much less."** Good to hear; I did not measure it. From
  this build the call profiler, which ran in every play session, is off, so
  it should drop a little more.

## The review's recommendations

Done:

1. **Returning to a zone that was stopped and started again** is seen at
   once. The reader kept its place in the old server's console and missed
   the new one's lines.
2. **A zone server that is asked to stop is followed until its process is
   gone.** Until then it counts as loaded and no spare starts in its place.
   One that refuses stays on the list, with an event. After a hero switch
   the old zone is stopped only if the hero left behind was read back saved.
3. **The zone you leave gives way after every arrival**, whether a spare is
   kept or not and whether the shared zone tree is ready or not. Your
   **Keep the zone you just left loaded** option still keeps one.
4. **Android's memory warnings reach the game side.** On "running low" the
   optional preloading stops. On "running critical", or under 1 GB
   available, a spare zone server that no trip has claimed is given up, and
   nothing is preloaded for a minute.
5. **The screen path copies each picture once**, not twice.
6. **The call profiler is off in play**, its record no longer depends on an
   error, the game does the second screen's work only while the panel
   shows, and the binding file's check value is computed once.
- Evidence: every memory sample names each zone process and its role, and
  uses the device's real page size.

Not done, and why:

- **Choosing the spare by the likely trip, and releasing a zone started at
  login that turns out unused**: needs a rule for "likely" that I would be
  guessing at; the memory warning now covers the urgent case.
- **The worker's idle spin, file-staging cache, a frame buffer pool**: each
  needs timing on the Thor first; changing them blind could cost frame rate.
- **One-second samples around zone entry**: samples stay at ten seconds.

## Not fixed

- **The "low memory" close.** Nothing in CI can show whether items 2 to 4
  prevent it. If it happens again, the export will say more than before.
- Contacts on the companion map, fog, mission-interior maps: as in 14.0.9.

## What CI showed, and what only the Thor can show

- **Everything builds**, the client's new C code included (build
  49804103896).
- **The tested paths still play**: mission, controller and screen
  (49841323730) and a new hero, reopen, save and logout (49849678244), each
  on the first try.
- **Two heroes and both switches: one of two runs failed.** The first
  (49825084631) failed in its first session, before any hero switch: the
  game ran at 2 frames a second after entering Atlas Park and the logout
  never got through. The second (49830470225), same build, passed. This is
  the same failure as one run of 14.0.9. New this time: the log shows the
  zone server was still reading its files when the session ended, five
  minutes after it reported ready. I do not know why; it has happened in 2
  of 6 such runs since 14.0.9, never in 14.0.8 or before.
- **The released file** carries the new client code (the tap command line,
  the panel marker) and the new app code (the memory warning file, the
  profiler off).
- **Desktop tests**: a stopped zone counts until its process exits and no
  spare starts meanwhile; a refused stop stays listed; a lingering one is
  asked again and killed at last; cleanup happens with the spare off; a
  critical warning releases a warm spare and holds preloading for a minute.
- **The review's own probes**, rerun: the restarted zone is detected; the
  zone left is stopped at 30 seconds in all three travel cases; a failed
  stop keeps the zone tracked; an unverified old hero stops nothing; the
  profiler record is present in every case.

Not shown anywhere: the second screen (CI has no Android and no panel, so
neither the map bounds nor the tap file has run with a panel reading them);
a memory warning (only Android sends one); a zone server that lingers or
refuses to stop; a switch between heroes in two zones.

## Steps (update in place: no uninstall; nothing to import)

1. Install 14.0.11 over 14.0.10.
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

5. **Play**, enter Atlas Park. Second screen, **Map**: does the map appear,
   and is your marker where you stand? Walk a little: does it follow?
6. Second screen, **Powers**: tap a power. How long until it fires: at once,
   a blink, half a second, longer? The same for an inspiration.
7. Take the train or a gate to another zone. Does the map change? After
   about half a minute the zone you left is stopped (unless you ticked
   **Keep the zone you just left loaded**); nothing should show on screen.
8. Go back to the first zone. It starts again (a minute or two); do you
   arrive, and does the game carry on?
9. Quit to the character list and enter with a hero in another zone, then
   back, as on 14.0.10.
10. Play as long as you like. If Android closes the app: open it, **Setup**
    tab: **Recover interrupted reports**, **Play** tab: **Reports /
    export**, and send everything.

## Still open

- The app closing on 2026-12-14 and 2026-12-15: not explained.
- 14.0.6 ring arranger, 14.0.8 asset checklist, 14.0.9 accolades at level 3:
  not reported on yet.
- The left stick still types W, A, S and D into an open chat line.

## Report

The export, and what you saw at steps 5 to 9. Lines I will read:
`zone_stop_requested`, `zone_stopped`, `zone_stop_refused`,
`memory_pressure_response`, `ARMPORT_COMPANION_COMMAND_V1`,
`guest_memory_sample` (`zone_processes`, `memory_pressure`), `trim_memory`,
the exit records.

CI at `96f36e58e`: build 49804103896; switches 49825084631 (failed) and
49830470225 (passed); mission and controller 49841323730; runtime
49849678244; APK 49857937277 (94,147,160 bytes, sha256
`db6da719346ef11e684607369e963f75538889584fe7ca601029f0448d65bf88`,
signer unchanged; downloaded and hashed; 54 guest files equal the commit).
