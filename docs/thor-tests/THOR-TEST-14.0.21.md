# Thor test: COH Atlas Gameplay 14.0.21 (ARM64 client)

14.0.21 has the changes you asked for on December 23 and 24. It installs over
14.0.20 (version code 136). The app, the guest scripts, the zone server, the
database server and the game client changed.

None of it has been on a Thor. CI ran the real servers and the real client,
but it cannot look at a screen: the vendor's picture pages, the merit vendor's
click area and the second screen are the parts I have not seen drawn.

## Options (set once, before Play)

- Leave everything under **Recommended** ticked.
- Tick **Unlock all power sets/costume options** (Test). It is the old "Unlock
  all content" under its new name; your tick is kept.
- Tick **Teammates** (Test).
- Leave **Accolade and veteran reward powers for every hero** (Experimental)
  unticked.
- For the second screen: **ConsolePort-style controller** and **Second-screen
  companion** on the Controller tab, as before.

## What to try

1. **Accolades.** Log in Ralakar. The ten store accolades he held are gone:
   the badges and their powers. Anything a hero earned stays.
2. **Keyboard box in the auction house.** Tap the price field, open the
   Keyboard box, type `500`, tap either button. The number goes into the field
   and no bid is placed until you tap Make Offer. The box now has two buttons,
   **Chat line** and **Into a field**.
3. **Your waiting Amulet bid.** It holds 1,000 inf for 2 Amulets at 500. Base
   salvage has traders now (they ask 391 to 529), so it should fill within a few
   in-game days of 30 minutes each. Or cancel it; that should return the 1,000.
4. **Selling a drop.** List a training, dual or single origin enhancement.
   The NPC buyer pays between a store's two prices, so a fair price sells.
5. **An item nobody trades.** Bid on a Hamidon enhancement or an event
   salvage. The game should say "No trader here deals in that item" and take
   nothing.
6. **Clicking the VIP Vendor.** A tap on her should now pick her. The merit
   window still opens from the unseen box she stands in, but only in its
   middle: tap just beside her.
7. **Vendor pages.** Her dialog should show pictures: a tile for each list and
   for Teammates, then twelve powers a page. Tap a picture to take a power or
   give it back; what is yours is green. "Next page", "Take all" and "Give
   back all" are the lines under the pictures.
8. **Teammates' share.** Defeat the same kind of enemy alone and with one or
   two teammates. Each teammate at your side takes a tenth of the experience
   and influence, half at the most. Missions' end rewards are not shared.
9. **Second screen, Powers.** Tap **Choose the powers shown here**, tap up to
   20 powers, tap **Done**. They should fill the screen with no scrolling.
   The choice is kept for each hero.
10. **Hero to get ready.** After this first session the Play tab's new button
    lists your heroes. Pick the one you will play next before the next Play;
    that hero's zone is then prepared while the game starts.
11. Quit from the game's own menu and export both reports.

## What I would like to know

- Do the vendor's pictures show, and are any of them plain white squares?
- Is the vendor easier to tap, and can you still open the merit window?
- Do twenty powers fit the second screen at a size you can use?

## What CI showed (at `c76868e56`)

- Build 51722741228: the client with the click-area patch and the zone server
  with the new server patch compile; the client ran.
- Run 51734963834, real servers: a hero given one store accolade lost the badge
  and the power at login; all 13 vendor pages were built (the longest 3,232 of
  20,000 characters; all 109 powers have a picture); four teammates were made;
  the database server read the 55,641 prices.
- Runs 51738663304 (mission, controller), 51743052952 (runtime) and 51747610545
  (two heroes) passed.
- APK run 51753563607: 94,560,934 bytes, sha256 `cab2ae85…9e9d`. Read back
  from the file: the scripts, the database server, the price table, the zone
  server's new texts and the app's new labels.
- Tested at the desk only: the share of a defeat, the click area's geometry,
  the second screen's grid, the hero picker. No bid, no refusal and no fight
  was run on the real servers.

## Decisions I made (say if you want them otherwise)

- The share counts the teammates on your map, and only defeats are shared.
- With the Experimental option ticked every hero gets the store accolades and
  the vendor's veteran powers. Unticked, store accolades are removed at login
  with no message.
- The merit window still opens, from the middle of the box only.

## Not in this release

- The price field mistake is closed in the app. The game itself still places
  a bid when Enter is pressed in an empty price field; the zone server
  refuses that bid, as in 14.0.20.
- Event salvage, attuned and special enhancements have no traders; they are
  refused, not held.
