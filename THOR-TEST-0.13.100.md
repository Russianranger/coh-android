# Thor test: COH Atlas Gameplay 0.13.100 (ARM64 client): the game's pictures on the HUD, and mouse look

0.13.100 answers your message of 2026-12-03 (13:46): the powers' own pictures on the
controller HUD, and a way to switch the right stick between mouse look and a free
cursor, with the cursor hidden and held at the middle in mouse look.

## What your export of 0.13.99 showed

- **The controller layer ran.** The binds were linked and loaded when Ralakar
  entered Mercy Island. Interact (X) was pressed twice and found nothing in reach
  both times; if you were standing at a contact or a door then, say so.
- **The character list and back worked.** You went to the list at 19:38:42 and
  were back in the world at 19:39:15; the session counted the second login.
- **Frame rate:** 60 FPS at the median of 88 five-second samples.
- **The session ended through the game's own Quit** ("Exit Now"). The app took
  the closed game for a failure and verified no save. The game normally saves a
  hero who quits that way (this export does not show it either way), but the app
  only checks the save after **Save character / log out**, so that is the route
  to use.

## What is new

**The game's pictures on the HUD.** Each tray slot shows the picture the game's own
tray shows for it: powers, inspirations and macros (0.13.99 showed initials for
powers and a number for the rest). A button or ring slice bound to a power or an
inspiration by name shows its picture too, once your hero has that power or
carries that inspiration. Recharge still sweeps over the picture; a toggle that is
on still has the dashed ring. The pictures arrive over the first seconds in the
world; until then a slot shows its initials.

**Mouse look and the free cursor.** The right stick has two modes:

| | Mouse look | Free cursor |
| --- | --- | --- |
| Right stick | Turns the camera | Moves the cursor, as in 0.13.99 |
| Cursor | Hidden, held at the middle | Shown |
| A, B without a trigger | Jump, clear target | The same; click and Escape for 4 s after the stick moved |
| HUD line | "Mouse look" | "Free cursor" |

- **R3 switches** between the two. The small R3 icon shows an eye in mouse look and
  an arrow in free cursor. **Nearest enemy moved from R3 to LT + R3.**
- A hero entering the world starts in mouse look, a few seconds after the
  `/bind_load` line (the switch itself is a bind).
- **The cursor comes by itself** while the game shows a dialog, contact, store,
  trade, reward, map choice or defeat window, and mouse look returns when it
  closes. Other windows (powers, enhancements, map, chat) need R3.
- **A touch on the screen** in mouse look switches to the free cursor; that first
  touch is not passed to the game.
- When the cursor comes back it is at the middle of the screen.
- The left stick is unchanged: forward and back, and left and right step sideways
  (the game's default A and D). With the right stick turning, that is a twin-stick
  layout.
- **Settings** (Setup tab, **ConsolePort bindings**): "The right stick starts in
  mouse look" (on), and the fastest turn in degrees a second (180; 60 to 360).
  Looking up and down runs at three fifths of that. Up on the stick looks up; the
  game's own "invert mouse" option turns that around.

| Button | No trigger | Hold LT | Hold RT | Hold LT + RT |
| --- | --- | --- | --- | --- |
| A, B, X, Y | Jump, clear target, interact, follow | First tray, slots 1 to 4 | Second tray, 1 to 4 | Third tray, 1 to 4 |
| D-pad up, right, down, left | Rings: travel, pets, windows, inspirations | First tray, slots 5 to 8 | Second tray, 5 to 8 | Third tray, 5 to 8 |
| LB, RB | Previous and next enemy | Previous and next ally | Nearest ally, assist | |
| L3 | Autorun | Keyboard | | |
| R3 | **Mouse look / free cursor** | **Nearest enemy** | | |
| View | Map | | | |
| Start | This app's menu | | | |

If you saved your own bindings in 0.13.99, they are kept; the switch is put on R3
if R3 still had "Nearest enemy", else on R3's first free trigger set.

## How mouse look works here, and what follows from it

The app can only tell the game where the pointer *is*, not how far it moved, so a
pointer pushed to the edge of the screen cannot turn further. In mouse look the
app instead holds the pointer at the middle and shifts it by as much as the stick
is pushed, and the game (client patch 0143) turns the camera at a speed read from
that shift. Two things follow:

- **The app's menu ends the look.** The game ends a look it hears nothing from
  for a second and a half, so that a menu or a closed app can never leave the
  camera turning. While Start is open the game is out of mouse look; within about
  a second after you close the menu it returns.
- **A very slow turn has steps.** The slowest turn is about 2 degrees a second at
  the default speed.

## What CI showed, and what only the Thor can show

Shown on the CI machine (a script plays the app's part; the Android app does not
run there):

- **The game's pictures** (runs 47225104159 and 47232827294): for a new hero
  with five powers in his trays the game wrote five picture files, 32 by 32
  pixels each, none refused, and named a picture for each of the 15 tray slots.
  One file was printed into the log; I decoded and looked at it: the Archery
  icon of his first power, the right way up and in the right colours.
- **Mouse look, in the game** (run 47232827294): the script did what the app
  does: pointer to the middle, the look-on bind, and the game reported the look
  within a tenth of a second. With the pointer held at full push to the right
  for four seconds the camera turned 234 degrees and not at all up or down;
  the look-off bind ended it. Switched on again and then sent nothing, the
  game ended the look by itself. (234 and not 720 degrees: the CI machine draws
  about three frames a second and the game counts at most a tenth of a second
  per frame. Below 10 FPS the turn is slower than set; at the Thor's frame
  rates it is not.)
- **That check failed once first** (run 47225104159), through my test script,
  not the game: the script paused for seconds between its steps without
  sending the pointer, and the game ended the look in that pause, as it is
  built to. The run that passed used the same game build with the corrected
  script.
- **A finished mission, and the character list and back**: as in 0.13.99
  (mission left, arrival seen 8.9 s after its server ended, run 47225104159;
  return from the character list counted, run 47232827294).
- **The usual check** (run 47218822023): a new hero, reopen, save and logout.
Not shown in CI:

- **Anything on a device.** No controller, no HUD drawing, no parked pointer of
  the Android app ran in CI. The button logic, the pointer's place for each stick
  position and the picture files' reading are tested on a desktop Java only.
- **How the look feels:** the speed, the curve, the smoothness at 20 to 60 FPS,
  whether the camera drifts with the stick at rest.
- **The pictures on the HUD as drawn**, and how they look scaled up.

Only the Thor can show all of that.

## Steps (update in place: no uninstall; nothing to import)

1. Install 0.13.100 over the installed version.
2. **Setup** tab: tap **Set up / update runtime**, wait for **Runtime ready**.
   "ConsolePort-style controller (beta)" stays as you left it (ticked).
3. **Options** tab: tap **Restore recommended options**. The options then are:

   Game login (above the lists; **Restore recommended options** does not touch it):
   - Login name and password: empty (COHLOCAL / offline) until you save one
   - Quick login: as you left it (ticked in your last test)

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

   Your last launch had **Start mission maps** ticked as well; tick it again if
   you want to enter a mission in this test.

4. **Launch A: pictures and mouse look.** **Play**, enter with Ralakar.
   - The app types `/bind_load`; a few seconds later the cursor disappears and the
     HUD line reads "Mouse look". Until then the right stick moves the cursor.
   - **Pictures:** within about ten seconds the LT, RT and LT + RT icons should
     be your tray's pictures. Hold LT and compare the eight big icons with slots
     1 to 8 of the game's first tray. Check a pet command macro if you have one in
     a tray.
   - **Look:** turn with the right stick, slowly and at full push, and look up and
     down. Let go: the camera should stand still. Walk with the left stick while
     turning.
   - Fight something: LT/RT powers while turning; LB and RB still step through
     enemies; LT + R3 picks the nearest.
   - **R3:** the cursor appears at the middle and the stick moves it. Open the
     powers window (D-pad down, ring), move the cursor into it and click with A
     (A clicks for four seconds after the stick moved). R3 again: mouse look.
   - Talk to a contact (X): the cursor should come by itself, A clicks, and mouse
     look should return when the window closes.
   - In mouse look, touch the screen once: free cursor. R3 to go back.
   - Start, wait three seconds, close the menu: mouse look should return within
     about a second.
   - Rings in mouse look: hold D-pad up and point with the right stick; the camera
     should rest while the ring is open.
   - **Save character / log out**, **Finish**, export.
5. **Launch B (optional): the settings.** Setup tab, **ConsolePort bindings**: set
   the turning speed to what Launch A made you want (lower if it was too fast),
   **Save**. **Play**, try it, **Save character / log out**, **Finish**, export.
6. If mouse look misbehaves (the camera turns by itself, the cursor does not come
   back, R3 does nothing): press R3 or touch the screen for the free cursor; if
   that does not help, Start, Setup tab, **ConsolePort bindings**, untick "The
   right stick starts in mouse look", **Save**. The layer then works as in
   0.13.99 until you press R3.

If the app closes to the Android home screen at any time: open it again,
**Setup** tab: **Recover interrupted reports**, **Play** tab: **Reports /
export**, export what was recovered.

## Still open

- **Another hero in the same launch** is refused, not followed (0.13.99).
- **Quitting through the game's own Quit** ends the session as failed in the app
  (see the top). Not changed here; say if you want the app to treat it as a
  normal end and check the save.
- **Save character / log out pressed at the character list** types into the list.
- **Building doors with the Interact button**; a ring that shows only the
  inspirations you carry: not done. (A ring slice for an inspiration you do not
  carry keeps its plain icon.)
- **Turning with the keys Q and E** has no button; mouse look replaces it.
- **16 mission maps** without navigation data, **large mission maps** unentered,
  **supergroup bases** without navigation data: as in the 0.13.98 sheet.

## Report

The exports and what you saw, above all: whether the pictures are the right ones
and the right way up, how the turning feels (too fast, too slow, jumpy, drifting),
whether the cursor came and went when it should, and anything that turned the
camera without the stick. Fields I will read:

- `controller_consoleport.client` in the guest report: `icons_written`,
  `icons_refused`, `look_on`, `look_off`, and `looks[]` (`why`, `frames`,
  `yaw_degrees`, `pitch_degrees` for each look that ended).
- `operation.log`: `game_command_dispatch name=load_binds`.
- The client's log lines `ARMPORT_HUD_ICON_V1` and `ARMPORT_STICK_LOOK_V1`.

Details: `HANDOFF-X86.md`, section "0.13.100 (115)", and
`docs/consoleport_controller_handoff.md`, section 0.

CI at `96e38c197`: build 47198193909; runtime 47218822023 (zone server
382.8 s / 24.6 s); mission with the picture check 47225104159 (failed on the
look check, see above); pictures, mouse look and the return 47232827294 (the
build's client and data, test script of `dc164a523`); APK 47238012172
(94,057,048 bytes, sha256
`f7e9339dd29d568ffed9a6514c1d1f95573e439f357b0f91e2d09dccc1d72abb`, signer
unchanged; downloaded and hashed; 54 guest files equal the commit; the
navigation descriptor in it is 1.2.0's). Not run for this version: the two
heroes probe, the base probe, the account probe, and the 32-bit reference
build of the game patches 0139 to 0143.
