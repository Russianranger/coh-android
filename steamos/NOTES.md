# SteamOS: how the test package works

For whoever works on this next. Branch `steamos`, started 2026-12-25 from `main`
(4e9bc5214, release 14.0.21). **Everything new is in `steamos/`** and one workflow
file; nothing of the Thor's build, patches or guest scripts is changed, so `main`
can be merged in at any time.

## The parts

| Part | Where it comes from |
|---|---|
| PC client | `upstream/` + `armport/patches` (152) + `steamos/patches` (11) + `steamos/controller`, built by `build_client.sh` with the pinned llvm-mingw 20250910. The built files are in `client/`. |
| The Architect's server, `MissionServer.exe` | from the same source and by the same script, 32-bit; `server/mission-server-i686.tar.xz` |
| DbServer, zone server, database driver, schema, Cg programs, client bins, the headless player | out of the released APK 14.0.21 (`game-package-trusted`, `dbserver-schema`, `psqlodbc_x86.msi`, `armport-client.zip`). DbServer is `startup-dbserver.exe`, the one that asks for maps by file, with **one number changed** by `setup.py` (below, *Bases*). |
| `libc++.dll`, `libunwind.dll` | llvm-mingw's own (LLVM, Apache-2.0 with exceptions) |
| Game data | the four public packs `coh-assets-v1.0.0`, unchanged |
| Path maps | the three public packs `coh-navigation-maps-v1.2.0`, unchanged; they stay packed |
| Door list | `server/doors.db.xz`, made here with `tests/tour.py` |
| Prices of the auction house | `market-prices.txt` out of the same APK |
| The Primalist | `single-player-content.zip` out of the same APK (`armport/content/single-player`), put in by `coh/primalist.py` |
| Wine | 11.0, 64-bit only (`wine-11.0-amd64-wow64`, Kron4ek); runs the 32-bit servers without 32-bit system libraries |
| PostgreSQL | 18.7 from npm (`@embedded-postgres/linux-x64`); brings its own libraries |

`pins.json` pins every download by size and SHA-256. `files.json` pins what
`install.sh` fetches from this branch; **run `make_manifest.py` after any change**
(a test fails otherwise).

## The client patches

- `0001`: 64-bit x86 takes the road of the ARM64 client: the same switches (HUD
  state, frame cap, fixed screen size, quick login), the same stand-ins for PhysX,
  Cg and nvDXT. Mostly `#if` lines, 28 files. ARM64 and i686 compile as before.
- `0002`: zlib from GitHub instead of googlesource.com; no CubeMapGen (the Release
  client never used it). Every source comes from GitHub now.
- `0003`: `COH_FRAME_TIMES_V1` lines (frame times per 5 s, zone or not, position)
  and a readable counter on screen.
- `0004`: for a hand-held that runs its own servers.
  - *Sleep.* Wine's performance counter is `CLOCK_BOOTTIME`: it goes on while the Deck
    sleeps. After more than a minute asleep the first look found a server that had been
    silent for too long, and the game went to its login screen. Time in which the game
    itself did not run no longer counts (`COH_SLEEP_V1` in the log).
  - *A server that ended.* The launcher leaves a file named after the port in
    `run/ended` (`COH_ENDED_SERVERS`). The game looks there when its server has been
    silent for five seconds, and need not wait the stock 60 s.
  - *Login again.* Quick login runs once more after a hero has played, so a lost
    connection and "Quit to Login" lead to the hero list without a keyboard.

- `0005`: the controller layer's hooks (below), a few lines in each of 20 files, mostly the user interface. `interactNearest`
  (the X button) also finds what the mouse would click on within reach, not only people and doors: it tries some 330 lines out
  from the hero's chest and back, since a surface is met only from its front. The Architect's light, plaques, consoles.
- `0006`: the login waits until the file `COH_SERVERS_FILE` is there and says so on the screen.
  The launcher starts the game and the servers at the same time; that saves about five seconds.
- `0007`: a screen that has the wanted size already is not switched, and how often it draws is its own
  business. The game asks for 60 Hz, and on a screen that runs at 90 only, **as a Deck OLED's does**, its size
  counted as "not supported" and it went to 1024x768. Not switching is also a cure for a flaw in Wine 11.0;
  see *Known traps*.
- `0008`: **the whole interface was black for a moment** when a window with new pictures opened
  (costumes, portraits). Every element is multiplied with a white picture on the second texture unit,
  which `rdrSetup2DRendering` puts there. Then the elements are collected, and that can load textures
  and free others; `rdrTexFreeDirect` takes everything off every unit, the white too. That frame stays
  on the screen until the next one is done, and the next one is long, because it paints the portraits.
  Now the drawing puts the white back itself. **The Thor's client has this flaw as well.**
- `0009`: **the ready-made hero came back with empty power trays**, in tests 1 and 2 too. A tray is saved by
  the names of its powers, and the server learns those only from the client, with a change to a tray
  (`tray_getPowerStrings`); without names every slot is emptied at the next login. The trays now go to the
  server once when a hero enters, and wholly empty ones are filled first, as the server does it for a new
  hero. By the code a hero from the creator who leaves, or changes zone, before any change to a tray loses them
  the same way, **on the Thor too**; that was not tried.
- `0010`: **who is defeated falls over** (`Game/src/entity/ragdollClient.c`). The zone server computes the fall with its
  own PhysX and sends eleven turns of bones, several times a second; default deaths and knock-backs of everybody with a
  human shape are done so. The client only needs a tree of its skeleton's bones to put them on, and it made that tree with
  PhysX, which this build does not have: the bodies stood or lay stiff. Now the tree is made without. It also gives the tree back
  when a body vanishes; the original lost about 15 KB each time. **The Thor's client could have the same**; the patch is in no
  way about x86, but the `#if` leaves ARM64 out.
- `0011`: the Mission Architect's server (below).

The build leaves no machine paths in the program: the same sources give the same
file, so CI can compare its own build with the one in `client/`.

The client starts with `-nopopups`: heroes here have access level 9, and then every
flaw in the game's data opens a Windows dialog in the middle of a loading screen. The launcher
also answers two questions of the game before each start, in its registry (`client.AT_START`): "safe
mode?" after a start that did not finish, and once, on a graphics chip as new as the Deck's, "use Ultra
Mode?". Yes to that one would switch on all the effects the launcher switches off.

## The controller layer (`controller/`)

The Thor app's ConsolePort-style controls (`Cp*.java`, `docs/consoleport_controller_handoff.md`),
in C and inside the game. The Java classes press spare keys and draw over the game's picture; here
the game reads the controller, runs the commands and draws with its own sprites and power pictures.
The rules, the default layout and the layout file (`consoleport.json`) are the same, and
`tests/test_controller.py` compares them with the Java where it is checked out.

- `cohpad_input.c` knows no game: buttons and sticks in, commands out. That is where rules belong,
  with a test. `cohpad_game.c` is the only file that knows the game.
- The controller comes through XInput. In Gaming Mode Steam makes a virtual Xbox pad (28de:11ff),
  SDL sees it, Wine's winebus passes it on. A thread polls it 250 times a second and remembers short
  presses; the log says `COH_PAD_V1 controller connected`, `first input`, `gone`. Of several controllers
  the one somebody uses counts, for a Deck in its dock.
- **SDL hides that pad** unless `SDL_GAMECONTROLLER_ALLOW_STEAM_VIRTUAL_GAMEPAD` says not to. Steam may set it
  for a game of its library; the launcher does in any case (`coh/wine.py`), and the report tells what Steam
  said (`steam_input`). It also sets `SDL_JOYSTICK_HIDAPI_STEAMDECK=0`: SDL has a driver of its own for the
  Deck's controls, and they would be a second controller, on the desktop beside the mouse and the keys Steam
  makes of them. All others come through SDL too, not raw (`DisableHidraw`), so a PlayStation controller is
  one the game knows. The servers' Wine has no controllers at all (`winebus.sys=`).
- What the PC version does and the Thor's does not: B closes the window in front and Y says yes
  to a question, a window that opens frees the cursor until it is closed, A sends a chat line, LB and RB
  scroll as long as they are held. The first time a hero is played with a controller the three sets get
  the first three trays, and the chat box moves to the upper left (`saves/controller/known-hero-ID`).
- **The pointer is the game's own** while the controller is what was used last (`cohPadPointer`): a sprite
  at a place the layer keeps. Only the compositor moves the system's pointer under Wayland and gamescope,
  and gamescope hides it after three seconds without a mouse. A mouse, the trackpad or a finger takes over
  at its first motion.
- **The D-pad goes from one thing to click to the next** (`cohpad_spots.c`, the geometry alone, with tests).
  The game asks `mouseCollision` for every button, row and link it draws; that question also notes the
  place and the window it is in. `mouseCollisionQuiet` is the same question about something that is no stop
  (frames, tooltips, scroll bars). The scroll bars note where the wheel works and whether there is more. So
  a new window of the game needs no list of its buttons, but its number in `s_windows` if it wants the
  cursor. In a window that opens the pointer goes to the first thing; not when the hero falls. On a row of a list
  "right" goes to the buttons on it before anything beside it, and "left" from there back to the row. What was under the
  pointer can vanish: it goes to something near then, or to the first thing, but never far by itself; that could be *Delete*.
- **Under Wine `GetTickCount` moves in steps of 16 ms**, so it stands still for one or two frames. A timer that keeps
  `GetTickCount() | 1`, because 0 stands for "off", can begin one millisecond ahead of the clock, and the unsigned difference is
  then 49 days. Until test 4 that could swallow a wish for the chat line or the keyboard. `COHPAD_SINCE` has a sign.
- In a full-screen menu X and B are its "Next" and "Back" buttons (`cohPadTurns`, asked by the buttons
  themselves, so a grey one stays shut); where there is none the Enter or Escape key goes out.
- **The game has joystick support of its own**, through DirectInput and on by default. With both, every
  press counted twice, and a press the game did not know closed its menus. It stays off as long as this
  layer is on. It was also what told the game that somebody is there: without it a player with a
  controller would have been "away" after 5 minutes and logged out after 20 (`inpPadUsed`, `AFKTick`).
- Clicks, keys and the wheel go into `win/input.c` directly (`inpPad...`): under Wine, SendInput does
  not reach DirectInput. A press of more than 0.4 s is a drag for the game; for a thumb only
  motion makes a drag.
- Sprites: a generated picture up to 30 pixels goes into a shared sheet, a larger one becomes its own
  texture. `PIX_NO_VFLIP` turns only the second kind upside down. A picture whose sides are exactly
  32, 64, 128 or 256 is never uploaded.
- A question of the game can have answers of its own ("Hero" or "Villain"). No button says yes or no to it,
  and the help line does not claim so (`dialogTakesYesNo`).
- `COH_PAD=0` in the environment switches it off, `COH_PAD_TRACE=1` logs where the pointer is and what
  it chose from. A changed layout file is taken within half a second.
- Tests without a controller: `tests/fake_steam_pad.c` is Steam's pad as the kernel shows it, so the whole way
  is played; `tests/fake_xinput.c`, built as `xinput1_4.dll`, is the short cut. `tests/pad.py` plays both.

### Places and commands (`cohpad_places.c`)

What the Thor app has on its page *Commands* (`ClientCommands.java`), and every zone. LT and Menu open it, or *Places and
Commands* in the game's own menu; that is there without a controller too.

- The page is one of the button editor's pages (`CP_EDIT_GO` in `cohpad_edit.c`): groups, rows, a row's value. What the rows are
  and do is in `cohpad_places.c`. All of it is a command one could type (`COH_PAD_V1 page: ...` in the log). No new kind of
  action for a button: the Thor app refuses a layout file with one it does not know.
- Zones: `mapmovespawn NUMBER PLACE`. The place is one the zone's map has a name for; most have one for the teleporters of
  bases, `BaseTeleportSpawn`. `mapmove` alone puts the hero in front of any door. For a name that is not there the hero stands
  where he stood in the zone before, in the air or in a wall: **`tests/tour.py places` goes to all of them and looks**. The list
  has the levels of `specs/maps.spec`, and only what the hero's side may enter.
- Four zones let everybody in and **send him away again after some seconds**, two loading screens in all: the Midnighter Club and
  Cimerora whoever is not of the Midnight Squad (badge `MSMember`), the two Ouroboros whoever has not trained to level 14 or is of
  the other side. It is the script `ForbiddenZones` in `specs/maps.spec`. The page says so beforehand (`sent_away`).
- *Train* is `train 0`: the server's own way to a trainer's page, from anywhere.
- A text field under the pointer, or in a question, brings Steam's keyboard up by itself (`look_at_typing`). `dialogYesNo` also
  answers questions with a text field, and Enter does.

### Building a base

The three windows of the base editor are windows for the player's hand (`s_windows`), but only while something is built: the
list of rooms is also on the screen when nobody builds. Before, the camera stayed in mouse look: no window saw the pointer, and
the view turned with it. While building the button display is not drawn, because the list is there; one line says what the
buttons do. A list that scrolls sideways is one the D-pad and the wheel know now (`cohPadScrolls`).

### The button editor (`cohpad_edit.c`)

What the Thor app has on its second screen (`CpHudEditor.java`, `CpBindingsDialog.java`, `CpHeroSchemes.java`),
over the game's picture. *Controller Buttons* in the game's own menu opens it (`UI/uiDock.c`), as long as there is
a controller.

- It knows no game: pages, rows and drawing on the same canvas as the display, with a layout of its own that
  replaces the hero's only when it is saved. `CpEditHost` is what it asks the game for: the hero's powers
  (`cohPadHas` in `UI/uiTray.c`, what the powers window lists, without what works by itself), other heroes'
  layouts, saving. `tests/test_controller.py` plays it, and checks that no page runs over.
- The files are the Thor's: `consoleport-hero-ID.json`, `consoleport.json` for all heroes without one,
  `consoleport-heroes.txt` with the names. No new kinds of actions, so a file goes both ways. A power whose name
  a layout file cannot carry (brackets) is not offered.
- While it is open the game gets nothing: the controller layer sees a pad nobody touches, `inpPadTake` empties the
  mouse's and the keyboard's queue for the editor, key binds and `mouseCollision` are closed (`cohPadEditing`). The
  button that closes it counts for the game only after it was let go (`cpInputWait`). It closes by itself when the
  hero's world is gone.
- Every line and box also notes where it is, for a finger or the mouse (`place`).
- The game never gives a generated sprite back, and every size of the display needs a hundred of them. On the page
  that changes the size none are made; one of another size stands in, stretched (`shape` in `cohpad_game.c`).

## Gaming Mode (`coh/steam.py`)

- `coh steam` hands `~/.local/share/applications/coh-steamos.desktop` to `steamos-add-to-steam`.
  That entry runs `coh start --steam`: no terminal, errors in a window (kdialog, zenity, xmessage),
  and the game waits for the screen, so that the Deck's frame limit works.
- gamescope finds a game's window by walking up the process tree to Steam's `reaper`. The game is a
  descendant of the launcher, so it is found, although it runs in its own session.
- Without the focus the game takes no input at all, from a controller neither, and lets its sound go down. In
  Gaming Mode its window is the only one, so there it asks for the focus itself when it has none
  (`COH_PAD_ALONE`; the log says `the game has no focus and asks for it`).
- *Exit game* sends SIGTERM to the launcher's process group. The servers are in sessions of their
  own and do not hear it; the launcher saves and stops, about six seconds here.
- The game asks for Steam's keyboard with a file (`COH_KEYBOARD_FILE`); the launcher runs
  `steam -ifrunning steam://open/keyboard`.
- In Desktop Mode Steam keeps its desktop layout even for a game started from Steam, so the
  controller layer is for Gaming Mode.

## The Thor app's extras (`coh/options.py`)

`saves/options.json`, changed by `coh options`. On at first, as the owner had them on the Thor
(THOR-TEST-14.0.21): *unlock* (`ARMPORT_UNLOCK_ALL` for client and zone servers, the account rights
as `OverrideAuthBit` lines), *market* (`COH_WINE_DB_LOCAL_MARKET`; offers in `saves/local-market.txt`),
*teammates*, *taskforces* and *primalist*. New here and on: *architect*. Off: *accolades*, *effects*.

### The Mission Architect (`coh/architect.py`)

The editor and the test of a story are in the client and in the released zone server. What is published is kept by a server
the Thor app does not have, `MissionServer`; without it the game says that its servers are being maintained.

- It is built from this source with the toolchain file of the Thor's servers, in their configuration (OptDebug), and without
  symbols: 3.5 MB. It calls DbServer (port 6974) and comes back by itself when it was away.
- `0011` changes little in it: options for a compiler that is not Microsoft's; its folder from `COH_MISSION_SERVER_DIR`
  (`saves/architect`); an error ends it instead of waiting for a key at a window nobody sees; the file
  `COH_MISSION_SERVER_END` ends it in order; 100 stories a player may publish instead of 3.
- It writes a journal of every change at once and its two files when it ends. A killed one read its journal at the next start,
  and nothing was missing.
- The zone server checks a story against `scripts/player_created/uitemplate.scrollset`, which is only in the client's
  `scripts.loc`. Setup copies it.
- The way of a story: `.storyarc` files in the client's `Missions` are *My Creations*; *Publish* sends them through the zone server.
  The hero who plays one is in a "task force", so other contacts do not talk to him.
- **The studio.** In the original the window opens at a console in a studio, so the story begins there. Here it opens anywhere, and then
  *Play* and *Test* bring the hero to the studio of his zone, or to Atlas Park's or Mercy Island's (`cohStoryBegins`, from
  `UI/uiNet.c`), and the guide speaks (`contactdialog`). Seventeen zones have one, always the same building with one light, which is
  the missions' door (`s_studios`, from `Doors.db`). The zone server gives a mission the light of the zone in which it was taken. Any
  other lets the hero in as well, but only the first time: with the mission open it says "You must complete your active mission".
  So the page always leads to that one (`mission_studio`).
- X at the light: when a mission waits the light comes before the hologram next to it (`missionInReach` in `UI/uiCursor.c`).
- **Mirror Match** (`stories/`) is ours: a small bunker, empty but for `DDDoppelganger`, the game's own name for a boss made
  after the player. Setup puts it among the player's stories, once.

**What the player makes** (`coh/files.py`): the game writes stories, costumes, critters and pictures beside its program, and
that folder is made anew when its data change. In tests 1 to 4 they would have been lost then. The folders are links into
`saves/files` now, and "save as default" files are copied there after each session.

### Arena, and a base of one's own

- **Arena matches do not work for one player, by their rules.** ArenaServer wants two players at least, on two sides, for every kind
  of match (`ArenaServer/src`), and there is nobody else. It is not in the package.
- **A hero's own base** (`/apartment`) opens, but it is unfinished: its blocks are 16 feet wide instead of 32
  (`APARTMENT_BLOCK_SIZE`), and a room next to the entrance "may not be reachable from the entrance", wherever it is put. Storage and
  prices ask for a supergroup. `kind_of` in `coh/zones.py` refuses it; one line lets it in.

### The Primalist (`coh/primalist.py`)

As the Thor app does it (`android/guest/single_player_content.py`, HANDOFF-X86.md 0.13.85 to 0.13.89), but always
and at installation, not when it is switched on:

- 39 texts (the class, its powers, effects, words) go into the servers' data. Some replace a file the client
  shares through a hard link; the servers get a file of their own, the client keeps its own. The PC client has all
  of it compiled in, as the Thor's.
- `classes.bin` and `powers.bin` are the only lists of the servers made from those texts. They are removed; the
  zone server of the *first start* makes them again (45 s here).
- What the servers say comes from `messages-en.bin` alone; outside development mode they read no text file. Four lines of
  the Primalist's are not in it, so he was a "P297054078" to the Architect's guide. `teach` adds them. Nothing in the Thor app
  changes that list, so he should be the same there wherever a server names his class.
- The database knows classes by a number, from the names in `server/db/templates/vars.attribute`. The class comes
  after the last one, so no saved number changes. Without that line (test 3 on the same database) DbServer says
  that the name is missing and goes on: a saved Primalist shows as "OfflineString", all others play as before,
  and he is whole again once the line is back.
- The switch only decides who may be one: `ARMPORT_PRIMALIST` for client and zone servers, the ownership of the
  product `ctatprim`. Without it the list of heroes puts a padlock on a saved Primalist, so with one saved it stays
  on (`saves/primalist`, looked up at the end of every session).
- The headless player cannot choose it for the ready-made hero: it asks the same question and has no such variable.
- "Upheaval ... links to no valid powers" in the zone server's log is an old flaw of the data, on the Thor too.

## A session (`coh/session.py`)

The game, and beside it the database, DbServer and one zone server loaded ahead; at the end the
client first, then the servers, after no hero is left in their memory
(`-dbquery -getstatus 3 <id>` answers `invalid container request`).

- The servers' Wine folder has no screen (`Graphics=null`); no X server is started.
- Every program runs in its own session with its output in a file, so a closed
  terminal does not kill the database. SIGHUP, Ctrl+C and errors all save first.
- On a stop the client gets WM_CLOSE. It then tells the server and the save is
  immediate; a killed client keeps its hero in the zone for about 100 s.
- Leftovers of a killed launcher are stopped at the next start.
- PostgreSQL's socket sits in `run/` (0700) without a password; the game's role has
  a random one over 127.0.0.1.

## Zones and missions (`coh/zones.py`)

DbServer runs with `COH_WINE_DB_MANUAL_ATLAS`, `_EXTERNAL_MAPS`, `_EXTERNAL_MAPS_DIR`
and `_IDLE_WAIT_MS=15` (`patches/external-maps`). For each map it needs it writes
`run/maps/map-<id>-<cookie>.json`; the launcher starts a server for it. The same for a
zone, a mission (`maps/missions/...` with its info) and a supergroup's base
(`Base(supergroupid=N,userid=0)`). An arena and the base of a hero without a supergroup are refused:
`MapServer -dbquery -delink N` gives the map back and the hero stays where it is.

- **One server is always loaded ahead** (`ARMPORT_SPARE_FILE`, `patches/mapserver-zone-travel`):
  map 0 until the file says `ARMPORT_SPARE_ASSIGN_V1 map_id=N cookie=C`. With it a zone
  opens in 1 to 4.5 s and a mission in about 1 s here, without it in 6 to 9 s.
- `ARMPORT_DEFER_ZONE_LOADS=1`: path maps and ragdolls load behind the loading screen.
- At most three servers, the spare among them; the spare needs 3.5 GB of free memory, and
  below 1.2 GB only the hero's own maps stay. It is loaded 8 s after the hero has arrived. A
  zone left behind closes after 20 s, once DbServer says that the hero is not in it nor on
  the way.
- In a mission the zone outside stays open. An unfinished mission stays 15 minutes, because
  a defeated hero wakes up in the hospital and goes back. A finished one ends by itself.
- A zone server that dies is reported, and the zone opens again when the hero comes back.
  A map that dies while the hero is on the way into it would leave the game on its loading
  screen for ever; then the zone behind is closed too and the game is back at the hero list.
- Ports go round (7001 to 7099) so that `run/ended/<port>` stays true for a while.

`weeklyTF.cfg` must exist or DbServer stops at the first map (`weeklyTFcfg.c:120`); the
launcher writes the Thor app's text.

### Path maps (`coh/paths.py`)

Villains, pets and citizens need a graph for each map: 66 zones and 2,520 missions, 7.3 GB
unpacked. They stay in the packs in `downloads/`; setup writes an index
(`game/paths.json`) and the launcher takes out the one for a map before its server opens.

### The door list

DbServer knows the doors of a zone only after that zone has run. A mission is then always put
into the present zone, and a saved one gets another door at login. **The Thor app has this
too.** The package brings the mission doors and contacts of all zones (6,267 of 24,795 doors)
and writes them to `server/db/Doors.db` at every start; DbServer adds the rest as zones run.

`COH_HOME=~/coh-steamos python3 steamos/tests/tour.py zones` visits all zones with the headless
player and writes a new list.

### Bases, and a flaw in the servers under Wine

**`netio_send.c` cannot take a partial send** ("TCP sent a partial packet! The packet code can't
deal with this yet"). Windows takes a packet whole or not at all; Linux takes what fits. The code
then sends the whole packet again, so the other side reads garbage from there on, sees a
"disconnect" and closes. DbServer gives zones 1 MB of buffer, other maps 64 KB (`dbinit.c`,
`registerDbClient`); a base is sent the door list like a zone and reads nothing for 0.2 s after
its "ready". With the full list about half of all bases closed at once. `setup.py` changes that
one number in DbServer (64 KB to 1 MB). The right place is the source: send only the rest of the
packet, or at least the large buffer for bases. **The Thor app can meet this as well**, the more
zones its DbServer has seen.

A base also asks "prgbcnmasterv01", a computer Cryptic had, for a path map, and the name lookup
stops its server for 25 s. `-beaconusemasterserver 127.0.0.1` makes that fail at once.

## The folders

`game/client/data` and `game/server/data` are two trees built from the packs in
place (`coh/unpack.py`). Files both need are one file with two hard links, read-only.
Names are matched without regard to case, first layer wins. The servers also need every
`.geo` file of the client (406 of them are nowhere else), or walls are missing in the
collision. `saves/` holds the database and its key and is never touched by an update.

## The report

Frame rate for each place on its own, how long each place took to open, load, what went
wrong. The first ten seconds in a place do not count, nor does sleep.

## What was tested, 2026-12-25 to 27

On a cloud PC (two Xeon cores, no graphics chip, software drawing at 2 to 8 fps), inside a
current Arch Linux userland (glibc 2.44, Python 3.14, PipeWire), as an ordinary user.

With the headless player: all 66 zones open, the hero arrives, every path map loads (median
7.7 s, at most 11.5 s without a server loaded ahead); 40 different mission maps entered and left
(median 6.2 s); the last zone is there again after a restart.

With the real client:

- the tram from Atlas Park to Kings Row; a mission in Pocket D taken in Atlas Park;
- the first story contact (Matthew Habashy): two tasks of his arc, clue and experience;
- missions through their door, defeat, hospital, back into the same mission, finished, reward,
  out with the Exit button;
- quit inside a mission: the next start is in the zone, the mission is still there;
- a new hero in the Galaxy City tutorial, a new villain in Mercy Island;
- a supergroup base, entered again and again with a fresh server each time;
- nine zones one after the other in one session: the game stays at 1.9 GB, a zone server at 1.8;
- a killed zone server: back at the hero list after 7 s, the zone opens again;
- sleep, by freezing every process for 65 s to 20 minutes, also with the game awake a second
  before its servers: the game goes on;
- a power cut in the middle of a session (the test computer was restarted): the database repairs
  itself, all heroes are there, in the right zone;
- "Quit to Login Screen" (straight to the hero list), "Quit to Character Select", "Quit to
  Desktop", Ctrl+C from a loading screen, a closed terminal, a killed launcher, two starts at once;
- no network at all, with all effects, in a window of 800x600; music and sound through PipeWire.

Installation from nothing: 5 min 10 s, a gigabyte of downloads among it. Update of test 1: 3 min
56 s, heroes kept.

Test 3, with the real client, a virtual controller that takes the Deck's way (evdev, SDL, winebus, XInput)
and stand-ins for `steam`, `steamos-add-to-steam` and Steam's `reaper`:

- without mouse or keyboard except for typed words: start with one press, a hero created from the
  first page to Atlas Park, talking, fighting, the three trays, rings, chat, auction house, settings,
  powers dragged into a tray, eight other windows, the way out through the game's menu;
- the controller unplugged while the hero walks, and plugged in again; two controllers in turn; layout
  files, a broken one too;
- a start as from Steam: the window carries Steam's number, *Exit game* saves and ends all in 6 s, an
  error opens a window; quit from the game's menu: all has ended after 10 s;
- a bid in the auction house, bought and still there after a restart; four teammates who fight, travel
  along and come back after a restart; Positron's task force started alone, its first mission opened;
- the settings by window, by words and in a terminal;
- the focus taken away by another program: the game has it back within two seconds;
- a Wayland desktop with Xwayland at 90 Hz (weston without a screen; its fixed 60 Hz changed), and a graphics
  card that says it is AMD's: the game asks those for their memory through DirectDraw;
- installation from nothing with the packs already there: 2 min 51 s, then one press from the hero list to
  Atlas Park.

### Is the processor fast enough for 60 fps?

Yes, with room. Measured with drawing swallowed at the driver's door (`LD_PRELOAD`), so without any
graphics chip, on one core that scores 3,798 in 7-Zip's single-thread test, about what to expect of a Deck's core.
A frame at 60 fps may take 16.7 ms:

| Place | fps | game thread, ms | drawing thread, ms |
|---|---|---|---|
| Atlas Park plaza | 168 | 3.6 | 2.5 |
| Imperial City | 166 | 3.6 | 2.6 |
| Nova Praetoria | 173 | 3.0 | 2.3 |
| First Ward, 40 enemies around | 189 | 3.4 | 2.1 |
| Steel Canyon | 193 | 2.9 | 1.8 |
| Kings Row | 193 | 2.3 | 1.8 |
| Skyway City | 199 | 2.7 | 1.8 |
| Talos Island | 198 | 2.8 | 1.9 |
| Grandville | 219 | 2.2 | 1.5 |
| Brickstown | 230 | 1.8 | 1.4 |

Independence Port, Founders' Falls, Perez Park and Neutropolis lie between these. Atlas Park is the most
work for the graphics chip: about 1,900 draws and 129,000 triangles a frame. What the Deck's chip makes of
that is the question only the Deck can answer.

Test 4, the same way:

- a Primalist made with the controller: creator, Atlas Park, the wolf's shape at level 20, a Hellion defeated in it,
  saved, there again after a restart; the switch off with him saved, before and after a session noticed it;
- the button editor by controller alone: a button alone and with triggers, an empty one, a power by name, a ring's
  place, size and place of the display, saved for one hero and for all, a new hero who then has them, another
  hero's buttons taken over, left without saving; and by mouse, as a finger would, out with Escape;
- a zone server killed while the editor was open: it closes, the hero list takes mouse and controller again;
- the update from test 3 with its heroes (2 min 31 s), and an installation from nothing with the packs already
  there (5 min 2 s beside a build on both cores).

Test 5, the same way, 2026-12-26 to 27:

- the page of places by controller and by mouse: all its groups; a level set and trained, with two slots; a supergroup founded, its
  name typed; from a zone to the base, from the base and from a mission straight to another zone; leaving and finishing a mission;
- **all 58 zones with their 65 places of arrival**, with the headless player; the club and Cimerora with and without the badge;
- a base: a room and things chosen, turned and put down, the view moved, left and entered again;
- the Architect: a story made in the editor, tested, published and played; *Mirror Match* tested and published, and played the
  whole way with the controller, both from a zone with a studio and from one without; its mission left and entered again; quit inside
  and outside; the arrival in all 17 studios; the server killed, its journal read again; a story file put in while the game ran;
- the double and several Hellions defeated: they fall over;
- the seamless border from Nova Praetoria to Imperial City, on foot (the zone behind it opens in 5.8 s);
- a hero who still lives in Praetoria (made one in the database): what his page shows, a story taken and its door in his zone;
- the update of a test 4 that had been installed from GitHub, with its heroes, a story and a costume (2 s, and 8.5 MB to download), and an
  installation from nothing with the packs already there (3 min).

Not tested: a real Deck or any graphics chip, Gaming Mode itself, a real sleep, a real controller or finger, Steam's
keyboard, long sessions, a whole task force, trials.

## Known traps

- **Wine 11.0 can lose the screen when a program sets its mode**, also to the same one.
  `release_display_manager_ctx` (`dlls/win32u/sysparams.c`) lets go of its lock and only then deletes
  graphics cards that are "not present"; if a second process is just writing them, it deletes a
  card that is there. From then on "Failed to read display config": full screen fails and the
  screen is 1024x768 for the rest of the session. A mode change makes the game's process and Wine's
  explorer do this at the same moment. Seen in 1 of about 40 starts of the game and in 3 of 150 of a
  small test program under load. Patch 0007 avoids the change: then 0 of 150 under the same load. The Thor
  app also sets a mode.
- PostgreSQL builds that use the system's `libxml2.so.2` do not start on current Arch:
  that library is `libxml2.so.16` there. The npm build carries its own.
- The zone server crashes at `READIES.INC` when `atlas-assets.zip` is missing from its
  data: that archive's names begin with `assets/`, not `data/`.
- Without `atlas-world-supplement` in the *server's* data the hero falls through a world
  without ground and sees only sky.
- `ARMPORT_SCREEN_FIXED` is for full screen only: a window's frame counts as another size and
  the game then complains about it.
- Port 6997 stays in TIME_WAIT for a minute after a stop; check for a listener, not for
  a free bind.
- The headless player crashes on the way into a base, on the way out of one mission map
  (`.../captain_nolan/old_apartments.txt`), with a hero in a supergroup and with a Primalist. The real client does not. It
  takes 128 commands in one run.

## Next

1. The Deck's report: frame rate zone by zone, load, heat.
2. What the report says about the controller, the keyboard and *Exit game*.
3. Mirror Match on a real screen: the double has the hero's powers, and how hard he is to beat nobody has tried.
