# Thor test: COH Atlas Gameplay 14.0.10 (ARM64 client): vendor powers off the hero's list, memory relief, the game's look

14.0.10 answers your reports of 2026-12-15 on 14.0.9. It installs over 14.0.9
(version code 125 after 124). The game client, the zone server and the app
changed.

## What your exports showed

- **Making a hero in a session works.** Iledrion played in Atlas Park;
  Trallen was made in the creator and entered Nova Praetoria; the session
  took Trallen as its hero two seconds later, with Iledrion's saved data
  checked. Trallen was saved.
- **The companion works on the Thor at least as far as the map picture**:
  the game wrote Nova Praetoria's map (1024 by 1024) on the first try.
- **Android closed the app eight seconds after the switch** ("low memory"
  record, no crash in the app, about 4.9 GB still reclaimable). Atlas Park's
  zone server was still loaded beside Nova Praetoria's. Android had also sent
  its "memory critical" warning. The same record as on 2026-12-14, and as
  three closes in November. I still cannot prove the cause.
- **Trallen's extra powers were not real.** The zone server removed one
  vendor power at his first login and never gave another. The game client
  was granting the vendor's costume powers and pets to its own copy of the
  hero, because only the servers had been told the vendor is on.

## What is new

- **Vendor powers are off the hero's list unless the vendor gave them.** The
  client follows the same list as the server. A badge's reward no longer
  gives a vendor power either (the jump pack and a rocket pack came that
  way); the rocket pack is now on the vendor's travel list (109 powers).
- **The zone a hero leaves behind is stopped** when another hero enters a
  different zone, to give its memory back at that moment. Going back to the
  first hero starts its zone again (a minute or two).
- **Memory evidence.** Every ten-second sample now names the largest
  processes and the kernel's reclaim counts, so the next close, if there is
  one, says who held the memory.
- **The game's look.** The menu and the second-screen panel use dark blue
  pills with a bright blue rim, white condensed lettering and pale blue
  headings. The speech bubbles and hand-lettering are gone.

## Not fixed

- **The "low memory" close itself.** This release removes one large block of
  memory at the moment it happened and records more; it may happen again.
- Heroes that already hold real vendor powers keep them until given back.
- Contacts on the companion map, fog, mission-interior maps: as in 14.0.9.

## What CI showed, and what only the Thor can show

- **Everything builds and the tested paths still play**, each on the first
  try: two heroes and both switches (run 49641061644); mission, controller
  and screen (49650383290); a new hero, reopen, save and logout
  (49657383103).
- **The released file**: the client and the zone server in the APK both
  carry the vendor's list and the switch.
- **Desktop tests**: the client and server lists are one list; a zone left
  behind is stopped and the occupied or a starting one is not; the memory
  line names the largest processes and the reclaim counts.

Not shown anywhere: the client's power list with the vendor on (no test
reads it); a hero switch between two zones (CI's two heroes are both in
Atlas Park, so nothing is stopped there); whether stopping the zone left
behind prevents the close; the new look on a screen.

## Steps (update in place: no uninstall; nothing to import)

1. Install 14.0.10 over 14.0.9.
2. Look at the menu: do the buttons, tabs and lettering feel like the game's
   windows? Say what to change (colour, size, weight).
3. **Setup** tab: **Set up / update runtime**, wait for **Runtime ready**.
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

5. **Play** with Trallen. Powers window: are the costume powers and pets
   gone? Is anything there that he should not have? (Name it.)
6. Second screen: the same look as the menu? Powers, Inspirations, Map,
   Items as on 14.0.9: say what works and what does not; you have not told
   me yet how the panel behaved.
7. Quit to the character list, enter with a hero in another zone (Iledrion
   in Atlas Park). Does the game carry on? Then back to Trallen: his zone
   starts again; how long does it take?
8. Play as long as you like. If Android closes the app: open it, **Setup**
   tab: **Recover interrupted reports**, **Play** tab: **Reports / export**,
   and send everything; this build's samples will name the processes.

## Still open

- The app closing while you arranged the controller (2026-12-14): not
  explained either; the same record.
- 14.0.6 ring arranger, 14.0.8 asset checklist, 14.0.9 accolades at level 3:
  not reported on yet.
- The left stick still types W, A, S and D into an open chat line.

## Report

The export, and what you saw at steps 2 and 5 to 8. Lines I will read:
`guest_memory_sample` (`largest`, `reclaim`), `hero_switched`
(`zones_stopped`), `trim_memory`, the exit records.

CI at `9d60aa7a3`, every run first try: build 49620611998; switches
49641061644; mission and controller 49650383290; runtime 49657383103; APK
49664313972 (94,143,064 bytes, sha256
`d30f790e302cb18ae0c096c8c63f2722b3ba19581d1cf3ccd6c25a4da9f060ed`,
signer unchanged; downloaded and hashed; 54 guest files equal the commit).
