# Thor test: COH Atlas Gameplay 14.0.15 (ARM64 client): Atlas Park on the shared set, a record for the next crash

14.0.15 answers your report of 2026-12-17 on 14.0.14 and the reviews of that
build and that session. It installs over 14.0.14 (version code 130). The
guest scripts and the app changed; the game client and the zone server are
14.0.14's.

## Your report

- **"Zoning to Atlas Park took a long time"** (249 seconds). Atlas Park still
  had its own set of server files, made when asked for: 118 s to make it,
  then 120 s for a cold server. The spare could not help. This is what Kings
  Row did before 14.0.12, and the answer is the same: Atlas Park now uses
  the shared set when its navigation data checks out there.
- **"The second session crashed shortly after logging in."** Android ended
  the app 10 seconds after Prima entered Atlas Park. It recorded a plain
  kill signal, not "low memory" as on December 14 and 15, and it had
  reported 7.4 GB available. One zone server was running. I do not know
  what sent it, and nothing in this build is known to prevent it. What this
  build does is record what was missing (see below), so the next one shows
  a cause. Your gear theory cannot be confirmed or ruled out from the last
  export: gear taps were not recorded.
- **The base saved, and the map zoom works**: as you saw; the log agrees.

## What changed

- **Atlas Park on the shared zone set**, with its own set as the fallback.
  The second Atlas Park instance is unchanged.
- **A record for the next crash:**
  - gear open and close, tab switches, window focus, activity start and
    stop, and commands sent, each saved at once;
  - memory every 2 seconds for the first 45 seconds after you arrive in a
    zone;
  - every stop signal the game side sends, so a kill that is not in the log
    was not the app's own;
  - whether your Thor reports low-memory kills as such, the app's process
    number, and Android's last memory warning.
- **A zone server whose start failed is followed until it has really gone.**
  It could have lived on uncounted while a spare started beside it.
- **A memory warning from Android** now always holds new spares and
  preloading for a minute. A critical one stays pending for that minute: if
  available memory falls under 7 GB meanwhile, an unclaimed spare is
  released without waiting for another warning.
- **Second-screen map:** the previous zone's picture is taken down as soon
  as you change zone.
- **Options:** a warning appears under Supergroup bases if Fast server is
  unticked (the older server does not save a base at every edit).

## Measured, not changed

The 27 seconds of map loading that the last review could not account for
happens only in a freshly made own set (Atlas Park 30.6 s; Kings Row 24.7 s
on 14.0.11). On the shared set, across your last sessions, Kings Row loads
its map in 8 to 12 s and Skyway City in about 6. Moving Atlas Park should
remove it; no server change was needed to find that.

## Not done

- A neutral spare at login (a login in a shared-set zone still takes about
  100 s for its server; mid-session the same server takes about 42 s). It
  needs measuring first.
- Reusing Kings Row's navigation check for Atlas Park. The first Atlas Park
  check hashes about 490 MB once (about 43 s); the app does it ahead of
  time while a spare waits.

## What you should know before testing

- **Atlas Park on the shared set has run only on a small test set**, never
  with the real game data. If the check fails on the Thor, Atlas Park starts
  the old slow way. If the check passes but the zone server rejects the
  data, enemies and pets will not path on that visit; the app notes it and
  uses the old way from the next start.
- **The first login in Atlas Park after this update may be about 40 s
  slower**, once, while that check runs.

## What CI showed, and what only the Thor can show

- **Everything builds** (build 50233229676).
- **Two heroes with both switches** (50245771419), **mission, controller
  and screen** (50252306873) and **new hero, reopen, save and logout**
  (50257955030) all passed on the first try. This shows the old paths still
  work: CI has no shared zone set, so Atlas Park ran from its own set there,
  as before.
- **The released file** matches the commit (54 guest files equal), signer
  unchanged; the app contains the new record's fields; the real Kings Row
  check passes on the scripts taken out of it (17 tests).
- **Desktop tests** (all pass): the real Atlas Park check placing its data
  in a small shared set, reusing it, and refusing changed or unknown files;
  the route choice with that real check; a memory warning with plenty of
  memory keeping the spare but holding new work; a failed zone start being
  followed until its server is gone; the tap record in the app's real Java.

Not shown anywhere: Atlas Park on the shared set with real data; any of the
new record on a device; a real memory warning.

## Steps (update in place: no uninstall; nothing to import)

1. Install 14.0.15 over 14.0.14.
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

   **Then tick these again** (Restore recommended options unticks them):
   **Start mission maps**, **Unlock all content**, **Primalist archetype**,
   **Supergroup bases**. Leave **Keep the zone you just left loaded**
   unticked.

5. **Play** with Prima (saved in Atlas Park). Do not open the gear for 45
   seconds after you stand in the world. Does the app survive? Do enemies
   move?
6. **Quit** from the game's menu, **Play** again with Prima. This time,
   about 10 seconds after you stand in the world, open the gear and switch
   to **Commands**; press nothing else. Does the app survive?
7. Travel to Skyway City, stay two minutes, then go back to **Atlas Park**.
   How long until you stand there? Do enemies move?
8. Enter the base: is the room from last time there after the restart?
9. Second screen: change zone and watch the map. Is the old picture gone
   at once, and the new one right?
10. If Android closes the app at any point: open it, **Setup** tab:
    **Recover interrupted reports**, **Play** tab: **Reports / export**,
    and send everything. Say what you were doing in the last ten seconds.

## Still open

- The closes of 2026-12-14, 12-15 and 12-18: not explained.
- Base prices are not enforced (building is free for a hero with access
  level): your call.
- 14.0.6 ring arranger, 14.0.8 asset checklist, 14.0.9 accolades at level 3:
  not reported on yet.
- The left stick still types W, A, S and D into an open chat line.

## Report

The exports, and what you saw at steps 5 to 9. Lines I will read:
`atlas_tree` (route `zones` or `atlas`, and why), `atlas_beacons`, the `ui_`
events in the app's record, `guest_signal`, `guest_memory_sample` after each
arrival, `low_memory_kill_report_supported`, the `memory_pressure` rows.

CI at `5db338716`: build 50233229676; switches 50245771419; mission and
controller 50252306873; runtime 50257955030; APK 50262965070 (94,159,448
bytes, sha256
`49714cd30cb10c4dfc49537016b0b531232f164a30b8ff34bec518acabb05912`, signer
unchanged).
