# City of Heroes on SteamOS: second test package

This runs the game from this repository on a Steam Deck, offline: the original
servers, a PostgreSQL database in a plain folder, and a 64-bit PC build of the
client. New in test 2: **all 66 zones and the missions**. Trams, gates and mission
doors work, and each zone's server starts when you go there. The tutorials and a
start as a villain work too, and sleep no longer throws you out of the game.

It is still a test. Its main question is whether the Deck holds 60 fps, so it
measures that, zone by zone, and writes a report. Built and tried on an Arch Linux
system much like SteamOS, but **not yet on a real Deck**.

## Install, or update from test 1

1. Hold the power button and choose **Switch to Desktop**.
2. Open **Konsole** from the application menu.
3. Copy this line, paste it there (hold L2 or right-click, then **Paste**) and press
   Enter:

```
curl -fsSL https://raw.githubusercontent.com/Russianranger/coh-android/steamos/steamos/install.sh | bash
```

The same line updates test 1: it downloads 3.3 GB more and keeps your heroes. A
new installation downloads 8.2 GB and needs about 25 GB of free space. It asks
nothing, needs no password, and stays inside the folder `coh-steamos` in your home
folder. If it is interrupted, run the same line again; it goes on where it stopped.

If you still have the `COH-Assets-1.0.0-*.zip` or `COH-Navigation-Maps-1.2.0-*.zip`
packs from the Thor, put them in `~/coh-steamos/downloads` first and they are not
downloaded again. Keep that folder afterwards: the game takes the paths of villains
and citizens from it when you first enter a zone.

## Play

Open **City of Heroes (test)** on the desktop. A window shows the servers starting,
then the game opens at the hero list. Choose the ready-made hero and press **Next**,
or make your own.

| On the Deck | In the game |
|---|---|
| D-pad | walk and turn |
| right trackpad, R2 | pointer, click |
| hold L2 and move the pointer | look around |
| Steam + X | keyboard |

Those are the usual Desktop Mode controls; a proper controller layout comes later.
The frame rate is at the top of the screen: green from 60 up, yellow from 40, red
below.

Quit from the game's own menu: **Menu**, **Quit**, **Quit to Desktop**, with one click;
a second one cancels it. Your hero is saved, the servers stop, and the window shows the
result.

## What to try

1. Atlas Park: stand in front of City Hall for a minute, then run through the streets.
2. Take the tram or a gate to another zone. Steel Canyon and Skyway City are next door.
3. Take a mission from a contact and play it to the end.
4. Quit inside a mission, start again, and check where your hero wakes up.
5. Do the same with **City of Heroes (test, all effects)**. That one turns on the
   water, shadows and bloom the Thor plays without.
6. Listen for music and sound, and try sleep and wake in the middle of a session.

To see many zones quickly, press Enter, type `/mapmove` and a number, and press Enter
again: 1 Atlas Park, 5 Kings Row, 6 Steel Canyon, 7 Skyway City, 8 Talos Island,
11 Brickstown, 61 Peregrine Island, 71 Mercy Island, 77 Grandville. For a supergroup
base type `/sgcreate` and a name, then `/enterbase`; `/exitbase` leads out.

If the server of a zone ever stops by itself, the game says **Lost connection to
server** and is back at the hero list after some seconds. Choose your hero again.

## Send the report

Every session leaves a file `coh-report-….zip` on the desktop. It holds the result,
how fast each place ran and opened, and the logs, without the database password. Send
that file, also when something went wrong; then it matters most.

## What does not work yet

- The auction house, teammates and the other extras of the Thor app; its options, its
  button bar and its second screen.
- Arenas, personal bases, and missions made by players (Architect).
- Ragdolls, as on the Thor.
- Gaming Mode is untested. You can add the desktop icon to Steam and try.

## Other commands

`~/coh-steamos/coh` alone lists them. `start --cap 60` limits the frame rate,
`start --window` plays in a window, `status` lists the saved heroes, and
`remove` deletes everything, the heroes too.

How it is made and what is known: [NOTES.md](NOTES.md).
