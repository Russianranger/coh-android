# Thor test: COH Atlas Gameplay 0.13.93 (ARM64 client): the mission marker

0.13.93 answers your second test of 0.13.91 (2026-11-28 late evening, export
052531): "abandoning and reaccepting the mission, but same result". You were
right about the marker both times. It led into the lobby building, and the
mission was never there.

## What your export showed

- **The marker pointed at the lobby building's own door.** I measured the
  star on the compass in the screenshots of both exports. Inside the lobby
  it pointed at the way out; outside it pointed back in. Your mission door
  is about 420 yards east of that building, beside the contact Fire Wire:
  the door you used on November 28.
- **Why.** The game's server does not point a marker straight at its goal.
  It asks the zone's navigation data whether the hero can get there on
  foot or by air, and if not, it points at the first door on the way. The
  navigation data I generated for Mercy Island holds 125 points with no
  links to anything. Eight of them lie where the lobby's exit puts a hero.
  Standing there, Ralakar counted as cut off from the zone, and the only
  way "out" the server knew was the lobby door. The server also keeps that
  answer until the hero next uses a door, so walking away did not help.
- **Abandoning and taking the mission again changed nothing**, because the
  mission and its door were never at fault.
- **No mission door was entered in that session** (four trips through the
  lobby door, the abandon dialog, a call to Kuzmin, then the logout), so the
  fix from 0.13.91 has still not been tried.
- Not only Mercy Island: the map pack's build report counts 857 such points
  in 31 of its 64 zones. Mercy Island has the most.

## What changed

- **The server leaves points without links out** when it looks for the
  hero's place in the navigation data. In front of the lobby it now finds a
  normal point 9 feet away, which belongs to the zone at large, and the
  marker points at the mission door. Inside a lobby the marker still points
  at the way out, as the game means it to.
- **The server records where it sends a marker**: one line for each of the
  first 64 answers of a zone, and the report sums them up per zone. If a
  marker is wrong again, the export shows what the server answered.
- From 0.13.92, which you may not have installed: a hero whose session ended
  inside a mission comes back at his mission door, not in a lobby.
- Nothing in the Android app itself changed except the version. The zone
  server (the x86 MapServer) was rebuilt. The navigation map pack is
  unchanged: nothing to import again.

## What CI showed, and what only the Thor can show

Shown on the CI machine (it plays the app's part with a script; the Android
app itself does not run there):

- The changed code, taken from the patched server source and run on a Linux
  host with stand-ins for the rest of the server: from Ralakar's place in
  front of the lobby, with an unlinked point 2.4 feet away, the request for
  the marker is answered with the mission door; from inside the lobby it is
  answered with the way out. The same test fails on the unpatched source
  (build 46231416923).
- The same lookup worked out on the real Mercy Island navigation file from
  the pack, outside the server: Ralakar's place, the lobby's four exit
  places and both of his logout places then belong to the zone at large.
- The rebuilt zone server starts, creates a hero, reopens it and saves as
  before (runtime run 46238190727, passed; zone server 365.4 s for a new
  hero, 23.7 s reopened).
- A mission still opens with the rebuilt server and the hero arrives at its
  start (mission run 46240866978, passed: CI's test mission ready in 68.7 s,
  1 arrival, 1 return, its server ended cleanly).
- The published file was downloaded and checked: its game-side files are
  the files of this commit, and the zone server inside is the rebuilt one.

Not shown in CI:

- **The rebuilt server answering a marker request on Mercy Island.** CI has
  Atlas Park only, and does not look at the compass.
- **A marker record from a running server.** CI's logs do not print the
  per-zone rows, so the first real `waypoints` rows will be in your export.
- Kuzmin's mission: CI has no zone pack.

Only the Thor can show:

- that the star points east from in front of the lobby building;
- that the mission stays open after the briefing, and what it is like
  inside.

## Steps (update in place: no uninstall; assets and the navigation map pack stay imported)

1. Install 0.13.93 over the installed version (0.13.91 or 0.13.92).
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


4. **Launch A: the marker and the mission.** Options: tick **Start mission
   maps**. **Play** tab: tap **Play**, log in, select **Ralakar**, Enter
   Game. He starts in front of the lobby building.
   - Look at the compass first. The star should now sit at **E**, not at
     the building. If you turn to face it, the marker in the world shows
     the distance, about 420 yards.
   - Follow it to the door beside **Fire Wire** and enter.
   - Expected: the mission loads and stays open after the briefing.
   - Inside, look at three things: do the enemies notice you and fight; do
     they walk towards you or stand where they are (navigation is not there
     yet); can you finish or leave through the door.
   - Leave the mission, **Save character / log out**, wait for "Saved",
     **Finish**, export.
   - If the star still points at the lobby building: export at once, then
     go east anyway. The door is where it was on November 28.
   - If the app goes back to its menu while you are inside the mission:
     export at once, then start again with Ralakar. He should be back at
     the mission door. Tell me where he was.
5. **Launch B (optional): the lobby.** With Ralakar and a mission in his
   list, walk into the lobby building and out again. Inside, the star
   should point at the way out. Outside, it should point at the mission
   again, not back at the building. Export.
6. **Options** tab: **Restore recommended options** when done.

If the app closes to the Android home screen at any time: open it again,
**Setup** tab: **Recover interrupted reports**, **Play** tab: **Reports /
export**, export what was recovered.

## Still open

- **The points without links are still in the map pack.** The server now
  steps around them. Removing them from the pack means making the pack
  again (1.4 GB to download and import), so I will do that only together
  with the next change to the pack.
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

- The marker: `launch_history.generations[].waypoints` (`count`,
  `to_a_door_on_the_way`, `last`, `last_to_a_door`: where the hero stood,
  what was asked for, what the server answered).
- Launch A: `character_zoning.transfers` (`mission`, `request_to_arrival_ms`),
  `stock_travel.mission_maps` (`starts`, `refused`, `ended`), the app's result
  (`passed`, `status`), the mission server's console
  (`character-zoning-generation-*-console-tail.txt`).
- A hero returned from a mission that is gone:
  `launch_history.generations[].mission_gone`.
- Any launch: `operation.log` (`guest_memory_sample`), `lifecycle`
  (`trim_memory`), `android_process_exit_history`.

Details: `HANDOFF-X86.md`, section "0.13.93 (108)".

CI at `277cf6878`: build 46231416923; runtime 46238190727; mission
46240866978; APK 46243673459 (93,962,754 bytes, sha256
`d4086db9060a47498a91a90a806798fcc0f3888638fd1e70bcfbab9f9198c6c5`, signer
unchanged; downloaded and hashed; 53 guest files equal the commit). The file
is the same length as 0.13.92's and a different file (the hash differs).
