# Thor test: COH Atlas Gameplay 14.0.3 (ARM64 client): saving a changed controller layout

14.0.3 answers your message of 2026-12-08: "The resolution is working, no
issues there. When attempting to edit the consoleport ui, the movement worka,
but after saving it the controls mess up, the mouse doesnt engage mouse look,
the chat box continuously gets typed into, its like thw controls shift". It is
a full release like 14.0.2 and installs over it (version code 118 after 117).

## What your export of 14.0.2 showed

- **The screen size works.** The session ran at 1280 × 720: the game's window
  was 1280 × 720, and the app drew about 58 to 67 frames a second in the world.
- **The save.** The arranging screen was opened about a minute after the hero
  entered. When you saved, the app typed "/bind_load" into the game's chat
  line, once, as it was built to. After that the game never took the mouse
  look key again: its own record has the one look it started at entry and no
  other. The export does not show which key went wrong, and I could not
  reproduce the typing in CI, which runs no Android code.
- **Why that breaks everything at once.** The controller layer gives each
  command of a layout a spare key, in the layout's order. A changed layout
  therefore moves commands to other keys. On Save the app used the new keys
  at once and asked the game to follow by that typed line, and nothing told
  the app whether the game had. If the game keeps the old layout, every
  button runs what the old layout had on its new key: "like the controls
  shift". Many of the spare keys are Shift with a letter; with the chat line
  left open those are typed into it, and no command runs at all, mouse look
  included. That design was mine, and it had only ever been tested by the
  typed line arriving whole.

## What is new

- **The game follows the layout by itself.** It reads the layout's key file
  again when it changes (about twice a second) and says which one it has
  loaded. The app types nothing any more, neither when a hero enters nor after
  Save.
- **The buttons wait for the game.** After Save the buttons send nothing
  until the game names the saved layout. That should take under a second. A
  button pressed in between shows "The game is loading this layout".
- **An open chat line no longer gets the controller's keys.** While the
  game's chat line is open, the controller's commands rest and the HUD says
  "The chat line is open: B closes it". B empties and closes the line. Mouse
  look is not asked for meanwhile.
- **If the game does not answer** within 12 seconds, the app falls back to
  the old typed line once. I do not expect that on the Thor; the export would
  show it ("load_binds" in the app's event list).

## What CI showed, and what only the Thor can show

- **A changed layout, followed without typing** (run 48175024861). With the
  hero in the world and five test buttons answering, a script replaced the
  layout's key file the way Save does, with one command moved to another key,
  and typed nothing. The game reported the new file 0.4 s later and had
  loaded each file once. The moved command then ran on its new key and no
  longer on the old one.
- **The chat line is reported.** With the chat line open the game said so,
  and with it closed it said that too.
- **Everything 14.0.2's CI showed, again** (same run): a launch at
  1280 × 720 fills the display; a size asked for in the running game is kept;
  mouse look started at entry and taken over, turned by the stick and ended;
  a mission finished and left; one return from the character list. One
  difference: the script did not find the screen size message on screen this
  time (the game's own record shows the request was received and the size
  kept, which is what CI requires; the message is only reported).
- **The usual check** (run 48181490837): a new hero, reopen, save and logout;
  zone server 377.4 s for the new hero, 20.5 s reopened.
- **One failed run before these.** The first mission run (48170235092)
  stopped early: in its first session CI's own typed logout line did not take
  effect in the game. That is the same kind of failure as yours, a typed chat
  line that did not arrive, in a session that never loads a layout. I ran it
  again from the same build without any change and it passed. I have not
  found why a typed line sometimes fails; 14.0.3 stops depending on one for
  the controller, and the other typed lines (Save and log out, the Commands
  tab) are as before.

Not shown in CI:

- **The arranging screen and its Save button.** CI runs no Android code; a
  script stands in for the app and replaces the key file as Save does. The
  app's side (waiting for the game, the message, B on an open chat line) has
  desktop tests only.
- **Why the typed line failed on the Thor.** 14.0.3 removes the typing; it
  does not explain it.
- **Anything on a device.**

## Steps (update in place: no uninstall; nothing to import)

1. Install 14.0.3 over 14.0.2.
2. **Setup** tab: tap **Set up / update runtime**, wait for **Runtime ready**.
   This step matters: the fix is in the game client, which this installs.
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

   Under "Client and renderer" (**Restore recommended options** does not touch
   it): Game screen size for next launch: as you have it (1280 × 720).

4. **Play**, enter with a hero, and check the controller as it is: mouse
   look, a tray slot, jump.
5. **Arrange and save.** Open the arranging screen, change something that
   moves a command (drag one block onto another), **Save**. Then:
   - Do the two blocks do what they show now?
   - Do the other buttons still do what they did (a tray slot, jump, a ring)?
   - Does mouse look come back by itself?
   - Is the chat line untouched?
6. Save a second change straight after the first (put a power on a block),
   and check again.
7. **The chat line.** Tap into the game's chat line so that it is open, then
   press a controller button: expect the message and nothing typed. Press B:
   the line should close, and the buttons work again.
8. **Save character / log out**, **Finish**, export.
9. **If the controls are wrong after a save anyway:** press B once (in case
   the chat line is open), wait fifteen seconds, try again, and export that
   session whatever happens. Leaving to the character list and entering
   again loads the layout afresh.

If the app closes to the Android home screen at any time: open it again,
**Setup** tab: **Recover interrupted reports**, **Play** tab: **Reports /
export**, export what was recovered.

## Still open

- **Your saved layout from 14.0.2 is kept.** The layout you saved is in the
  app and is the one 14.0.3 starts with; the game loads it when the hero
  enters.
- **The left stick still types** W, A, S and D into an open chat line: only
  the buttons rest. B closes the line.
- **The graphics probe folders** (6.8 GB) are not in the storage clean-up yet.
- **A hero who is not the one saved last** starts slower; **the Primalist's
  Upheaval forms** have no powers behind them in the game data; **the game's
  own power bars** are still drawn beside the HUD; **another hero in the same
  launch** is refused; **the game's own Quit** ends the session as failed: all
  as before.

## Report

The export, and what you saw at steps 5 to 7. Fields I will read:

- Guest report: `controller_consoleport.client.binds_files` (each layout file
  the game loaded: its sum and the count of reloads), `looks`, `look_on`.
- App report: `lifecycle` (a "load_binds" entry means the app fell back to
  typing).
- The client's log lines `ARMPORT_HUD_BINDS_V1`.

Details: `HANDOFF-X86.md`, section "14.0.3 (118)".

CI at `a210d625e`: build 48150584853; mission, controller, layout follow,
screen launch and return 48175024861 (after 48170235092 failed as described);
runtime 48181490837 (zone server 377.4 s / 20.5 s); APK 48187805140 (94,093,912
bytes, sha256 `cf2ffb4cc4eea4df2f69e1da51f0b0cdd9313af39ff003713fbf6a299d2f5d6c`, signer
unchanged; downloaded and hashed; 54 guest files equal the commit; the
navigation descriptor in it is 1.2.0's). Not run for this version: the two
heroes probe, the base probe, the account probe, and the 32-bit reference
build of the game patches 0139 to 0146.
