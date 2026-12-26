# Thor test: COH Atlas Gameplay 14.0.2 (ARM64 client): the screen size, fixed

14.0.2 answers your two messages of 2026-12-07: "The storage fix worked great,
much better. The resolution however, did not. The screen is off center"
(17:27), and, after I suggested the app's own setting, "i tried that and it
didnt work" (20:16). It is a full release like 14.0.1 and installs over it
(version code 117 after 116).

## What your exports and screenshots of 14.0.1 showed

- **The off-centre screen, both ways.** In the first session the launch was at
  800 × 600 and 1280 × 720 was chosen in the game's own options window. In the
  second, "1280 × 720 (wide)" was set in the app's Options tab before Play. The
  result was the same: the display was 1280 × 720, and the game's picture was
  800 × 600 in its top left corner, showing the lower left part of a screen
  laid out for 1280 × 720.
- **The cause was in the app's own launcher.** The launcher is the small
  program that starts the game and keeps its window in place. It still put the
  game's window back to 800 × 600 on every pass, whatever size the launch had
  asked for. 14.0.1 gave it the size list and I did not change that part. So no
  size but 800 × 600 could have worked in 14.0.1, from the app's setting or from
  the game's options. I released the list without a test that started the game
  at a larger size, then pointed you to it, and on the way told you two causes
  that were wrong (a missing window manager; the size the window is created
  at). CI found the real one once it started the game at 1280 × 720 and printed
  what Wine did with the window: the game set it to 1280 × 720 each time, and
  each time a resize to 800 × 600 arrived from the launcher.
- **Storage worked.** One scan of 66 seconds, then 73.6 GB removed in 691,212
  files and folders, nothing failed. 34.8 GB are allocated afterwards. The
  largest things kept: the current game working folder (6.1 GB), seven graphics
  probe folders of 0.97 GB each, and the server data of the last sessions. The
  probe folders are a candidate for the next clean-up block; I have not checked
  yet which of them are still needed.
- **Mouse look at entry worked.** The game loaded the binds and started the look
  when Prima entered; the app took it over and you used it for 2,589 frames
  before switching it off.
- **Prima on Atlas Park:** 258 seconds from Play to the world (363 on December
  7), and the hero was seen 1.4 seconds after the game was ready (67 before).
- **Frame rate** in that session: median 52, up to 62 (45 five-second samples,
  part of them after the switch).

I have no word from you yet on the arranging screen and the colours.

## What is new

- **The launcher keeps the game's window at the size of the launch.** That is
  the fix. (The game also creates its window at that size now.)
- **The game keeps its screen size while it runs.** Choosing another size in the
  game's options window (or a full-screen switch there) changes nothing on
  screen. The game answers with a message: "The screen size is set when the
  game starts. The next launch will use 1280 x 720." Tap its OK button.
- **The app starts the next launch at that size.** When the session ends, the
  size goes into **Options** tab, "Game screen size for next launch", and the
  next **Play** uses it. You can also set it there yourself before a launch:
  800 × 600 (as before), 1024 × 768, 1280 × 720 (wide), 1280 × 960, 1600 × 900
  (wide), 1920 × 1080 (wide).
- **A size the app does not offer** (the game lists more than these six) gets
  the message "The launcher does not offer … Choose a size on its Options tab."
  and nothing is changed.
- **ARM64 client only.** With "x86 client (fallback)" the game stays at
  800 × 600.
- **A larger screen costs frame rate.** The picture travels uncompressed from
  the game to the app: 1280 × 720 is 1.9 times the pixels of 800 × 600,
  1920 × 1080 is 4.3 times. I do not know what that costs on the Thor.

## What CI showed, and what only the Thor can show

- **The fault itself, reproduced.** Started at 1280 × 720 with 14.0.1's
  launcher, CI showed your screenshot: a 1280 × 720 display with the game's
  picture 800 × 600 in the corner (runs 47996182255 and 48003530049 on a side
  branch). The second of these printed what Wine did with the window, which
  named the launcher.
- **A launch at 1280 × 720 fills the display** (run 48036785533, and
  48010864107 before it): at the login screen the frame is 1280 × 720, the
  game's window and its drawing window are both 1280 × 720, and the picture
  reaches the bottom edge and 1119 of 1279 across. The login picture itself
  is 4:3: at a wide size the game draws it in the middle with a dark band
  left and right (160 pixels each at 1280 × 720). That is the game's own
  layout there, not the fault. CI requires this launch to fill from now on.
- **A size asked for in the running game** (same run; the game at 800 × 600,
  the hero in the world, "/screen 1280 720" typed): the frame stayed
  800 × 600, the message "The screen size is set when the game starts. The
  next launch will use 1280 x 720." was on screen, its OK button closed it,
  and the game's report for the app said: asked once, 1280 × 720, a size the
  app offers.
- **Everything 14.0.1's CI showed, again** (same run): binds and mouse look
  on at the hero's entry and taken over, the look turned by the stick and
  ended by its bind, five test chords, five pictures, a mission finished and
  left (arrival 5.6 s after its server ended), one return from the character
  list.
- **The usual check** (run 48042399650): a new hero, reopen, save and logout;
  zone server 370.9 s for the new hero, 19.8 s reopened.

Not shown in CI:

- **Anything on a device**, and with it the Thor's own graphics driver at a
  larger size. CI draws the game in software. What it shares with the Thor is
  the display server, Wine, the launcher and the game. The fault was in the
  launcher, not in the graphics driver, so I expect the Thor to show what CI
  shows; only the Thor can confirm it.
- **The world at a larger size.** CI's launch at 1280 × 720 stops at the
  login screen. The character list, the hero in the world, touch, the
  controller HUD's place and mouse look at that size are for the Thor.
- **Any size but 1280 × 720.**
- **The game's options window itself.** CI asks for the size with the game's
  chat command, which goes through the same check as the options window.
- **The app saving the size for the next launch** and the Options list showing
  it: desktop tests of the app's code only.
- **The frame rate** at any size but 800 × 600.

## Steps (update in place: no uninstall; nothing to import)

1. Install 14.0.2 over 14.0.1.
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

   Under "Client and renderer" (a list, not a tick box; **Restore recommended
   options** does not touch it):
   - Game screen size for next launch: set it to **1280 × 720 (wide)** for
     Launch A

4. **Launch A: 1280 × 720 from the start.** **Play**. The first screen to
   look at is the login screen or the character list:
   - Does the game fill the screen, with nothing cut off? At a wide size the
     login screen is a 4:3 picture in the middle with a dark band left and
     right: that is the game's own layout (CI showed it so). I have not seen
     the character list or the world at a wide size. If the picture is in a
     corner again, stop there: **Finish**, export, and set the size back to
     800 × 600.
   - Then enter with a hero.
   - Does a touch land where you touch, and is the controller HUD in place
     (arrange it if not)? Does mouse look work as at 800 × 600?
   - Play for a few minutes, then **Save character / log out**, **Finish**,
     export. The export has the frame rate.
5. **Launch B: choosing in the game.** In a launch at any size, open the game's
   options, pick another resolution and apply. Expect the message and no change
   on screen. If it was one of the six above (1600 × 900, say): **Save
   character / log out**, **Finish**, open **Options**: the list should now
   say that size. **Play** again: the game should start at it. Export. I do
   not know which resolutions the game's own list offers on the Thor; say if
   the six are not all there.
6. Optional: 1920 × 1080, the Thor's own size, for the frame rate.
7. **If a size goes wrong** (a picture in a corner again, black screen, a
   session that ends at once, touch off its place): set **Game screen size for
   next launch** back to 800 × 600 (as before), launch again, and export the
   failed session.

If the app closes to the Android home screen at any time: open it again,
**Setup** tab: **Recover interrupted reports**, **Play** tab: **Reports /
export**, export what was recovered.

## Still open

- **The size cannot change while the game runs.** With the launcher's fault
  gone this may now be possible; it is untested, so 14.0.2 keeps the size and
  starts the next launch at the new one.
- **The graphics probe folders** (6.8 GB) are not in the storage clean-up yet.
- **A hero who is not the one saved last** starts slower; **the Primalist's
  Upheaval forms** have no powers behind them in the game data; **the game's
  own power bars** are still drawn beside the HUD; **another hero in the same
  launch** is refused; **the game's own Quit** ends the session as failed: all
  as in the 14.0.1 sheet.

## Report

The exports and what you saw: whether the game filled the screen at each size,
the frame rate, whether the message came and the next launch used the size, and
anything about the arranging screen and the colours from 14.0.1. Fields I will
read:

- Guest report: `client_screen` (`width`, `height`, `asked`, and `game`:
  `fixed`, `asks`, `last`, `offered`).
- App report: `game_screen_adopted`, `source_width`, `source_height`.
- The client's log lines `ARMPORT_SCREEN_V1`.

Details: `HANDOFF-X86.md`, section "14.0.2 (117)".

CI at `67638b662`: build 48016584265 (its server job was run a second time:
the first attempt received a damaged copy of an asset archive from CI's
storage); mission, controller, screen launch and return 48036785533; runtime
48042399650 (zone server 370.9 s / 19.8 s); APK 48048508898 (94,089,816 bytes,
sha256 `d6fb65da67e18602cc2453ef3dcb254eb2576b0044eceeb78725a2637be2e483`, signer
unchanged; downloaded and hashed; 54 guest files equal the commit; the
navigation descriptor in it is 1.2.0's). Side branch `x86/probe-1402`: probe
runs 47996182255, 48003530049, 48010864107. Not run for this version: the two
heroes probe, the base probe, the account probe, and the 32-bit reference
build of the game patches 0139 to 0145.
