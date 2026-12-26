# Thor test: COH Atlas Gameplay 14.0.20 (ARM64 client): the auction crash, teammates, solo task forces

14.0.20 is the release you asked for on 2026-12-22, with the fix for your
auction house session of 2026-12-23. It installs over 14.0.19 (version
code 135). The app, the guest scripts, the zone server and the database
server changed. The game client's source is unchanged since 14.0.18.

Teammates and solo task forces are first versions. No hero has recruited a
teammate at the vendor or started a task force alone yet; CI cannot click
in the game. Your test is the first real one.

## Your auction house session of December 23

- **Nothing was listed because the option was off.** "Auction house" was a
  Test option, unticked by default, and the export shows that session ran
  without it. The game's window then opens and nobody answers it.
- **The crash was the zone server's.** At 00:38:17 CST Atlas Park's zone
  server ended at one of its own development checks: "Assertion failed",
  AuctionClient.c line 1060. That check expects every auction request to
  hold either inf or items. A request that holds neither, such as a bid
  whose price or count is 0, fails it. This build of the server ends at any
  failed development check, and the session ended with it.
- **What the log holds.** Prima's bid at 00:35:59 (100 inf for 1
  S_Orichalcum) was logged and went to nobody. The request that failed the
  check was not logged, so I cannot say what it held.
- **Start.** Play to the login screen took 108 s (146 s on December 22).
  The GPU check was remembered, as the last sheet expected.

## What is new

### Auction house

- **Ticked by default**, and now under Recommended. Trading still needs
  **Unlock all content**; the app says so under the option.
- **The crash is fixed in two ways.** The zone server now refuses a request
  that holds neither inf nor items before that check, and the game shows
  "The auction house needs a price and a count of at least 1."
- **New option "Zone servers survive their own checks"** (Recommended,
  ticked). A live server reported a failed development check and went on.
  With the option the zone servers do the same. Unticked, they end as
  before. It covers the zone servers only, not the database server.

### Teammates (new Test option, unticked)

Tick **Teammates**. The VIP Vendor in Atlas Park and in Mercy Island then
has a **Teammates** line.

- **Four roles, one of each:** Tank, Melee, Ranged, Support. Recruit one,
  several, or all four with one line.
- **What they are.** The game's own generic heroes, made your hero's pets:
  a Super Strength tanker, a Martial Arts scrapper, an Energy blaster and
  a Radiation defender. A villain gets generic villains: a brute, a
  stalker, a Fire corruptor and a Radiation corruptor.
- **Level.** Always your hero's combat level. When you level, or are
  exemplared, they are made again at the new level.
- **Orders.** They are in the pet window, with the game's pet commands.
  They start on Defensive: they fight what attacks you and what you attack.
- **Defeat.** A defeated teammate is back after 30 s.
- **Other zones and missions.** They are made again a moment after you
  arrive.
- **Sending one away.** Dismiss in the pet window sends one away until you
  change zone. The vendor's line lets one go for good.
- **Kept with the hero.** The roster is stored in the hero's saved record,
  so they should be back at the next login without a visit to the vendor.
  Step 19 checks that.
- **Cost.** Free.

### Solo task forces (new Test option, unticked)

Tick **Solo task forces**.

- **No team needed.** A task force, strike force or trial contact that asks
  for a team of three to eight starts it for one hero.
- **Sized for one.** Its missions follow your difficulty settings, as
  ordinary missions do. With the game's standard settings an archvillain
  becomes an elite boss, and a lone hero's bosses become lieutenants.
- **Unchanged:** the contact's level limits.

### Start, storage and background work

- **Graphics check folders.** The check kept a new 0.97 GB Wine folder
  after every restart of the Thor and never removed one. With eight it
  could keep none, and every check then paid the whole Wine start (25 s
  against 5). Unused folders are now removed at launch, for at most six
  seconds of each launch. To remove them at once: **Setup** tab,
  **Storage: see and remove old data**, the line **Graphics check folders
  no longer used**.
- **Navigation data ahead of your trips.** On December 22 the supervisor
  prepared 40 zones for three you visited. It now prepares the last six
  zones your heroes entered and up to eight zones one step away (door,
  monorail, ferry). A first trip to any other zone prepares its data then:
  about 12 s once per zone and app version.
- **Fewer database processes.** The database server opens five connections
  where the original opens 65. On the Thor that was 74 PostgreSQL
  processes for one player.
- **A cheaper ownership check.** The check of which Wine processes belong
  to the session ran out of its time at the same place in 152 of 155
  samples on December 22. It now goes on where it stopped.
- **Two records in every export are readable again:** the zone servers'
  console tails, and the client's cache inventory.

## The choices I made for the teammates

You asked for the framework; these are the decisions I took to build it.
Tell me which to change.

1. **Four fixed roles, one teammate per role.** No second Tank.
2. **Generic heroes from the game data**, with the looks and powers those
   critters have. No costume, power set or name of your choosing yet.
3. **Named after the role**: Tank, Melee, Ranged, Support.
4. **Boss class.** The generic heroes exist only in that class.
5. **Low levels use the lowest version there is.** The data start at
   level 1 for the blaster, 6 for the scrapper, 11 for the tanker and 21
   for the defender. Below that, the lowest version is set to your level.
6. **Pets, not team members.** They are in the pet window, not the team
   window, and the game treats them as your pets.
7. **Free, with a 30 s return after a defeat.**
8. **Solo task forces are one switch**, not two: the team size and the
   scaling go together.

## What CI showed, and what only the Thor can show

CI ran the released commit through seven stages. Its game is drawn in
software at 2 to 10 frames a second, so none of its times are Thor times.

- **The rebuilt zone server makes teammates for a real hero** (run
  51324021480). In CI a zone server recruits all four roles for the first
  hero it sees. For a new level 1 hero each one made a Tank, a Melee, a
  Ranged and a Support teammate at level 1: once in the first session, and
  in the second session on both zone servers the hero stood on, the saved
  zone and then the zone it travelled to. The game went on to travel, save
  and log out with them there.
- **Without the option nothing is made** (run 51329550641: three zone
  servers, no teammate).
- **Fewer database processes.** 14 PostgreSQL processes in each of the
  six sessions measured, where the same stage of 14.0.19 had 74.
  The database server's share of a processor did not change (2.2 to 2.8 %
  of a core in CI), so this saves memory and threads, not processor time.
  I have no memory figure.
- **The auction house came up in every session of the game's own zone
  travel**: the database server said that it answers, and answered the
  game's question at login. One session typed /ah and got the price table
  (40,044 rows).
- **The zone servers ran with "survive their own checks" in those
  sessions.** No check failed in CI, so the switch itself has not acted.
- **The plain start still works** (run 51336253514, none of the new
  options), and two heroes in one launch (run 51343712546).
- **The released file** matches the commit (54 guest files equal). Its
  Fast server carries the teammates' and the refusal's text, its database
  server is the rebuilt one, and the new options are in the app. It is
  signed with the certificate your installed app has.

Not shown anywhere:

- A bid, a listing or the new refusal in the game. No typed command places
  a bid, so steps 9 to 12 are the first real ones.
- A teammate recruited at the vendor, in a fight, in a mission, dismissed,
  or back after a defeat. CI's teammates stood beside a level 1 hero who
  fought nothing.
- Whether the roster survives a restart or a trip on its own. In CI every
  zone server recruited again by itself.
- How strong four Boss-class teammates are beside your hero, and what they
  do to the experience you earn. The game counts a pet's work as its
  owner's.
- A task force started alone, and anything inside one. Not examined:
  missions that need several heroes in several places at once.
- The removal of the graphics check folders. CI has no GPU check.
- Any saving on the Thor.

Three attempts were lost on the way, all to mistakes of mine:

- **The database server's first build** (run 51279331098) stopped in its
  own check: a script lists the files the patch touches and I had not
  added the new one. Nothing was built; the second run passed.
- **A build cancelled after a few minutes** (run 51283829576): the
  Teammates option said it needs Unlock all content. It needs only the
  Fast server.
- **A build that failed after 85 minutes** (run 51287001776). The zone
  server's compiler refused one line of the teammates' code: this code
  base's text-formatting call does not take a buffer handed over as a
  pointer. My desk check used the ordinary one and accepted it. The desk
  check now compiles the teammates' code under the server's rule.

## Steps (update in place: no uninstall; nothing to import; do not clear data)

1. Install 14.0.20 over 14.0.19.
2. **Setup** tab: **Set up / update runtime**, wait for **Runtime ready**.
3. **Controller** tab: **Second-screen companion** ticked, as you had it.
4. **Options** tab: tap **Restore recommended options**. The options then are:

   Game login (above the lists; **Restore recommended options** does not touch it):
   - Login name and password: empty (COHLOCAL / offline) until you save one
   - Quick login: as you left it

   Checked - Recommended (23):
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
   - Auction house (NPC traders buy and sell at prices that move each in-game day; type /ah or visit an auctioneer; needs Unlock all content to trade) - moved here, now ticked
   - Zone servers survive their own checks (a zone server that fails one of its development checks reports it and goes on, as a live server did; unticked, it ends, and the session with it; needs Fast server) - new

   Your choice - Optional (2); **Restore recommended options** leaves these as they are:
   - Keep the zone you just left loaded (about 1.2 GB more memory; needs the spare zone server)
   - Hold 40 FPS in the world (cooler, longer battery; evenly paced on the 120 Hz screen; needs the 60 FPS option)

   Unchecked - Test (7), each ticked only for the launch that names it:
   - Start mission maps (test; needs the game's own zone travel and the imported zone assets)
   - Unlock all content (test; store, veteran and pack rewards, locked power sets and archetypes; needs Fast server)
   - Primalist archetype (test; adds its name to the saved game once and stays on; older app versions will not open that saved game; needs Fast server)
   - Supergroup bases (test; create a supergroup and enter its base from the Commands tab; needs the game's own zone travel and the imported zone assets)
   - Solo task forces (test; one hero may start a task force, strike force or trial that asks for a team, and its missions follow your difficulty settings; needs Fast server) - new
   - Teammates (test; the VIP Vendor in Atlas Park and Mercy Island has a Teammates page: a Tank, a Melee, a Ranged and a Support hero who fight at your side; needs Fast server) - new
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
   **Supergroup bases**. **For this test also tick Solo task forces and
   Teammates.** **Hold 40 FPS in the world** stays as you had it. Leave
   **Keep the zone you just left loaded** and **Send only changed screen
   areas** unticked.

5. Optional, **Setup** tab: **Storage: see and remove old data**. If the
   line **Graphics check folders no longer used** is there, note its
   number and remove them. Each is about 0.97 GB.

### Launch A: the auction house, then teammates

6. **Play** with Prima, or another hero in Atlas Park with at least 2,000
   inf. Note the time from Play until the login screen (108 s on
   December 23).
7. Type **/ah**. Does the window list items now?
8. Find **Luck Charm** (common salvage) and select it. Note the first two
   lines of its sales history. The first should be between 978 and 1,323,
   the second between 722 and 977.
9. **Buy one:** bid the first line's price for 1. It should be bought at
   once. Take it out of its slot.
10. **Sell it:** put the Luck Charm up for 1 inf. It should sell at once.
    Collect the inf.
11. **Leave a bid waiting:** bid 100 inf for 1 Luck Charm. It should stay
    as a bid. Leave it there.
12. **The request that ended the session on December 23:** do again what
    you did then. If you do not remember, bid 0 inf for 1 Luck Charm. The
    game should say "The auction house needs a price and a count of at
    least 1." and go on. If the window does not let you send such a bid,
    note that instead.
13. Close the window. Go to the **VIP Vendor** by the statue and choose
    **Teammates**, then **Recruit all four**. Do four heroes named Tank,
    Melee, Ranged and Support appear beside you, and are they in the pet
    window?
14. Fight a group. Do they fight with you? Does the Support one heal or
    buff, and do the others hold their own?
15. Take the monorail or a tunnel to another zone. Are all four beside you
    a moment after you arrive?
16. If you have a mission, enter it. Do they come in with you?
17. In the pet window, **Dismiss** one. It should stay away until you
    change zone. At a vendor, **Recruit all four** brings it back at once.
18. Gear, **Save character / log out**, then **Finish**, then export.

If a step of 7 to 12 fails, note what the game said and go on with 13.

### Launch B: after a restart, and a task force alone

19. **Play** with the same hero. Are the teammates back at login, without
    a visit to the vendor?
20. Type **/ah**. The bid of step 11 should still be waiting. Cancel it:
    the 100 inf should come back.
21. **A task force alone.** With a hero of level 10 or above, talk to
    **Positron** in Steel Canyon and ask for his first task force. A
    villain of level 15 or above can ask **Virgil Tarikoss** in Cap au
    Diable. **Set level…** on the Commands tab raises a hero if needed.
    Without the option the contact says the team is too small. With it,
    does the task force start?
22. Enter its first mission. Are the groups sized for one hero, and do the
    teammates come in?
23. Leave the task force when you have seen enough (team window, **Quit
    Task Force**), then **Finish**, then export.

### Only if something misbehaves

- **Teammates:** untick **Teammates**. They are gone at the next login and
  the roster is kept for later.
- **A zone server ends again:** the export names the check. Send it.
- **Picture:** stripes, patches that do not update, or tearing that
  14.0.17 did not have: tick **Send only changed screen areas** for one
  more launch and tell me which looked right.

If the app closes at any point: open it again, **Recover interrupted
reports**, and send everything.

## Still open

- Shall "Zone servers survive their own checks" stay ticked by default? I
  turned it on without asking, because the alternative is a session that
  ends on a check the live game survived. Shall I give the database server
  the same?
- Was Wayfinder's gentler memory killer on for the session of December 20?
- Base prices are free for your heroes (access level 9). Shall I enforce
  them?
- 14.0.17's memory handoff has not been seen on the Thor yet.
- The left stick still types W, A, S and D into an open chat line.

## Report

The exports, the times at steps 6 and 19, the number at step 5, and what
happened at each of steps 7 to 17 and 19 to 22. Lines I will read:
`solo_play` and each zone server's `solo_play` rows (`ARMPORT_TEAMMATE_V1`,
`ARMPORT_AUCTION_REQUEST_V1`), `local_market`, `probe_prefix_housekeeping`,
`graphs_ahead_zones`, `program_cpu` (its PostgreSQL count) and
`live_lineage`.

CI at `19686c32c`: database server 51280455066 (pinned by 51282930956);
build 51306950091; Primalist, the market and the teammates' self-test
51324021480; mission and controller 51329550641; runtime 51336253514; dry
APK 51343122052; hero switches 51343712546; APK 51353193895 (94,401,190
bytes, sha256
`9530abfa054f73b11171c3d5bcc60e1b46c894ad50406a9e469b56c2f197a199`, signer
unchanged). Lost attempts: database server 51279331098 (at `e737c4fc7`),
builds 51283829576 (cancelled, at `61ea0a6b1`) and 51287001776 (failed,
at `d09d9b14a`).
