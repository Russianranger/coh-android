# Thor test: COH Atlas Gameplay 0.13.94 (ARM64 client): your own login, quick login, deleting a hero, supergroup bases

0.13.94 answers your four requests of 2026-11-29. It also holds everything
from 0.13.93 (the mission marker), which you may not have installed: if so,
do launch D of this sheet as well.

## What changed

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
  bases**. In the game's chat:
  - `/sgcreate YourGroupName` makes your hero's own supergroup (no level
    10, no registrar);
  - `/enterbase` enters its base. A new supergroup gets the default plot.
  The base's server is started the way a mission's is.

## What CI showed, and what only the Thor can show

Shown on the CI machine (it plays the app's part with a script; the Android
app itself does not run there):

- **A typed login.** The real ARM64 client was given a login the way the
  launcher gives it (a name, a salt and a key, no password). The script
  typed the name and password, the client accepted them once and showed the
  character list, and a second hero was made there (account run
  46375385450, passed; the same in two earlier runs).
- **Quick login.** In the next session of that run the client logged in by
  itself and chose the server by itself. The first try of this stopped at
  the game's one-entry "Select a server" list; that is why the client now
  chooses it.
- **Deleting a hero.** The script deleted the second hero in the character
  list (delete button, the name typed, OK). The database server's record
  of the deletion was found, the session went on, the first hero entered
  and its save was verified. This was the harder case: the deleted hero was
  the one played last.
- **A supergroup base.** `/sgcreate`, then `/enterbase`: the base's server
  started, the hero arrived in the base 143 s after the command (CI is
  slower than the Thor), `/exitbase` brought the hero back to the zone, and
  the save was verified (base run 46394106591, passed; an earlier run,
  46353574165, left with a zone command instead).
- The usual checks with the rebuilt client: a new hero, reopen and save
  (runtime run 46382240407, passed), and CI's test mission (mission run
  46387339886, passed: 1 arrival, 1 return).
- The key the launcher makes and the key the game makes agree, and both
  equal the standard one (PBKDF2), in tests on a desktop machine.
- The published file was downloaded and checked: its game-side files are
  the files of this commit, the app holds the login code, and the game
  client inside is the rebuilt one.

Not shown in CI:

- **The Game login section of the app.** CI does not run the Android
  screens. The rules behind the two fields are tested; tapping them is not.
- **A login name other than COHLOCAL on the running game.** CI's script
  types COHLOCAL / offline, so the login set there used that name with a
  real key. Another name, and the refusal of a wrong password, are tested
  on the client's login code built for a desktop machine, not on the
  running game.
- **A base beyond its entry room**: the editor, placing items, the entry
  portal, a second visit to a base that already exists, prestige.

Only the Thor can show:

- that the game's password field takes your password from the Android
  keyboard;
- how long a base takes to open there, and what it is like inside.

## Steps (update in place: no uninstall; assets and the navigation map pack stay imported)

1. Install 0.13.94 over the installed version.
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
   - Supergroup bases (test; in the game's chat type /sgcreate and a name, then /enterbase; needs the game's own zone travel and the imported zone assets)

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
6. **Launch C: a supergroup base.** Options: tick **Supergroup bases**.
   **Play**, enter with a hero you do not mind testing with.
   - Open the chat and type `/sgcreate` and a name for the group, for
     example `/sgcreate Thor Testers`. The game may not answer in the
     chat; the next step shows whether it worked.
   - Type `/enterbase`. Expected: a loading screen, then the base's entry
     room.
   - Look around.
   - Leave: type `/exitbase`. Expected: a loading screen, then the zone
     you came from. (The base's entry portal should do the same; I have
     not tried it. If you try it and it does nothing, use `/exitbase`.)
   - **Save character / log out**, **Finish**, export.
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
- A base: `character_zoning.stock_travel.mission_maps` (`bases`: started,
  arrivals; `starts[].base`; `refused`), the base server's console
  (`character-zoning-generation-*-console-tail.txt`).
- The marker and the mission: as in the 0.13.93 sheet
  (`launch_history.generations[].waypoints`).
- Any launch: `operation.log` (`guest_memory_sample`), `lifecycle`
  (`trim_memory`), `android_process_exit_history`.

Details: `HANDOFF-X86.md`, section "0.13.94 (109)".

CI at `e8b94be5f`: build 46363168601; account 46375385450; runtime
46382240407; mission 46387339886; APK 46393050345 (93,975,042 bytes, sha256
`021464f9fe6f64ace74dc4acac778fc856ff5ee49142c9d7ac52e33ef8238cd7`, signer
unchanged; downloaded and hashed; 53 guest files equal the commit). Base
46394106591 at `f0576b03a` (a change to CI's script only) with the same
build.
