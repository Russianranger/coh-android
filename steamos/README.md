# City of Heroes on SteamOS: third test package

This runs the game from this repository on a Steam Deck, offline: the original
servers, a PostgreSQL database in a plain folder, and a 64-bit PC build of the
client. New in test 3:

- **Gaming Mode and the controller.** The Thor's button display, power trays and
  rings are part of the game now. No setup beyond adding it to Steam.
- **The Thor app's extras:** auction house, teammates, task forces for one hero,
  everything unlocked. A settings window switches them.
- The game opens while its servers are still starting, and the ready-made hero has powers
  in the tray from the start.

It is still a test. It was built and tried on an Arch Linux system much like SteamOS,
but **not yet on a real Deck**. Whether the Deck holds 60 fps is the main question, so
the game measures it, zone by zone, and writes a report.

## Install or update

1. Hold the power button and choose **Switch to Desktop**.
2. Open **Konsole** from the application menu.
3. Copy this line, paste it there (hold L2 or right-click, then **Paste**) and press
   Enter:

```
curl -fsSL https://raw.githubusercontent.com/Russianranger/coh-android/steamos/steamos/install.sh | bash
```

The same line updates an older test and keeps your heroes. From test 2 it takes under a
minute, from test 1 it downloads 3.3 GB more. A new installation downloads 8.2 GB and
needs about 25 GB of free space. It asks nothing, needs no password, and stays inside
the folder `coh-steamos` in your home folder. If it is interrupted, run the same line
again; it goes on where it stopped.

If you still have the `COH-Assets-1.0.0-*.zip` or `COH-Navigation-Maps-1.2.0-*.zip`
packs from the Thor, put them in `~/coh-steamos/downloads` first and they are not
downloaded again. Keep that folder afterwards: the game takes the paths of villains
and citizens from it when you first enter a zone.

## Add it to Gaming Mode, once

1. In the same window type this and press Enter:

```
~/coh-steamos/coh steam
```

2. Double-click **Return to Gaming Mode** on the desktop. The game is in your library
   under **Non-Steam**, named **City of Heroes**.
3. On its page press the controller picture beside **Play**, open the current layout's
   name, then **Templates**, and choose **Gamepad With Mouse Trackpad**. The right
   trackpad is a mouse then, which helps in windows.
4. Press **Play**. In the game press the **...** button, open the battery page, and set
   the frame limit to 60.

## The controller

The screen shows what each button does. Hold LT, RT or both, and it shows that set.

| Button | What it does |
|---|---|
| left stick, right stick | walk, look around |
| A, B, X, Y | jump, clear the target, talk or use, follow |
| LB, RB | previous and next enemy |
| LT, RT, LT + RT held | your first, second and third power tray: slots 1 to 4 on A B X Y, 5 to 8 on the D-pad |
| D-pad | rings: up travel, right pets, down windows, left inspirations. Hold, point with the right stick, let go |
| L3, R3 | autorun; mouse look or free cursor |
| View, Menu | map; the game's menu |

In windows, menus and questions the D-pad goes from one thing to the next, and the right
stick moves the cursor freely. **A** clicks, **X** right-clicks, **B** closes or says no,
**Y** says yes, **LB** and **RB** scroll. On full-screen pages, such as the hero creator,
**X** is Next and **B** is Back. In the list of heroes **A** starts with the hero you
played last.

- **To put a power on a button:** open the powers window from the windows ring, go to the
  power, hold **A**, go down to the tray, and let go on a slot.
- **To write:** press **Steam + X**, or take the ring's chat entry. On full-screen pages
  **Y** opens the keyboard too.

A layout file made with the Thor app works here too: put its `consoleport.json` in
`~/coh-steamos/saves/controller`.

On the desktop the Deck's own controls stay as they are, a mouse and a few keys, and the
buttons do not show. Keyboard and mouse work everywhere.

## Settings

**City of Heroes settings** on the desktop has the switches. They count from the next
start.

| Switch | At first |
|---|---|
| Unlock all power sets and costume pieces (the auction house needs it) | on |
| Auction house: `/auctionhouse` opens it anywhere | on |
| Teammates, recruited at the VIP Vendor by the statue in Atlas Park | on |
| Task forces for one hero alone | on |
| Accolade and veteran powers without earning them | off |
| Water, shadows, bloom and the other graphics effects | off |

## What to try

1. Start in Gaming Mode. Do the buttons show, and do they do what they say? Try the
   D-pad in the menus and create a hero with it.
2. Atlas Park: stand in front of City Hall for a minute, then run through the streets.
3. Talk to a contact with **X**, take a mission, play it to the end.
4. Recruit teammates at the VIP Vendor and fight beside them.
5. Take the tram to another zone. Steel Canyon and Skyway City are next door.
6. Open the chat entry of the windows ring: does Steam's keyboard come up?
7. Press the power button in the middle of a session, wait a minute, wake it up.
8. End it once from the game's menu and once with Steam's **Exit game**. Your hero is
   saved both times.
9. Turn the graphics effects on in the settings and compare.

To see many zones quickly, open the chat entry, type `/mapmove` and a number:
1 Atlas Park, 5 Kings Row, 6 Steel Canyon, 7 Skyway City, 8 Talos Island,
11 Brickstown, 61 Peregrine Island, 71 Mercy Island, 77 Grandville. For a supergroup
base type `/sgcreate` and a name, then `/enterbase`; `/exitbase` leads out.

If the server of a zone ever stops by itself, the game says **Lost connection to
server** and is back at the hero list after some seconds. Choose your hero again.

## Send the report

Every session leaves a file `coh-report-….zip` on the desktop, also when it was played
in Gaming Mode; the newest five stay. It holds the result, how fast each place ran and
opened, whether a controller reached the game, and the logs, without the database
password. Send that file, also when something went wrong; then it matters most.

## What does not work yet

- The Thor app's second screen, and its editor for the buttons.
- The Primalist archetype.
- Arenas, personal bases, and missions made by players (Architect).
- Ragdolls, as on the Thor.

## Other commands

`~/coh-steamos/coh` alone lists them. `start --cap 60` limits the frame rate,
`start --window` plays in a window, `options` is the settings window, `status` lists the
saved heroes, and `remove` deletes everything, the heroes too.

How it is made and what is known: [NOTES.md](NOTES.md).
