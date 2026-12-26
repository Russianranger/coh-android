# Thor test: COH Atlas Gameplay 14.0.7 (ARM64 client): the VIP Vendor

14.0.7 answers your message of 2026-12-12 08:32: "Take everything as planned
… build the vendor as planned". It is a full release and installs over 14.0.6
(version code 122 after 121). The zone server and the client changed; the app
itself is as in 14.0.6, whose arranging screen you have not reported on yet.

## What is new

- **The Merit Vendors are now the VIP Vendor.** The one by the statue in
  Atlas Park (two stand there) and the one in Mercy Island. Talking to one
  opens a list instead of the old store. Everything is free.
- **Five lists, 108 powers:** costume powers (40), travel powers (21: the
  prestige sprints, jump pack, Ninja Run, Beast Run, the rocket and hover
  boards, the teleports), pets (28), veteran powers (9), others (10). Eight
  a page. A power you hold is marked; choosing it gives it back, choosing
  one you lack gives it to you. One entry takes a whole page at once.
- **The game no longer hands these out by itself.** With the vendor on, the
  account does not count as owning the 77 store products behind them, so no
  login and no level-up gives them.
- **One removal per hero.** The first time each existing hero enters the
  game on 14.0.7, every one of the 108 that hero holds is taken away, the
  veteran ones too, as you chose. It happens once (the hero is marked); what
  you then take from the vendor stays.
- The vendor is on whenever the Fast server is (the recommended setting). It
  does not need "Unlock all content".

## What you will notice that is not a fault

- **Empty tray slots and controller buttons** where a removed power sat.
  Take the power back at the vendor and put it back, or clear the slot.
- **The map and the name over a vendor's head may still say "Merit
  Vendor".** The server names it VIP Vendor; where the client draws the name
  from its own text, I have not changed it. Tell me which you see.
- Creation-time power sets, archetypes and costume pieces are not touched.

## What CI showed, and what only the Thor can show

- **The vendor's functions ran on a server built from this code**: at a new
  hero's login all 108 powers were known to the server, one costume power
  was taken and given back, one veteran power was taken (run 49011520752,
  the commit before the last; its console is printed because that run
  failed).
- **Why it failed, and the fix**: the mark for "removal done" was not kept,
  so the removal ran at every login and the saved powers changed between
  sessions. The mark is now one the game stores. With it, the same test
  passed: saved powers equal at reopen, two heroes and both switches (run
  49025383011). A passing run does not print the server console, so that the
  removal then ran once is concluded from the equal rows, not read.
- **Nothing else moved**: mission, controller and screen run (49030115050);
  a new hero, reopen, save and logout (49033362557). Both first try.
- **The released file**: the zone server inside the APK carries the vendor
  (its name, the 108 power names, the switch).

Not shown in CI: the conversation itself. No test walks to the vendor and
taps through the pages; CI ran the same take and give-back functions the
pages call, at login, on a new hero (one costume power taken and given back,
one veteran power taken, and the saved rows unchanged at the next login).
Also not shown: the one removal on a hero that holds dozens of these powers
(CI heroes are new), Mercy Island, and anything on a device.

## Steps (update in place: no uninstall; nothing to import)

1. Install 14.0.7 over 14.0.6.
2. **Setup** tab: tap **Set up / update runtime**, wait for **Runtime ready**.
   This release needs it: the zone server is new.
3. **Options** tab: tap **Restore recommended options**. The options then are:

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

4. **Play**, enter with the hero that had the many extra powers.
   - Are the costume, pet and prestige powers gone from the Powers window?
   - Are the hero's own power sets, inherent powers and accolades all there?
   - Did entering take longer than usual, or stall?
5. Go to the statue in Atlas Park and talk to a Merit Vendor.
   - What name does it show? Does the list open instead of a store?
   - Open each of the five lists; turn a page forward and back.
   - Take one costume power, one travel power, one pet and one veteran
     power. Does each appear in the Powers window, and work?
   - Give one back. Is it gone?
   - Try the entry that takes a whole page.
   - Does **Leave** close it, and can you talk to it again?
6. **Save character / log out**, **Play** again with the same hero.
   - Are the powers you took still there, and nothing else come back?
7. Enter with the second hero: are its extras gone too, once?
8. If you have a villain in Mercy Island: the same at its vendor.
9. Level up once if it is near: does any removed power come back?

If the app closes to the Android home screen at any time: open it again,
**Setup** tab: **Recover interrupted reports**, **Play** tab: **Reports /
export**, export what was recovered.

## If something is refused or missing

Say which power and what the vendor said. A power the game's data will not
give (one tied to an archetype, say) is reported in the conversation as not
given; I have not tried all 108 one by one.

## Still open

- 14.0.6: actions as bubbles and the ring arranger, not yet tested by you.
- **The game's own Quit** ends the session as failed; use the app's
  **Save character / log out**.
- **The left stick still types** W, A, S and D into an open chat line.
- **The graphics probe folders** (6.8 GB) are not in the storage clean-up.
- "Cache inventory: Linked private cache directory refused" in your 14.0.3
  reports: not looked into yet.
- CI has no test with two heroes in two zones (your 14.0.5 result is the
  evidence for that fix).

## Report

The export, and what you saw at steps 4 to 9. Fields I will read:

- Server console in the export: lines starting `ARMPORT_VIP_VENDOR_V1`
  (`reset db_id=… removed=… known=108 catalogue=108`, once per hero).
- Guest report: `vip_vendor_changes`, `character_reopen`,
  `client_account_unlock`.

CI at `026017846`: build 49015584831; switches 49025383011; mission and
controller 49030115050; runtime 49033362557; APK 49036879896 (94,114,392
bytes, sha256 `8048b060eb8e51902b07457d2979bec57bbabaf60beef9313667e2f372a4bab4`,
signer unchanged; downloaded and hashed; 54 guest files equal the commit).
Before it: probes 48998147121 and 49011520752 failed on the saved powers
changing (two fixes, two rebuilds).
