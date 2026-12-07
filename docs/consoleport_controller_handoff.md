# ConsolePort-style controller layer — handoff

For the agent integrating it. Written 2026-12-03 against `x86/perf-round3` at `7ea7e6ba7` (0.13.98).

**Owner's requests (2026-12-02):** make controller input "more streamlined, similar to ConsolePort for World of Warcraft"; build a mockup combining command bindings, pointer-free targeting, a crossbar with trigger modifiers and radial rings, as close to ConsolePort's look as possible. The owner tried the mockup ("it works wonderfully") and asked for "a handoff document and all the necessary code so my fable agent can attempt to integrate it".

**What you are getting:** a complete, staged integration in `integrations/consoleport/`. Nothing in the build path changes until you run its installer. Everything that can run on a desktop JDK has been run. The Android build, the client build and every device behaviour are still unverified. Getting those verified is your job.

---

## 0. Integration (0.13.99, 2026-12-03)

The layer is installed (`4b96ffe2d` as staged, `71bb68aa8` and `ca80d2e17` the review). The staged
copies and `install.py` are gone from `integrations/consoleport/`; the mockup stays. Sections 1 to 14
below are the handoff as written, for the design and its reasons. Where they differ from the code,
this section is right.

**Changed in review**

| Finding | Change |
|---|---|
| At the login screen, the character list, the creator and the level-up screen nothing takes a bind, and A clicked only for 4 s after the right stick moved. | `CpInput.setMenus`: there A is a left click, B Escape, X Enter, Y and L3 the text dialog, the D-pad the arrow keys; no sets, no rings. The HUD shows one line. The game says which it is (0140's new line `game 0|1 <hero id>`); without the state file the guest's "connected" decides. |
| `/bind_load` was typed once per session, but the game keeps binds with the hero. | Typed once for each hero id that enters the world in the session (`CpController.refresh`). |
| A chord stays down 80 ms; a click or key inside that time met its modifier (a Ctrl-click in the tray makes a power the automatic one). | Every native output releases the chord first (`nativeAction`, `holdNative`). |
| The game's default profile binds Left Ctrl alone to `+alt2tray` (`upstream/i24/data/menu/defaultkey/defaultkeybindings.kb`): every Ctrl chord flashed the third tray, and holding jump showed it. | The bind file ends with `LCTRL "nop"` (`CpBindFile.FIXED`), 73 lines. |
| 0139 took the nearest clickable entity: the player's own pet for anyone with pets, often a passer-by in a zone. | Own pets are left out (`entIsMyPet`); a contact or other persistent NPC (`contactOrPnpc`), mission item, base detail or door entity is preferred to the rest. |
| A state file left by an earlier client was read as the current state. | 0140 writes the file again every 5 s when nothing changed; the app ignores a file older than 15 s (`STALE_MS`); the guest removes the file at every launch. |
| The state was read only while the HUD was drawn, and compared by the file's counter (each client restarts it). | Read whenever the game is in front and the mode is on; compared by content. |
| The glow of the held set's small icon was drawn with an unscaled radius. | `(r+7)*s`. |
| Five tests in `armport/tests` pinned a patch's place from the end of the series and failed with 0139 and 0140 after them; `test_client_commands_java` still expected 0.13.95. | They name the place from the start. |

**Added**

- The keyboard (owner, 2026-12-03: "make sure there is a function to bring up the keyboard in one of
  the radial menus"): `native:ChatEntry`, the top slice of the Windows ring and LT + L3. It opens a
  dialog with the Android keyboard; with a hero in the world it types Enter, the line, Enter (a chat
  line or slash command, up to 64 characters), or, unticked, types into the game field that was
  selected. Outside the world it is the text dialog. It is also an action of the ordinary controller
  profile. `native:TextEntry` stays as "Keyboard: type into the selected field".
- CI, `single_player_probe=controller`: the script writes the app's default bind file
  (`armport/app/consoleport-default-keybinds.txt`, tied to `CpBindFile` by a test) into the shared
  folder, types `/bind_load`, presses one chord of each kind of the pool, and reads the state file.

**Still as the handoff says**

- Doors that are world geometry need the cursor. Sending the hero's own position to the server would
  let it pick any door within 90 ft (`MAX_DOOR_BEACON_DIST`), so 0139 was not extended.
- Inspirations ring: small inspirations by name. Travel ring: example powers.
- The 72-chord limit; chords type into an open chat line.
- CI does not run the Android classes: controller events, the HUD's drawing on a device and the
  bindings editor are untested there.

### 0.13.100 (2026-12-03): the game's pictures, and mouse look

Owner, after 0.13.99 on the Thor: "The implementation of the controls is great, but we need to
tweak it a bit. I would like powers to maintain the graphics you would see normally. I also need a
way to alternate the cursor from a mouselook mode and a free cursor mode. I know with other
controls that utilize mouse look, the cursor needs to pin itself in the middle and hide itself
while in mouselook mode, so implement something similar here".

**Pictures** (client patch 0142, `CpIconStore`, `CpHudState`, `CpHudView`).

- The client writes one file per picture beside the state file:
  `consoleport-icon-KEY.rgba` = `COHICON1`, width and height (16 bits, low byte first), four
  zero bytes, RGBA rows from the top. KEY is the sprite's name in lower case. The pixels come from
  `armportAtlasSpritePixels` (`graphics/textureatlas.c`): the atlas's own load sequence
  (`texFind`, `texLoadRawData`, `uncompressRawTexInfo`, `texUnloadRawData`) on a copy, because the
  atlas frees its pixels once a sprite is in a page. At most two files a poll (200 ms), each once
  per client run; the guest removes the files of an earlier client.
- State lines: `icon KIND SLOT KEY` after a `slot` line; `power KEY NAME` for each click or toggle
  power of the hero and `insp KEY NAME` for each inspiration carried (for buttons and ring slices
  bound by name). A line appears once its file is written. Slots now list inspirations and macros
  too (0140 listed powers only). The state buffer is 12,288 bytes (the app reads up to 16 KB).
- The app reads a named picture once per session on the state reader's thread and draws it
  clipped to the round slot, under the recharge sweep and the toggle ring. Without a picture a
  slot looks as in 0.13.99.

**Mouse look** (client patch 0143, `CpInput`, `CpLook`, `ClientSurface`).

- The app's pointer is absolute (a VNC pointer): relative motion ends at the screen edge, and a
  jump back to the middle would read as motion. So the game takes the turning from where the
  pointer is *held*. `stick_look N` (N: top speed in degrees a second, 0 off) sets `canlook`; while
  it is on, `armportStickLookFrame` (`win/input.c`, after the mouse was read) replaces
  `mouse_dx`/`mouse_dy` by a rate read from the cursor's offset from the middle of the window:
  reach = 2/5 of the height, rest = reach/10, deflection = (|offset| - rest)/(reach - rest), looking
  up and down at 3/5 of the speed. `CpLook` computes the same offset for the stick.
- The lowest bits of the two offsets are the app's beat, a counter from 0 to 3 stepped about
  every 120 ms. The game counts the time the pointer did not change in frames (at most 100 ms
  each, so a frame the game took long over is not silence): after 400 ms it turns nothing, after
  1500 ms it ends the look (`why=silent`). A menu, a closed app or a switched-off layer cannot
  leave the camera turning or the cursor hidden; `CpInput` asks again when it is back.
- `CpInput` holds the game's look to the mode: chords `CTRL+F11` (`stick_look N`) and `CTRL+F12`
  (`stick_look 0`), kept back from the pool (70 chords are left; the default scheme uses 68),
  pressed whenever the look wanted differs from the `look` line of the state (without a state
  file: three times). Wanted: mode is mouse look, a hero is in the world, this hero's binds were
  loaded 4.5 s ago, no dialog of the game is up. The pointer parks before the look-on chord and
  stays parked until the game reports the look off, so entering and leaving never turn the camera;
  the cursor shows again at the middle.
- `native:LookToggle` switches the mode: R3 by default (the nearest enemy moved to LT + R3). A
  scheme saved by 0.13.99 gets it on R3 at load (`CpScheme.Draft.addLookToggle`). A touch on the
  game while parked also switches to the free cursor (that touch is not sent).
- Settings: `look` (start in mouse look, default on) and `lookSpeed` (60 to 360, default 180).
- The left stick is untouched: in the game's default profile A and D already step sideways and
  Q and E turn (`defaultkeybindings.kb`), so with the right stick turning the layout is a
  twin-stick one. (A filter that swapped A/D for Q/E in mouse look was written and removed for
  that reason.)
- CI (`single_player_probe=controller`): the script reads the pictures as the app does and prints
  one (`CONTROLLER_PICTURE_V1`, base64); it presses the look chords, holds the pointer at the full
  reach with the beat for four seconds, reads `look 1` and `look 0` from the state, and leaves a
  second look without a pointer event, which the client must end as `silent`
  (`CONTROLLER_LOOK_V1`; the waits follow the state file, since CI's frame rate is not known).
  The look is one action on the script's own clock, a pointer event every tenth of a second:
  run 47225104159 failed because the first version's steps were RFB frames (seconds) apart
  with no pointer event between them, and the client's watch ended the look in the gap.
  Run 47232827294 (build 47198193909's client): `look 1` after 0.1 s, yaw 234 degrees in 4 s
  (13 frames of 18 degrees at about 3 FPS; a frame counts at most 100 ms), pitch 0, then
  `command` and `silent`. Five pictures written, one decoded and viewed. Nothing of the
  app's side ran there.

---

### 14.0.1 (2026-12-07): arranging on the game, side colours, binds and look at entry

Owner, after 0.13.100 on the Thor: "I want to be able to adjust what is in each block - whether
that is drag and drop or a menu ... preferably both similar to how console port does it"; "a lag
between when the character entered the world and when I could effectively use mouse look.
Preferably this would be initiated prior to world entry"; "repositioned ... villains ... red ...
heroes ... blue ... maybe ... an opacity ... ultimately this will replace the power bars".

- **Arrange mode** (`CpHudEditor`, `CpHudView.beginEdit`): Setup, "Arrange the controller HUD (on
  the game)". The HUD view takes the touches: a tap on a block calls `EditListener.blockTapped`
  (menus: tray slot, a power of this hero, another action, a ring, a power or an inspiration by
  name, nothing); a drag from block to block is `Draft.swap`; a drag from the palette (the hero's
  `power` lines, paged) is `Draft.place(..., "power:NAME")`; any other drag moves the HUD. The bar
  has the shown trigger set, size, opacity, colours, "HUD to the middle", the spare key count,
  Cancel and Save. The controller is not live for the game while it is open (`dialogOpen`), the
  state is still read.
- **Scheme**: `x`, `y` (shift of the HUD as a fraction of the view, at most 0.5 and 0.85) and
  `theme` (`auto`, `hero`, `villain`); a scheme of 0.13.99 or 0.13.100 loads with the middle and
  `auto`.
- **Colours**: state line `side 0|1|2` (client patch 0144: hero, villain, Praetoria);
  `CpHudView.themeColor`.
- **Entry** (client patch 0144, `ARMPORT_HUD_ENTRY`): the client loads `keybinds.txt` and starts
  the stick look for each hero that enters; state line `binds ID`. `CpController` writes the bind
  file at session start, takes `binds ID == hero id` as the load, and `CpInput` adopts the look.
  The typed `/bind_load` remains for binds changed while a hero is in the world and for a client
  without the patch.
- **Not done**: hiding the game's own trays; rings' slices in arrange mode (still in the bindings
  dialog); a look restarted by the game when the same hero comes back from the character list
  (the app starts that one, as in 0.13.100).
- **CI** (run 47794609592): the script types no `/bind_load`; `CONTROLLER_ENTRY_V1` shows the
  look on and the binds loaded at the hero's connection, the look taken over, turned 108 degrees
  in 2 s and ended by its chord. The Android classes did not run.

## 1. Status at a glance

| Part | Where (staged) | Installed to | State |
|---|---|---|---|
| App classes (10 files, `Cp*.java`) | `integrations/consoleport/android/java/…/cohclientinteractive/` | `android/interactive/src/main/java/…/cohclientinteractive/` | Written; desktop tests pass; Android classes compile against SDK stand-ins with `-Xlint:all -Werror` |
| App wiring (ClientActivity, ControllerManager, ClientCommands, InteractiveRfbClient, ClientRuntime, `build_thor_apk.py`, one existing test) | `integrations/consoleport/patches/android-wiring.patch` | in place | Applies cleanly to `7ea7e6ba7`; existing tests unchanged (see §12) |
| Guest change (bind-file link, HUD file variable) | `integrations/consoleport/patches/guest-armport-interactive.patch` | `armport/app/armport_interactive.py` | Applies cleanly; unit-tested |
| Client patch 0139 `/interact_nearest` | `integrations/consoleport/client-patches/` | `armport/patches/` + `series` | Applies on top of the full 0001–0138 series; **not compiled** (needs CI) |
| Client patch 0140 HUD state file | same | same | Applies on top of 0139; **not compiled** (needs CI) |
| Tests | `integrations/consoleport/tests/test_consoleport_java.py` | `tools/android/interactive/` | 19 tests, all pass after install |
| Installer | `integrations/consoleport/install.py` | — | `--check` passes (installs into a temporary worktree and runs the tests there) |
| Mockup (approved) | `integrations/consoleport/reference/consoleport_hud_mockup.dc.html` (+ `canvas.json`) | — | Reference only. Live copy: https://claude.ai/artifact/C6DMxV48wzCrJRutzfHY7X |

Not done (needs you, CI or the owner): building the APK, building the client with 0139/0140, any device run, a version bump and release notes.

## 2. What the player gets

- **Hold LT, RT or both** and every button switches to another set (ConsolePort's modifiers). By default the sets are the game's own power trays: LT = first tray, RT = second tray, LT + RT = third tray, slots 1–8 on A, B, X, Y and the D-pad (clockwise from up for 5–8). Any slot can be rebound to a power by name, a targeting command, a window, a pet command, an inspiration, a ring, or a controller output (click, Escape, Tab, wheel, Enter, text dialog, options menu).
- **With no trigger held:** A jumps (held: keeps rising), B clears the target, X talks/uses/enters the nearest thing in reach (0139), Y follows the target, LB/RB step through enemies, R3 targets the nearest enemy, L3 toggles autorun, View opens the map. Using an attack with nothing targeted already picks the nearest enemy (stock game: `trayobj_select` → `selectNearestTargetForPower`, no patch needed).
- **The D-pad opens rings** (radial menus): up Travel, right Pets and bots, down Windows, left Inspirations. Press and hold, point with the right stick, let go to use. A quick tap leaves the ring open: the D-pad or the stick points, A uses, B closes.
- **Cursor wake** (ConsolePort's interface cursor): for 4 s after the right stick moves the cursor, and while the game shows a dialog, contact, store, trade, reward, map-choice or defeat window (0140), A is a left click and B is Escape.
- **A button HUD** over the game, drawn as in the mockup: ten clusters (big icon for the held set, three small icons for the other sets tucked behind it), LT/RT pills, a set banner, the ring, and a small row for L3, View and R3. With 0140 the tray slots show the power's initials, a recharge sweep, a dashed ring for a toggle that is on and a blue tint when there is not enough endurance.
- **Start always opens the options menu.** The left stick walks and the right stick moves the cursor exactly as before.
- **Setup tab:** a "ConsolePort-style controller (beta)" checkbox and a "ConsolePort bindings" editor (buttons × four sets, the four rings, HUD size and opacity, and the settings above). Off by default; turning it off restores the ordinary profile at once.

## 3. Install, check, test

```sh
python3 integrations/consoleport/install.py --check   # temp sparse worktree of HEAD: install + run tests; changes nothing here
python3 integrations/consoleport/install.py           # install into this checkout (idempotent; refuses to overwrite differing files)
cd tools/android/interactive && python3 -m unittest test_consoleport_java test_client_controller_java test_client_sidebar_commands test_client_commands_java
cd armport/tests && python3 -m unittest test_client_routing
```

The installer:
1. copies the ten `Cp*.java` files into the interactive source set;
2. `git apply`s `patches/android-wiring.patch`, falling back to `--3way` if the files moved;
3. `git apply`s `patches/guest-armport-interactive.patch`;
4. copies `client-patches/0139-*.patch` and `0140-*.patch` into `armport/patches/` and appends them to `series`. It refuses if another patch already uses 0139 or 0140. In that case, renumber: rename the file, update the series entry and the "patch 0139/0140" comments in the patch text and in the Java and Python comments that mention them.
5. copies the test into `tools/android/interactive/`.

It never builds, signs, commits or pushes, and it never touches `upstream/`.

To edit a client patch later, use the repo's own tool: `python3 armport/scripts/patchwork.py init <dir>` (applies the whole series as commits, 0139/0140 included once installed), commit a fixup, and run `patchwork.py export <dir>`.

## 4. How it works

```
gamepad ─► ControllerManager ─┬─ buttons, triggers, D-pad, Start/View ─► CpInput ─┐
                              │   (only while ConsolePort is on)                   │ atoms: "ControlLeft","F1",
                              └─ sticks ─► ControllerInput (base layer:            │ "MouseLeft","Escape",
                                   Main's sticks only: WASD + cursor)              │ "ClientMenu", wheel …
                                         │  right stick ─► CpInput.point() while   ▼
                                         │  a ring is open (cursor held still)  ControllerBridge (existing gates)
                                         ▼                                         │
                                    cursor / WASD                                  ▼
                                                              RFB key/pointer events ─► Xtigervnc ─► Wine ─► game
                                                                                                  │
   CpController ── writes files/s/consoleport-keybinds.txt ─────────── /presentation-socket ──┐     │ binds:
                   types /bind_load once per session (Commands-tab route and gate)            │     │ CTRL+F1 "+up" …
                   polls files/s/consoleport-hud.txt (150 ms, background thread) ◄── 0140 ◄───┼─────┘
                   ─► CpHudView (draws) and CpInput (dialog → cursor wake)                    │
   guest armport_interactive.py: armport-client-<id>/keybinds.txt → /presentation-socket/consoleport-keybinds.txt
```

**Commands go through binds, not typing.** Typing a chat command costs 240 ms per character (`InteractiveRfbClient.tapCommandKey`). So the app assigns every distinct command one spare key chord, writes a bind file, and the game runs the command when the chord arrives. Only `/bind_load` is typed: 10 characters, once per session, and again after the editor saves.

**Bind file delivery.** `/bind_load` reads `<game folder>/keybinds.txt` (`bindListLoad`, `UI/uiKeybind.c`). The Release client is built with `FINAL` (`cmake/CoXTargets.cmake`), so `isDevelopmentMode()` is 0 and the `C:/keybinds.txt` branch is never taken. The guest links that name to the file the app writes into its socket folder (`files/s`, bound to `/presentation-socket`). The app never creates that folder: `ClientSocketRecovery` makes it with mode 0700 and the guest refuses any other mode. The game keeps binds with the hero (`bindKey(…, save=1)`), so reloading each session is for heroes made since, and for changes.

**One chord at a time.** CoH runs the bind for *every* held modifier (`keybind_findCommand`), so CpInput never holds two chords: a new chord first releases the old one (key up, then modifier up). A chord stays down at least 80 ms. A "+" command (jump) stays down while its button is held. Every other command is released after 80 ms whatever the button does, so no modifier is held for long while the left stick walks.

**Sets.** LT and RT go to CpInput with ControllerInput's hysteresis (press at 35 %, release below 20 %). They never reach the game.

**HUD state (0140).** With `ARMPORT_HUD_FILE` set, the client writes at most 5 times a second, and only when the text changed:

```
COHHUD 1
seq 17
ui 0                       1 while a dialog/contact/store/trade/reward/map-choice/defeat window is up
tray 0 1                   kind (0 powexec_slot, 1 altslot, 2 alt2slot) and the tray number those commands use
slot 0 3 640 1 Fire Blast  kind, slot 1-10, ready 0-1000, flags (1 toggle on, 2 auto, 4 low endurance), name
end
```

It writes a temporary file, then `MoveFileExA(…, MOVEFILE_REPLACE_EXISTING)`. The guest sets the variable only when the app launched with the option on (`COH_CONSOLEPORT=1`). Without it, the HUD still works; it just shows slot numbers and no recharge.

## 5. Default scheme and its bind file

The default is `CpScheme.defaults()`. The chords are assigned in order (sets none → LT → RT → LT+RT across the buttons, then the rings) from the pool in §6. There are 68 distinct commands for 72 chords. The four unused chords and any later unused ones are bound to `nop`, so a changed scheme never leaves an old command behind.

| Button | No trigger | LT | RT | LT + RT |
|---|---|---|---|---|
| D-pad up | Travel ring (app ring) | First tray · slot 5 (`CTRL+F10` → `powexec_slot 5`) | Second tray · slot 5 (`SHIFT+F8` → `powexec_altslot 5`) | Third tray · slot 5 (`CTRL+7` → `powexec_alt2slot 5`) |
| D-pad left | Inspirations ring (app ring) | First tray · slot 8 (`CTRL+F11` → `powexec_slot 8`) | Second tray · slot 8 (`SHIFT+F9` → `powexec_altslot 8`) | Third tray · slot 8 (`CTRL+8` → `powexec_alt2slot 8`) |
| D-pad right | Pets and bots ring (app ring) | First tray · slot 6 (`CTRL+F12` → `powexec_slot 6`) | Second tray · slot 6 (`SHIFT+F11` → `powexec_altslot 6`) | Third tray · slot 6 (`CTRL+9` → `powexec_alt2slot 6`) |
| D-pad down | Windows ring (app ring) | First tray · slot 7 (`SHIFT+F1` → `powexec_slot 7`) | Second tray · slot 7 (`SHIFT+F12` → `powexec_altslot 7`) | Third tray · slot 7 (`CTRL+0` → `powexec_alt2slot 7`) |
| A | Jump (`CTRL+F1` → `+up`) | First tray · slot 1 (`SHIFT+F2` → `powexec_slot 1`) | Second tray · slot 1 (`CTRL+1` → `powexec_altslot 1`) | Third tray · slot 1 (`CTRL+B` → `powexec_alt2slot 1`) |
| B | Clear target (`CTRL+F2` → `unselect`) | First tray · slot 2 (`SHIFT+F3` → `powexec_slot 2`) | Second tray · slot 2 (`CTRL+2` → `powexec_altslot 2`) | Third tray · slot 2 (`CTRL+E` → `powexec_alt2slot 2`) |
| X | Interact (`CTRL+F3` → `interact_nearest`, 0139) | First tray · slot 3 (`SHIFT+F4` → `powexec_slot 3`) | Second tray · slot 3 (`CTRL+3` → `powexec_altslot 3`) | Third tray · slot 3 (`CTRL+F` → `powexec_alt2slot 3`) |
| Y | Follow target (`CTRL+F4` → `follow`) | First tray · slot 4 (`SHIFT+F5` → `powexec_slot 4`) | Second tray · slot 4 (`CTRL+4` → `powexec_altslot 4`) | Third tray · slot 4 (`CTRL+G` → `powexec_alt2slot 4`) |
| LB | Previous enemy (`CTRL+F5` → `target_enemy_prev`) | Previous ally (`SHIFT+F6` → `target_friend_prev`) | Nearest ally (`CTRL+5` → `target_friend_near`) | — |
| RB | Next enemy (`CTRL+F6` → `target_enemy_next`) | Next ally (`SHIFT+F7` → `target_friend_next`) | Assist (`CTRL+6` → `assist`) | — |
| L3 | Autorun (`CTRL+F7` → `++autorun`) | Type a chat line (app's text dialog) | — | — |
| R3 | Nearest enemy (`CTRL+F8` → `target_enemy_near`) | — | — | — |
| View (Select) | Map window (`CTRL+F9` → `toggle map`) | — | — | — |
| Start | Options menu (fixed) | | | |

Rings (slice 0 at the top, clockwise):
- **Travel**: Sprint (`CTRL+H`) · Super Speed (`CTRL+I`) · Fly (`CTRL+J`) · Super Jump (`CTRL+K`) · Long Range Teleport (`CTRL+L`) · Ouroboros Portal (`CTRL+N`) · Mission Transporter (`CTRL+O`) · Base Transporter (`CTRL+P`) — all `powexec_name`.
- **Inspirations**: Respite (`CTRL+Q`) · Catch a Breath (`CTRL+R`) · Luck (`CTRL+T`) · Enrage (`CTRL+U`) · Insight (`CTRL+Y`) · Sturdy (`SHIFT+B`) · Break Free (`SHIFT+C`) · Awaken (`SHIFT+E`) — `inspexec_name` matches display names exactly (case ignored), so these are the small ones.
- **Pets and bots**: `petcom_all` attack · follow · goto · stay · aggressive · defensive · passive · dismiss (`SHIFT+F` … `SHIFT+M`).
- **Windows**: map (`CTRL+F9`, shared with View) · powerlist · enhancements · salvage · recipes · contacts · badge · options (`SHIFT+N` … `SHIFT+U`). The names were checked against `s_aUserWindows` in `UI/uiWindows.c`. Note that `toggle powers` is the *tray*; the Powers window is `powerlist`. The mockup said `powers`; the code uses `powerlist`.

The mockup's example used named Fire Blast powers; the shipped defaults use tray slots so they work for every hero. The editor's "Add a power by name…" restores the mockup's style per hero.

## 6. Key pool (CpBindFile.POOL) and why

72 chords, in assignment order: `CTRL+F1–F12`, `SHIFT+F1–F12` except F10, `CTRL+1–0`, `CTRL+` letters except W A S D C V X Z M, `SHIFT+` letters except W A S D. The order puts the chords that type nothing first.

The following are left out:
- **ALT chords**: Windows' system menu and ALT+F4; the game also tends to bind ALT itself.
- **SHIFT+F10**: the context menu.
- **SHIFT+digits**: Xtigervnc lifts Shift to produce the unshifted digit keysym, so the game would see a plain digit. ControllerBridge only upper-cases letters while Shift is held, which works because `'A'` is the shifted level.
- **W A S D**: the left stick holds them; a chord whose key is already down never reaches the game.
- **CTRL+C V X Z**: edit shortcuts.
- **CTRL+M**: a carriage return, which would send an open chat line.

If the chat line is open, chords type into it: SHIFT letters arrive as capitals. B in cursor wake (Escape) closes it.

A CoH bind holds one modifier, which is why there are no CTRL+SHIFT chords. If a scheme needs more than 72 different commands, the extra ones are listed (`Result.unassigned`). The editor says so and the HUD hints "No spare key left". Ideas for more room are in §11.

## 7. The app classes

All are in package `io.github.russianranger.cohclientinteractive`. The first six have no Android imports.

- **CpAction** — the catalog of actions. COMMAND actions are bind commands. RING actions open an app ring. NATIVE actions are ControllerBridge outputs. Ids are stable strings: `jump`, `window:map`, `pet:attack`, `native:MouseLeft`, `slot:N`/`altslot:N`/`alt2slot:N`, `power:NAME`, `insp:NAME`, `ring:ID`. Names are limited to letters, digits, space and `'-:.!&`, at most 40 characters, so nothing can break out of the quoted bind or chain `$$`.
- **CpScheme** — consoleport.json (format 1) with a strict JSON reader, atomic save, and the defaults. Thirteen bindable buttons × four sets; four rings × eight slices (rings cannot hold rings); settings: `hud`, `swap`, `petals`, `hold`, `pointerWake`, `scale` (0.6–1.4), `opacity` (0.3–1).
- **CpBindFile** — pool, assignment, file text (no comments or blank lines, because `bindListLoad` prefixes `bind `), and the COMMAND → chord map.
- **CpInput** — the state machine (§4). It is fed by ControllerManager and outputs to a `ControllerInput.Sink` (the activity's ControllerBridge, so every existing gate applies). `baseLayers()` builds ControllerInput's only layer while the mode is on.
- **CpHudState** — the parser for 0140's file.
- **CpSvgPath / CpIcons** — the mockup's 55 icons and 4 D-pad chevrons as SVG path data (copied verbatim; a test compares them with the mockup) and a parser with arcs, which turns them into `android.graphics.Path`.
- **CpHudView** — the HUD. It uses the mockup's 1280×720 geometry (clusters `CL`, petals `PET_OFF`, ring at 640,300, radii 64/172, items at 118), scaled to the view and anchored bottom-centre. A test checks the geometry against the mockup. It never takes touch, focus or accessibility.
- **CpBindingsDialog** — the editor, built with AlertDialog and spinners in the style of ControllerDialog. It works by touch, or with the D-pad's ordinary focus while capture is off.
- **CpController** — the glue the activity keeps. It owns CpInput and CpHudView, loads and saves the scheme, writes the bind file, asks the activity to type `/bind_load` once per session (retrying every 5 s while refused), and polls the HUD file on a background thread while the HUD shows.

## 8. The wiring (what `android-wiring.patch` changes)

- **ControllerManager** — a `consolePort(CpInput)` switch. While it is on, buttons, triggers, D-pad, Start and View go to CpInput (`feed()`); ControllerInput is configured with `CpInput.baseLayers(Main)`; the right stick goes to `CpInput.point()` while a ring is open (the cursor stays still) and reports `pointerActivity()` beyond the deadzone; the 16 ms tick also ticks CpInput; capture on/off reaches CpInput.
- **ClientActivity** — the field; creation right after the ControllerManager, with the HUD inserted between the game surface and the cursor overlay (the cursor stays on top) and below the menu; the Setup tab checkbox, button and help line; `refreshConsolePort()` on the 32 ms input tick (HUD visible = game session running, input active, menu closed, window focused; binds load when `canSendPerformanceCommand()` and the service allows `LOAD_BINDS`); `consolePortHost()` (load binds on the Commands tab's route, the dialog sets `mappingsOpen`, the checkbox state is persisted); `close()` in `onDestroy`.
- **ClientCommands** — `LOAD_BINDS("load_binds","/bind_load",false)` with its status text.
- **InteractiveRfbClient.gameCommandAllowed** — also allows exactly `/bind_load`. The two allow lists must agree; the existing test checks that.
- **ClientRuntime** — `consolePortEnabled()` / `setConsolePortEnabled()` (pref `consoleport-controller` in `client-launch-options`) and `COH_CONSOLEPORT=0|1` in the guest environment.
- **build_thor_apk.py** — the ten files in `ADDED_JAVA_SOURCES`. The build counts sources, so an unlisted file fails the build.
- **test_client_commands_java.py** — knows the fourth command and its line.

The version (`VERSION_NAME, VERSION_CODE = '0.13.98', 113`) is deliberately unchanged. Bump it when you cut a build (the repo convention is a THOR-TEST-x.md and release notes per version).

## 9. Client patches

**0139-armport-interact-nearest** (`cmdparse/cmdgame.c`, `UI/uiCursor.c`, `UI/uiCursor.h`). A new command `interact_nearest`. It uses the selected target if a left click on it would do something; otherwise it picks the nearest entity such a click would talk to, use or enter, within `INTERACT_DISTANCE`. The rules are copied from `handleMouseOverEntity` and the click-to-move path in `playerSticky.c`: NPCs, clickable base details and friendly critters are touched with `CLIENTINP_TOUCH_NPC`; mission items need `closeEnoughToInteract`; door entities use `enterDoorClient`; every candidate must pass `isEntitySelectable` (as `cursorFind` requires) and, except doors, the vision phase. The target window then shows who answers. With nothing in reach it prints a chat line. It logs `ARMPORT_INTERACT_V1 found=0|1 type=… door=…`. It is not guarded by `__aarch64__`: it is a plain new command and harmless in the i686 reference build. **Limitation:** doors that are world geometry ("Door" property on a group def) are not entities, so they still need the cursor (wake it, point, A).

**0140-armport-controller-hud-state** (`UI/uiTray.c`, `UI/uiTray.h`, `game.c`). `armportHudStatePoll()` is called from `engine_update` next to patch 0121's poll, guarded like 0121 (`__aarch64__ && __MINGW32__`), so the i686 reference is unchanged. It uses the same tray lookups as the tray UI (`tray_razer_adjust`, `current_trays`, `getTrayObj`, `character_GetPowerFromArrayIndices`, `powerInfo_PowerGetRechargeTimer`, `trayslot_IsActive`) and Win32 file calls only. Without `ARMPORT_HUD_FILE` it returns at once.

What was checked here: both patches apply with `git apply --whitespace=nowarn` on a `patchwork.py init` tree (upstream + 0001–0138), the same way patchwork applies the series. The new C functions were syntax- and type-checked with gcc and clang (`-std=c11 -Wall -Wextra`) against stub declarations written to match the real signatures; that is not the real headers. **CI must build both ARM64 and i686** (`armport-reference.yml` builds the client from the series).

## 10. Integration plan and acceptance

1. **Install and test on the host.** Run `install.py --check`, then install. Expected: `test_consoleport_java` 19/19; `test_client_controller_java`, `test_client_sidebar_commands`, `test_client_routing` unchanged; `test_client_commands_java` has only its existing failure (its version check still names 0.13.95).
2. **CI client build.** Run the ArmPort reference/build workflow with 0139/0140 in the series, for ARM64 and i686. Fix compile errors with patchwork. Acceptance: both build, and the replay/reference comparisons the series normally passes still pass.
3. **APK.** The owner must approve building or signing an APK (repo rule). Build with the normal Thor path (`armport/app/build_thor_apk.py` / its workflow) and bump the version. Acceptance: the build's source count check passes, and the Setup tab shows the checkbox and the bindings button.
4. **Device test** (owner, Thor; give them this list):
   1. Setup tab → tick "ConsolePort-style controller (beta)" → Play.
   2. When the hero is in the world, the status line says "Controller binds loaded" and the game's chat shows the "keybinds loaded" message. If it does not: see §11, "bind load".
   3. Hold LT: the banner says "LT set" and the big icons change; press A → tray 1 slot 1 fires (an attack picks the nearest enemy if nothing is targeted).
   4. LB/RB cycle enemies; R3 targets the nearest; B clears.
   5. Walk to a contact, press X → the contact dialog opens (0139). B closes it (cursor wake: the dialog makes B Escape).
   6. Hold D-pad up, point the right stick at Sprint, let go → Sprint toggles. Tap D-pad down → Windows ring stays open; D-pad right then A → Enhancements.
   7. Hold A while flying or with Super Jump → keeps rising.
   8. Move the right stick: the cursor moves and the HUD banner says "Cursor · A clicks · B closes"; after 4 s, A jumps again.
   9. Use a power with a recharge: its slot shows a sweep (0140); a toggle shows the dashed ring.
   10. Start opens the menu; untick the checkbox → the original controller profile works at once.

   Ask for the report export plus a short screen recording. In the guest report, look for `controller_consoleport` (`binds_linked: true`) and in the client log for `ARMPORT_INTERACT_V1`.
5. **Polish** after the device test: HUD size and position on Thor, which defaults feel right, the follow-ups in §13.

## 11. Risks, and what to look at first

- **Bind load.**
  - The command goes out on the Commands tab's route (Enter, `/bind_load`, Enter) when `canSendPerformanceCommand()` allows it. The status line says when it was typed.
  - If the game says nothing, check that `armport-client-<id>/keybinds.txt` is a link to `/presentation-socket/consoleport-keybinds.txt` and that the app wrote the file (it needs `files/s` to exist, which it does after any launch).
  - If the game prints the lines back as errors, the file format is wrong (`bindListLoad` prints each failing line).
- **Chords and the VNC/X path.**
  - Expect `CTRL` then `F1` keysyms from ControllerBridge (the test checks the order through the real bridge).
  - If chords do nothing in game, try `/bind CTRL+F1 "say hi"` by hand with a keyboard to separate a bind problem from a delivery problem.
  - Then check whether Xtigervnc delivers Control+F-keys and Shift+letters as expected. Shift+letter relies on the upper-case keysym.
- **Default binds on the bare modifier keys.** If the game binds `CTRL` or `SHIFT` alone (for example a momentary alt tray), every chord also triggers that briefly.
  - Fix A: add `LCTRL "nop"` / `LSHIFT "nop"` lines (and the CTRL/SHIFT forms) to the bind file.
  - Fix B: move the pool to plain keys.
  - Check `/bind_save` output on device first.
- **Keys held across set changes.** The one-chord rule covers chords. The left stick's W A S D are unaffected: CTRL+W etc. are never bound.
- **Chat open.** Chords type into it (§6).
- **Powers by name.** These are exact display names; the game answers in chat if the hero lacks the power. The Travel ring's defaults are examples (most heroes lack some).
- **Inspirations ring.** It covers small inspirations only (exact display names). See §13 for a dynamic ring.
- **World-geometry doors.** 0139 cannot reach them (§9).
- **72-chord limit.** See §6. If owners hit it, possible ways out:
  - plain F-keys as a last resort (only emitted when assigned);
  - per-ring bind pages swapped with `bind_load_file_silent` (slow to type);
  - a client patch with a new command that runs "slot N of an app-defined list" (one bind per button and set, list written by the app).
- **Performance.** The HUD redraws on change and during the 160 ms press flash. The HUD file is at most 5 writes per second and about 2 KB. Poll reads happen off the main thread.
- **Losing LB/RB right-click.** The ordinary profile used LB/RB for right-click and turning the view. In ConsolePort mode the camera follows the hero (A/D turn via the left stick). If the owner wants a free camera, bind `native:MouseRight` to a set.
- **Repo rules.**
  - Never edit `upstream/`.
  - Native changes go through patchwork.
  - Building or signing an APK needs the owner's approval.
  - No merges, releases or protected-branch changes without the owner.
  - `STATUS.md` stays within 40 lines.
- **CI routing.** The `classify_*_change.py` scripts route unknown files to full builds. Expect that, and don't add allowlist entries without reason.

## 12. Verification log (this handoff)

- `install.py --check` (sparse worktree of HEAD plus this package): `test_consoleport_java` OK (19, none skipped); `test_client_controller_java` OK; `test_client_sidebar_commands` OK; `test_client_routing` OK; `test_client_commands_java` only its existing version failure.
- Before and after the wiring: all 72 test files under `tools/` and `armport/tests` that read a touched file were run with and without the edits. The only difference was `armport/tests/test_client_routing.py`, which was fixed by making the guest step tolerant (it never stops a launch). Failures present before *and* after, untouched: `test_classify_storage_cleanup_change`, `test_client_commands_java` (version), `test_client_gpu_repair_evidence`, `test_storage_recovery_ui`.
- javac `--release 8 -Xlint:all -Werror`: all `Cp*` classes plus the wired ControllerManager against the SDK stand-ins in the test; the two new ClientActivity methods compiled in a host class with the activity's member signatures.
- C: both patches apply after 0138; the new functions compile with gcc/clang `-Wall -Wextra` against stub declarations.
- Not run anywhere: an Android build, a client build, a device session.

## 13. Follow-ups worth doing (not started)

- **Real power icons**: read each power's icon texture name with 0140 and draw the game's own icons, as ConsolePort does.
- **Dynamic Inspirations ring** from the HUD state (the client knows the inspiration tray), executed with `inspexec_tray col row`.
- **Side-bar layout for 4:3 in 16:9**: on Thor the game is pillarboxed (about 240 px each side at 1080p). The clusters could sit in the bars at scale ~0.8 instead of over the game.
- **A controller-navigable editor**, like the mockup's menu (Bindings / Bind file / Settings tabs), instead of the touch dialog.
- **Per-hero schemes**: key the scheme by hero name from the session's connected event.
- **More HUD state**: target name and con colour, endurance bar, and pet count for the Pets ring.

## 14. Files

```
integrations/consoleport/
  README.md                         what is here and the two commands
  install.py                        installer and --check
  android/java/io/github/russianranger/cohclientinteractive/
    CpAction.java CpScheme.java CpBindFile.java CpInput.java CpHudState.java
    CpSvgPath.java CpIcons.java CpHudView.java CpBindingsDialog.java CpController.java
  patches/android-wiring.patch      app wiring (git diff against 7ea7e6ba7)
  patches/guest-armport-interactive.patch
  client-patches/0139-armport-interact-nearest.patch
  client-patches/0140-armport-controller-hud-state.patch
  tests/test_consoleport_java.py    → tools/android/interactive/ (embeds its SDK stand-ins and harness)
  reference/consoleport_hud_mockup.dc.html, canvas.json   the approved mockup (Design canvas source)
docs/consoleport_controller_handoff.md   this file
```
