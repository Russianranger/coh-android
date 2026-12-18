# Thor test: COH Atlas Gameplay 0.13.91 (ARM64 client): the mission map stays open

0.13.91 answers your test of 0.13.90 (2026-11-28, exports 174252, 174317,
175133, 181131 and 182802). All three things you tried with heroes worked.
The mission did not crash the game: the app's own watch on the game's window
stopped a healthy session, and that is fixed.

## What your exports showed

- **Ralakar (174317): passed**, chosen while Prima's zone was the prepared
  one, the same launch that closed the app on 0.13.89. In Mercy Island 468 s
  after Play, saved and verified.
- **Prima (175133): passed**, chosen while Ralakar's zone was the prepared
  one. In Atlas Park 279 s after Play, saved and verified.
- **Third hero (181131): made and saved.** Iledrion, a Dominator, created in
  the character list and saved; the next launch listed three heroes. After
  the save the app showed "Runtime cleanup needs attention": while tidying
  up, the guest met one process of the app that it could not inspect, and it
  refuses to guess. Nothing was lost. This has happened before now and then.
- **Why 0.13.89 closed (from Android's own record, which 0.13.90 now reads):**
  Android's low-memory killer ended the app at 19:07:44 UTC on November 27,
  four seconds after the character list appeared, while the app was in the
  foreground. Ten seconds earlier 8 GB was available and four fifths of the
  swap was free. The close at the character list on 0.13.85 has the same
  record. So it was not a crash in the app's code, and not Ralakar: the same
  kind of launch passed three times today.
- **What is still not known:** why Android does that with memory free. Today
  Android sent the app its strongest memory warning twice with about 7 GB
  available, both times around Enter Game. In the launch with Ralakar that
  is when the guest starts laying out the files of his zone (about 37,000
  entries, about 1½ minutes), and until now no memory figure was taken during
  that stretch.
- **The mission (182802): the game did not crash.** Ralakar entered
  Kuzmin's mission (the hidden Longbow base) 8.3 s after the door, the zone
  server was ready and the briefing was on screen. A moment later the guest
  ended the session with "window or startup evidence disappeared". Its check
  of the game's window title expected a map name ending ".txt" in small
  letters; this mission's name is written in capitals (".TXT"). CI's test
  mission has a name in small letters, so CI did not meet it.
- The mission's server also reported that the map has **no navigation data**.
  That is a known gap: the navigation pack covers the 66 zones, not the
  mission maps. See "Still open" below.

## What changed

- **A mission map no longer ends the session.** The window check takes the
  map's name as the game writes it.
- **Memory figures during the file layout.** Every 2 seconds while the guest
  lays out a zone's files, with free pages, pages waiting to be written and
  the pressure on storage. If Android closes the app there again, the
  recovered export shows what led up to it.
- **Cleanup looks again.** A process the cleanup cannot inspect is looked at
  again for 2 seconds. If it has ended by then, the cleanup goes on; if it is
  still there, the result is as before, and the report now names it.
- Nothing in the Android app itself changed except the version.

## What CI showed, and what only the Thor can show

Shown on the CI machine (it plays the app's part with a script; the Android
app itself does not run there):

- The game side of this version starts, creates a hero, reopens it and saves
  as before (runtime run 46185679720, passed; zone server 388.5 s for a new
  hero, 24.0 s reopened).
- A mission still opens and closes under the new window-title rule (mission
  run 46188837614, passed): CI's test mission, an office map with a
  lower-case name, started in 74.3 s, the hero arrived and came back, and
  the mission's server ended cleanly.
- The published file was downloaded and checked: its game-side files are
  the files of this commit, with the three changes in them.

Not shown in CI:

- **The mission that failed on your Thor.** CI has no zone pack, so it
  cannot load Kuzmin's mission or any map whose name is written in capitals.
  The fix is tested against the exact window title from your export, by a
  unit test, and nowhere else.
- The second look at an unreadable process: tested with stand-ins only. CI
  has never produced such a process.
- The memory figures every 2 seconds: the CI log I can read does not print
  them; unit tests show their form.

Only the Thor can show:

- **that the mission stays open** after the briefing, and what it is like
  inside (enemies, pets, the way out);
- what the unreadable process is, if it appears again;
- whether Android closes the app again, and what the 2-second figures say
  in the seconds before.

## Steps (update in place: no uninstall; assets and the navigation map pack stay imported)

1. Install 0.13.91 over the installed version (0.13.90).
2. **Setup** tab: tap **Set up / update runtime**, wait for **Runtime ready**.
3. **Options** tab: tap **Restore recommended options**. The options then are:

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

   Unchecked - Test (3), each ticked only for the launch that names it:
   - Start mission maps (test; needs the game's own zone travel and the imported zone assets)
   - Unlock all content (test; store, veteran and pack rewards, locked power sets and archetypes; needs Fast server)
   - Primalist archetype (test; adds its name to the saved game once and stays on; older app versions will not open that saved game; needs Fast server)

   Unchecked - Experimental (5):
   - Start King's Row in the background (zoning)
   - Lower the waiting zone server's priority (zoning, experimental)
   - Shared server memory (experiment: zone servers share game data)
   - Draw on the game's own thread (frame rate experiment)
   - Keep prepared zone object files (experimental, ARM64 client; faster zone loading)

4. **Launch A: the mission.** Options: tick **Start mission maps**. **Play**
   tab: tap **Play**, log in, select **Ralakar**, Enter Game. Go to Kuzmin's
   mission door and enter, as on 0.13.90.
   - Expected: the mission stays open. Look at three things: do the enemies
     at the entrance notice you and fight; do they walk towards you or stand
     where they are (navigation is not there yet); can you finish or leave
     through the door.
   - Leave the mission, **Save character / log out**, wait for "Saved",
     **Finish**, export.
   - If the app goes back to its menu again: export at once.
5. **Launch B (optional): any hero, no test options.** If "Runtime cleanup
   needs attention" appears after a session, export **before** the
   force-stop; the report now names the process.
6. **Options** tab: **Restore recommended options** when done.

If the app closes to the Android home screen at any time: open it again,
**Setup** tab: **Recover interrupted reports**, **Play** tab: **Reports /
export**, export what was recovered.

## Still open

- **Navigation inside missions.** A mission map has no navigation data, so
  enemies there do not find their way around walls and corners. Making that
  data for the mission maps (there are 5,105) is the next piece of work on
  missions; what you see in launch A decides how urgent it is.
- **Android closing the app at the character list** (0.13.85 once, 0.13.89
  once). Not prevented by this version. It loses no saved data; starting
  again works.
- A hero from another zone than the prepared one waits about 3¾ minutes
  after Enter Game (1½ min for the files of his zone, 2¼ min for the zone
  server). The hero played last goes straight in.
- Not supported: deleting a hero in the character list, and two heroes in
  one launch (save, **Finish**, then **Play** again).

## Report

The exports and what you saw. Fields I will read:

- Launch A: `character_zoning.transfers` (`mission`, `request_to_arrival_ms`),
  the app's result (`passed`, `status`), the mission server's console
  (`character-zoning-generation-*-console-tail.txt`).
- Any launch: `operation.log` (`guest_memory_sample` with `busy`,
  `MemFree`, `Dirty`, `io_pressure`), `lifecycle` (`trim_memory`),
  `android_process_exit_history`.
- A cleanup failure: `wine_process_cleanup.permission_observations` (`name`,
  `parent_name`, `parent_is_this_session`, `resolution`).

Details: `HANDOFF-X86.md`, section "0.13.91 (106)".

CI at `0862c9669`: build 46178065718; runtime 46185679720; mission
46188837614; APK 46191999638 (93,958,658 bytes, sha256
`2fb7ca9c72301ea37e2ff22ad0b54b8d21ba6970c8facd6fcd6a0d1def990ffd`, signer
unchanged; downloaded and hashed; 53 guest files equal the commit).
