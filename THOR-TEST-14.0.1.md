# Thor test: COH Atlas Gameplay 14.0.1 (ARM64 client): arrange the controller HUD, storage in one scan, game screen size

14.0.1 answers your message of 2026-12-07 (00:27): what each controller block
holds, by menu and by drag and drop; mouse look ready when the hero enters;
storage clean-up after one scan; a changeable game resolution; the controller
HUD movable, in the hero's or villain's colour, with opacity. It is published as
a full release under the version name you gave. For Android it is the next
version after 0.13.100 (version code 116 after 115), so it installs over it.

## What your exports of 0.13.100 showed

Three exports (December 4 setup and play, December 7 play) and the storage
report of December 4.

**Broken, and changed in 14.0.1**

- **1280 x 720 ended the session** (December 7). The game switched, the display
  followed, and the app's display receiver refused it: "RFB framebuffer size
  exceeds bounds: 1280x720". It took nothing above 1024 x 768. Your install is
  not damaged by it: the app starts the game at a stated size each launch.
- **Storage clean-up was blocked by one folder.** The scan stopped at
  `rootfs/opt/coh-navigation` inside an old runtime, a folder left without any
  permissions (errno 13), reported itself incomplete, and an incomplete scan
  allows no removal. Every later attempt met the same folder.
- **What the storage holds:** 59.1 GB in 1,117,467 files and folders. 38.5 GB of
  it is the game's working state, most of it left by finished sessions: 51
  folders of login server copies, 45 of zone copies, 20 unpacked sets of server
  programs, 11 copies of the server data. Old runtimes take 11.3 GB, the
  download cache 0.7 GB, old reports 0.4 GB.
- **The hero was seen 67 seconds late on Atlas Park** (December 7, Prima). The
  game was connected at 06:02:19; the app's guest side noticed the hero in the
  world at 06:03:26, because for Atlas Park it read a log the server writes
  late. The binds and mouse look came only after that, then 4.5 seconds more.
  That is the lag you described. On other zones the wait was the 4.5 seconds.

**Broken or limited, not changed**

- **Prima needed 363 seconds from Play to the world** (goal: under 300). The
  app prepares the zone of the hero saved last (Ralakar's Mercy Island) while
  the game starts; Prima stood in Atlas Park, which was prepared only after you
  chose her. With one hero, or the hero played last, the December 4 launch
  took 188 seconds.
- **Three Primalist powers have nothing behind them.** The server's log says
  that the three forms of Upheaval (Hunter, Primal, Prowler) point to powers
  that do not exist in the game data. That is the state of the Primalist in the
  data (it was never finished by the game's makers); the powers that use it may
  do nothing.
- **The server data cache stops making copies at 16** and you have 11. Five
  more app versions or option changes without a clean-up and zone preparation
  would have gone back to the slow path without a message. The new clean-up
  removes the stale copies; the limit itself is unchanged.
- **Two force-stops on December 4** are in Android's records around the storage
  attempts. Nothing was lost by them.

**Worked** (December 4, Ralakar): controller layer on, 41 pictures written,
seven mouse looks switched on and off and turned, frame cap 60, save verified.

## What is new

### 1. Arrange the controller HUD (menu and drag and drop)

With a hero in the world: **Start**, **Setup** tab, **Arrange the controller
HUD (on the game)**. The menu closes, the HUD gets a frame and a bar appears at
the top. The game keeps running underneath; the controller's buttons do nothing
for the game until you leave.

- **Tap a block** for its menu: **A tray slot…** (first, second or third tray,
  slot 1 to 10), **A power of this hero…** (the list the game sends),
  **Another action…** (jump, interact, targeting, windows, mouse look and the
  rest), **A ring…**, **A power by name…**, **An inspiration by name…**,
  **Nothing**.
- **Drag a block onto another block** to swap what they hold.
- **Drag a power from the row of your hero's powers** onto a block. The row
  pages if the hero has more powers than fit.
- **Drag anywhere else** to move the whole HUD.
- **Showing: …** in the bar picks which trigger set you are arranging: no
  trigger, hold LT, hold RT, hold LT + RT.
- **Size − / Size +**, **Fainter / Stronger** (opacity, 30 to 100 percent),
  **Colours**, **HUD to the middle**.
- **Save** keeps it and writes the binds; **Cancel** drops every change.
  "Spare keys" counts the key combinations left for powers bound by name.

A block bound to a power by name works on any tray layout; a block bound to a
tray slot shows whatever you put in that slot in the game. Rings' slices and
the remaining settings are still in **ConsolePort bindings**.

### 2. Hero blue, villain red

The HUD's frame, labels and highlights take the side of the hero in the world:
blue for a hero, red for a villain, grey for a Praetorian. **Colours** in the
arranging bar switches between "follow the game", "hero blue" and "villain
red". The game's own pictures keep their colours.

### 3. Mouse look at the moment the hero enters

The game itself now loads the controller binds and starts mouse look when the
hero enters the world (client patch 0144); before, the app typed `/bind_load`
and pressed the look switch seconds later. The app takes the running look over.
If the app does not answer within four seconds, the game ends the look.
"The right stick starts in mouse look" (ConsolePort bindings) still decides
whether a look starts at all; a change to it counts from the next launch.

### 4. Storage: one scan, tick, remove

**Setup** tab, **Storage: see and remove old data**.

- **Scan storage** once. It removes nothing. It no longer stops at a folder it
  cannot read: it opens the folder and goes on.
- The result lists what is there and, under "Can be removed", blocks with their
  sizes: each **older runtime**, **Folders of finished sessions**, **Server
  data copies no recent session used**, **Server programs of earlier
  versions**, **Older session reports**, **Runtime download cache**. All are
  ticked except the download cache (removing it makes the next runtime update
  download again).
- **Remove ticked (n, about X)** asks once and removes them all, without
  another scan. What could not be removed is listed with the reason, and the
  rest still goes.
- Never removed: your heroes, the current runtime, the imported game data, the
  asset and navigation packs. The newest two sessions' folders, the newest
  three reports and the server data the last three sessions used stay.
- What is removed is made again when needed; the first launch afterwards can
  take longer once.

### 5. Game screen size

**Options** tab, under "Client and renderer": **Game screen size for next
launch**: 800 × 600 (as before), 1024 × 768, 1280 × 720 (wide), 1280 × 960,
1600 × 900 (wide), 1920 × 1080 (wide). It can be changed while no session
runs. The display and the game both start at that size.

- The app now also accepts a size chosen in the game's own options window, up
  to 1920 × 1200. The next launch starts at the app's setting again.
- **A larger screen costs frame rate**: the picture travels uncompressed from
  the game to the app, and 1280 × 720 is 1.9 times the pixels of 800 × 600,
  1920 × 1080 is 4.3 times. I do not know yet what that costs on the Thor.
- The session's evidence screenshots stay 800 × 600 (the top-left part of a
  larger screen).
- **ARM64 client only.** With "x86 client (fallback)" the game is still
  started at 800 × 600 (its launcher in the APK is the old one; I found this
  when checking the published APK). You use the ARM64 client.

## What CI showed, and what only the Thor can show

Shown on the CI machine (a script plays the app's part; the Android app does
not run there):

- **Binds and mouse look at entry, in the game** (run 47794609592): nothing
  typed `/bind_load` in this run. Two thousandths of a second after the script
  saw the hero connected, the game's state already said: binds loaded for this
  hero, mouse look on, side hero. The script then did what the app does: it
  held the pointer at the middle for two seconds, pushed it to the right for
  two seconds (the camera turned 108 degrees, none up or down), and pressed the
  look-off bind, which ended the look. That bind, and the five test chords
  pressed afterwards (all five answered), work only if the game loaded the
  bind file by itself.
- **The look as in 0.13.100** (same run): switched on by its bind, 198 degrees
  in four seconds at full push, off by its bind; switched on again and sent
  nothing, the game ended it by itself without a turn.
- **Pictures** (same run): five written, 32 by 32, none refused.
- **A finished mission, and the character list and back** (same run): the
  mission was finished and left, the arrival seen 9.7 s after its server
  ended; one return from the character list counted.
- **The usual check** (run 47788392571): a new hero, reopen, save and logout;
  zone server 367.0 s for the new hero, 23.6 s reopened. Both runs went through
  the changed display and launcher code at 800 × 600.
Not shown in CI:

- **Anything on a device.**
- **The late hero on Atlas Park.** The fix reads the zone server's own line
  first. Your case (a hero on Atlas Park while another hero's zone was the
  prepared one) does not occur in CI, where the only hero's zone is the
  prepared one and was read that way before. A desktop test covers the changed
  rule; the Thor shows whether Prima is seen at once.
- **A villain's or a Praetorian's colours:** CI's hero is a hero ("side 0").
- **The game at another size than 800 × 600.** No CI job starts it that way or
  switches it while it runs: the test script reads the screen at fixed places.
  What is tested, on a desktop, is that the display receiver accepts a switch
  to 1280 × 720 and paints the new frame, that the guest, the launcher and the
  app take the same six sizes and nothing else, and that touches map onto each
  size. Whether the game draws its windows well at each size, and the frame
  rate, only the Thor can show.
- **The arranging screen.** Its logic (menus, swaps, a dragged power, moving
  the HUD, Save and Cancel) runs in desktop tests against stand-ins for
  Android's views. Nothing of it was ever drawn or touched.
- **The storage screen on real storage.** The scan and the removal run in
  desktop tests on made-up folders, among them one that cannot be read, a
  removal that fails halfway, and a stop in the middle. Your 59 GB were not
  there.
- **The colours as drawn**, and the look's feel at entry at 20 to 60 FPS.

## Steps (update in place: no uninstall; nothing to import)

1. Install 14.0.1 over the installed version.
2. **Setup** tab: tap **Set up / update runtime**, wait for **Runtime ready**.
3. **Storage first** (nothing may be running): **Setup** tab, **Storage: see
   and remove old data**, **Scan storage**. Note how long it takes and what it
   lists. Leave the ticks, tap **Remove ticked**, confirm. Then **Export
   storage report**. I cannot say beforehand how much comes back: the old
   runtimes are at least 11 GB, and a large part of the 38.5 GB of working
   state is session leftovers, but the December 4 report does not size them
   one by one. The scan's list does. Say what remained and what it said about
   anything it could not remove. The list also names the largest things it
   keeps; if one of those is large, the export shows me what to add.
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

   Under "Client and renderer" (a list, not a tick box; **Restore recommended
   options** does not touch it):
   - Game screen size for next launch: 800 × 600 (as before) for Launch A

   Your Primalist launches had **Primalist archetype** on; it stays on by
   itself. Tick the Test options you want for a launch as before.

5. **Launch A: entry, colours, arranging** (800 × 600). **Play**, enter with a
   hero; repeat later with a villain.
   - **At entry:** the cursor should be gone and the HUD should read "Mouse
     look" as soon as you see the world, with the right stick turning at once.
     Say how long it took if it did not. With Prima on Atlas Park above all.
   - **Colours:** blue frame for the hero, red for the villain.
   - **Arrange:** Start, Setup tab, **Arrange the controller HUD (on the
     game)**. Tap a block and give it another tray slot; drag one block onto
     another; drag a power from the row onto a block; drag the HUD to another
     place; try **Fainter**, **Size +**, **Colours**. **Save**. Then use the
     changed buttons in a fight.
   - Open it again, change something, **Cancel**: nothing should have changed.
   - **Save character / log out**, **Finish**, export.
6. **Launch B: a larger screen.** **Options** tab, **Game screen size for next
   launch**: 1280 × 720. **Play**.
   - Does the game fill the screen without bars? Are the game's windows where
     you can reach them, and is touch landing where you touch?
   - Is the controller HUD still in place and the right size (arrange it if
     not)? Does mouse look work as at 800 × 600?
   - The frame rate compared with Launch A (the export has it).
   - **Save character / log out**, **Finish**, export.
   - If you like, a third launch at 1920 × 1080, the Thor's own size.
7. **Optional: the game's own options window.** In a launch at 800 × 600,
   change the resolution in the game's options to 1280 × 720, as on December 7.
   The session should go on at the new size. Export either way.
8. **If a size goes wrong** (black screen, a session that ends at once, touch
   off its place): set **Game screen size for next launch** back to
   800 × 600 (as before) and launch again; export the failed session.
   **If the look at entry misbehaves:** R3 or a touch gives the free cursor;
   ConsolePort bindings, untick "The right stick starts in mouse look", Save,
   and launch again.

If the app closes to the Android home screen at any time: open it again,
**Setup** tab: **Recover interrupted reports**, **Play** tab: **Reports /
export**, export what was recovered.

## Still open

- **A hero who is not the one saved last** starts slower (the 363 seconds
  above). Preparing the chosen hero's zone at the character list would need the
  list earlier in the start; not done.
- **The Primalist's Upheaval forms** have no powers behind them in the game
  data.
- **The HUD does not replace the game's power bars yet.** They are still
  drawn; with the HUD arranged to your liking, hiding them is the next step if
  you want it.
- **Another hero in the same launch** is refused, not followed (0.13.99).
- **Quitting through the game's own Quit** ends the session as failed in the
  app. Use **Save character / log out**.
- **The storage scan is still a full walk** of about a million entries each
  time you scan; the removal no longer needs a second one.
- **16 mission maps** without navigation data, **large mission maps**
  unentered, **supergroup bases** without navigation data: as in the 0.13.98
  sheet.

## Report

The exports (storage report included) and what you saw, above all: how long
the scan took and how much storage came back; whether mouse look was there at
entry; whether arranging by tap and by drag did what you expected and what
felt awkward; the colours; each screen size you tried with its frame rate.
Fields I will read:

- Storage report: `items[]`, `removable_bytes`, `scan_ms`, `kept`,
  `largest_kept_session_area` after a scan; `removed_bytes`, `removed_items`,
  `failures[]`, `after` after a removal.
- Guest report: `client_screen`, `controller_consoleport.entry_look`, and in
  `controller_consoleport.client`: `entry_on`, `entry_binds`, `entry_looks`,
  `look_on`, `look_off`, `looks[]`.
- The client's log lines `ARMPORT_HUD_ENTRY_V1` and `ARMPORT_STICK_LOOK_V1`.
- `client_display_ready` with the width and height the display started at.

Details: `HANDOFF-X86.md`, section "14.0.1 (116)", and
`docs/consoleport_controller_handoff.md`.

CI at `d210da4cd`: build 47773192265 (client patch 0144 compiled); runtime
47788392571 (zone server 367.0 s / 23.6 s); mission, controller, entry and
return 47794609592; APK 47800620135 (94,085,720 bytes, sha256
`407aabde05065cd24754c78bd2278978219b5c3ba938c3826d67ae7bd6ed5e43`, signer
unchanged; downloaded and hashed; 54 guest files equal the commit; the
navigation descriptor in it is 1.2.0's). Not run for this version: the two
heroes probe, the base probe, the account probe, and the 32-bit reference
build of the game patches 0139 to 0144.
