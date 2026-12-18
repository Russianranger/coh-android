# Thor test: COH Atlas Gameplay 14.0.8 (ARM64 client): vendor powers stay away, Set level, Controller tab, comic menu, asset checklist

14.0.8 answers your notes of 2026-12-13 after 14.0.7 on the Thor. It is a full
release and installs over 14.0.7 (version code 123 after 122). The zone
server, the client and the app changed.

## What is new

- **The vendor's powers stay away.** Your export showed that every power you
  gave back by hand was in the vendor's list: the game had handed 14 of them
  back (Ninja Run, the jump pack, the rocket pack, Mission Teleport, Glide,
  Mini Snow Beast, Snowball, Self Destruction, LKT Remover, Vanguard MVAS,
  Renewal of Light, Mystic Fortune, Secondary Mutation, Shadowy Presence).
  Their rule accepts an old "pack" flag the local account carries, besides
  the store product I had blocked. The automatic grant now skips every power
  the vendor holds.
- **Commands tab: Set level.** Asks for a level from 2 to 50 and types
  `/levelup_xp`. The hero gets that level's experience; you then train at a
  trainer level by level and choose powers as usual. It cannot lower a level.
- **A fifth tab, Controller.** The ConsolePort controller tick box, its
  bindings, the HUD arranger and their notes moved there from Setup, with
  the legacy "Controller mappings". The tabs are in two rows: Play, Options,
  Setup; Commands, Controller.
- **Comic look.** Every button in the menu is a speech bubble (paper, ink
  outline, a tail); the chosen tab is yellow; headings are yellow; the text
  is in Android's hand-lettered family. No font file was added.
- **Setup: asset checklist.** Under each pack's line, every part by its file
  name on the release page, ticked or crossed: `COH-Assets-1.0.0-Base.zip`,
  `-Audio.zip`, `-Zones.zip`, `-Reference.zip`, and
  `COH-Navigation-Maps-1.2.0-Part-1.zip` to `-Part-3.zip`.

## Not in this release

- **Making a new hero without leaving the session.** Still asks for Save
  character / log out first. It is next.
- **Accolade powers.** The game's own Accolades set has 20 powers and none
  has a store or veteran rule, and your heroes hold very few badges, so I
  could not tell from the export which powers you mean. Please name two or
  three as the Powers window shows them.
- A hero that still holds some of the 14 is not cleaned a second time (the
  one removal is already marked). Give them back at the vendor once; they
  should now stay away.

## What CI showed, and what only the Thor can show

- **The server with the two changes builds and plays**: two heroes and both
  switches with saved powers equal at reopen (run 49237108659); mission,
  controller and screen run (49243911364); a new hero, reopen, save and
  logout (49250375305). All first try.
- **The rules of the app changes, in desktop tests**: which levels the Set
  level command takes (2 to 50, plain numbers) and that the app and its
  transport agree on it; that the Controller page holds the controller
  controls and Setup no longer does; the release file names of the parts.
- **The released file**: the zone server inside the APK carries the level
  switch and the vendor.

Not shown in CI: the conversation with the vendor; a hero that held the 14
powers (CI heroes are new, and the CI account has none of the old flags as
far as I know); the level command typed into the game and what the game
answers; every app change on a device (the tabs, the bubbles, the font, the
checklist are compiled and their rules tested on a desktop, not looked at).

## Steps (update in place: no uninstall; nothing to import)

1. Install 14.0.8 over 14.0.7.
2. Look at the menu: are the buttons readable as bubbles, the text legible
   at this size, the two rows of tabs comfortable? Say what to change.
3. **Setup** tab: tap **Set up / update runtime**, wait for **Runtime ready**
   (the zone server is new). Does the list under the asset lines show seven
   parts, all ticked?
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

5. **Controller** tab: is everything for the controller there, and working
   (tick box, bindings, arranger, legacy mappings)?
6. **Play**, enter with a hero. Are the powers you gave back still gone?
   Talk to the VIP Vendor, take one of the 14 (Ninja Run), give it back.
7. **Save character / log out**, **Play**, same hero: has anything come back?
8. **Commands** tab, **Set level…**, 10. Does the game's chat answer, and can
   you train at a trainer up to 10? After a level-up: has any vendor power
   come back?
9. At level 10: **Create supergroup…** (Test option "Supergroup bases" for
   the base itself).

If the app closes to the Android home screen at any time: open it again,
**Setup** tab: **Recover interrupted reports**, **Play** tab: **Reports /
export**, export what was recovered.

## Still open

- 14.0.6: actions as bubbles and the ring arranger, not yet reported on.
- The session of your last export ended as "failed" ("window or startup
  evidence disappeared"): did you leave with the game's own Quit, or did the
  app close by itself?
- **The left stick still types** W, A, S and D into an open chat line.
- **The graphics probe folders** (6.8 GB) are not in the storage clean-up.
- "Cache inventory: Linked private cache directory refused": not looked into.

## Report

The export, and what you saw at steps 2 to 9. Fields I will read: the
server's `ArmPort:VipVendor` log lines, `account_unlock.applied` (should now
list `ARMPORT_LEVEL_COMMAND`), the saved level of the hero.

CI at `f365da3f2`, every run first try: build 49223296422; switches
49237108659; mission and controller 49243911364; runtime 49250375305; APK
49256534325 (94,118,488 bytes, sha256 `538ef82f336d4baf667919c2eac67b679cfdaff735097b86097efd618c787bd0`,
signer unchanged; downloaded and hashed; 54 guest files equal the commit).
