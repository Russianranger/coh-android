# City of Heroes on SteamOS: fifth test package

This runs the game from this repository on a Steam Deck, offline: the original
servers, a PostgreSQL database in a plain folder, and a 64-bit PC build of the
client. It is made for Gaming Mode: the Thor's button display, power trays and rings are
part of the game. New in test 5:

- **Places and commands on one page, without typing.** Hold **LT** and press **Menu**: go to
  any zone, to the base, to the auction house, set the hero's level, train without a trainer.
- **The Mission Architect.** Make missions of your own, test them, publish them and play
  them, offline. One is there already: **Mirror Match**, a duel with your own double.
- **Bases can be built with the controller.**
- **Who is defeated falls over,** and who is knocked away tumbles, as in the original game.
- **Steam's keyboard comes up by itself** when you press **A** on a text field.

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

The same line updates an older test and keeps your heroes. From test 4 it takes less than a
minute; from test 2 or 3 two or three, because the servers have to learn the Primalist; from
test 1 it downloads 3.3 GB more. A new installation downloads 8.2 GB and needs about 25 GB of
free space. It asks nothing, needs no password, and stays inside the folder `coh-steamos` in
your home folder. If it is interrupted, run the same line again; it goes on where it stopped.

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
| LT + Menu | places and commands |

In windows, menus and questions the D-pad goes from one thing to the next, and the right
stick moves the cursor freely. **A** clicks, **X** right-clicks, **B** closes or says no,
**Y** says yes, **LB** and **RB** scroll. On full-screen pages, such as the hero creator,
**X** is Next and **B** is Back. In the list of heroes **A** starts with the hero you
played last.

- **To put a power into a tray:** open the powers window from the windows ring, go to the
  power, hold **A**, go down to the tray, and let go on a slot.
- **To write:** press **A** on the text field, or take the windows ring's chat entry. If the
  keyboard does not come up, press **Steam + X**.

On the desktop the Deck's own controls stay as they are, a mouse and a few keys, and the
buttons do not show. Keyboard and mouse work everywhere.

## Change the buttons

1. Press **Menu** and choose **Controller Buttons**, near the end of the list. The page
   shows what every button does; hold LT, RT or both to see their sets.
2. Press the button you want to change, alone or together with LT, RT or both.
3. Choose what it should do. **LB** and **RB** change the group (trays, your hero's
   powers, inspirations, rings, movement, targets, windows, pets), the D-pad goes up and
   down, **A** takes it. **Y** leaves the button empty.
4. Press **Menu** and choose **Save for** your hero or **Save for all heroes**. Nothing
   changes in the game before that.

The same page behind **Menu** has more: what is in the four rings, the size, place and
colours of the display, how fast the stick turns the view, another hero's buttons, and the
original ones. A finger on the screen works too. The game goes on meanwhile, so do it in a
quiet place.

A layout file made with the Thor app works here too: put its `consoleport.json` in
`~/coh-steamos/saves/controller`.

## Places and commands

Hold **LT** and press **Menu**, or choose **Places and Commands** in the game's menu. **LB**
and **RB** change the group, the D-pad goes up and down, **A** does it.

- **Zones:** all of them, with the levels their missions are for. A zone needs 10 to 20
  seconds the first time in a session. The hero gets there without tram, ship or door. Grey
  ones do not take this hero yet; the line below the name says what they ask for.
- **Supergroup and base:** found a supergroup (it asks for a name), go to its base, build,
  leave.
- **Missions and trade:** the Mission Architect and its studio, the auction house, and the
  way out of a mission. **Finish the mission** is for one that something in it keeps from
  ending.
- **The hero:** left and right choose a level, **A** gives the experience for it, and **Train**
  takes the powers and slots, one level after the other.

## Build a base

In the base choose **Build** on that page. The list of rooms and things is at the lower edge.

- **A** takes one from the list. It hangs on the cursor then; move it with the right stick to
  where it turns blue, and **A** puts it down. **X** turns it, **B** puts it away.
- **LB** and **RB** move the view closer and further. **R3** changes between the cursor and
  looking around; the left stick moves the hero, and the view with him.
- **B** ends building.

Rooms and things are paid with prestige, but here nobody checks the price.

## The Mission Architect

**Mission Architect** on the page of places opens its window anywhere. **Browse and Play** has
what is published. **My Creations** has what you made, and **Mirror Match** from the start.

1. In **My Creations** press **A** on a story to open it. Its buttons are at the right end:
   **Publish**, **Edit**, **Test**, **Delete**. **Test** plays it at once. A published one has
   **Play** in **Browse and Play**.
2. The game asks whether to enter the Architect's mode: **Y**. The hero is brought to the
   Architect's studio and the guide speaks. Ask about available missions, take the one there
   is, and close the talk with **B**.
3. **X** leads into the mission, through the light beside you. Afterwards you stand here
   again, and **X** talks to the guide: about the next mission, or his last words.

While you play a story all other contacts are silent. **The Architect's story** on the page of
places quits it; during a test it also has tools, such as going to the next enemy. If you went
away in the middle, **To the Architect's studio** leads back.

What you make is in `~/coh-steamos/saves/files/Missions`. A `.storyarc` file from somebody
else goes there too; it shows up in the window the next time you open it from the page.

## Settings

**City of Heroes settings** on the desktop has the switches. They count from the next
start.

| Switch | At first |
|---|---|
| Unlock all power sets and costume pieces (the auction house needs it) | on |
| The Primalist; it stays as long as one of your heroes is one | on |
| Auction house: `/auctionhouse` opens it anywhere | on |
| Mission Architect: publish stories of your own and play them | on |
| Teammates, recruited at the VIP Vendor by the statue in Atlas Park | on |
| Task forces for one hero alone | on |
| Accolade and veteran powers without earning them | off |
| Water, shadows, bloom and the other graphics effects | off |

## What to try

1. Start in Gaming Mode. Do the buttons show, and do they do what they say? Try the
   D-pad in the menus and create a hero with it.
2. Change a button, save, quit, start again: is it still there? Is the text big enough to
   read?
3. Go to a few zones with **LT + Menu**, and to the Architect's studio. Play **Mirror Match**.
4. Atlas Park: stand in front of City Hall for a minute, then run through the streets.
5. Talk to a contact with **X**, take a mission, play it to the end.
6. Recruit teammates at the VIP Vendor and fight beside them.
7. Found a supergroup and build a room. Does Steam's keyboard come up for the name?
8. Defeat somebody: does he fall as a body falls?
9. Press the power button in the middle of a session, wait a minute, wake it up.
10. End it once from the game's menu and once with Steam's **Exit game**. Your hero is
    saved both times.
11. Turn the graphics effects on in the settings and compare.

If the server of a zone ever stops by itself, the game says **Lost connection to
server** and is back at the hero list after some seconds. Choose your hero again.

## Send the report

Every session leaves a file `coh-report-….zip` on the desktop, also when it was played
in Gaming Mode; the newest five stay. It holds the result, how fast each place ran and
opened, whether a controller reached the game, and the logs, without the database
password. Send that file, also when something went wrong; then it matters most.

## What does not work yet

- **Arena matches.** The game's own rules want at least two players on two sides. The duel in
  **Mirror Match** is the nearest thing to it.
- **A base without a supergroup.** The game's makers left it half finished: no room can be
  joined to its entrance. A supergroup of your own gives you a whole one.
- The Primalist has no sample pictures in the creator and no ancillary power pools, as on
  the Thor.
- What the Thor shows on its second screen beside the commands (powers, map, items) is in the
  game's own windows here: the windows ring.

## Other commands

`~/coh-steamos/coh` alone lists them. `start --cap 60` limits the frame rate,
`start --window` plays in a window, `options` is the settings window, `status` lists the
saved heroes, and `remove` deletes everything, the heroes too.

How it is made and what is known: [NOTES.md](NOTES.md).
