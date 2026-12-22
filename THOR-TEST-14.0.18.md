# Thor test: COH Atlas Gameplay 14.0.18 (ARM64 client): less work in the world, a shorter second start

14.0.18 is the power and start-up work you approved on 2026-12-21, after the
review of your December 20 session. It installs over 14.0.17 (version code
133). The game client and the zone server are 14.0.17's; the app, the guest
scripts and the database server changed. The auction house is not in it.

## What the December 20 session showed

In the world at 60 FPS the game used about three of the Thor's eight cores:
the client 1.6, the display server 0.3, Wine's server 0.2, and the database
server 0.2 with nothing to do.

## Two things in my review were wrong

- **"The zone finishes just as the login does."** On a normal day the zone
  server is ready 38 to 45 s after its start, before the game asks for it. I
  read the figure from the wrong record. Preparing the zone earlier would
  gain nothing, so it is not in this build.
- **"Atlas Park took 25 s to load beside a game drawing 60 frames."** That
  wait was your switch to Prima at the character list, where the game draws
  10 frames a second. Your two waits in the world that day took 2.2 s and
  0.5 s. I had built a 10 FPS hold for zone waits on that reading. It is
  switched off in this build: nothing was measured that it would help, and
  you would have seen a choppy picture for it.

## What changed

- **"Hold 40 FPS in the world"** (new, under Optional, off). On the 120 Hz
  upper screen each frame then stays for exactly three refreshes, so motion
  is evenly paced, and the game, the display server and the app do two
  thirds of the work. Needs the 60 FPS option.
- **10 FPS while the app is not on screen** (Home, another app, screen off).
  Nothing lowered the game's frame rate there before. It goes back within a
  few seconds when you return.
- **The database server rests when idle** ("Servers rest while idle", on).
  It looked for work 900 times a second; it now waits for the network, and a
  packet still wakes it at once.
- **The display server sends whole frames.** It used to compare every frame
  with the one before and cut it into about a thousand pieces. If the
  picture misbehaves, **"Send only changed screen areas"** (under Test) goes
  back to the old way.
- **The app tells Android the game's frame rate**, so the screen may follow.
  If the upper screen blinks once when the game appears, tell me.
- **A GPU check that passed is remembered** ("Remember a passed GPU check",
  on): 30 to 36 s less at every start after the first. The first start after
  an update, a driver change or 30 days runs the whole check.
- **The Primalist's compiled definitions are kept.** When the zone data has
  to be prepared anew (after an update, or after a session that ended
  badly), the zone server no longer compiles them again: 57 to 77 s less at
  such a start.
- **The export now shows what every program used**, every 30 seconds: the
  client, each zone server, the database server, Wine's server, the display
  server, PostgreSQL, PRoot, the supervisor and the app itself.

## What CI showed, and what only the Thor can show

CI ran the released commit through six stages. Its game is drawn in software
at 2 to 10 frames a second on GitHub's machines, so none of its times are
Thor times.

- **Everything builds** (build 51035031363), and the app builds and signs
  with the certificate your installed app has (dry run 51069388307).
- **The database server's idle wait is on.** Its own line ("the main loop
  waits for the network while nothing is pending, at most ms=15") was read
  in all six sessions that asked for it (51052664146, 51075259887,
  51082929911). A new hero, save, logout, reopen, both hero switches, a
  mission and the Primalist all still work with it.
- **The frame-cap file works with the real game.** CI's game never draws
  more than 10 frames a second, so CI asked for 9 and 8 where you will ask
  for 40 and 10. The game took each cap within about three seconds of its
  writing ("applied cap=9"), gave it back when the file went ("restored
  cap=9 ... maxfps=10") and took the next. Five such lines of the game's
  own in every reopen session.
- **Whole frames reach the screen.** The display server ran without frame
  comparison in all eight sessions, and CI's scripts steer the game by
  reading that picture.
- **What every program used** is in every report (CI's client: 0.9 to 2.5
  cores of software drawing).
- **The released file** matches the commit (54 guest files equal), holds
  the new options and the rebuilt database server, signer unchanged.
- **Desktop tests** (77, all pass): the cap file against the game's
  answers, among them an answer that never comes, a cap line glued to
  other output, and your own lower frame limit left alone; 40 held from
  the first moment in the world; 10 while the app is off screen, for that
  session only; no hold during a zone wait on the device; the GPU check
  skipped once, and run in full after any change to the driver, the
  runtime or the game program, or after 30 days; the Primalist's
  definitions kept and given to a fresh set of zone data, and never to
  other game data or another zone server.

One stage failed once and passed when run again unchanged (51070042132,
then 51075259887): the script's typed logout was not taken by a game
drawing 2 frames a second. CI has failed this way several times since
November and the cause is not known; the cap exchange was the same to a
few tenths of a second in the failed run and in the passing one.

Before this chain, three of my own mistakes cost three CI attempts: the new
Java file was missing from the app builder's list (the APK step refused it;
nothing was released), a test of mine did not hold in CI's partial copy of
the repo, and the first reader of the game's lines missed one that was
glued to other output. All three are fixed, each with a test or a tool
that would have caught it.

Not shown anywhere: 40 FPS itself and how it looks; the 10 FPS hold while
the app is off screen and the frame-rate hint (CI has no Android); the
remembered GPU check (CI has no GPU); the kept Primalist definitions in use
(CI's first start drops nothing, so it has nothing to keep); and whether
any of it makes the Thor cooler. No temperature or power figure exists for
this build. The two launches below are that measurement.

## Not done

- **Empty zone servers** still tick 30 times a second (about 8 % of a core
  for each kept zone). It needs a zone server change.
- **Frames over shared memory** and **Wine waits without its server**: both
  need a rebuilt runtime. I would rather see this release's figures first.
- **The auction house**: next release, as you said.

## Steps (update in place: no uninstall; nothing to import; do not clear data)

1. Install 14.0.18 over 14.0.17.
2. **Setup** tab: **Set up / update runtime**, wait for **Runtime ready**.
3. **Controller** tab: **Second-screen companion** ticked, as you had it.
4. **Options** tab: tap **Restore recommended options**. The options then are:

   Game login (above the lists; **Restore recommended options** does not touch it):
   - Login name and password: empty (COHLOCAL / offline) until you save one
   - Quick login: as you left it

   Checked - Recommended (21):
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
   - Remember a passed GPU check (about 30 s less at every start after the first) - new
   - Servers rest while idle (the database server waits for work instead of looking 900 times a second) - new
   - Lighter system-call monitor (untick for the 0.13.36 one)
   - Do not monitor ordinary socket traffic (needs Lighter system-call monitor)
   - Find files in any letter case in one step (needs Lighter system-call monitor)
   - Load zone server animations when first used (faster zone start)
   - Remember folder locations in the Wine server (faster file opening)
   - Reuse prepared collision meshes (faster zone start, needs Fast server)
   - Faster number emulation in zone servers (64-bit x87; faster zone start and travel)
   - Finish zone loading while the game loads the zone (needs Fast server)

   Your choice - Optional (2); **Restore recommended options** leaves these as they are:
   - Keep the zone you just left loaded (about 1.2 GB more memory; needs the spare zone server)
   - Hold 40 FPS in the world (cooler, longer battery; evenly paced on the 120 Hz screen; needs the 60 FPS option) - new

   Unchecked - Test (5), each ticked only for the launch that names it:
   - Start mission maps (test; needs the game's own zone travel and the imported zone assets)
   - Unlock all content (test; store, veteran and pack rewards, locked power sets and archetypes; needs Fast server)
   - Primalist archetype (test; adds its name to the saved game once and stays on; older app versions will not open that saved game; needs Fast server)
   - Supergroup bases (test; create a supergroup and enter its base from the Commands tab; needs the game's own zone travel and the imported zone assets)
   - Send only changed screen areas (the display path up to 14.0.17; only if the picture misbehaves) - new

   Unchecked - Experimental (5):
   - Start King's Row in the background (zoning)
   - Lower the waiting zone server's priority (zoning, experimental)
   - Shared server memory (experiment: zone servers share game data)
   - Draw on the game's own thread (frame rate experiment)
   - Keep prepared zone object files (experimental, ARM64 client; faster zone loading)

   Under "Client and renderer": as you have it (1280 × 720).

   **Then tick these again** (Restore recommended options unticks them):
   **Start mission maps**, **Unlock all content**, **Primalist archetype**,
   **Supergroup bases**. Leave **Keep the zone you just left loaded**,
   **Hold 40 FPS in the world** and **Send only changed screen areas**
   unticked for the first launch.

### Launch A: 60 FPS, the first start

5. **Play** with Ralakar (Mercy Island). Note the time from Play until you
   stand in the world. This start runs the whole GPU check once more.
6. Stay in Mercy Island for five minutes, moving about. Note the CPU
   temperature at the end.
7. Press **Home**, wait a minute, come back to the game. Is the picture
   smooth again within a few seconds?
8. Gear, **Commands**, **Enter base**, then leave the base.
9. Gear, **Save character / log out**, then **Finish**, then export.

### Launch B: 40 FPS, the second start

10. **Options** tab: tick **Hold 40 FPS in the world**.
11. **Play** with Ralakar. Note the time from Play until you stand in the
    world. It should be about half a minute shorter than step 5.
12. Same place, five minutes, moving about. Note the CPU temperature at the
    end. Does motion look even on the upper screen? **Show FPS** should read
    about 40.
13. Enter the base and leave it. Does **Show FPS** still read about 40
    afterwards?
14. **Finish**, then export.

### Only if the picture misbehaves

Stripes, patches that do not update, or tearing that 14.0.17 did not have:
tick **Send only changed screen areas** for one more launch and tell me
which looked right.

If the app closes at any point: open it again, **Recover interrupted
reports**, and send everything.

## Still open

- Was Wayfinder's gentler memory killer on for the session of December 20?
  The export cannot show it.
- Base prices are free for your heroes (access level 9). Shall I enforce
  them?
- 14.0.17's memory handoff (the zone you left for a base stopped under a
  critical warning) has not been seen on the Thor yet. It is still in this
  build.
- The left stick still types W, A, S and D into an open chat line.
- **The key that signs the app.** Android installs a new version over the
  old one only when both are signed with the same key. That key was kept as
  a GitHub build file of September 30, and GitHub deletes those after 90
  days: on December 29. My review of December 21 listed ten such files and
  missed this one; I found it on release day. Had it gone, no later version
  would have installed over the one on your Thor, and an uninstall deletes
  the saved heroes. It is renewed now (the copy is the same three files,
  byte for byte; good until 2027-03-22), and every release run says how
  many days its copy has left. Two things would make it permanent, and both
  are yours to decide: download it once and keep it (the file
  "coh-client-interactive-signing" at the bottom of
  https://github.com/Russianranger/coh-android/actions/runs/51098275216),
  or let me copy it into the pipeline-inputs release, where nothing
  expires but anyone can download it. It is a development key whose
  password already stands in the public repository, so that copy would
  reveal nothing new.

## Report

The exports, the times at steps 5 and 11, the two temperatures, what Show
FPS read in launch B, and anything odd about the picture. Lines I will
read: `frame_cap`, `program_cpu`, `dbserver_idle_wait`,
`display_frame_comparison`, `pass_memory` (in `client_gpu_profile`),
`compiled_bins_kept`, `content_frame_rate`, `zone_tree_prepared`,
`temperatures`.

CI at `f81df35ef`: build 51035031363; switches 51052664146; runtime
51062113805; mission and controller 51075259887 (51070042132 failed once at
the typed logout); Primalist 51082929911; APK 51089744141 (94,192,216
bytes, sha256
`39af49afa9a532c2429387dba9fd2b66d324af5c7193c31cf14a578ed9601103`, signer
unchanged). Signing key renewed by run 51098275216.
