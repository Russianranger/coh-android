# Thor test: COH Atlas Gameplay 14.0.6 (ARM64 client): actions as bubbles, rings arranged slice by slice

14.0.6 answers the controller part of your message of 2026-12-12: "similar to
the power sets, to have those actions as bubbles that can be dragged and
dropped, and the ability to edit the radial menus easily". It is a full
release and installs over 14.0.5 (version code 121 after 120). Only the app
changed; the game, its servers and the saved heroes are as in 14.0.5.

**The vendor is not in this release.** What I found for it is at the end.

## What is new, all in the arranging screen

- **List: powers / actions.** A new button in the top bar switches the rows
  of bubbles between this hero's powers and the actions: the four rings, the
  three trays' slots, movement, targeting, windows, pets, controller and
  mouse, inspirations, a group a row. Drag an action onto a block like a
  power. Tap one for its name.
- **Arranging: buttons / a ring.** A new button chooses what the lower half
  shows: the buttons as before, or one ring with its eight slices.
  - Drag a power or an action from the list onto a slice.
  - Drag a slice onto another slice to exchange them.
  - Drag a slice out of the ring to empty it.
  - Tap a slice: a line says what it holds, and "this hero does not have it"
    for a power the hero lacks. Tap it again for its menu.
  - The same button, while a ring is shown, offers **Empty the slices with
    powers this hero does not have**: one step for a travel ring with six
    powers the hero cannot use.
- An empty slice stays in the ring in play; choosing it only says "That slice
  is empty".
- With a layout per hero (14.0.5), each hero keeps its own rings. Save asks
  whom the layout is for, as before.

## What CI showed, and what only the Thor can show

- **The rules of the new arranging, in desktop tests of the app's classes**:
  every action appears once in the list, a group a row; an action dropped on
  a block is set; a power or an action dropped on a slice is set; a ring
  dropped on a slice is refused; two slices are exchanged; a slice dragged
  out is emptied; the clean-up leaves only the hero's powers; what Save
  hands over is what was arranged.
- **Nothing else moved** (the game and servers are unchanged): two heroes and
  both switches (run 48969708980), the mission, controller and screen run
  (48973700295), a new hero, reopen, save and logout (48977095571; zone
  server 378.9 s new, 20.3 s reopened). All first try.

Not shown in CI: any of this on a device. No Android code runs in CI. The
rules above (what a drop does, what is refused, what the clean-up empties,
what is saved) run in desktop tests of the app's own classes; how it looks
and feels under a finger does not.

## Steps (update in place: no uninstall; nothing to import)

1. Install 14.0.6 over 14.0.5.
2. **Setup** tab: tap **Set up / update runtime**, wait for **Runtime ready**.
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

4. **Play**, enter with a hero. Open the arranging screen.
5. **Actions as bubbles.** Tap **List: powers (tap for actions)**.
   - Do rows of action bubbles appear, each row under a group name?
   - Tap one: does the line name it?
   - Drag one onto a block: does the block take it?
   - Do the arrows turn the pages? Is anything too small to hit or to read?
6. **A ring.** Tap **Arranging: buttons (tap for a ring)**, choose the Travel
   ring.
   - Do you see eight slices? Tap one: does the line say what it holds, and
     say when this hero does not have it?
   - Drag one of this hero's powers onto a slice (switch the list back to
     powers first).
   - Drag a slice onto another, and one out of the ring.
   - Tap the Arranging button again and choose **Empty the slices with powers
     this hero does not have**. Are only this hero's travel powers left?
7. **Save** for this hero. In play, open the Travel ring: does it show what
   you arranged, and do the remaining slices work?
8. Switch to the other hero: does it still have its own rings?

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

The export, and what you saw at steps 5 to 8. Fields I will read:

- Guest report: `character_reopen.heroes.switches` (each switch: the hero
  left, whether its rows were read as saved, the hero entered, its zone),
  `hero_switches`, `one_hero_per_launch.client` (`other_hero_entered`,
  `other_hero_refused`), `client_account_unlock`,
  `controller_consoleport.client.binds_files`.
- App report: `lifecycle` (`hero_switched character_id=… from=… map_id=…`).

## The vendor: where it stands

You asked for the powers that come from veteran rewards to be taken off the
heroes and offered by a vendor in Atlas Park and Mercy Island, free.

- What a hero gets today, and why: "Unlock all content" makes the one account
  own every store product. The game then gives every hero 40 costume powers
  and about 40 more (prestige travel powers and jump packs, vanity and combat
  pets, the store's travel powers, a few others). Your second hero had 107
  saved powers, 42 of them of this temporary kind.
- The game's own stores cannot sell powers; they sell enhancements,
  inspirations and the like. What can give a power is a conversation with a
  character: a page of it can hand out a reward, and a reward can be a power.
- So the vendor will be a character you talk to, with a list to pick from.
  It can be added either as game data (which the fast zone start is built
  from, so that route touches a lot) or by the server itself placing the
  character and running the conversation. I have not chosen yet, and nothing
  is built.
- The powers will only be taken away in the release that has the vendor.

Details: `HANDOFF-X86.md`, section "14.0.6 (121)".

CI at `277719ba2`, every run first try: build 48961675626; switches
48969708980; mission and controller 48973700295; runtime 48977095571;
APK 48980524902 (94,106,200 bytes, the same size as 14.0.5 and a
different file: sha256 `b0c81ecc839ddce9b0e8e2143c70f1cc1539136b2b14d1d9d3b708c175a474af`,
signer unchanged; downloaded and hashed; 54 guest files equal the commit).
