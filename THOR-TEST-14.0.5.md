# Thor test: COH Atlas Gameplay 14.0.5 (ARM64 client): second hero in another zone, a layout per hero, three rows of powers

14.0.5 answers your message of 2026-12-09, 22:58: "I tried logging into a
second character, but it crashed right when the zone loaded"; "we need a way
to setup control templates per character"; "I would like powers to be
displayed up to 3 rows, and that tapping on a power or existing control puts a
message showing what the power name or action is". It is a full release and
installs over 14.0.4 (version code 120 after 119).

## What your export of 14.0.4 showed

- **It was not a crash of the game: my own check ended the session, wrongly.**
  The first hero was in Mercy Island. You went to the character list and chose
  Prima; the game started Atlas Park (68 seconds) and Prima was loading into
  it. At that moment the session compared Prima's saved zone (Atlas Park) with
  the zone the session still had as current (Mercy Island, the first hero's),
  and stopped with "The game started Mercy Island for Prima, who is saved in
  Atlas Park; nothing was moved". Nothing was moved or changed for either hero.
- **Why CI did not catch it.** CI's two heroes are both in Atlas Park, so the
  two zones were always the same there. I had listed "a second hero in another
  zone" as not shown; it was the first thing to fail.
- 14.0.5 compares with the zone the hero entered. A test now runs that check
  with your two zones. CI still has no two heroes in two zones.

## What is new

- **A second hero in another zone enters** (the fix above).
- **A controller layout for each hero.**
  - The layout you have now is the **default**: a hero without its own uses it.
  - **Save** in the arranging screen with a hero in the world asks: "For
    (hero) only" or "For (hero), and as the default for heroes without their
    own layout". The bindings dialog saves for the hero in the world.
  - When another hero enters, its layout is taken and the game follows it by
    itself; nothing is typed. Expect about a second before the buttons answer.
  - **Copy from…** in the arranging screen takes the default layout or
    another hero's as a start. Nothing is kept until Save.
  - Layouts are kept by the hero's number in the saved game. If you delete a
    hero and make a new one, the new one can get the old one's layout.
  - Mouse look at entry (on or off, and its speed) is set when the game
    starts, from the layout used last. A hero whose layout differs in that
    gets it from the next launch.
- **Up to three rows of powers** in the arranging screen, each row under its
  power set's name. The arrows turn the page; **Power set…** jumps to a set's
  page.
- **Tap for the name.** A tap on a power shows its name and power set. A tap
  on a block shows what that button does alone and with LT, RT and LT + RT.
  **A second tap on the same block opens its menu** (in 14.0.4 the first tap
  did). A tap beside everything clears the line.

## What CI showed, and what only the Thor can show

- **The check itself, with your two zones** (a test, not a played session):
  a hero saved in Atlas Park that entered Atlas Park while the session's
  current zone was still Mercy Island is accepted; the same hero "entering"
  Mercy Island is still refused.
- **Two heroes in one zone, both switches, again** (run 48490510480): the
  session followed the hero that entered each time, the hero left behind had
  been saved by the game's own logout, and the final save passed.
- **The layouts, the three rows and the tap line as rules** (desktop tests of
  the app's own classes): each hero's file, the default for the others, the
  list to copy from, a refused file falling back to the default, pages of
  three rows with one power set a row, the words for a power and for a block,
  the second tap opening the menu, and Save asking whom it is for.
- **Everything 14.0.4's CI showed** (run 48497268281): layout followed without
  typing, 1280 x 720 filling the display, a mission finished and left, one
  return from the character list.
- **The usual check** (run 48502720397): a new hero, reopen, save and logout;
  zone server 369.2 s for the new hero, 20.3 s reopened.

Not shown in CI:

- **A second hero in another zone.** As above: tested as a check, not played.
- **The layouts, the three rows and the tap line on a device.** No Android
  code runs in CI; their rules run in desktop tests.
- **The game following a layout change at a hero switch.** The same mechanism
  as after Save (which you confirmed in 14.0.3), but not run at a switch.

## Steps (update in place: no uninstall; nothing to import)

1. Install 14.0.5 over 14.0.4.
2. **Setup** tab: tap **Set up / update runtime**, wait for **Runtime ready**.
   The fix is in the runtime.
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

4. **Play**, enter with the hero you played first last time (Mercy Island).
5. **Switch to Prima.** Menu, Quit, **Quit to character select**, choose
   Prima, **Enter**. Atlas Park has to start (about a minute last time).
   - Does Prima arrive in Atlas Park and can you play?
   - This is the step that failed in 14.0.4.
6. **Arranging screen** with Prima in the world:
   - Are there up to three rows of powers, each under a power set's name?
   - Tap a power: does a line name it and its set?
   - Tap a block: does the line say what the button does? Tap it again: does
     its menu open?
   - Change something, **Save**, choose "For Prima only".
7. **Switch back** to the first hero.
   - Does it arrive on Mercy Island?
   - Does it have the layout from before your change (the default)?
   - Open the arranging screen, change something else, **Save** for this hero
     only. Optional: **Copy from…** shows "The default layout" and "Prima's
     layout".
8. **Switch to Prima again.** Does Prima's own layout come back, without
   setting anything up?
9. **Save character / log out**, **Finish**. Then **Play** once more and
   enter with either hero: is its own layout there?

If the app closes to the Android home screen at any time: open it again,
**Setup** tab: **Recover interrupted reports**, **Play** tab: **Reports /
export**, export what was recovered.

## If a switch goes wrong

Export that session whatever happens. The saved heroes are not written by
anything but the game itself; if the session ends as failed after a switch,
both heroes should still be in the list at the next **Play**. Say which hero
you left, which you entered with, and what the screen showed.

## Still open

- **The vendor for veteran and costume powers** (next step).
- **The game's own Quit** ends the session as failed; use the app's
  **Save character / log out**.
- **The left stick still types** W, A, S and D into an open chat line.
- **The graphics probe folders** (6.8 GB) are not in the storage clean-up.
- **The Primalist's Upheaval forms** have no powers behind them in the game
  data; **the game's own power bars** are still drawn beside the HUD.
- Both of your 14.0.3 reports carry a line "Cache inventory: Linked private
  cache directory refused". I have not looked into it yet.

## Report

The export, and what you saw at steps 5 to 9. Fields I will read:

- Guest report: `character_reopen.heroes.switches` (each switch: the hero
  left, whether its rows were read as saved, the hero entered, its zone),
  `hero_switches`, `one_hero_per_launch.client` (`other_hero_entered`,
  `other_hero_refused`), `client_account_unlock`,
  `controller_consoleport.client.binds_files`.
- App report: `lifecycle` (`hero_switched character_id=… from=… map_id=…`).

Details: `HANDOFF-X86.md`, section "14.0.5 (120)".

CI at `6f337222c`, every run first try: build 48478278267; two heroes and
both switches 48490510480; mission, controller and screen 48497268281;
runtime 48502720397 (zone server 369.2 s / 20.3 s); APK 48508479768
(94,106,200 bytes, sha256 `3f76b4b89ea1372e447e1cf1e041336ee78184fa66457b9819437b4c92758e0d`, signer
unchanged; downloaded and hashed; 54 guest files equal the commit). Not run
for this version: the base probe, the account probe, and the 32-bit
reference build of the game patches 0139 to 0148.
