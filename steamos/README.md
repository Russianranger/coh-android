# City of Heroes on SteamOS: first test package

This runs the game from this repository on a Steam Deck, offline: the original
servers, a PostgreSQL database in a plain folder, and a new 64-bit PC build of
the client. It is a test with one zone, **Atlas Park**. Its main question is
whether the Deck holds 60 fps, so it measures that and writes a report.

Built and tried on an Arch Linux system much like SteamOS, but **not yet on a
real Deck**.

## Install

1. Hold the power button and choose **Switch to Desktop**.
2. Open **Konsole** from the application menu.
3. Copy this line, paste it there (hold L2 or right-click, then **Paste**) and press
   Enter:

```
curl -fsSL https://raw.githubusercontent.com/Russianranger/coh-android/steamos/steamos/install.sh | bash
```

It downloads 5 GB and needs about 20 GB of free space while it works. It asks
nothing, needs no password, and stays inside the folder `coh-steamos` in your
home folder. If it is interrupted, run the same line again; it goes on where it
stopped.

If you still have the four `COH-Assets-1.0.0-*.zip` packs from the Thor, put
them in `~/coh-steamos/downloads` first and they are not downloaded again.

## Play

Open **City of Heroes (test)** on the desktop. A window shows the servers
starting, then the game opens at the hero list.

- One ready-made hero is there. Choose it and press **Next**.
- Or make your own. Answer **No** to the tutorial and choose **Hero**: only
  Atlas Park exists in this test.

| On the Deck | In the game |
|---|---|
| D-pad | walk and turn |
| right trackpad, R2 | pointer, click |
| hold L2 and move the pointer | look around |
| Steam + X | keyboard |

Those are the usual Desktop Mode controls; a proper controller layout comes
later. The frame rate is at the top of the screen: green from 60 up, yellow from
40, red below.

Quit from the game's own menu: **Menu**, **Quit**, **Quit to Desktop**. Your hero is saved, the
servers stop, and the window shows the result.

## What to try

1. Stand in front of City Hall for a minute, then turn around slowly.
2. Walk or run through the streets for five minutes, and fight a few villains.
3. Quit, start again, and check that your hero stands where you left it.
4. Do the same with **City of Heroes (test, all effects)**. That one turns on the
   water, shadows and bloom the Thor plays without.
5. Listen for music and sound, and try sleep and wake in the middle of a session.

## Send the report

Every session leaves a file `coh-report-….zip` on the desktop. It holds the
result and the logs, without the database password. Send that file, also when
something went wrong; then it matters most.

## What does not work yet

- Other zones, trams, missions behind doors, the auction house, supergroup bases.
- The tutorial and a start as a villain. The game then says that "new maps cannot be
  started" and returns to its login screen: press **Exit** and start again.
- The Thor app's options, its button bar and its second screen.
- Ragdolls, as on the Thor.
- Gaming Mode is untested. You can add the desktop icon to Steam and try.

## Other commands

`~/coh-steamos/coh` alone lists them. `start --cap 60` limits the frame rate,
`start --window` plays in a window, `status` lists the saved heroes, and
`remove` deletes everything, the heroes too.

How it is made and what is known: [NOTES.md](NOTES.md).
