# Thor test: COH Atlas Gameplay 14.0.16 (ARM64 client): Play starts again, save after a hero switch, Atlas Park on the shared set

14.0.16 answers your reports of 2026-12-18 on 14.0.15 and the review of those
sessions. It installs over 14.0.15 (version code 131). The guest scripts and
the app changed; the game client and the zone server are 14.0.14's.

**Do not clear the app's data and do not uninstall.** Installing this build
over 14.0.15 is what frees the app; your heroes are untouched.

## Your report

- **"Failed every time" after three force-closes.** The last long session
  left a report over its 2 MB limit. The app keeps a copy of the previous
  report before every Play, refused that file, and nothing ever removed it.
  Each attempt stopped there after 3 to 4 seconds, before the game or the
  database was started. This build sets such a file aside and goes on.
- **"Failed to show the finish button."** After a hero switch, the save was
  still compared against the first hero (Prima). Ralakar's save was read
  from the database a second before the check failed, so it was the check
  that was wrong, not the save. The app had the same fault on its side: it
  refused every zone change after the first switch and still believed the
  hero was Prima in Atlas Park.
- **"Failed to give the full log."** The same oversized report. A report can
  no longer exceed the limit.
- **Atlas Park was not on the shared set in either session.** I told you
  this was by design and blamed my test sheet. That was wrong: 14.0.15 asked
  the question too early in the start-up, got "no", and kept it. A hero
  saved in Atlas Park could never get the new route. Fixed here.

## What changed

- **Play starts again** when an old report is too large: the file is kept
  on the device under another name, a small record of it is exported, and
  nothing else is touched.
- **One bounded report writer.** Repeated database read-outs are summarized
  (they were 432 KB of the 1.5 MB report after 23 minutes). If a report is
  still too large it is reduced in a fixed order that keeps the failure, the
  save checks and the cleanup rows.
- **Hero switch, both sides.** The switch is announced once, verified,
  before the arrival it causes. The guest's save check and the app's hero,
  baseline, zone tracker and views change together from it.
- **Atlas Park's route** is decided after the session's layout is known.
- **Quit from the game's menu**, with the hero's rows read back, now says
  "Game quit, save read back" instead of only "failed". It is still not a
  full Save / Finish check.
- **The record:** a run of "input released" rows is one row with a count
  (75 of 133 rows last time). A memory warning's response is written as an
  event at all; a naming mistake of mine had silenced it since 14.0.11.
- **Measured only, nothing changed:** which condition the save check waits
  on after a logout (it took 76 s last time), the processor time of the
  navigation checks made ahead, and a spare server's true age at a request.

## What to expect

- **The first Play** takes the old report aside. You should see nothing of
  it; the session's export will contain `oversized-guest-output.json`.
- **The first login in Atlas Park** may be about 40 s slower, once, while
  Atlas Park's navigation data is checked in the shared set. If the check
  fails, Atlas Park uses its own set as before and the export says why.
- **Trip times from last time** (the game's own clock): Atlas Park to the
  base 44 s, to Talos Island 90 s, Talos to Steel Canyon 19 s, Steel Canyon
  to Kings Row 22 s, Kings Row to Atlas Park 54 s (249 s on 14.0.14).

## What CI showed, and what only the Thor can show

- **Everything builds** (build 50321395618). An earlier build attempt
  (50318770681) stopped in a test of mine that read a file the build did not
  check out; fixed.
- **Two heroes with both switches** (50339819527), **mission, controller
  and screen** (50348242832) and **new hero, reopen, save and logout**
  (50354995684) all passed on the first try. In the two-heroes run the real
  game side announced each switch as verified before anything else, which
  the test now requires. Both heroes were in Atlas Park there, so no zone
  change followed a switch, and the run switches back before it saves.
- **The released file** matches the commit (54 guest files equal), signer
  unchanged; the app contains the set-aside and hero-switch code; the
  report writer taken out of the file reduces a 12 MB test report to 0.9 MB
  with all 700 process rows kept.
- **Desktop tests** (all pass), in the app's real Java: an oversized old
  report is set aside and Play's preservation goes on, exactly at the limit
  it is left alone, links and hard links are still refused, an interrupted
  set-aside is completed, the second Play makes no new record; your
  session's seven zone events are followed through both switches to
  Ralakar in Mercy Island, and the same events are refused the way 14.0.15
  refused them when the switch is not applied. In the guest: the save check
  adopts a verified switch and still refuses another hero's save without
  one; the Atlas Park route stays open until the layout is decided.

Not shown anywhere: the first Play on a device in your state; Save character
/ log out after a switch to a hero that stays the last one (CI switches back
to the first hero before it saves); Atlas Park on the shared set with real
data; a report near the limit from a real long session.

## Not done

- Markers for the 35 s Talos Island spent between asking for the scene and
  loading it. They need changes in the game client and server, which this
  build does not touch so that it could reach you sooner.
- Separate result rows for save, cleanup and export.
- The spare at login, and reusing Kings Row's navigation check for Atlas
  Park, as before.

## Steps (update in place: no uninstall; nothing to import; do not clear data)

1. Install 14.0.16 over 14.0.15.
2. **Setup** tab: **Set up / update runtime**, wait for **Runtime ready**.
3. **Controller** tab: **Second-screen companion** ticked, as you had it.
4. **Options** tab: tap **Restore recommended options**. The options then are:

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

   **Then tick these again** (Restore recommended options unticks them):
   **Start mission maps**, **Unlock all content**, **Primalist archetype**,
   **Supergroup bases**. Leave **Keep the zone you just left loaded**
   unticked.

5. **Play** with Prima (saved in Atlas Park). Does it start? This is the
   step that failed three times. Note how long until you stand in the world,
   and whether enemies move in Atlas Park.
6. Go to the base and back to Atlas Park, then to another zone and back to
   **Atlas Park**. How long is the trip back?
7. Go to the character list, enter with **Trallen**, then with **Ralakar**.
   Check Ralakar's supergroup, base and the upgraded plot from last time.
8. With Ralakar still the hero, gear, **Save character / log out**. Does
   **Finish** appear? Tap it. Does the export work?
9. **Play** once more and enter with Ralakar: is he where you left him?
10. Optional: a long session (40 minutes or more) ending with Save
    character / log out and Finish, to try the report limit for real.

## Still open

- Base prices are free for your heroes (access level 9). Shall I enforce
  them?
- The closes by Android of December 14, 15 and 18 are not explained. No
  close happened in the two sessions on 14.0.15.
- The left stick still types W, A, S and D into an open chat line.

## Report

The exports, and what you saw at steps 5 to 9. Lines I will read:
`oversized-guest-output.json`, `atlas_tree` (route `zones` or `atlas`, and
why), `atlas_beacons`, `hero_switch_verified`, the app's zone events after
each switch, `character_saved`, `save_wait`, `report_bound` (absent unless a
report had to be reduced), `graphs_ahead_cost`.

CI at `4c9beaa54`: build 50321395618; switches 50339819527; mission and
controller 50348242832; runtime 50354995684; APK 50361029409 (94,163,544
bytes, sha256
`c7208faa9b80d0a5ac610d4e5076c9610f2e389eb27fabe1b39a93abf7be27a0`, signer
unchanged).
