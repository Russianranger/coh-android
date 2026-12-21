# Thor test: COH Atlas Gameplay 14.0.17 (ARM64 client): memory pressure in a base, no more periodic rebuild, better evidence

14.0.17 answers your reports of 2026-12-19 and -20 on 14.0.16 and the review
of the first of those sessions. It installs over 14.0.16 (version code 132).
Only the guest scripts changed; the app's Java, the game client and the zone
server are 14.0.16's.

## Your reports

- **"Entered the supergroup base and shortly after the game crashed"
  (December 19).** Android closed the app for low memory, 5 s after Ralakar
  arrived in the base. Android had warned "memory critical" 20 s after the
  login. The answer to a warning was "release the spare server"; there was
  none, and Mercy Island's server (1.8 GB) is always kept during a base visit.
- **The session of December 20** (Ralakar, base, back, switch to Prima in
  Atlas Park, Quit) worked: no close, the hero switch was followed by both
  sides, Quit was named as "Game quit, save read back", and **Atlas Park ran
  on the shared zone set for the first time**, with its navigation data
  verified (5,637 files, 494 MB, 35 s, done ahead).
- **Heat: "high 60s, low 70s, especially in Mercy Island".** Measured from
  the client's own figures: at 60 FPS it uses about 1.7 CPU cores in Atlas
  Park and about 2 in Mercy Island. The Atlas Park figure is the same as on
  14.0.15 (same client), so nothing got worse there; Mercy Island is a
  heavier scene. Beside it, the database and Wine's server use about half a
  core between them all the time. **Nothing in this build lowers that.**

## What I found that nobody asked about

The zone data the game keeps between sessions grows with every zone you
visit: 0.8 GB when new, 1.9 GB about ten sessions later. At 2 GB the next
session refused it and made all of it again: 61 to 68 s of copying at the
start, and a lot of memory churn. That happened on December 7, 15, 19 and
20. **Android closed the app in the sessions of the 15th and the 19th.** I
cannot prove the rebuild caused those closes, but it is the one thing those
two sessions share. It also explains your 4 min 50 s starts.

## What changed

- **Under a critical memory warning, the zone you left for a supergroup
  base is stopped** as soon as the database server shows the hero settled
  inside. Leaving the base then starts that zone again (slower than usual:
  expect 40 to 100 s, less once a spare server is ready). Without a warning,
  base visits are exactly as before. Ordinary missions are not included yet.
- **The zone data is no longer rebuilt** for passing 2 GB. The limit is now
  far above what every zone together writes.
- **Better evidence if Android closes the app again:** memory is sampled at
  once on a warning, a zone request, a zone ready, an arrival and a stop,
  then about every second for 20 s. Each large process is listed with what
  its memory is made of and its CPU time. The client's loading lines go into
  the live log too.
- **Temperature:** the app tries to read the Thor's own sensors. Android
  often hides them from apps; the export will say either way.

## What to expect

- **This first start is still slow** (one last rebuild is possible, because
  the last session's data may again be over the old limit). **The second
  start should be about a minute shorter.**
- If Android warns "memory critical" and you are in the base, the trip back
  out takes longer than usual. That is the new behaviour working.

## What CI showed, and what only the Thor can show

- **Everything builds** (build 50747815825).
- **Two heroes with both switches** (50761429971), **mission, controller
  and screen** (50769073324) and **new hero, reopen, save and logout**
  (50775122360) all passed on the first try. This shows the old paths still
  work with the new sampling running. CI's logs do not show the new lines
  themselves, and CI never produces a memory warning.
- **The released file** matches the commit (54 guest files equal), signer
  unchanged; the new tests also pass on the scripts taken out of the file.
- **Desktop tests** (all pass): your December 19 sequence (a warning in
  Mercy Island, the base 67 s later) ends with Mercy Island's server asked
  to stop; nothing is stopped without a warning, during a transfer, a save
  or a logout, while the database server does not show the hero settled, or
  when the player's own "keep previous zone" is on; a return that begins
  while the question is being asked is protected; the one-second windows;
  the client's loading lines; the larger limit.

Not shown anywhere: the stop of the previous zone on a real warning (CI has
no supergroup base and no memory warnings; this is desktop-tested only),
the return from the base after it, the larger limit on your real data, any
sensor reading.

## Not done

- **Heat.** Lowering it needs changes in the game client (frame pacing,
  worker threads) or a lower frame cap. I measured first, as agreed.
- **Where the client's extra 1 GB after a login comes from.** This build
  records what it is made of; no fix yet.
- **Ordinary missions** in the memory handoff; markers for the Talos Island
  scene stall; a device trace (it needs a computer attached to the Thor; I
  can write the steps if you want to run one).

## About Wayfinder's "gentler memory killer"

If it was on for the session of December 20, please say so: the export
cannot show it. With 14.0.17 I suggest one session with it on and one with
it off, so we can tell the two changes apart.

## Steps (update in place: no uninstall; nothing to import; do not clear data)

1. Install 14.0.17 over 14.0.16.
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

5. **Play** with Ralakar (Mercy Island). Note the time from Play until you
   stand in the world.
6. Wait about 50 seconds, then gear, **Commands**, **Enter base**. Check the
   base layout and the upgraded plot.
7. Leave the base. Does Mercy Island come back, and after how long?
8. Gear, **Save character / log out**, then **Finish**. (This has not been
   done on the Thor since the fix in 14.0.16.)
9. **Play** a second time with Ralakar. Is this start faster than step 5?
10. Optional: switch to Prima, visit two zones, come back to Atlas Park.

If the app closes at any point: open it again, **Recover interrupted
reports**, and send everything.

## Still open

- Base prices are free for your heroes (access level 9). Shall I enforce
  them?
- The left stick still types W, A, S and D into an open chat line.
- The close of December 18 (a plain kill signal with 7.4 GB available) is
  not explained.

## Report

The exports, the times at steps 5, 7 and 9, and the temperature you see.
Lines I will read: `zone_tree_prepared` (seconds, reused or not),
`pressure_handoff`, `memory_pressure_response`, `guest_memory_sample` (with
`largest_detail` and `temperatures`), `client_markers`, `atlas_tree`,
`character_saved`, `save_wait`.

CI at `98d2fac67`: build 50747815825; switches 50761429971; mission and
controller 50769073324; runtime 50775122360; APK 50781221979 (94,171,736
bytes, sha256
`3068a2af10f8114106e6d3228e4aa454b0445cbfb7f2765549bc8bab195be555`, signer
unchanged).
