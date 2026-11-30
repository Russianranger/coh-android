# Thor test: COH Atlas Gameplay 0.13.95 (ARM64 client): a Commands tab; your own login, quick login, deleting a hero, supergroup bases

0.13.95 adds the Commands tab you asked for on 2026-11-30. Everything from
0.13.94 (your four requests of 2026-11-29) and from 0.13.93 (the mission
marker) is in it, so if you have not tested those two yet, install this one
and use this sheet for all three. Launch C is the new part.

## What changed

New in 0.13.95:

- **A Commands tab**, the fourth tab beside Play, Options and Setup. A
  button there types a chat command into the game for you, the way **Save
  character / log out** does. Three buttons to start with:
  - **Create supergroup…** asks for a name, then types `/sgcreate` and
    that name. Name: 3 to 32 letters, digits, spaces and hyphens.
  - **Enter base** types `/enterbase`.
  - **Exit base** types `/exitbase`. It also leaves a mission.
  The buttons work while your hero is in the game, like the FPS buttons.
  **Enter base** also needs the Test option **Supergroup bases** ticked
  before Play; a line under the buttons says so when it is not.
- The launcher cannot read the game's chat. After a tap the status line
  says the command was typed; the game's own answer (for example that a
  name is taken) appears in its chat window only.
- Typing takes a few seconds (about a quarter second per character). The
  game's chat line opens, fills and closes by itself.
- **A guard in the game client for a crash at logout.** The first CI run
  of this version lost the game two seconds after `/quittologin`, the
  command **Save character / log out** types. The client had left for
  the login screen at once, in the middle of drawing its windows, and the
  next window read a hero that was no longer there. The client now stops
  drawing windows for that frame, and prints a line when it leaves that
  way. The same code is in 0.13.94 and earlier. See "Still open".

From 0.13.94:

- **A login of your own.** Options tab, new section **Game login** at the
  top: type a login name and a password, tap **Save login**. From the next
  Play the game's login screen takes that name and password and nothing
  else. **Back to COHLOCAL / offline** removes it again.
  - Your heroes are the same under any login. Inside, the saved game still
    belongs to the one local account; the game checks what you type and
    then goes on as that account. Reports therefore still say COHLOCAL.
  - The launcher stores the name and a key made from the password, never
    the password. The password is a lock on the login screen only: it does
    not encrypt the saved game.
  - Name: 3 to 14 letters and digits. Password: 4 to 16 characters
    (letters, digits and `!#$()*+,-./:;=?@[]^_{}~`).
- **Quick login.** Same section, a tick box. The game's login screen
  submits by itself and the character list follows. No password is asked
  for then, even if you set one.
- **Deleting a hero works.** Select the hero in the game's character list,
  press the delete button, type the hero's name. Before, the session
  stopped with "preserve all characters" as soon as a hero was gone. Now
  the session follows the deletion, using the database server's own record
  of it.
  - **The last hero cannot be deleted**: with one hero left, the delete
    button is off. The launcher needs one saved hero to open the game.
  - A deleted hero is gone for good. The launcher keeps no copy.
- **Supergroup bases, as a test option.** Options tab, Test: **Supergroup
  bases**. `/sgcreate YourGroupName` makes your hero's own supergroup (no
  level 10, no registrar), `/enterbase` enters its base (a new supergroup
  gets the default plot), `/exitbase` leaves it. The Commands tab types
  all three. The base's server is started the way a mission's is.

## What CI showed, and what only the Thor can show

Shown on the CI machine (it plays the app's part with a script; the Android
app itself does not run there):

- **The first build of this version failed its runtime check** (run
  46487856366): the game client crashed two seconds after `/quittologin`,
  as described above. Nothing was published from that build.
- **The second build, with the guard, passed all three checks**: a new
  hero, reopen, save and logout (runtime run 46514257968), CI's test
  mission (mission run 46520516395: 1 arrival, 1 return), and a supergroup
  base (base run 46527426686: `/sgcreate`, `/enterbase`, the hero in the base
  147.1 s after the command, back in the zone through `/exitbase`, save
  verified). CI's script types the same three commands the Commands tab
  types.
- **The Commands tab's logic**, in tests on a desktop machine: the name
  rule, the exact keys typed for each command, that nothing else can be
  typed through the tab, that the buttons go grey while a command is being
  typed, and that Enter base is off without the option.
- The published file was downloaded and checked: its game-side files are
  the files of this commit, the app holds the Commands tab, and the game
  client inside is the rebuilt one with the guard.

Not shown in CI:

- **The Commands tab itself.** CI does not run the Android screens.
- **The guard doing its work.** In the passing runs the client did not
  leave early at logout, so the crash did not come back and the guard was
  never needed. One failure in one run, not seen again: I cannot say how
  rare it is, or that it has never happened on the Thor.
- **A base beyond its entry room**: the editor, placing items, the entry
  portal, a second visit to a base that already exists, prestige.

Only the Thor can show:

- that the four tab names fit and the name dialog works with the Android
  keyboard;
- that the game takes the typed command while you are in the menu;
- how long a base takes to open there, and what it is like inside.

## Steps (update in place: no uninstall; assets and the navigation map pack stay imported)

1. Install 0.13.95 over the installed version.
2. **Setup** tab: tap **Set up / update runtime**, wait for **Runtime ready**.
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

4. **Launch A: your own login.** Options, Game login: type a name and a
   password, **Save login**. The line above the fields then names your
   login. **Play**.
   - The game's login screen shows your name already. Type your password
     and log in. Expected: the character list with all your heroes.
   - Once, try a wrong password first. Expected: a message that the login
     is not the one set in the launcher, and the login screen stays.
   - Enter with any hero, **Save character / log out**, **Finish**, export.
5. **Launch B: quick login and deleting a hero.** Options, Game login:
   tick **Quick login**. **Play**.
   - Expected: no login screen to fill in; the character list appears by
     itself.
   - Delete the third hero you made on November 28 (or any hero you do not
     need): select it, press the delete button at the top right, type its
     name, OK. Expected: the hero leaves the list.
   - Enter with another hero, **Save character / log out**, wait for
     "Saved", **Finish**, export.
   - If you want to see the other case too: in a later launch, delete the
     hero you played last and enter with another one.
6. **Launch C: a supergroup base, from the Commands tab.** Options: tick
   **Supergroup bases**. **Play**, enter with a hero you do not mind
   testing with.
   - Open the menu, **Commands** tab. Tap **Create supergroup…**, type a
     name (for example `Thor Testers`), tap **Create**. Expected: the
     status line says "Supergroup command sent", and in the game the chat
     line opens, `/sgcreate Thor Testers` is typed and it closes.
   - Tap **Enter base**. Expected: a loading screen, then the base's entry
     room. Tap **Resume game** to look around.
   - Open the menu, **Commands** tab, tap **Exit base**. Expected: a
     loading screen, then the zone you came from.
   - **Save character / log out**, **Finish**, export.
   - Things worth a look while you are there: whether the four tab names
     fit on one line, and whether the buttons go grey while a command is
     being typed.
   - If **Enter base** does nothing: the supergroup was probably not made
     (the game says why in its chat window). Tell me what the chat says.
   - If the app goes back to its menu or the game says the map failed:
     export at once. That export is what I need.
7. **Launch D (only if you have not run 0.13.93's test): the mission.**
   Options: tick **Start mission maps**. Play Ralakar. The compass star
   should sit at **E** from in front of the lobby building, about 420
   yards from the door beside **Fire Wire**. Enter the door. Expected: the
   mission loads and stays open after the briefing. Leave, save, export.
8. **Options** tab: **Restore recommended options** when done. Your login
   and Quick login stay as you set them.

If the app closes to the Android home screen at any time: open it again,
**Setup** tab: **Recover interrupted reports**, **Play** tab: **Reports /
export**, export what was recovered.

## Still open

- **If you forget the password**: **Back to COHLOCAL / offline** on the
  Options tab removes the login. Nothing is lost; that is also why the
  password is not real protection.
- **The logout crash is guarded, not explained.** Why the client left at
  once in that run is not known: it does so when it has heard nothing
  from the zone server for five seconds, and the server's log shows it
  working normally. CI has not reproduced the crash, before or after the
  change, so no run proves the guard. If a logout on the Thor ever ends
  with the game gone instead of the character list, export; the client
  now reports that case.
- **The Commands tab has not run on a device.** Its rules, its buttons'
  logic and the keys it types are tested on a desktop machine; the tab
  itself, the name dialog and the Android keyboard are not.
- **Supergroup bases are new ground.** CI entered a new base and left
  it with `/exitbase`. It did not use the base editor, place anything, use
  the entry portal or visit an existing base a second time. In CI the
  base's server was still running when the session ended; whether it stays
  in memory on the Thor after you leave will show in the export.
- **Fighting in supergroup mode** (earning prestige) may make the app
  report a save as not verified, because its check of rewards does not
  know prestige. The save itself is the game's own.
- **A session that ends inside a base** (the app closing, not a logout) has
  not been tried. The hero's last saved place is kept.
- **The mission itself** and **navigation inside missions**: as in the
  0.13.93 sheet. Not yet seen on the Thor.
- **Android closing the app at the character list** (0.13.85 once, 0.13.89
  once). Not prevented. It loses no saved data; starting again works.
- Not supported: two heroes in one launch (save, **Finish**, then **Play**
  again).

## Report

The exports and what you saw. Fields I will read:

- Login: `client_login` (`launcher_login`, `quick_login`, `client`: how
  often the game accepted or refused a login, and whether it logged in by
  itself). The salt and the password key are never in a report.
- A deleted hero: `character_reopen.heroes.deleted` (ID, name, whether it
  was the hero the launch expected).
- A Commands button: `operation.log` lines `game_command_queued`,
  `game_command_dispatch` and `game_command_submitted` with the command's
  name (`create_supergroup`, `enter_base`, `exit_base`).
- A logout that left at once: lines `ARMPORT_QUIT_V1` (how long the zone
  server had been silent) and `ARMPORT_WINDOWS_V1` (which window asked) in
  the client's output.
- A base: `character_zoning.stock_travel.mission_maps` (`bases`: started,
  arrivals; `starts[].base`; `refused`), the base server's console
  (`character-zoning-generation-*-console-tail.txt`).
- The marker and the mission: as in the 0.13.93 sheet
  (`launch_history.generations[].waypoints`).
- Any launch: `operation.log` (`guest_memory_sample`), `lifecycle`
  (`trim_memory`), `android_process_exit_history`.

Details: `HANDOFF-X86.md`, sections "0.13.95 (110)" and "0.13.94 (109)".

CI: first build 46466818771 at `88f6c1ea3`, runtime 46487856366 failed
(client fault at logout). At `5b6c6cb4a`: build 46496063069; runtime
46514257968; mission 46520516395; APK 46526799532 (93,979,138 bytes, sha256
`0c4f912ee7cf6aece8adfc95c070177fb7802a80138cf4ff4c0dcc54c16e5cc2`, signer
unchanged; downloaded and hashed; 53 guest files equal the commit); base
46527426686. The account probe (login, quick login, deleting a hero) was not
run again for this version; its last run is 0.13.94's 46375385450.
