# Thor test: COH Atlas Gameplay 14.0.9 (ARM64 client): second-screen companion, a new hero without leaving, accolades earned

14.0.9 answers your message of 2026-12-14 16:13: all three phases of the
companion, a new hero from the character list, and the accolade powers, in
one release. It installs over 14.0.8 (version code 124 after 123). The game
client, the zone server and the app changed.

**None of the three has run on a device or in CI as you will use it.** CI has
no second display, never taps a power, and never makes a hero after another
has played. Please treat this as a first test and send the export either way.

## What is new

### Second-screen companion

- **Controller** tab: tick **Second-screen companion**. It is off by default
  and does nothing on a device with one screen. It needs **ConsolePort-style
  controller** ticked before Play (that is what makes the game report its
  state).
- On the second display, five tabs:
  - **Powers**: the hero's click and toggle powers by power set, with their
    pictures. Tap one to use it.
  - **Inspirations**: the ones carried. Tap one to use it.
  - **Map**: the zone's own map picture, the hero as a yellow arrow, train
    stations, hospitals, stores, neighbourhood names, the mission (orange)
    and your thumbtack (pink).
  - **Items**: enhancements in the tray and in powers, salvage, recipes.
    Lists only; slot and craft in the game.
  - **Controller**: opens the ConsolePort bindings or the HUD arranger on
    the game screen; Enter base and Exit base.
- The panel never takes the controller or the keyboard from the game.
- Limits I know of:
  - Tapping a power types its command into the game's chat, so it takes a
    moment and does nothing while a menu or text entry is open.
  - Missions and bases have no map picture (the game draws those from the
    rooms). The panel says so and still shows your position.
  - The whole zone is shown; the game's fog of unexplored areas is not.
  - Contacts are not on the map yet; the mission and the waypoint are.

### A new hero without leaving the app

- From the character list (the game's Quit to character select), an empty
  slot now opens the creator even after a hero has played.
- The session follows the new hero once the game has saved it for the first
  time, about a minute after it enters the world. **Please do not use Save
  character / log out during that first minute or two**; I do not know what
  the app reports if you do (the game still saves the hero).
- Deleting a hero still needs Save character / log out first.
- A launch that starts with a brand-new hero as its first hero is as before.

### Accolade powers

- Found: with **Unlock all content**, the game treated the store's accolade
  products as owned, and each gives its accolade power at level 3. That is
  why new heroes had about nine of them.
- Now those products are never owned, so accolades come only from their
  badges, earned in play.
- Heroes that already have them keep them (you said you will start fresh).

## What CI showed, and what only the Thor can show

- **Everything builds and the old paths still play**: two heroes and both
  switches (run 49433983870); mission, controller and screen (49441177012);
  a new hero, reopen, save and logout (49445886523).
- **The companion's file code ran without harm** in the mission run, which
  plays with the controller option on. That run does not print what the
  file held, so I have not seen a map or a list come out of the game.
- **One failure I cannot explain.** The first two-hero run (49429946626)
  failed in its first session: the game ran at 2 frames a second instead of
  10 when the test asked it to log out, and the logout was not delivered in
  time. The companion's code was not active in that run. The same run again
  passed, and so did the two after it. I do not know the cause; if the game
  turns very slow for you, export.
- **Desktop tests of the rules**: the companion file's reading, the map's
  mirrored x and the hero's heading, which power names may be typed, the
  setting-aside of a hero made in a session.

Not shown anywhere: the panel on a second display; tapping a power or an
inspiration; a real zone's map picture; whether touching the lower screen
disturbs the game; a hero made after another had played (the game side and
the app side are both new and untested together); accolades staying away at
level 3.

## Steps (update in place: no uninstall; nothing to import)

1. Install 14.0.9 over 14.0.8.
2. **Setup** tab: **Set up / update runtime**, wait for **Runtime ready**.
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

4. **Controller** tab: tick **ConsolePort-style controller** and
   **Second-screen companion**.
   - Does a panel appear on the lower screen? If not, what does the app say?
5. **Play**, enter with a hero.
   - Does the game still take the controller and keyboard normally?
   - **Powers**: are they listed with pictures? Tap one: does it fire, and
     how long does it take? Does the chat line get in the way?
   - **Inspirations**: tap one. Is it used?
   - **Map**: is the zone picture there? Is the arrow where you are, and does
     it turn the way you face? If it is mirrored or offset, tell me how.
   - **Items**: do the lists match the game's windows?
   - Enter a mission: what does the Map tab show?
   - Untick the option while playing: does the panel go away and the game
     carry on? Tick it again.
6. In the game, quit to the character list. Choose an empty slot and make a
   new hero. Enter the world and play for two or three minutes.
   - Did the creator open? Did the app stay calm?
   - After a few minutes: **Save character / log out**. What does the app say?
7. **Play** again with the new hero. **Commands** tab, **Set level…**, 5, and
   train. Has any accolade power appeared? (Before, they came at level 3.)

If the app closes to the Android home screen at any time: open it again,
**Setup** tab: **Recover interrupted reports**, **Play** tab: **Reports /
export**, export what was recovered.

## Still open

- The app being closed by Android on 2026-12-14 while you arranged the
  controller: not explained. If it happens again, export at once.
- 14.0.6 and 14.0.8 app changes (ring arranger, bubbles, asset checklist):
  tell me what you think of them when you have looked.
- The left stick still types W, A, S and D into an open chat line.

## Report

The export, and what you saw at steps 4 to 7. Lines I will read: the client's
`ARMPORT_COMPANION_MAP_V1`, `ArmPort heroes: a new hero is made after one
has played`; the guest's `hero_made_in_session`, `hero_switched`
(`to_made_in_session`), and the session's result.

CI at `7c16b71d8`: build 49411923861; switches 49429946626 (**failed**,
unexplained) then 49433983870 (passed); mission and controller 49441177012;
runtime 49445886523; APK 49450903799 (94,138,968 bytes, sha256
`167c86ce09e26310c12fea345be4dc4f1d88aa6518362e5166abc0de9f874918`,
signer unchanged; downloaded and hashed; 54 guest files equal the commit).
