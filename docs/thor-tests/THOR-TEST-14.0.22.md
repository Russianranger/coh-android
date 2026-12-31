# Thor test: COH Atlas Gameplay 14.0.22 (ARM64 client)

14.0.22 has the two changes you asked for on December 29. It installs over
14.0.21 (version code 137). The app, the guest scripts, the zone server and
the game client changed; the database server did not.

None of it has been on a Thor. CI ran the real servers and the real client
and tried each rule on a zone server, but it did not fight a street group for
ten minutes.

## Options (set once, before Play)

- Leave everything under **Recommended** ticked. The new one there is
  **Defeated enemies stay away for 10 minutes**; an update turns it on.
- Keep **Unlock all power sets/costume options** (Test) as you had it.
- Leave **Accolade, veteran reward and promotional costume powers for every
  hero** (Experimental) unticked.

## What to try

1. **Costume powers.** Log in Prima and open the Powers list. The seventeen
   costume-change powers are gone (PPD Hardsuit, Freakshow Boss, Carnival
   Harlequin, Ring Mistress, Knives of Artemis, Praetorian Clockwork, Ghoul,
   Praetorian Policeman, Rikti, Vahzilok, Coralax, Olympian Guard, Mk-VI, IDF
   Ranger, Talon Huntress, RuluShin, Riptide). Costume pieces in the tailor
   and at character creation are as before.
2. **Vendor powers.** The same list no longer has the powers you took at the
   VIP Vendor, and no Image of the Well Pet. This happens once for each hero.
   Take what you want at the vendor again (the pet is under Pets), log out
   and in: what you took is still there.
3. **Respawn.** In Atlas Park, defeat a group, note the time, and stay near.
   It should not come back for ten minutes. Then walk away, come back after
   the ten minutes, and it may be there again.
4. **A second hero.** Log in another hero and check the Powers list the same
   way.
5. Quit from the game's own menu and export both reports.

## What I would like to know

- Is any power left in a hero's list that the hero did not earn or take?
- Do enemies you defeated come back before ten minutes anywhere?
- Is ten minutes right, or would you like another number?
- With teammates recruited: did the game ever stop for a minute or more just
  after a hero came into a zone? CI's software renderer did that at times. The
  GPU renderer your Thor uses does not run that code, so I do not expect it;
  an export of such a session would settle it.

## Limits

- The wait is for groups you defeat. A spawn point that was empty when you
  passed can still fill later, and a group you left alive follows the game's
  own rules.
- Groups of Atlas Park and Mercy Island that used to come back after 10 to 30
  seconds now wait ten minutes too. A starter task that asks for one kind of
  enemy may need a short walk to the next group.
- Leaving a zone and coming back starts that zone fresh, as before.
- Unticking the respawn option gives the game's own timing back.
