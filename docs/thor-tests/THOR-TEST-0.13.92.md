# Thor test: COH Atlas Gameplay 0.13.92 (ARM64 client): back at the mission door

0.13.92 answers your first test of 0.13.91 (2026-11-28 evening, exports
022429 and 022450): the game had put Ralakar in a different building from
his mission. Your second export (052531) showed one more fault, which this
version does **not** fix: near that building the mission marker points the
wrong way. 0.13.93 is being built for that. The mission itself has still not
been tried since the fix in 0.13.91, and it can be reached now (step 4).

## What your export showed

- **No mission was asked for in that session.** The game never requested a
  mission map, so the 0.13.91 fix did not get its turn.
- **Why Ralakar woke up indoors.** When 0.13.90 cut the session on November
  28, his saved record still said "entering a mission". On this login the
  mission no longer existed. The zone server then looked for a mission start
  point in the zone itself, and Mercy Island has 12 of them. The one it
  picked is in an Arachnos office lobby about 1,300 feet from his mission.
- **Why its doors said "You cannot enter".** They are mission doors for
  other missions. The client log has the message three times. That is the
  game's normal answer at a door that is not yours.
- **Where his mission door is.** The door you used on November 28, right
  beside the contact Fire Wire, about 420 yards east of the lobby building.
- **The marker is wrong there, as you said.** In both sessions the star on
  the compass points at the lobby building's own door: inside the lobby at
  the way out, outside at the way back in (measured on the two screenshots
  in your exports). The server works the marker out from the navigation
  data I generated for Mercy Island. That data holds 125 points with no
  links to anything, eight of them where the lobby's exit puts a hero. A
  hero standing on one counts as cut off from the rest of the zone, and the
  only way "out" the server knows is the lobby door. The server also keeps
  that answer until the hero next uses a door, so the marker stays wrong
  while he walks away.
- **Abandoning and taking the mission again (052531) changed nothing**,
  because the mission and its door were never the fault.
- **Where he is now.** Saved outside the lobby building, in the open. The
  save was verified.

## What changed

- **A hero whose session ended inside a mission comes back at the mission
  door**, facing away from it, as if he had just walked out. Before, the
  zone server could put him at any mission start point of the zone, or in
  zones without one show an error.
- When that happens the zone server writes one line, and the report shows
  it, so I can see it in an export.
- Nothing in the Android app itself changed except the version. The zone
  server (the x86 MapServer) was rebuilt.
- **Not changed: the marker.** This version was built before your second
  export.

## What CI showed, and what only the Thor can show

Shown on the CI machine (it plays the app's part with a script; the Android
app itself does not run there):

- The changed function, taken from the patched server source and run on a
  Linux host with stand-ins for the rest of the server: a hero flagged as
  entering a mission on a zone is put at his saved place, turned around; a
  mission map still starts its hero at the mission start. The same test
  fails on the unpatched source (build 46217676673).
- The rebuilt zone server starts, creates a hero, reopens it and saves as
  before (runtime run 46224426610, passed; zone server 368.9 s for a new
  hero, 23.6 s reopened).
- A mission still opens with the rebuilt server and the hero arrives at its
  start (mission run 46227043455, passed: CI's test mission ready in 71.4 s,
  1 arrival, 1 return, its server ended cleanly).
- The published file was downloaded and checked: its game-side files are
  the files of this commit, and the zone server inside is the rebuilt one.

Not shown in CI:

- **The rebuilt server with a hero in that state.** CI's sessions end by
  logout, so no CI hero is ever saved as "entering a mission".
- **The mission marker.** CI does not look at the compass, and its Atlas
  Park data is not the Mercy Island data.
- Kuzmin's mission: CI has no zone pack.

Only the Thor can show:

- that the mission stays open after the briefing, and what it is like
  inside;
- where a hero comes back after a session that ends inside a mission.

## Steps (update in place: no uninstall; assets and the navigation map pack stay imported)

1. Install 0.13.92 over the installed version.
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
   tab: tap **Play**, log in, select **Ralakar**, Enter Game. He starts
   outside the Arachnos lobby building. **Ignore the mission marker**: it
   points back at that building. Turn until the compass reads **E** and go
   about 420 yards east (very slightly north) to the door beside the
   contact **Fire Wire**, the door you used on November 28. Enter.
   - Expected: the mission loads and stays open after the briefing.
   - Inside, look at three things: do the enemies notice you and fight; do
     they walk towards you or stand where they are (navigation is not there
     yet); can you finish or leave through the door.
   - Leave the mission, **Save character / log out**, wait for "Saved",
     **Finish**, export.
   - If the app goes back to its menu while you are inside: export at once,
     then start again with Ralakar. He should now be back at the mission
     door. Tell me where he was.
5. **Launch B (optional): any hero, no test options.** If "Runtime cleanup
   needs attention" appears after a session, export **before** the
   force-stop; the report names the process.
6. **Options** tab: **Restore recommended options** when done.

If the app closes to the Android home screen at any time: open it again,
**Setup** tab: **Recover interrupted reports**, **Play** tab: **Reports /
export**, export what was recovered.

## Still open

- **The mission marker near the lobby building** (and wherever else a hero
  stands on one of the unlinked points: 31 of the 64 zones in the pack have
  some, 857 in all). Fix in 0.13.93: the server will leave such points out
  when it looks for the hero's place in the navigation data.
- **The mission itself.** Not yet seen staying open on the Thor.
- **Navigation inside missions.** A mission map has no navigation data, so
  enemies there do not find their way around walls and corners. Making that
  data for the mission maps (there are 5,105) is the next piece of work on
  missions; what you see in launch A decides how urgent it is.
- **Android closing the app at the character list** (0.13.85 once, 0.13.89
  once). Not prevented. It loses no saved data; starting again works.
- A hero from another zone than the prepared one waits about 3¾ minutes
  after Enter Game. The hero played last goes straight in.
- Not supported: deleting a hero in the character list, and two heroes in
  one launch (save, **Finish**, then **Play** again).

## Report

The exports and what you saw. Fields I will read:

- Launch A: `character_zoning.transfers` (`mission`, `request_to_arrival_ms`),
  `stock_travel.mission_maps` (`starts`, `refused`, `ended`), the app's result
  (`passed`, `status`), the mission server's console
  (`character-zoning-generation-*-console-tail.txt`).
- A hero returned from a mission that is gone:
  `launch_history.generations[].mission_gone`.
- Any launch: `operation.log` (`guest_memory_sample`), `lifecycle`
  (`trim_memory`), `android_process_exit_history`.

Details: `HANDOFF-X86.md`, section "0.13.92 (107)".

CI at `7836280d3`: build 46217676673; runtime 46224426610; mission
46227043455; APK 46229719925 (93,962,754 bytes, sha256
`f880055790f367f07282a840e257f9b170bdded3ea8d053bc9cd1f39280f53ad`, signer
unchanged; downloaded and hashed; 53 guest files equal the commit).
