# Thor test: COH Atlas Gameplay 0.13.99 (ARM64 client): the controller layer, and the character list

0.13.99 answers your message of 2026-12-03: the controller layer from PR 13 with a
keyboard in a ring, its review, and whether you can go to the character list in a
session.

## What your export of 0.13.98 showed

- **The fix worked.** In Operative Kuzmin's mission the server left first when you
  finished and went out, the session waited, and your arrival in Mercy Island was
  seen 8.8 s later. The save at the end was verified.
- The navigation data was already installed from the earlier launch and loaded
  again (879 points).
- You had to start the mission again: the stop on December 2 came before the
  finished mission was saved.

## What is new

**The controller layer** (off until you tick it; Setup tab, under "Controller and
options button": **ConsolePort-style controller (beta)**). Tick it before Play.

| Button | No trigger | Hold LT | Hold RT | Hold LT + RT |
| --- | --- | --- | --- | --- |
| A, B, X, Y | Jump, clear target, interact, follow | First tray, slots 1 to 4 | Second tray, 1 to 4 | Third tray, 1 to 4 |
| D-pad up, right, down, left | Rings: travel, pets, windows, inspirations | First tray, slots 5 to 8 | Second tray, 5 to 8 | Third tray, 5 to 8 |
| LB, RB | Previous and next enemy | Previous and next ally | Nearest ally, assist | |
| L3 | Autorun | Keyboard | | |
| R3, View | Nearest enemy, map | | | |
| Start | This app's menu | | | |

- **Rings:** hold the D-pad direction, point with the right stick, let go. A short
  tap leaves the ring open: stick or D-pad points, A uses, B closes.
- **Keyboard:** the top of the Windows ring (hold D-pad down, push the right stick
  up, let go), or LT + L3. It opens a dialog with the Android keyboard and types
  what you write as a chat line or a slash command (Enter, your text, Enter), about
  a quarter of a second for each character, up to 64. Untick its box to type into a
  game field you selected instead.
- **Cursor:** the right stick moves it as before. For four seconds after it moved,
  and while the game shows a dialog, contact, store or reward window, A clicks and
  B is Escape.
- **Menus:** at the login screen, the character list, the creator and the level-up
  screen A clicks, B goes back, X is Enter, Y opens the text dialog and the D-pad is
  the arrow keys.
- **Interact (X)** talks to, uses or enters what is within reach. Doors that are
  part of a building (most mission doors) still need the cursor: move it onto the
  door with the right stick and press A.
- The binds load into the game each time a hero enters the world: the app types
  `/bind_load`, which takes about three seconds, and the game answers in chat.
- **ConsolePort bindings** (the button below the tick box) changes any button or
  ring slice.

**The character list in a session.** Your hero can go to the game's character list
("Quit to character select") and come back in the same launch. Until 0.13.98 the
save at the end then failed. **Another hero is refused**: the list shows a message
and lets only the hero of this launch enter; making a hero there shows the same
message and the delete button is off. To switch, make or delete a hero: enter with
your hero, use **Save character / log out** in the app, **Finish**, then **Play**.

## What the review of the controller layer changed

- At the login screen and the character list A only clicked for four seconds after
  the stick moved. The buttons are pointer buttons there now (see Menus).
- A click right after a button press could arrive as a Ctrl-click (in the tray that
  makes a power fire by itself).
- Every Ctrl-based button showed the third tray for a moment, and holding jump kept
  it up: the game's default binds Left Ctrl to that. The layer unbinds Left Ctrl
  for the hero.
- Interact took the nearest clickable thing: your own pet, or a passer-by. It skips
  your pets and prefers contacts, mission objects and doors.
- The binds were loaded once per launch; they belong to the hero, so they are
  loaded for each hero that enters.
- A state file left by an earlier launch could be read as the current state.
- Five of the project's own tests would have failed the build with the two new
  game patches.

## What CI showed, and what only the Thor can show

Shown on the CI machine (a script plays the app's part; the Android app does not
run there):

- **The controller's commands, in the game** (run 47157146785): the script
  put the app's default bind file where the app puts it, typed `/bind_load`
  and pressed five button combinations, one of each kind. The game ran the
  Interact command five times (nothing was in reach, so talking to a contact
  with it is not shown), and wrote the state the HUD reads: three trays, 15
  slots, the first one "Snap Shot", 0.9 s old when read.
- **The character list and back** (the same run, and run 47109731222): the hero
  quit to the character list, entered again, and the save at the end was
  verified with both logins counted. In the first of the two runs he had
  finished and left a mission before (ready 2.1 s after the door, enemies with
  navigation data; his arrival in the zone was seen 9.6 s after its server
  left).
- **Another hero refused** (run 47109731222): with two heroes on the account,
  the script entered with the first, quit to the list and asked for the
  second. The game refused once and showed the message; the first hero
  entered again and his save was verified. This run used the game client of
  the build before the last one; the client's source is the same in both.
- **The usual check** (run 47149445455): a new hero, reopen, save and logout.
Not shown in CI:

- **A controller.** No gamepad, no Android input, no HUD drawing and no bindings
  editor ran in CI. Those parts are tested on a desktop Java only (the button logic
  with a recording output, the drawing against stand-ins).
- **How the chords feel in play:** timing at 20 to 30 FPS, held jump while moving,
  rings during a fight.
- **The keyboard dialog** and the Android keyboard.
- **Recharge and toggle display** on the HUD.

Only the Thor can show all of that.

## Steps (update in place: no uninstall; nothing to import)

1. Install 0.13.99 over the installed version.
2. **Setup** tab: tap **Set up / update runtime**, wait for **Runtime ready**.
   Then, under "Controller and options button", tick **ConsolePort-style
   controller (beta)**.
3. **Options** tab: tap **Restore recommended options**. The options then are:

   Game login (new, above the lists; **Restore recommended options** does
   not touch it):
   - Login name and password: empty (COHLOCAL / offline) until you save one
   - Quick login: unticked until you tick it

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

4. **Launch A: the controller.** **Play**. At the login screen and the character
   list use A to click (the HUD line reads "Menus"). Enter with Ralakar.
   - A few seconds after you arrive the app types `/bind_load`; the game's chat
     says the keybinds were loaded. Wait for that before pressing buttons.
   - No trigger: A jumps (hold it), LB and RB step through enemies, R3 picks the
     nearest, B clears, View opens the map, L3 toggles autorun.
   - Hold LT: A, B, X, Y and the D-pad use slots 1 to 8 of your first tray. RT:
     the second tray. Both: the third.
   - Walk to a contact and press X. B closes the window that opens.
   - Hold D-pad up, point at a travel power you have, let go.
   - Hold D-pad right for the pet commands with a pet out.
   - Open the keyboard (D-pad down, stick up, let go), type `hello`, Send.
   - Start opens the menu. **Save character / log out**, **Finish**, export.
5. **Launch B: the character list.** **Play**, enter with Ralakar. In the game's
   menu choose Quit, then "Quit to character select" (30 seconds).
   - At the list select another hero and press the play button: a message should
     say this launch is playing Ralakar.
   - Select Ralakar, play. Walk around, then **Save character / log out**,
     **Finish**, export. Expected: the save is verified as usual.
   - Do not press **Save character / log out** while the list is showing: enter
     with the hero first.
6. If the buttons do nothing in the world, the binds did not load: Setup tab,
   **ConsolePort bindings**, **Save** loads them again. If something else feels
   wrong, untick the option on the Setup tab: the ordinary profile is back at once.

If the app closes to the Android home screen at any time: open it again,
**Setup** tab: **Recover interrupted reports**, **Play** tab: **Reports /
export**, export what was recovered.

## Still open

- **Another hero in the same launch** is refused, not followed. Following it
  means moving the session's save check, its zone servers and the app's state to
  the other hero while the game runs; say if you want it.
- **Save character / log out pressed at the character list** types into the list.
  Enter with the hero first.
- **Building doors with the Interact button**, real power icons on the HUD, a ring
  that shows the inspirations you carry: not done.
- **16 mission maps** without navigation data, **large mission maps** unentered,
  **supergroup bases** without navigation data: as in the 0.13.98 sheet.
- **Android closing the app at the character list** (0.13.85 once, 0.13.89 once).
  Not prevented. It loses no saved data; starting again works.

## Report

The exports and what you saw, above all: which buttons did nothing or the wrong
thing, whether the chat showed the keybinds message, and how the HUD sits on the
screen (size, position, anything it covers). Fields I will read:

- `controller_consoleport` in the guest report (`binds_linked`, `hud_requested`,
  `client.interact_found`, `client.interact_nothing`).
- `one_hero_per_launch.client` (`hero_remembered`, `other_hero_refused`).
- `character_zoning.reentries[]` and `character_reopen.logins_in_session` for the
  return from the character list.
- `operation.log`: `game_command_dispatch name=load_binds`, `chat_line_dispatch`.

Details: `HANDOFF-X86.md`, section "0.13.99 (114)", and
`docs/consoleport_controller_handoff.md`, section 0.

CI at `3d8576989`: build 47121246029; runtime 47149445455 (zone server
370.5 s / 24.5 s); mission, controller commands and the return 47157146785;
two heroes 47109731222 (client and data of build 47060501976); APK 47164455795
(94,040,664 bytes, sha256
`8386e1f19f18c740d4e5f1927273bdb7fcfe58ef5f0e1fdf0abe59cd75a1e585`, signer
unchanged; downloaded and hashed; 54 guest files equal the commit; the
navigation descriptor in it is 1.2.0's). Not run for this version: the base
probe, the account probe, and the 32-bit reference build of the three new
game patches.
