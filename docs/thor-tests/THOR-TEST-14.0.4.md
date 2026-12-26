# Thor test: COH Atlas Gameplay 14.0.4 (ARM64 client): another hero in the same launch, power sets, powers by set

14.0.4 answers your messages of 2026-12-08, 23:34 and 23:39: "we need the
ability to log out to character screen and play a different character, I'm
still blocked there"; "Powersets at character creation should always be
unlocked"; "There should be a way to change the powers to drag and drop based
on power set". It is a full release like 14.0.3 and installs over it (version
code 119 after 118). The vendor for veteran and costume powers (free, in Atlas
Park and Mercy Island) is the next step and is not in this version.

## What your exports of 14.0.3 showed

- **The save fix worked.** After one save the game loaded the changed layout
  by itself, nothing was typed, and mouse look came back seven times. In the
  second session the saved layout was loaded when the hero entered.
- **1280 × 720**, about 60 frames a second in the first session, 54 in the
  second.
- **The block you met.** The character list refused Ralakar because Prima had
  played in that launch. I built that refusal in 0.13.100; 14.0.4 removes it
  for saved heroes.
- **Both sessions are marked failed** only because they ended with the game's
  own Quit (still open).

## What is new

- **Another saved hero in the same launch.** In the game: Menu, Quit, "Quit to
  character select". At the list, choose another saved hero and enter. The
  session follows that hero: the game starts its zone if it is in another one
  (expect the same wait as at a launch for a zone that was not loaded), the
  app's **Save character / log out** is for that hero, and the controller HUD
  shows its powers. You can go back and forth.
- **What the list still refuses**, with a message: making a hero or deleting
  one after a hero has played, and another hero in a launch in which the
  creator was opened. For those: **Save character / log out**, **Finish**,
  **Play**.
- **Every hero starts where it was saved.** The game itself asks for the
  hero's zone; nothing moves a hero to Atlas Park.
- **Power sets at character creation are always open**: every primary and
  secondary set, every power pool and every archetype that the game's store
  sold, with "Unlock all content" on or off. Veteran rewards and costume
  pieces still follow that option.
- **Powers by power set in the arranging screen.** The row of powers shows one
  set at a time, with its name. The arrows go from set to set, the new
  **Power set…** button jumps to one, and a block's menu ("A power of this
  hero…") asks for the set first.

## What CI showed, and what only the Thor can show

- **Another saved hero in the same launch** (run 48381793996). With two
  saved heroes, the script logged the first out to the character list, chose
  the second and pressed Play, then went back the same way. Both times the
  session followed the hero that entered; the hero that was left had been
  saved by the game's own logout (its rows were checked), and the first
  hero's final save and logout passed afterwards. Making a hero after one had
  played was still refused.
- **The creation switch is on for the game and its zone servers** (every
  run): the game and the map server both report it. CI made its heroes with
  sets that were never locked, so it did not show a formerly locked set
  being chosen.
- **A mistake in my first build of this, found by CI and fixed before
  release.** I first opened every store code beginning with the letters the
  power sets use. Those letters also belong to the store's travel powers
  (hover board, magic carpet and others), some badges and a reward table, so
  the map server handed those to every hero. In CI the game then stopped for
  about four minutes shortly after a hero entered, typed commands were lost
  and the server dropped the connection: 7 of 9 runs of that build failed
  that way (48292991239, 48296601086, 48303779765, 48308576907, 48325510020,
  48343048152, 48351047852). The release names the 28 power set codes and
  the 6 archetype codes one by one; a test compares that list with the
  game's data and checks that no power, badge or reward asks for one of
  them. With that, the three runs below passed first time. This build was
  never published.
- **Everything 14.0.3's CI showed, again** (run 48391409725): a changed
  layout followed without typing (0.2 s), the chat line reported, a launch
  at 1280 x 720 filling the display, a size asked for in the game kept,
  mouse look at entry taken over, a mission finished and left, one return
  from the character list.
- **The usual check** (run 48398358843): a new hero, reopen, save and logout;
  zone server 372.1 s for the new hero, 20.2 s reopened.

Not shown in CI:

- **A second hero in another zone than the first.** CI's two heroes are both
  in Atlas Park. Prima (Atlas Park) and Ralakar (Mercy Island) on the Thor are
  the first test of a switch that has to start a zone. The code path is the
  one a trip uses.
- **The app's side of the switch**: the name it shows and the hero its
  **Save character / log out** is sent for (desktop tests only).
- **The creator's lists on a device.** The check of the product codes is
  against the game's own definition files; no CI session opens a set that was
  locked.
- **The arranging screen** (no Android code runs in CI).
- **A hero left inside a mission, or a switch during a zone change.**

## Steps (update in place: no uninstall; nothing to import)

1. Install 14.0.4 over 14.0.3.
2. **Setup** tab: tap **Set up / update runtime**, wait for **Runtime ready**.
   This step matters: the changes are in the game client and the zone server.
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

4. **Play**, enter with Prima. Check the HUD and one power.
5. **Switch.** Menu, Quit, **Quit to character select**. Choose Ralakar,
   **Enter**. Mercy Island has to start: the screen can stay on the loading
   picture for a few minutes.
   - Does Ralakar arrive on Mercy Island, where it was saved?
   - Does the HUD show Ralakar's powers and villain red?
   - Do the buttons work (the layout is the same one for every hero)?
6. **Back.** Quit to character select again, choose Prima, enter.
   - Does Prima arrive in Atlas Park?
7. **Save character / log out** in the app, **Finish**. The report should
   end as passed, for Prima.
8. **Play** again and look at the character list: both heroes there, nothing
   lost. If you like, enter with Ralakar first this time and save with it.
9. **Creation** (optional, it makes a hero): **Play**, at the list choose an
   empty slot. In the creator, are sets open that were locked before (for
   example Beam Rifle, Water Blast, Titan Weapons, Staff Fighting, the
   Sorcery pool)? You can leave the creator with Back without making a hero;
   after that, this launch refuses a switch (Finish and Play clears it).
10. **Arranging screen** with a hero in the world: is the row of powers
    headed by a power set's name, do the arrows change the set, does
    **Power set…** list the sets, and does a block's menu ask for the set?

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

The export, and what you saw at steps 5 to 10. Fields I will read:

- Guest report: `character_reopen.heroes.switches` (each switch: the hero
  left, whether its rows were read as saved, the hero entered, its zone),
  `hero_switches`, `one_hero_per_launch.client` (`other_hero_entered`,
  `other_hero_refused`), `client_account_unlock`,
  `controller_consoleport.client.binds_files`.
- App report: `lifecycle` (`hero_switched character_id=… from=… map_id=…`).

Details: `HANDOFF-X86.md`, section "14.0.4 (119)".

CI at `2390bf03f`: build 48360627772; two heroes and both switches
48381793996; mission, controller, layout follow, screen launch and return
48391409725; runtime 48398358843 (zone server 372.1 s / 20.2 s); APK 48405253896
(94,102,104 bytes, sha256 `5693d6fdc9782f6422772c0ef095f09f67b5d1f8511e7dda99814a7e88af5bbd`, signer
unchanged; downloaded and hashed; 54 guest files equal the commit; the
game and the map server in it hold the list of 34 codes). Not run for this
version: the base probe, the account probe, and the 32-bit reference build
of the game patches 0139 to 0148.
