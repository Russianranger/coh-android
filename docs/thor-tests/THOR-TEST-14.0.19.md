# Thor test: COH Atlas Gameplay 14.0.19 (ARM64 client): the auction house

14.0.19 is the auction house you approved on 2026-12-22. It installs over
14.0.18 (version code 134). The game client and the zone server are
14.0.18's; the app, the guest scripts and the database server changed.

No hero has traded in it yet. The checks could not click in the game's
auction window, so your first bid is the first real one.

## What it is

The game's own auction window, answered on the device. Open it with
**/ah**, or at an auctioneer.

- **Who you trade with.** Two NPC traders, one selling and one buying,
  stand behind 40,044 items: invention salvage, recipes, crafted
  enhancements and inspirations.
- **Prices.** Each item has a reference price built from the game's own
  data, by rarity and level. The NPCs sell about 15 % above it and buy
  about 15 % below it. Both prices move by up to 15 % each in-game day
  (30 minutes).
- **Where to read them.** Select an item. In its sales history, the first
  line is the price the NPCs sell at today, the second the price they buy
  at today. The next lines are yesterday's.
- **Buying.** A bid at or above today's selling price is filled at once.
  You pay what you bid, as in the original game, so bid the first line.
- **Selling.** A listing at or below today's buying price sells at once,
  for the buying price (the second line), whatever lower price you asked.
- **Waiting.** Any other bid or listing waits. It is held against each
  later day's prices when you open the window, when you log in, and when
  the day changes while you play.
- **Fees.** The game's own: 5 % of your asking price to list, and 10 % of
  the sale in all when you collect, 5 inf at least.
- **No money loop.** No NPC sells below what a store pays, or buys above
  what a store or a worktable charges. For each of the 20,175 recipes
  whose ingredients the NPCs sell, buying them, crafting and selling the
  result back returns less than it cost (98.9 % at best).
- **Where the slots are kept.** In one small file beside the saved game.
  It follows the hero's own saves: after a crash, hero and slots are as
  at the hero's last save.
- **Cost.** Nothing while the option is off. With it on: no new program,
  and by my estimate about 2.5 MB in the database server once the window
  is used and about 4 MB in a zone server that showed it.

## What it needs

- **Auction house** ticked (new, under Test, off by default).
- **Unlock all content** ticked. The game lets an account trade only with
  it, and **/ah** works away from an auctioneer only with it. Without it
  you can look at prices at an auctioneer and nothing else; the app says
  so under the option.

## Limits

- **Not traded by the NPCs:** store-bought, attuned and special
  enhancements, base salvage, tokens, and anything else outside the
  table. You can store, list and bid for such items; nothing answers.
- **A stop during a save can double an item.** The slots file is written
  just before the hero's record goes to the database. A stop between the
  two can leave an item both with the hero and in a slot. Nothing is lost
  in any case.
- **Enhancement converters** were not examined as a way around the price
  guards.
- **The window does not open on mission maps.** That is the game's rule.

## What CI showed, and what only the Thor can show

CI ran the released commit through six stages. Its game is drawn in software
at 2 to 10 frames a second, so none of its times are Thor times.

- **The market's own code, on Linux and on Windows** (run 51153610346):
  every kind of transaction, both traders at the table's prices, the slots
  file, and 4,800 random steps with 470 stops. After a stop with no save
  under way, hero and slots came back exactly as saved (280 stops, and 222
  more of the zone server alone). Of 190 stops during a save, 105 doubled
  something; none lost anything. In 900 trades with the NPCs the hero paid
  1,266 million inf and got 492 million back. Both systems gave the same
  figures. This plays the zone server's half from a model I wrote from its
  source. It is not the zone server.
- **The database server builds with it** (same run), on the first try,
  26 KB larger.
- **The real servers and game come up with it.** In four sessions (runs
  51218284683 and 51223206771) the database server said that it answers
  the auction house, read the saved slots ("ready heroes=0 slots=0") and
  answered the game's question at every login. A new hero, save, reopen, a
  mission, the return to the character list and the Primalist all still
  work with the option on.
- **The window opens.** In one of those sessions the script typed /ah. The
  database server then read the price table ("prices rows=40044") and sent
  the hero's slots and the counts of every item ("inventory ident=1
  slots=0 batch_bytes=259524"). The game went on to travel, save and log
  out.
- **With the option off nothing changed** (runs 51228952596 and
  51234794759): the plain start, and two heroes with both switches.
- **The released file** matches the commit (54 guest files equal),
  holds the price table, the option and the rebuilt database server, and
  is signed with the certificate your installed app has. It is the first
  release signed from the key kept with the pipeline files.

Not shown anywhere: a bid, a listing, a collection or a cancellation by a
hero; what the window lists and how it looks; a waiting order filled on a
later day; the slots after a real crash. Steps 6 to 11 and 15 below are
that test.

Two CI attempts were lost on the way:

- **A mistake of mine.** My script listed the two typed commands, and its
  own list of the commands it may type did not hold them. The stage ended
  at the first one (run 51180749106). A test now types every listed
  command through that list. The fix needed a second build.
- **A lost keystroke.** That second build failed once and passed when its
  failed job was run again unchanged (run 51190508406). The script's typed
  login name had lost its first letter, so the game opened another, empty
  account and waited at an empty character list. CI has failed on typed
  input several times since November; this is the first log that shows
  what was lost.

## Your 14.0.18 session of December 22

39 minutes with **Hold 40 FPS in the world** ticked, three heroes. The
exports agree with what you saw: the device did about a third less work.

| Share of one processor core, in Atlas Park | Dec 20, 60 FPS | Dec 22, 40 FPS |
|---|---|---|
| Game client | 156–166 % | 132 % |
| Display server | 27 % | 12 % |
| Wine server | 23 % | 9 % |
| Database server | 20 % | 7.5 % |
| Two zone servers | 21 % | 13 % |
| These five together | about 2.5 cores | 1.7 cores |

- **40 FPS held.** The game took the cap half a second after Ralakar
  entered and read a median of 40.7 FPS over 406 readings.
- **Temperature.** Android gives the app only the battery's: up 1 °C in
  the first 15 minutes and 3 °C over the 39. On December 20 it rose 4 °C
  in 15 minutes. Android's thermal status stayed at "none".
- **Start.** Play to the login screen took 146 s, with the whole GPU check
  (first start after the update). A pass was recorded for the next start.
  Ralakar stood in Mercy Island 5 min 8 s after Play; about 1 min 50 s of
  that was your own time at the character list.
- **Hero switches.** To Prima in Atlas Park: 27 s, through the waiting
  spare server. To Trallen in Nova Praetoria: 72 s, of which the game
  needed 47 s to load the zone.
- **Memory.** Never under 4.4 GB available, and no warning from Android.
- **Session end.** You left through the game's own Quit. Trallen's save
  was read back and verified; the report files that as "failed" only
  because Finish alone counts as a pass.

**New: the supervisor's own work costs about 0.4 of a core.** While you
play, it prepares the other zones' navigation data, one zone about every
42 s, so that a trip never waits for it. In that first session after the
update it installed 40 zones, in three of every four half-minutes. That
was roughly a sixth of everything the device did. Both of your trips found
their data ready. Later sessions mostly reuse the data and should cost
less; that is not measured. This build does not change it.

Not exercised on December 22: the 10 FPS hold while the app is off screen
(it never left the screen), the remembered GPU check (it needs a second
start), and a 60 FPS run on 14.0.18. Steps 5, 12 and 14 below cover the
first two.

## Steps (update in place: no uninstall; nothing to import; do not clear data)

1. Install 14.0.19 over 14.0.18.
2. **Setup** tab: **Set up / update runtime**, wait for **Runtime ready**.
3. **Controller** tab: **Second-screen companion** ticked, as you had it.
4. **Options** tab: tap **Restore recommended options**. The options then are:

   Game login (above the lists; **Restore recommended options** does not touch it):
   - Login name and password: empty (COHLOCAL / offline) until you save one
   - Quick login: as you left it

   Checked - Recommended (21):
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
   - Remember a passed GPU check (about 30 s less at every start after the first)
   - Servers rest while idle (the database server waits for work instead of looking 900 times a second)
   - Lighter system-call monitor (untick for the 0.13.36 one)
   - Do not monitor ordinary socket traffic (needs Lighter system-call monitor)
   - Find files in any letter case in one step (needs Lighter system-call monitor)
   - Load zone server animations when first used (faster zone start)
   - Remember folder locations in the Wine server (faster file opening)
   - Reuse prepared collision meshes (faster zone start, needs Fast server)
   - Faster number emulation in zone servers (64-bit x87; faster zone start and travel)
   - Finish zone loading while the game loads the zone (needs Fast server)

   Your choice - Optional (2); **Restore recommended options** leaves these as they are:
   - Keep the zone you just left loaded (about 1.2 GB more memory; needs the spare zone server)
   - Hold 40 FPS in the world (cooler, longer battery; evenly paced on the 120 Hz screen; needs the 60 FPS option)

   Unchecked - Test (6), each ticked only for the launch that names it:
   - Start mission maps (test; needs the game's own zone travel and the imported zone assets)
   - Unlock all content (test; store, veteran and pack rewards, locked power sets and archetypes; needs Fast server)
   - Primalist archetype (test; adds its name to the saved game once and stays on; older app versions will not open that saved game; needs Fast server)
   - Supergroup bases (test; create a supergroup and enter its base from the Commands tab; needs the game's own zone travel and the imported zone assets)
   - Auction house (test; NPC traders buy and sell at prices that move each in-game day; type /ah or visit an auctioneer; needs Unlock all content to trade) - new
   - Send only changed screen areas (the display path up to 14.0.17; only if the picture misbehaves)

   Unchecked - Experimental (5):
   - Start King's Row in the background (zoning)
   - Lower the waiting zone server's priority (zoning, experimental)
   - Shared server memory (experiment: zone servers share game data)
   - Draw on the game's own thread (frame rate experiment)
   - Keep prepared zone object files (experimental, ARM64 client; faster zone loading)

   Under "Client and renderer": as you have it (1280 × 720).

   **Then tick these again** (Restore recommended options unticks them):
   **Start mission maps**, **Unlock all content**, **Primalist archetype**,
   **Supergroup bases**, **Auction house**. **Hold 40 FPS in the world**
   stays as you had it, ticked. Leave **Keep the zone you just left
   loaded** and **Send only changed screen areas** unticked.

### Launch A: the first trades

5. **Play** with a hero who has at least 2,000 inf. Note the time from
   Play until the login screen. On December 22 it was 146 s, with the
   whole GPU check.
6. In the world, type **/ah**. Does the window open, and how many slots
   does it show?
7. Find **Luck Charm** (common salvage) and select it. Note the first two
   lines of its sales history. The first should be between 978 and 1,323,
   the second between 722 and 977.
8. **Buy one:** bid the first line's price for 1. It should be bought at
   once. Take it out of its slot. Your inf should be down by the bid.
9. **Sell it:** put the Luck Charm up for 1 inf. Listing takes 5 inf, and
   it should sell at once. Collect the inf. In all you should be up by the
   second line's price less 10 %.
10. **Leave a bid waiting:** bid 100 inf for 1 Luck Charm. It should stay
    as a bid, since no day's selling price is that low. Leave it there.
11. **Store and take back:** put any salvage or recipe into a slot without
    listing it, then take it out again.
12. Close the window. Press **Home**, wait a minute, come back. Is the
    picture smooth again within a few seconds?
13. Gear, **Save character / log out**, then **Finish**, then export.

If a step of 6 to 11 fails, note what the game said, skip the rest of
those steps, and go on with 12. The export holds every line the database
server wrote about the market.

### Launch B: the slots after a restart

14. **Play** with the same hero. Note the time from Play until the login
    screen. With the GPU check of launch A remembered it should be about
    30 s under those 146 s.
15. Type **/ah**. The bid of step 10 should still be there, waiting.
    Cancel it: the 100 inf should come back.
16. **Finish**, then export.

### Only if the picture misbehaves

Stripes, patches that do not update, or tearing that 14.0.17 did not have:
tick **Send only changed screen areas** for one more launch and tell me
which looked right.

If the app closes at any point: open it again, **Recover interrupted
reports**, and send everything.

## Still open

- Shall the supervisor prepare fewer zones ahead, or more slowly? See the
  December 22 session above.
- Was Wayfinder's gentler memory killer on for the session of December 20?
  The export cannot show it.
- Base prices are free for your heroes (access level 9). Shall I enforce
  them?
- 14.0.17's memory handoff (the zone you left for a base stopped under a
  critical warning) has not been seen on the Thor yet. The December 22
  session had no memory warning and no base visit.
- The left stick still types W, A, S and D into an open chat line.

## Report

The exports, the times at steps 5 and 14, and what happened at each of
steps 6 to 12 and 15. Lines I will read: `local_market` and the database
server's console (`COH_LOCAL_MARKET_V1`), then `pass_memory`,
`frame_cap` (its `background` reason at step 12), `program_cpu` and
`graphs_ahead_cost`.

CI at `7e676a92e`: database server 51153610346; build 51190508406 (one
job run again); Primalist and the auction window 51218284683; mission and
controller 51223206771; runtime 51228952596; dry APK 51234332661; hero
switches 51234794759; APK 51242154834 (94,384,806 bytes, sha256
`685cddfb4ea25d47609182adcdeb6aa6ae5e55d3a992b8f8e8029371c5be6496`, signer
unchanged). The first chain, at `95cd37e24`: build 51160240037, Primalist
51180749106 (failed on my script).
