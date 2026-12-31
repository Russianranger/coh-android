# x86 track: integration and handoff to Claude

Recorded 2026-11-02 America/Chicago. This assignment consolidates existing work;
Claude owns subsequent development. Coordination: [issue #10](https://github.com/Russianranger/coh-android/issues/10).
Direction: [armport/PERFORMANCE-PATH.md](armport/PERFORMANCE-PATH.md), commit
`365ab195e29120d1cf2c862a5a5db05a361ed2f9`. The x86 client is primary; ARM64
remains selectable, experimental and shelved. Keep x86 Win32 servers and
PhysX/ragdolls. Goals are measured from cold start even if resident/idle servers
are added later. `main` remains the default branch.

## Exact source and delivery identity

The frozen source checkpoint is **`6a9ccc5b7de531b7dd8b1ba1e6247e71ed05da31`**,
tree **`582106762cabf6090904f82548b94d67a2120489`**. Production behavior last changed
at **`263acad1f57faff91505afcbb517494a8fc9841e`** (tree
`69d572483ae8e75989f530471dc15dbf40638b8b`); the two following commits correct
test adapters only. Subsequent commits contain handoff documentation and
validation records only. The final
doc-bearing `x86-track` head and tree are recorded verbatim in issue #10's
completion/CI-request comment; that is the head Claude must build. A committed
file cannot contain its own commit/tree hash. Verify the delivered pair with:

```bash
git fetch origin x86-track
git rev-parse origin/x86-track origin/x86-track^{tree}
```

Publication used the connected GitHub Git-data tools because terminal push had
no credentials. Those tools assign commit metadata; ordered merge parents and
all source file trees were preserved. Commit references here use the published
IDs. Raw test logs retain the local audit IDs; see
[publication-map.json](armport/evidence/x86-track-integration/publication-map.json)
for their exact published counterparts and matching trees. No existing branch
history was rewritten.

No native source was edited during consolidation. `upstream/` remains tree
`b343713b3067b4921165323858cd6553cb4301cf`; x86 `patches/` remains tree
`ffcb910e17540ea97360b6783b3a2099d485f8bc`, identical at .36, both older PR tips
and all five integrated tips. The inherited 0119 changes came from the startup
branch through its ordinary merge; no native patch was authored for this task.

## What was merged

`x86-track` starts at sampler-review-fix, then uses these ordinary merge commits
in the requested order. No existing branch was rewritten or deleted.

| Source line | Exact source head | Integration commit |
|---|---|---|
| armport/sampler-review-fix (.46) | `8dc2a66d72477b3c62227e572538b13f0e4f912b` | branch starting point |
| armport/mapserver-startup-60s (PR #9) | `1f75894db9117f3567b76d087d7cc5ddce87b3e6` | `ce359256d0e7e1bb9872698c5ab9da6e91e84b7b` |
| armport/mapserver-modern-runtime-qualification | `84c79f336b94442dc151b06df6e993823746154c` | `fb9fce3c33f480cd78ad4aa9efcb439b8fd87547` |
| armport/m5-thor (includes King's Row docs) | `b7806a6bdfc3cf159f743786fc9ed6aab94ce801` | `28234c9a29556768405357bfd6bf1e1235ce2eef` |
| armport/performance-path (docs) | `365ab195e29120d1cf2c862a5a5db05a361ed2f9` | `9c4c8124c4732a49e6890c57cf6c92a87353573b` |

Startup and modern qualification merged without conflicts. The M5 conflicts
were only `STATUS.md`, `armport/M5-HANDOFF.md`, and `armport/M5-THOR-TEST.md`:
the latter two retain the newer b7806a6bd results instead of obsolete running-CI
claims; STATUS is one coherent file under 40 lines. No code from the five live
tips was deliberately dropped; the discarded conflict text was the obsolete
checkpoint/status prose. Commit
`556193f7ea1fce317af6d253199686979cf711ca` adds the current
[X86-THOR-TEST.md](X86-THOR-TEST.md) and labels the M5 sheets historical.
`ClientRuntime.clientArchitecture(Context)` still defaults to x86;
`ClientActivity` still offers `ARM64 client (experimental)`.

## .37 app/guest port and skip audit

Reviewed release `3570430cefdb15d9b239563e85cccf4d8fe6f32e` through PR #1 head
`643d12638210d653e3b28de29b6239baf67da91c`, and PR #2 head
`398b46680c02026714665e4d8864e9ef4af6822e`. The checkout actually reports .36
as their common merge-base with this line; regardless, neither PR tip was
merged or made a parent. Applicable changes were ported as normal commits,
as requested. The guest-only .36→PR #1 delta is +1858/-76; including tooling
and fixtures the reviewed android/tools/android range is 40 files, +9634/-82.

| Decision | Source and destination | Reason |
|---|---|---|
| Ported | `b46984c78d067705c47d7fdb5bb0cc5a4508d824` → `e50a0e42e1dc489f540ccecb788266e39fd3ed70`: `android/guest/game_device_diagnostic.py` and `tools/android/atlasgame/test_device_cleanup_lineage.py` | Independent namespace-link/disappearing-task cleanup hardening. Keep exact worker/token/prefix/start-time ownership and fail-closed handling. This is **not** a proved fix for Thor's EACCES/cache-return failure. |
| Integration wiring | `263acad1f57faff91505afcbb517494a8fc9841e` | Admit the changed cleanup helper in `armport/app/build_thor_apk.py:CHANGED_RUNTIME`; existing donor inventory already stages it. Two package tests verify current bytes, inner/outer pins and donor tamper rejection. Both commits credit the source. |
| Already superseded | b46984c78 manual-report hunks in `ClientAcceptance.java`/`ClientRuntime.java`, `test_manual_report_acceptance.py`, `fixtures/thor-manual-report-0.13.36-20261013.json` | Retained `0bf31c81b1b5a9f8427b4692c623702b30e7029e` has the stricter `clientInteractionPolicyAccepted` policy, used by `guestAccepted`, requiring completed interaction and Finish. `armport/tests/test_manual_session_acceptance.py` covers it with actual Java. |
| Skipped | Dormant native-startup-metadata feature, .36→643d126382; paths below | Coupled to unqualified native consumers and .36 donor manifests. `ACTIVATION_IMPLEMENTED=False`, component/reviewed execution authorities remain None. Bringing it in would add dormant performance/activation work rather than preserve an enabled capability. |
| Skipped | .37 packaging/admission/routing and associated tests; paths below | These qualify the skipped metadata chain rather than the current 0119/metrics lane. |
| Skipped | PR #2 `398b46680c02026714665e4d8864e9ef4af6822e`, and PR #1's equivalent later `643d12638210d653e3b28de29b6239baf67da91c` | Source-audit/workflow repairs for that same .37 promotion chain; they do not repair armport-build/app-runtime. |

Skipped guest paths under `android/guest/` (only their .37 deltas were skipped;
current inherited implementations stay):
`atlas_beacon_package.py`, `character_zoning.py`, `client_gpu_profile.py`,
`client_interactive_diagnostic.py`, `client_startup_diagnostic.py`,
`game_diagnostic.py`, `local_character_server.py`, `native_map_startup_contract.py`,
`native_startup_metadata_contract.py`, `server_animation_package.py`,
`server_cache_package.py`, `server_fx_catalog.py`, `texture_header_index.py`.

Skipped tools under `tools/android/interactive/`:
`build_client_zone_startup_apk.py`, `classify_client_zone_startup_change.py`,
`classify_map_startup_native_change.py`, `derive_native_metadata_cache_proof.py`,
`native_startup_component_migration.py`, `native_startup_metadata_admission.py`,
`prepare_native_metadata_qualification_fixtures.py`, `qualify_client_zone_startup.py`,
`release-client-zone-startup-0.13.37.json`; new tests
`test_client_zone_startup_package.py`, `test_derive_native_metadata_cache_proof.py`,
`test_map_startup_native_change.py`, `test_native_metadata_map_activation.py`,
`test_native_metadata_qualification_fixtures.py`, `test_native_metadata_runtime_activation.py`,
`test_native_startup_component_migration.py`, `test_native_startup_metadata_admission.py`,
`test_native_startup_metadata_contract.py`. Also skipped the whitelist-only
changes in `classify_client_animation_repair_change.py`,
`classify_client_map_startup_change.py`, `classify_client_profile_recovery_change.py`.
No source work was deleted; all donor branches remain recoverable.

## Known open defects and measurement limits

Evidence: b7806a6bd's
[dated Thor report](armport/notes/M5-THOR-20261102-RESULTS.md) and
[machine-readable summary](armport/evidence/20261102-thor-results.json).
Both supplied exports identify .44, ARM64 client with x86 servers; the companion
export is setup-only. They do not validate .45/.46/.47 or this x86 integration.

- Repeated Wine worker-environment **EACCES** → `persistent_live_permission_denied`
  → **`Atlas data cache return lacks proved owned Wine cleanup`**. The data cache
  remains stranded. Save committed and PostgreSQL/prefix graceful shutdown are
  separate successes. Do not weaken ownership proof or label cache return passed.
- User reports **King's Row worse than before the port**. Cold destination
  preparation **656.024 s**, request→arrival **711.056 s**. The short loaded-zone
  interval averages **25.63 rendered FPS**, not server tick/NPC smoothness.
  Atlas remained resident. No matched pre-port run proves the regression cause.
- Preparation destination RSS peaked at **1772.25 MiB**; system-wide deltas were
  **17,747 swap-in pages**, **289,318 swap-out pages**, **18,104 major faults**.
  These establish preparation pressure, not app-attributed PSS, thermal throttling
  or the cause of post-arrival stutter. Gameplay CPU/tick causation is unmeasured.
- **P2/P3 fixes are in** via `624537231` and sampler head8dc2a66d: pending discovery
  gets a fresh-window retry; observer lineage preparation is resumable/bounded.
  See [M5-SAMPLER-REVIEW.md](armport/notes/M5-SAMPLER-REVIEW.md). Launch history
  does not implement prior-zone retirement. This integration does not fix stutter.
- ODBC reuse, startup clocks, metrics and corrected 0119 pin are inherited from
  PR #9. Performance gain, x86 Thor gameplay FPS and ≤60-second cold starts are
  **unmeasured/unproved at this head**. Retained runtime CI is not modern Thor
  server qualification or a device test.

## Pinned runtime, server and version identities

Sources: [android/runtime-lock.json](android/runtime-lock.json),
[armport/app/server_package.py](armport/app/server_package.py),
[android/guest/dbserver_diagnostic.py](android/guest/dbserver_diagnostic.py),
[armport/app/build_thor_apk.py](armport/app/build_thor_apk.py). No pin changed here.

| Item | Pinned identity |
|---|---|
| Bookworm ARM64 base | 353710639 B; SHA256 `08c639c26506dc6fbd15464bec475337087bb23cb7c0c5ace2db5240ee36424f` |
| Wine/FEX runtime bundle | 318095727 B; SHA256 `030f38066af7b786c142e199cb84adec037840b0f029338849e43f99203a93e1` |
| Wine / FEX commits | `b073859675060c9211fcbccfd90e4e87520dc2c2` / `320c5f18475b0c8a7e99c51a5fdc5b5e35b147ab` |
| x86 ODBC | 18.00.0004; MSI SHA256 `1b1c85f694ecad95fd3a0125a8b071669772bef098366738de48812124896773` |
| Game source / data | `0b75ade0c801735e10c5798f641948a45cc50488` / `d51533ec8e6a9cf726b9214968077a05fdcf19f3` |
| DbServer package / schema manifests | run36460867428; SHA256 `95f62cc81b0743c13652e55aee01aed6871fc96d70a84b8dfd62fb8a0d9fe0d6` / `b89136892e69ceb39db640613d3f8a34abf2ef8e75e947f4034728b935938b92` |
| Original modern Thor MapServer (.36/.44 donor) | 7475200 B; SHA256 `fea96d0a20f5e245930abd0a97e8cc1da7c4ef4c83ff8a7d5a5c283ba8071363` |
| Retained .10 MapServer | producer `003b07bcd98cb100c1505c15670c07d11a240c8f`; SHA256 `52f85c9e2cccfe88eb92f0a2c379a45b14eb997339ce902ed7ba5d470f3690fb` |
| .36 APK donor | 42076692 B; SHA256 `14d88da1796d155dc1b98e45ac642c7702ff3286e7ef0f2a0772f8e48693b12f` |

The .46 instrumented modern PE was
`f359eecc07a92990701c3cdbeb1409d2a8a1f3ab5fbce941f52fd161d25526c1`
(build40929292200, build/source scope). The e563 .47-attempt modern PE was
`f893cee6cd6c4dc8b7c45c8b5f7c07572aaabbe50ee5b8730b9ddd3da12dac94`
(7494656 B; see the exact record in
`armport/evidence/mapserver-startup-native-41363927704.json`). These are
historical identities, not hashes for the as-yet-unbuilt integrated head.

`build_thor_apk.py` still reserves **0.13.47/versionCode62**. A prior .47 APK
workflow already succeeded (historical run41389970347); no APK was built or
handed off by this integration. **Next free pair: 0.13.48/versionCode63**.
Claude must advance both before any subsequent installable build.

## Local validation

Final source checkpoint: 6a9ccc5b7de531b7dd8b1ba1e6247e71ed05da31.
Full logs, commands, tree checks and limitations are retained in
[armport/evidence/x86-track-integration/validation.json](armport/evidence/x86-track-integration/validation.json),
with gzip logs and the complete `interactive-failure-index.json` in that directory.
The official Android SDK compile and real guest/native execution remain CI work;
host Java fixtures are not full Android or physical qualification.

| Suite | Result |
|---|---|
| Full ArmPort, pristine c86 baseline | **445 passed**, no skips/errors/failures; `armport-final.log.gz` |
| Modern-runtime controls | **53 passed**, no skips/errors/failures; `modern-runtime-final.log.gz` |
| Client guest / main device lifecycle / host smoke | **27 / 64 / 17 passed**; respective guest logs |
| Cleanup lineage, whole host /proc | 29 run, **1 error** from unreadable unrelated same-UID PID namespace; other28 passed. Controlled unchanged test fails identically on pristine c86 and merged code; see `controlled_proc_namespace.py` and both controlled logs. No ownership check was weakened. |
| Full interactive/Java before fixture corrections | **3048 run, 69 failures, 28 errors, 31 skips**, 717.383 s; `interactive-full.log.gz`. This suite is **not green**. |
| Affected modules after fixture corrections, at 6a9ccc5b7 | **138 run, 2 failures, no errors/skips**, 13.571 s; `merged-focused-final.log.gz`. All87 guest fixture cases pass; all Java harnesses compile. The remaining two failures are the old GPU bounded-.20-report positive expectations versus the current manual-reopen policy. |

Commands (use an installed `javac`, or a scratch launcher for
`java -m jdk.compiler/com.sun.tools.javac.Main`):

```bash
ARMPORT_SERVER_BASELINE_ROOT=<clean-c86-checkout> python3 -m unittest discover -s armport/tests -p 'test_*.py' -v
COH_CANDIDATE_ROOT=<repo> ARMPORT_SERVER_BASELINE_ROOT=<clean-c86-checkout> python3 -m unittest discover -s armport/modern-runtime -p 'test_*.py' -v
python3 -m unittest discover -s tools/android/client -p 'test_guest.py' -v
python3 -m unittest discover -s tools/android/atlasgame -p 'test_game_device_diagnostic.py' -v
python3 -m unittest discover -s tools/android/atlasgame -p 'test_host_device_smoke.py' -v
python3 -m unittest discover -s tools/android/atlasgame -p 'test_device*.py' -v
python3 -m unittest discover -s tools/android/interactive -p 'test_*.py' -v
PYTHONPATH=tools/android/interactive python3 -m unittest test_character_server test_kings_preparation_budgets test_saved_map_preparation test_local_launcher_wait test_client_capture_metrics test_client_gpu_repair_evidence test_storage_ui -v
```

The full interactive invocation used the file tree published ate50a0e42e; its production and interactive
test trees were identical through e5218566. Fixture-only commits
`2bf52f2cfd7040306e0c297d3cd424965d102b5d` and
`6a9ccc5b7de531b7dd8b1ba1e6247e71ed05da31` then supply the retained presentation,
architecture, thermal-clock, admitted-uninstrumented-package, launch-history and
ODBC dependencies to existing host adapters. No production behavior, historical
report bytes, readiness/timeout/ownership guard, or legacy acceptance assertion
was relaxed. Affected modules were rerun at the final source checkpoint; the
12-minute full interactive suite was not repeated after test-adapter-only changes.

Remaining qualification gaps are explicit: authenticated historical APKs/build
receipts/native MapServer fixtures are absent; host Vulkan CPU ICD and PostgreSQL
fixture gates are unavailable; obsolete historical publication-path/loader-count
and appearance-producer assertions disagree with the current line; two old GPU
positives disagree with the intentional manual-reopen policy. Representative
donor failures and the two guest synthetic-package errors were reproduced on
pre-port/startup source in the comparison logs. Do not claim every remaining
failure was independently reproduced, or treat these gates as passed. The
failure index preserves exact cases and errors for Claude. Missing fixtures and
historical requalification were not expanded into new runtime/native work.

## CI request and coordinator usage

**Use issue #10's exact frozen-head CI request; do not run the old coordinator
unchanged.** `.github/workflows/mapserver-startup-ci.yml` and
`armport/scripts/startup_ci_chain.py` target `armport/mapserver-startup-60s` and
unconditionally dispatch build → runtime → signed APK. Their historical branch
and APK behavior is preserved, not repurposed during this handoff.

Claude/reviewer should perform exactly one chain, verifying the branch still
equals the full SHA posted in issue #10 before each dispatch:

1. `armport-build.yml`, ref `x86-track`, input `build_server_metrics=true`.
2. Only after that succeeds, `armport-app-runtime.yml`, ref `x86-track`, with
   `client_run_id`, `data_run_id`, `server_run_id` all equal to that **same build**.
3. Record both run IDs, head SHA and results in issue #10. On failure record the
   run/job/step and stop; **do not dispatch armport-thor-apk or publish a release**.

The coordinator's frozen-head, duplicate-run and required-artifact checks in
`startup_ci_chain.py` remain the model for a future two-stage coordinator; it is
not directly runnable for this request. The workflows are branch-resident;
default `main` and repository settings must stay unchanged. At most two compiler
processes; ARM64 and i686 sequential; one CI chain at a time. Modern support
waiters/rollback helpers retain historical startup-branch/cohort defaults and
must not be mistaken for qualification of this integrated head.

Historical CI, kept distinct from the new request:

- [41363927704](https://github.com/Russianranger/coh-android/actions/runs/41363927704)
  build passed; [41372922907](https://github.com/Russianranger/coh-android/actions/runs/41372922907)
  failed in `interactive-guest`, step13 `Create, save, restart and reopen through
  the selected ARM64 app guest`: staging rejected the stale 0119 hash before
  guest launch. Repair/regression is
  included; source evidence is under `armport/evidence/mapserver-startup-*`.
- Corrected source1f75894db9117f3567b76d087d7cc5ddce87b3e6:
  [coordinator41378023882](https://github.com/Russianranger/coh-android/actions/runs/41378023882),
  [build41378036783](https://github.com/Russianranger/coh-android/actions/runs/41378036783)
  and [runtime41385774100](https://github.com/Russianranger/coh-android/actions/runs/41385774100)
  succeeded. Its historical APK41389970347 also succeeded; no APK link/handoff is
  requested. The coordinator explicitly reports modern Thor qualification and
  the ≤60-second target false. These runs do not qualify x86-track.

## Superseded lines and stop boundary

Use `x86-track` as the integration/development line. Draft PRs **#8, #9, #1, #2**
are superseded through issue #10, with comments pointing here before closure.
Their branches are retained. The five merged source tips above, plus the
older `armport/server-metrics` line inherited by sampler, are superseded as
development entry points. PR #1/#2 remain recoverable donors for the skipped
.37 work. `COH-ArmPort` stays historical/secondary; `native-android` stays frozen.
Do not delete branches, change default `main`, force-push, or merge this work
into main as part of the handoff.

After posting the final source/tree, local results, port/skip list and CI request
and closing the four draft PRs, this agent stops. Claude continues development.

## 0.13.50: ARM64 client primary, King's Row and client start (Claude, 2026-11-03)

User decision (2026-11-03 11:38 CST): keep the ARM64 client, shelve x86 as the
reversion path. Test sheet: [THOR-TEST-0.13.50.md](docs/thor-tests/THOR-TEST-0.13.50.md).

- **ARM64 is the default client**; `x86 client (fallback)` stays selectable.
- **Shared read-only server data** (option, on): both zone servers omit 15
  folders from their private trees and read them from one tree per Atlas data
  identity through `runtime/serverdata` (King's Row's runtime now has `tools/`).
  `sequencers` and `player_library` stay private: the wide CI probe rebuilt
  `sequencers.bin` and 21 power/salvage bins with them shared. A tree without
  its marker is rebuilt; older identities' trees are removed (directories and
  links only, checked first). The overlay's 52 files are all `object_library`.
- **Stranded-cache recovery race fixed** (0.13.49 session 1's 360 s cold mirror).
- **Client folder scan**: ArmPort patch 0120 (`ARMPORT_FOLDER_CACHE_SKIP`); the
  guest skips `scripts.loc` and `server/` for the ARM64 client (option, on). The
  ARM64 client is a production-mode client reading loose files (patch 0042), so
  it scans every folder upfront; switching it to the on-demand dev mode was
  rejected (different mode). The client source never reads either folder.
- **Client asset installs**: an unchanged reused install does one leaf pass, not
  two (visual 27.7 s, zones 47.6 s, audio 4.1 s on 0.13.49).
- Correction to the 0.13.49 priority note: the ARM64 client is in production
  mode, so the 7 nice-19 threads are threads it sets to idle priority itself,
  not an IDLE process class.
- Chain: build 41689729437 (client with 0120), runtime 41704290931 at
  `0bf0c1c4b` (shipping servers, fast mode, shared data and skip on; passed).
  APK 41711575113 failed: `zone_asset_package.py` and `client_visual_assets.py`
  were missing from `build_thor_apk.CHANGED_RUNTIME` (the only guest files changed
  since 0.13.49 that were not listed). Added; the APK is rebuilt from the same
  runtime, since guest payloads are byte-identical to `0bf0c1c4b`.
- **Published:** [coh-atlas-gameplay-v0.13.50](https://github.com/Russianranger/coh-android/releases/tag/coh-atlas-gameplay-v0.13.50)
  (pre-release), APK 41712293048 at `ef7d2d3dc`, 80,956,326 bytes, sha256
  `a789355404a594a34eb5146eba2efb6c560a8afd784743b53b10bae21bb00472`, version code 65.
- Runtime 41704290931 evidence: 15 folders shared (128,765 files, 3,524
  read-only directories), reused on reopen (link 0.004 s); reopen bin writes 0;
  story arcs 470/957/3528 both sessions; sequencer gap 40.7 s (level-1 probe
  40.8 s, 0.13.49 runtime 36.8 s; the wide set was 240 s). Creation: private
  mirror 31 s (was 99.5-106 s) plus 79 s to build the shared tree once.
  Client: `phase=skip folders=2`, scan 123,633 files in 44 s; client start
  81.7 → 71.8 s against runtime 41642095387. Reopen Atlas 129.6 s (unchanged).
  CI has no imported supplements, so the asset-pass trim is unmeasured there.
- Known: `test_classify_storage_cleanup_change` keys on the last commit's file
  list and fails for multi-area commits; not a behaviour regression.

## 0.13.51: cache reuse fix, station frame cap, thermal and tick evidence (Claude, 2026-11-03)

User follow-up to 0.13.50: in King's Row, NPCs, cars and the monorail train
jump from spot to spot; Atlas is fluid on first load and on return. The 76 °C is
the device's own reading (it idles at 40-43 °C). User approved the cache fix,
the station cap and evidence, and an earlier client start. Test sheet:
[THOR-TEST-0.13.51.md](docs/thor-tests/THOR-TEST-0.13.51.md).

- **Cache reuse** (`38cb5dee8`): `verify_changed_directories` skips the shared
  top-level folders at the root when the generation did not record them; a
  private copy of one is still refused. Atlas and King's Row tests reproduce the
  0.13.50 refusal without the fix.
- **Station frame cap** (ArmPort patch 0121, `2f893d9b8`): the client polls
  `ARMPORT_FPS_CAP_FILE` once a second with Win32 calls; zoning writes 10 in the
  `baseline` and `map_ready` phases (before the blocking Python preparation) and
  removes it at ready, arrival, failure and cleanup. `/maxfps` changes during
  the cap are kept. Native behaviour test with stubs; ARM64 syntax check.
- **Evidence:** `android_thermal_samples` (30 s, API 30 headroom);
  `character_zoning.tick_probe` (every 30 s, 4 s at 50 Hz of completed-tick gaps
  for the occupied map); `wine_priorities` now 12 samples every 120 s with
  `last_cpu` per program and `cpu_max_khz`.
- **NPC jumping, source reading** (Ouroboros, file:line in the review notes of
  this round): the server sends entity updates 4 times a second, and NPCs and
  cars are simulated and sent only every 15th tick (2 per second,
  entaiInstance.c:1605-1646, entsend.c:1284). The client draws them 2 x
  `auto_delay` (0.3 s) in the past (entrecv.c:4086, 4153), so 0.1 s of slack; a
  late update freezes them and they catch up (entrecv.c:4019). Ticks over 2/30 s
  also drop game time (svr_init.c:212) and make the client re-sync its clock
  (entrecv.c:3673). Likely: the King's Row NPC/car tick overruns under FEX, or
  FEX is still compiling that code right after the zone starts (the visit began
  within a minute of ready). No send rate or delay setting exists; the ARM64
  patches change none of this.
- **Not built: earlier client preparation.** With the cache reused, the 0.13.49
  and 0.13.50 phases put the client (about 311 s to login) and Atlas (about
  311 s to ready) within about 15 s of each other. The client's asset installs
  write into the x86 client-work tree that the server's data copy reads, so an
  overlap needs a new concurrency proof for at most 15 s. Next big items instead:
  Atlas MapServer start (228-242 s) and a saved client folder scan (105-114 s).
- Chain: build 41734472082 failed in "ArmPort zoning guards":
  `test_prepares_off_thread_then_spawns_and_observes_first_tick` used fake time
  124 s, read as a reversed clock on a runner up for under 124 s (reproduced with
  a 60 s monotonic clock; fixed in `e5c15c3b4`, test-only). Build 41735032151
  (client with 0121) passed; runtime 41745666658 at `e5c15c3b4` passed (shipping
  servers, fast mode, shared data, skip on, seccomp).
- Runtime 41745666658 evidence: reopen bin writes 0; story arcs 470/957/3528 both
  sessions; reopen data cache checkout 1.4 s with no cold mirror; shared tree
  reused (link 0.004 s); reopen Atlas spawn → ready 133.6 s; client scan
  123,633 files in 47 s, `phase=skip folders=2`. CI takes no monorail trip, so
  the frame cap and the tick probe are covered by unit tests only.
- **Published:** [coh-atlas-gameplay-v0.13.51](https://github.com/Russianranger/coh-android/releases/tag/coh-atlas-gameplay-v0.13.51)
  (pre-release), APK 41750489814 at `e5c15c3b4`, 80,960,422 bytes, sha256
  `7ce19258a588de3c2d740ffd6b9713c28f785c99fe8811aabc12aeb6fe5dc7ce`, version
  code 66, client run 41735032151. The package record's
  `armport_client.default_architecture: x86` is a stale label from
  `stage_app_assets.py`; the app's default has been ARM64 since 0.13.50
  (`ClientRuntime.clientArchitecture`).

## Other zones: start-up anatomy and on-demand starts (study, Claude, 2026-11-04)

User, 23:57 CST: "1 and 2 are approved for development"; memory must stay well
under 16 GB (their PC "start everything" script exceeds 30 GB). Two
source-reading studies (upstream/ouroboros, with file:line evidence):

- **Zone server start-up splits cleanly.** The MapServer learns its map only at
  `connectToDbserver` → `dbRegister` (svr_init.c:2137; dbcomm.c:250-289), after
  every shared phase. The map name, static flag and mission info arrive in the
  DbServer's reply (dbcontainer.c:152-197). Device times (0.13.51 exports):
  shared 211 s (Atlas) / 198 s (King's Row) — sequencers 52-67 s, FX 43-49 s,
  story arcs 49 s, object library 15-18 s, config 12-17 s; map-specific 49 s /
  33 s (`groupLoadMap` 17-22 s, PhysX setup 6-17 s, collision, beacons, initMap).
  A pre-loaded spare can block before `connectToDbserver`, receive its map id
  and cookie, re-run the `base_map_id`/`instance_id` lookup
  (staticMapInfo.c:590-605) and continue: ready about 33-49 s after assignment
  instead of 231-260 s. Precedent: `-tsr` parks after the shared loads. A
  spare holds a full private copy of the shared data under `-nosharedmemory`;
  the stock shared-memory path (`ParserLoadFilesShared`) is untested under Wine.
- **DbServer map starts have one choke point.** Login (`findBestMapByBaseId`),
  zone doors/trains (`handleMapXferRequest` → `startMapIfStatic`), instances
  and missions (`teamStartMap` → `handleContainerSet`) all call
  `launcherCommStartProcess` (launchercomm.c:1496-1642), which builds
  `mapserver.exe -db <host> -udp -1 -map_id <id> -launcher -cookie <n>` and
  sends it to a Launcher. With no Launcher (our case) a static zone's
  container is deleted (mapxfer.c:312), so that zone is gone until restart;
  missions fail. Proposed hook: an overlay gated by an environment variable
  publishes a request record (map id, cookie, base map, name, mission info,
  command) instead, keeps `starting=1`, and never deletes a static container;
  the supervisor starts (or assigns a spare to) the map with that id and
  cookie, and delinks it (`-dbquery -delink`) on failure. The DbServer then
  waits as it does for a Launcher (waiting list, cookie-checked register,
  ready-for-players). maps.db has 901 containers (66 base maps + 835 clones).
- **Risks noted:** character select waits 90 s for a map (client `-notimeout`
  or pre-starting the saved zone); mission doors and contact lookups need door
  records from every static zone (`Doors.db`, none shipped); no upstream start
  timeout; memory per process is unmeasured (0.13.53 adds `rss_kib` per
  process to `server-metrics.jsonl`).

## 0.13.83 (98): menu tabs and option categories, arrival acted on at once, missions scoped

Owner, 2026-11-24 (with exports 20261124-181424 setup, -181441 A, -182926 B of
0.13.82): "null" is fixed (it was the chat line of a rescued citizen); both
tests passed; the third zone server "edges pretty close to the limit of the
device" and should be "in its own category of optional"; recommended options
in their own category, experimental "for ones that had no apparent benefit",
a "test" category "for ones we are actively testing"; the menu cleaned up with
"the actively used commands towards the top and options be in a separate
tab"; then the roadmap: "server start and zoning is in a good place, the next
would be missions".

- **Thor 0.13.82.** `ready_records` 30 and 38 from the console, 0 from the
  entity log. `native_ready_to_observation_ms` 7,174 (A) and 8,945 (B); by
  the lifecycle the FPS buttons opened 9.4 s and 11.3 s after `ready.sent`
  (73-74 s in 0.13.81). Trips, client `xfer.wait` to `ready.sent`: 24.8,
  25.9, 21.2 s through a warm spare (11.8-14.5 s to the address, 2.0-2.2 s
  to `map.start`, 7.3-8.9 s load); 30.9 s with a spare loaded 17 s before;
  10.0 and 9.4 s back to the kept zone (0.5 s to the address).
  `keep_previous_zone.kept` 1, one eviction when a third spare needed room.
  Lowest `MemAvailable` 3,460 MiB with three servers (4,942 without),
  `SwapFree` 1,719 MiB (2,084). One arrival was recorded 9.7 s after its
  `resume_utc_ms`. `ARMPORT_GROUP_LOAD_V1`: `full_ms` 3,939-5,327, of it
  `read_ms` 1,357-2,516 and `geoload_ms` 247-542.
- **Launch A "failed"** only by `enhancement_preservation`: two inventory
  enhancements gained in play; `observed_inventory_boost_definitions` raised
  FileNotFoundError (the runtime it looks in is not the shared zone tree).
  `local_character_server.enhancement_change_in_ordinary_play()` (ARM64, no
  task profile, ordinary logout observed, session binding) now records
  `status: changed_in_play` instead of failing; malformed rows and the x86
  client keep the strict policy (`armport/tests/test_enhancement_additions.py`).
- **Arrival acted on at once.** The console line was read immediately but
  only at the next inspection: `character_evidence` and `_poll_stock_logs`
  each run every `POLL_SECONDS` 15 s inside the five-second loop.
  `character_zoning.ready_line_peek()` (called from
  `character_creation_diagnostic.between_polls`, throttled to 0.5 s) finds a
  new `ARMPORT_CLIENT_READY_V1 utc_ms=` in an owned console with one
  `bytearray.rfind`, makes both inspections due and the loop runs
  `observe_console()` now; two repeats 2 s apart while the first connection
  is not established. Report: `character_zoning.ready_peeks`.
- **Menu** (`ClientActivity.java`): state lines above a tab row; pages built
  by `buildPlayPage`, `buildOptionsPage`, `buildSetupPage`; `selectTab`
  remembers the tab (`coh.tab`) and the menu opens on Play during a game.
  Options: `category()` headings Recommended (19), Optional
  (`keepPreviousZone`), Test (none), Experimental (`prestartNextZone`,
  `idleResidentMaps`, `sharedHeap`, `glDirect`, `clientGroupBins`).
  `optionalOptions()` are named on the status line, never counted as a
  difference, and left alone by "Restore recommended options"; the report's
  `options_off_recommended` still lists them. `optionsNotice` repeats the
  line above the tabs when something differs. Local compile check (new):
  the app's sources against `android-33/android.jar` from a sparse clone of
  Sable/android-platforms, 162 classes; no Android run.
  `tools/android/test_recommended_options.py` (`OptionCategories`).
- **Missions, scoped.** A mission is `teamStartMap` creating a non-static
  map container with `MapName` and `MissionInfo`; the external-maps layer
  already publishes it and `zone_travel.decide` delinks it (`not_static`).
  The supervisor's entry now keeps `mission_info` (240 characters). What a
  mission map needs that a zone has: (1) assets: 5,105 map files under
  `maps/missions` in 503 folders; one map of each folder audited
  (`docs/android-evidence/mission-asset-audit-20261124.json`): 1,686
  geometry files named, 488 of them outside the retained baseline and all
  488 in the zones supplement the Thor has imported, so no new asset pack;
  the shared zone tree installs only the zones' collision leaves
  (`zone_index.COLLISION_FILES`) and needs the missions' as well; 48 of the
  503 maps have unresolved source edges; textures are not checked;
  (2) a zone-layer path for a dynamic map id (`MAPS`, `register_zone`,
  `supported`, console route, arrival, eviction; while in a mission the zone
  the hero came from should be kept instead of a spare); (3) navigation
  graphs for mission maps: the pack covers the 66 zones, and a map without
  a file gets "Beacon file not loaded for map" and no pathing
  (`beaconFile.c` `beaconReload`); `armport-zone-beacons.yml` generates one
  map per Windows job (a whole zone took up to 2 h 20 min with one worker;
  mission maps are far smaller but there are 5,105);
  (4) door lists: each static map sends its doors to the DbServer
  (`DBCLIENT_SEND_DOORS`), so only zones that have run are known. Debug
  commands for CI and the Thor (everyone has access level 9):
  `startmission <task> *` (assign and enter without a door),
  `missionxmap`, `gotomission`, `exitmission`, `completemission`.
- **Mission maps, written for 0.13.84 (on x86/perf-round3 after the 0.13.83 build; not in
  0.13.83, not yet run anywhere).** Test option "Start mission maps" (`COH_MISSION_MAPS=1`,
  Test category, off). `zone_travel.ZoneTravelPolicy(mission=, mission_tree=)`: a non-static
  request the owner admits (`character_zoning.admit_mission_request`: a file under
  `maps/missions`, mission info, hero in the world, zone pack imported, not already in a
  mission) starts in the shared zone tree like a zone; `register_mission` gives it a `MAPS`
  entry (no navigation graph). Arrival events carry `mission_map` / `from_mission_map`
  (`ClientZoning.missionMap`). No spare while inside (`in_a_mission`); a mission map the hero
  left is evicted first and may end by itself (`_tick_missions`, `health`). Collision
  leaves: full audit of all 5,105 maps
  (`armport/evidence/mission-asset-audit-all-20261124.json`): 501 files outside the
  baseline, 378 already zone leaves, 123 (24.4 MB) in `android/guest/mission_index.py`,
  installed with the option under a second data cache identity
  (`local_character_server.zone_tree_collision`). **Lock-out fixed:** a hero saved inside
  a mission has `mapid` = the mission's id, and `character_position` refused the reopen;
  it now follows `staticmapid`, as the DbServer does (`findBestMapByBaseId`). Session
  bounds raised (requests 256, starts 128, delinks 64, spares 48). CI probe:
  `armport-app-runtime.yml -f mission_probe=true` types `/startmission
  L1_P_Clockwork_Mission1 *` then `/exitmission` (`character_reopen_host_smoke.travel_trips`);
  CI has no zone pack, so `COH_MISSION_MAPS_TREE=atlas` starts the map in the Atlas tree.
  Unknown until it runs: whether CI's data holds the mission map file, what a mission
  server prints as its ready line, saving inside a mission (expected: verdict failed,
  character kept).
- **Chain** (published: APK 45503102987 at `de54a1b54`). Build 45466729870:
  its first attempt failed in `server-run` on a download timeout
  (`prepare_assets.py fetch`, `TimeoutError`), the re-run of the failed jobs
  passed. Zone change 45485919306 passed (object-file load 6.3-7.6 s, as
  before). Trusted 45492202751: zone server start 365.1 s new, 23.9 s
  reopened, map load 4,762 ms. Spare 45497903372 with `defer_zone_loads` and
  `keep_previous_zone`: `ready_records` 5 console / 0 log, arrivals recorded
  19.5 s and 10.8 s after the typed command (27.1 and 24.1 in 0.13.82),
  spare warm after 20.0 s and assigned to map 101, zone 101 ready 9.3 s
  after its request. Release verified: 93,618,442 bytes, sha256
  `c0e9843e61ef8c028b83643debfefacbb811c5ed1bce747dd09c853ccb3437dc`, signer
  92:95:53:53..., 51 guest files equal the commit, the dex holds the new
  menu's strings. The menu itself has not run on Android.

## 0.13.86 (101): fixes from the Thor test of 0.13.85; plain menu wording

Owner, 2026-11-25, after seven exports of 0.13.85 (20261126-011040 ... -035051
UTC): the app closed while a screenshot of the character list was taken; with
"Start mission maps" the other zones lost their navigation data; the Primalist
has no graphics; its first launch took long; one account should hold several
heroes without "Switch hero slot"; the checks ("check complete/incomplete")
belong in the report, not the menu; Show FPS belongs on the Options tab.

What the exports showed (`<scratch>/thor85/<stamp>`, `tools/thor85c.py`):

- 011040/011056: recovery exports of a reopen started 01:06:03 and stopped by
  Android at 01:09:46 with exit reason 3 (low memory, foreground, pss 208 MB).
  16.0 GB device, 11.0 GB available at setup; nothing recorded at the stop.
- 011853 (recommended options): passed; world 154 s, zone server 93.0 s, trip
  through the warm spare 13.5 s.
- 014613 (mission maps): the new zones tree (503 collision files) had every
  navigation graph refused, "Actual zone N source inventory has no qualified
  native profile"; the launch failed on "saved enhancements changed outside
  the verified preservation policy" after an enhancement was slotted and the
  hero took a tunnel (72 to 71).
- 030959 (mission maps): zone server 376 s (no graph; it built its own).
- 031914 (unlock on Ralakar): world 143.8 s; `unlock_all_changes` ents,
  powers, costumeparts; failed only in cleanup ("Wine descendant cleanup:
  Cannot inspect same-UID Wine ownership"), a known intermittent fault.
- 035051 (creation, unlock, Primalist): created and played to level 2. World
  902.9 s: about 3.5 min in the creator, then 457 s of preparation (shared
  tree link 335.0 s for 128,765 files, which also removed the other setting's
  tree; cold mirror 67.7 s; beacon graph 46.5 s) and zone server 126.2 s
  (classes.bin and powers.bin rebuilt).

Changes:

- **Navigation graphs in a zone tree with mission collision files.**
  `atlas_beacon_package.collision_input_snapshot(..., allowed_extra=())`: the
  actual inventory may exceed the declared one by exactly the allowed leaves;
  `zone_beacon_package` passes `mission_index.COLLISION_FILES`. Three tests in
  `test_zone_beacons.py`. CI has no zone asset pack: the Thor confirms.
- **Binding after a trip.** `character_zoning._stock_arrival` records
  `creation_report['stock_arrival']` (map, time, epoch, source);
  `local_character_server.stock_arrival_binds` lets `stock_zone_binding`
  accept a ready record of the zone the hero left when that record shows the
  later arrival (epoch equal to `zoning_epoch`, source one of
  `STOCK_ARRIVAL_SOURCES`). `client_ready_observed_utc_ms` is not moved
  (`session_purchases` reads it as the session start).
- **Shared server data.** `link_shared_server_data` plans per folder
  (`shared_tree_plan`): folders the content changes (menu, texts) get their
  own tree per content state; the others come from any sealed tree of the same
  source, including the whole tree 0.13.85 made (old key kept); nothing of the
  same source is removed. Report: `shared_trees`.
- **Primalist icon.** `armport/content/single-player/client/data/
  texture_library/GUI/Icons/Archetype/archetypeicon_primalist.texture` (32x32
  BGRA with mips, drawn by `tools/make_primalist_icon.py`; the supplied zip's
  icon is not used). `armport_client_package.package(client_data=)` carries
  up to 16 files of 1 MiB under `data/texture_library`; the runtime workflow
  passes the folder; the import's folder and the package's are merged.
- **Menu.** `ClientZoning.plainStatus/plainTiming` (pure Java, run by
  `test_plain_status_java.py` over every `stage("...")` name): the two lines
  above the tabs show plain words unless Setup's "Show test details and
  tools" is ticked (preference `test_details`); that box also shows the
  counters, the log and the test buttons (`testTools`). Show FPS and the caps
  are built by `addFpsControls` at the top of Options. "Play", "Finish";
  "Resume first character creation" on Setup.
- **Memory samples.** `ClientRuntime.systemMemorySample` adds
  `system_memory_available_bytes`, `_threshold_bytes`, `_low` to each 30 s
  sample, and each sample is written to the checkpoint (the recovery export of
  a stopped app then has them).

Not in 0.13.86: several heroes per account. Findings and the design are in
"0.13.87 (102)" below.

CI at `fafe21a12` (build 45757162842), all passed: probe with both options, the
trusted server and the spare 45766784376 (`shared_trees`: `content_folders` 2
roots, 10,715 files and `untouched_folders` 13 roots, 118,050 files, both new;
link 93.7 s; the reopened session reused both in 0.009 s; zone server 167.9 s
new, 23.9 s reopened; trip zone ready 9.5 s; 5 console ready records, 0 from
the log); zone change on the stock server 45770545583 (211.8 s / 86.5 s, trip
80.2 s); trusted 45774932914 (372.1 s / 23.9 s); spare 45779358365 (172.9 s /
23.3 s, trip 9.5 s). APK 45784045022 (93,942,274 bytes,
sha256 `733014e9b563d2638c9990a74985d70f7e230b73b736626ff98b68bc41625c1e`,
signer unchanged; downloaded and hashed; 53 guest files equal the commit;
the icon is in the client package, the menu texts and the memory field in
the dex). Test sheet: `THOR-TEST-0.13.86.md`.

Not shown: graphs in a mission-maps tree (no zone pack in CI), the untouched
folders taken from a 0.13.85 whole tree (CI starts empty), the icon on screen,
a Primalist created or played, `stock_arrival` after an enhancement (the CI
notices do not carry the record), anything in Java on Android.

The workspace has PostgreSQL 16 (`pg_ctlcluster 16 main start`, then the two
`psql`/`createdb` lines of `armport/scripts/pg_fixture.sh` through
`runuser -u postgres --`): `test_character_profile_eligibility` runs all its
real-database cases locally with the build workflow's environment line.

## 14.0.22 (137): defeated enemies stay away ten minutes, no promotional costume powers, vendor powers cleared once

**State, 2026-12-31.** Published as `coh-atlas-gameplay-v14.0.22` (the latest release; APK 94,614,182 bytes, sha256
`756146da2679e03976dc2252674f100fa920f6e00b1788e374aae824d0adb370`, downloaded and checked) from `078d4ac9c`, the
eighth build of this version. Its chain: build 52881859788, probe 52894449420, mps 52898175785, rt 52906512348,
apkdry 52910373907, switch 52910736591, apk 52916572514; `main` and the two x86 working branches are at that commit
plus the records. Not tried on a Thor. One thing is open and is CI's so far: a saved hero's session with teammates
at its side sometimes stops for one to three frames of about 220 s each right after the zone's load, and the zone
server drops the client (6 of 8 such sessions up to the sixth build, 1 of 6 on the seventh and eighth, none without
teammates). Both of the game's threads wait in the GL swap meanwhile and a third thread of the client computes;
the last part of this section ("Reading") has what that most likely is (the software renderer's anisotropic
filter on AArch64) and what would show it. The GPU renderer the Thor uses does not run that code; a guard for the
software renderer is not written.

**Owner, 2026-12-29** (after a session on 14.0.21, export 20261230-041733): "accolades seem taken care of - I'm still
getting some extra powers in the form of costume powers. I do not want the costume powers, only the costume parts";
"respawn on all enemies seems very short ... ideally we set it at 10 minutes or more"; then "Yes to all decisions,
1, 2, 3 and 4. Make sure there is nothing that will grant them powers again OR split that from the unlock all option
and put it in the experimental option like the others".

- **What the game does (found).** No zone has a respawn time. A cleared street group is made ready again by
  `EncounterCheckCleanup` (each group once in 3,000 ticks, 103 s on the Thor) when no hero is within 200 feet, and
  spawns again when one comes within its spawn radius; 383 spawn definitions of Atlas Park and Mercy Island also come
  back by their own timer of 10 to 30 s. The game gives every power of the Inherent category by itself when its
  condition holds: 237 automatic powers, 102 of them with a condition that asks the account (`ProductOwned?` 80,
  `auth>` 40); 85 are the VIP Vendor's, the other 17 are the promotional costume powers `Inherent.Inherent.Event_*`,
  each "`<flag> auth>`". "Unlock all" granted those 17 flags, so every hero got the 17 powers at every login.
- **Respawn wait** (server patch 0005: `encounter.c`, `encounterPrivate.h`). `ARMPORT_RESPAWN_WAIT=<seconds>` (1 to
  86400; the app's new option, on by default, gives 600): a group the game completed with success is not made ready
  again before that long, by `EncounterCheckCleanup`, by `EncounterStartAuto` or by the definition's own timer. City
  zones only (`EM_RESPAWN`). Not touched: a group left alive, one that only failed, one that rolled empty, groups run
  by scripts, copies of a group, mission maps. Console: `ARMPORT_RESPAWN_V1 wait= groups= city=`, `held= wait=`
  (at most 64 lines), and CI's `selftest` (`ARMPORT_RESPAWN_SELFTEST=1`, a second after a player is on the map).
- **Powers that came with the account** (`AccountData.c`, `character_base.c`, `pnpc.c`; client patch 0153 has the two
  shared files' lines byte for byte). `armport_unearned_power`: an automatic power whose condition has one of the
  account's eight words (`auth>`, `ProductOwned?`, five `Loyalty…`, `isVIP?`) and that the vendor does not hold. With
  the vendor's switch (every Fast server session, and the client) and without the experimental one it is not given
  by `character_GrantAutoIssuePowers` or `character_AddRewardPower`, and `armportUnearnedLogin` takes it from a hero
  at every login (`ARMPORT_UNEARNED_V1 removed`). Without the vendor's switch the game's own lines run.
- **Guest.** `game_diagnostic.PROMOTIONAL_POWER_AUTH_BITS` (17) are granted only with `COH_ACCOLADE_POWERS=1` together
  with the unlock; `UNLOCK_AUTH_BITS` has 48. None of the 17 opens a costume piece (a test scans the data and the
  source: six give a costume key that no piece asks for). `COH_RESPAWN_WAIT` reaches the zone servers.
- **Vendor.** Image of the Well Pet (`prestige_Wellemental_Pet`, flag `Promo2012C`, which stays: it opens 28 costume
  pieces) is the vendor's 110th power, under Pets. A hero whose token lacks bit 12 loses its vendor powers once more
  (`ARMPORT_VIP_VENDOR_V1 swept`), then holds only what it takes at the vendor.
- **App.** Option "Defeated enemies stay away for 10 minutes" (Recommended, on; `respawn-wait`); the experimental
  option is "Accolade, veteran reward and promotional costume powers for every hero". 39 options, 24 ticked.
- **Tests.** `test_solo_play.py`: the rule and the login pass compiled with stand-ins (a purchase follows the
  engine's rule, so the self-test's raised access level is shown to be needed); the respawn functions compiled with
  the game's own `EncounterCheckCleanup` and `EncounterStartAuto`; `TheGameData` re-derives the audit (237/102/85/17,
  vendor list 110, 2,171 badges of which 20 account-opened ones give a power: 2 vendor powers and the 18 store
  accolades).

**CI of the first build (`2bf1059c7`, build 52691619608) and what it showed.** The probe stage lost its client three
times, always the same way: in the saved hero's session the client loaded Atlas Park, sent "ready", drew no frame
in the world, and the zone server dropped it after 400 unanswered reliable packets (`[Disconnect:TickCheck]` 104 s
after `ResumeCharacter`); the client came back to the login screen 421 to 639 s after its entry ("Lost connection
to server"). The session that makes the hero passed each time, with the same trials.

| Run | What | Result |
| --- | --- | --- |
| 52705008836, 52712463827 | probe (Primalist, Unlock all, every trial) | failed as above |
| 52719451936 | the game's own travel, no probe (respawn wait on, vendor on, real login passes) | passed, 2 arrivals, `held` 37 |
| 52724224853 | probe with the Primalist only (no unlock: the vendor is on in every Fast server session, so every trial ran) | failed as above |
| 52732258954 | probe with Unlock all only (stock archetype, every trial) | passed |

So the stall needs the Primalist and one of the two trials new in this build: the first form of the unearned
trial (it bought `Inherent.Inherent.Event_Ghoul` and removed it inside every login pass) or the respawn self-test.
**What stops the client was not found.** Read and ruled out: the wire form of the trial (a "removed" entry for a
slot the client does not have is skipped by `entity_ReceivePowerInfoUpdate`; every status list writes one 0 bit for
a removed power), server errors forwarded to the client (`svrTickSendQueuedErrors`: type 3, which the client
ignores), the respawn self-test (touches one sleeping group, no entity), the rule itself (no Primalist power has an
account word). Facts found on the way, worth keeping:
- Every hero of the local server has access level 9 (`DefaultAccessLevel 9`): a purchase is never refused by the
  power's own condition, and the server sends such a client its queued data errors (ignored by the client).
- The client asks for the account inventory each time it receives its own entity (`entrecv.c`, `make_player`), and
  the login pass runs in the server's answer: twice per login in CI, the second time with the client in the world.
- The game's own flaw (`character_SendPowers`: a full update drops the empty slots, so the client's indices differ
  from the server's above a removed power until the hero's next zone) applies to every login-time removal, this
  one too. A full redefine (`powerDefChange` -1) would fix the indices but is not sent here: untested at login.
- `Inherent.Inherent` is per build (`g_numAutomaticSpecificPowersets`); the login pass takes from the current build.
- A Primalist has two automatic Inherent powers of its own, the last two of the set: `Primal_Energy_Dampen` (every
  6 s) and `Primal_Energy_Meter` (every tick, `kMeter` from `kRage`).
- In 14.0.4's stall the client used 273 s of processor time in a 268 s window: it computes, it does not wait.

**Second build (`76f58caf0`).** The trial no longer gives and takes inside a pass. `ARMPORT_UNEARNED_GIFT=1` (CI,
first session only, with the self-test's switch): the hero is given the power once, the way
`character_GrantAutoIssuePowers` gives one (the client is told through `powerDefChange`), and nothing is taken in
that session; the next session's first pass takes it from the saved hero (`removed db_id= powers=1`), which is
what an update does to a hero of 14.0.21. A hero's access level is only raised when it is 0. The respawn self-test
runs in the first session only (`FIRST_SESSION_OPTIONS`). A group counts as defeated only when an enemy of it fell
(`group->active->whokilledme`): the first build held 37 bystander groups of Atlas Park that the game completes by
itself. Diagnosis variants of `single_player_probe` (`true-plain`, `true-team`, `true-trial`, `true-nogift`;
`COH_PROBE_VARIANT`, `PROBE_VARIANTS`) leave options out of one session, so a failing session can be bisected on
the same build; failure details have the client's slow frame windows with their processor time
(`client_slow_windows`) and its words before a lost connection (`client_stdio_before_lost`).

**Third build (`aec28db10`): the client builds its copy of the powers again after a login removal.** A login sends
the hero's powers in full twice: while the client waits for the entities (`CLIENTSTATE_REQALLENTS`) and when it has
loaded the map (`entSendUpdate(..., client->ready != CLIENTSTATE_IN_GAME, ...)`). The client asks for the account
inventory when it receives its hero (`entrecv.c`, `make_player`), and the login passes run in the server's answer
(`dbcomm.c`, `DBSERVER_ACCOUNTSERVER_INVENTORY`): between the two full updates, with nothing sent in between. The
second full update is written without a set's empty slots (`character_SendPowers`: "we don't send the NULLs"), and
the queued "removed" entries follow it in the same packet and name the server's slots: the client would delete
whatever its shorter list has there. For a hero made with "Unlock all" on that is Rest, Walk and `Fitness_Fix`
(given at level 2, above the seventeen costume powers), and for a Primalist its two meter powers, until the next
zone. `armportPowersRedefine` pushes `(void *)-1` on `powerDefChange` (the game's own request: `cmdservercsr.c`
after a command changed powers, `DayJob.c` at a login, `character_ReceiveCreate` for every new hero) after the
unearned pass and after the vendor's removal at a login, each only when it took something. At a login no set
without powers can come before one with powers (sets come from saved rows), which is the one case the redefine's
reader cannot rebuild. Not added to the accolades' pass (its one removal happened with 14.0.21) nor to a give-back
at the vendor in the world. The first vendor removal (14.0.7) and the accolades' (14.0.21) had this flaw.

**Third build's probe stage (52762746331): the redesigned trial works; the run stopped at the host's rule for
saved rows.** Creation: `gift ... owned=1 given=1`, then `given=0`; nothing removed; respawn self-test
`held=1 released=1`. The saved Primalist's session: `selftest ... owned=1`, `removed db_id=1 powers=1
first=Inherent.Inherent.Event_Ghoul`, `after owned=0`; `ResumeCharacter` 14:07:41, map 101 after 32.1 s, Atlas
again after 8.8 s, ordinary logout, committed save; no `[Disconnect:TickCheck]`. Then
`Saved powers differ from the pre-reopen baseline`: `character_reopen_host_smoke.validate_report` asks the saved
`powers` rows to have the hash and count of the rows read before the login, and this session takes one power.
(The guest had passed: `unlock_all_change_recorded` / `vip_vendor_change_recorded` record a changed powers table.)
The solo-play requirements of both sessions pass when replayed on the run's notices
(`/home/claude/scratch/work1230/replay_solo.py`).

**Fourth build (`653de4869`): that session is judged by exactly the power it was to take.** Guest:
`saved_power_changes(previous, current, attributes)` is written to the proof (`character_reopen.saved_power_changes`)
whenever a reopened hero's saved power rows differ from the baseline's: `removed`/`added` names (24 listed, whole
counts), `rows_before`/`rows_after`, `before_sha256`/`after_sha256` (the very rows of `baseline.table_sha256` and
`table_sha256`). A power is one whole selected row without `subid` and `powerid` (the server numbers rows anew at
every save: `packageEntPowers`, `iID = iCntPowers+1`), so a changed unique ID, level or build shows as one gone and
one new. On a device this names the costume powers an update took, in the exported report. Host:
`validate_report(..., powers_taken=())` and `require_powers_taken`: exactly those names gone (case-folded), nothing
new, hashes differ, counts `before - n`, record bound to both saves. `interactive_host` passes
`(UNEARNED_GIFT_POWER,)` for the session after the one that made the probe's hero (`saved_with_gift`), nothing for
any other session. Why the rows should differ by exactly one: a load takes the rows first with their unique IDs
(`unpackEntPowers`, `powerset_AddNewPower(pset, ppowBase, thisDbPower->iUniqueID, NULL)`), then
`character_CreatePartTwo` gives what is missing; `Event_Ghoul` is `Available 0`, so the Inherent set's
`PowerSetLevelBought` stays 0 (the level-2 normalization of `test_gameplay_progress` does not apply to a level-1 hero).

**Fourth build's runs: the saved-rows rule works; the stall is back and goes with teammates.** All on build
52772559608 (`653de4869`), probe option in brackets:

| Run | Reopen session | Result |
| --- | --- | --- |
| 52787763885 [`true`] | all options | stall: one frame of 177 s (window 21, 193 s of processor time), TickCheck 139 s after resume |
| 52797136039 [`true-plain`] | no task forces, teammates, accolade trial | passed; `removed ... powers=1`, `powers_taken` rule passed |
| 52802618027 [`true-team`] | no accolade trial | stall right after the load: frames of 225.8, 224.0 and 221.2 s, TickCheck 100 s after resume |
| 52811068055 [`true-trial`] | no task forces, teammates | passed |

A frame-rate window closes at the first frame end after 5 s, so a window of 220 s is one frame. In the first build
the frames were 2 or 3 times 212 s. Each run has its own length (the runner's speed) and the frames of one run
differ by under 2 %: a fixed amount of work for each stuck frame. The server's console is the same in a run that
passes. With teammates: 4 stalls in 6 sessions (first build 3 of 4, third 0 of 1, fourth 2 of 2); without: 0 of 4.
14.0.20 and 14.0.21 passed this stage with teammates. The device's exports of 14.0.20 and 14.0.21 have no window
over 12 s but the zone loads. Not found by reading: the pet window (`uiPet.c`), the controller HUD's poll, the
status bars. One thought not followed: AArch64 saturates a float converted to an integer (`FCVTZS`: +INF gives
`INT_MAX`, where x86 gives `INT_MIN`), so a loop count from a bad float runs 2^31 times here and not at all on x86
(patch 0123 was the same family).

**Fifth build (`a7a61430a`, then `1dbfdd66a`): the client says where its main thread is.** Client patch 0154
(`armport/patches/0154-armport-stuck-frame-log.patch`): `timing.h` keeps the names of the timer marks the main
thread is inside (`ARMPORT_PHASE_PUSH` in `PERFINFO_AUTO_START_STATIC`, `ARMPORT_PHASE_POP` in the two stops;
`ARMPORT_PHASE_MARKS` on the Game target only; `ARMPORT_PHASE_TOP` at the top of `game_mainLoop`'s frame;
`ARMPORT_PHASE_PUSH_UNPROFILED` where the game wraps a start in `PERFINFO_RUN` and not its stop: three in
`uiWindows.c` with the window's name, `player.c` repredict, `sound_sys.c`; the server command in `clientcomm.c`,
whose own mark exists only with the profiler). `armport_frame_rate_log.h` has the three functions and a watchdog
thread (`armportStuckWatch`, started from `showFrameRate` with `ARMPORT_STUCK_LOG=1`): after ten seconds without a
counted frame `ARMPORT_STUCK_V1 seconds= depth= skipped= phases=a/b/c` every ten seconds (16 innermost names of 32
kept, 40 characters each, 30 lines an episode), then `ARMPORT_STUCK_V1 ended seconds=`. CI asks in both sessions
(`COH_STUCK_LOG=1` in `BOTH_SESSION_OPTIONS`, `armport_interactive.py`); the app does not (a mark then costs a
call). Host: `client_stuck()` and a "client stuck" notice for every session; a failure's details have
`client_stuck`, `client_stdio_in_slow_windows` and the workers' sleeps and spin hits in `client_slow_windows`.
Build 52816966297 stopped at `frame_rate_log_crt.py`: the game defines `CreateThread` as
`include_utils_h_for_threads` (or its `x_beginthreadex` wrapper) and times `Sleep` in a debug build; the header
now sets both aside. That check and 21 others of the build run here against `/home/claude/scratch/pw22/src`; the
ones that need llvm-mingw run with `/home/claude/scratch/tools/crt-standin/cc-standin.sh` as `--cc` (host clang,
stand-in Windows headers).

**Set aside, not in the tree: leaving the powers out where the hero is read.** `unpackEntPowers` could skip the
rows of unearned and (for a hero the vendor has not cleared) catalogue powers, so the client never sees them
and no slot is left empty (`/home/claude/scratch/v22/lplus/`: `character_db.c.lplus`, `pnpc.c.lplus`,
`full-with-lplus.diff`; `armportLoadBegin`, `armportLoadLeavesOut`). The runs above do not ask for it: the
removal at the login pass passed twice without teammates.

**Sixth build (`1dbfdd66a`, build 52820597589): the main thread waits; the thread that draws is the one that
computes.** Probe 52835468230 stalled again (one frame of 225.13 s in window 14 of 164, 230.3 s of processor time,
15 worker sleeps and 189 spin hits; every later window ordinary). The watchdog's 22 lines are all
`depth=5 phases=engine_update/gfxUpdateFrame/gfxDrawFinishFrame/windowUpdate/while_frames_buffered_`, then
`ended seconds=222`: `windowUpdate` (`Game/src/win/win_init.c`) sleeps there until the render thread has ended the
frame before (`frames_buffered > allow_frames_buffered`). The window's own lines are the zone load's last ones
(`geometry.wait`, `textures.wait`, the first frame's missing-texture warnings), so it is the first frame in the
world; the screen at that time was still the load screen (run 52802618027's showed the world with the four
teammates untextured). The creation session's notice has one "episode" of 292 s whose marks are the menus'
(`engine_update/top/serve_menus/updateToolTips`): frames are not counted in the character creator, so a session's
`episodes` is not a count of stalls. In ten or more creation sessions with the same four teammates no stall.

**Seventh build (`0a2123a77`, build 52848449407): the drawing thread's marks, places and registers.** Patch 0154:
`cmdDispatch` (`rt_queue.c`) says which command it starts and when it is done (`ARMPORT_PHASE_RENDER`); the header
keeps a second mark stack for the first thread other than the main one that says so, counts and times the commands
by kind (`DRAWCMD_*` numbers, `rt_queue.h`: `DRAWCMD_RDRSETUP` is 3), and the watchdog writes with each line
`ARMPORT_STUCK_RT_V1` (command, `for_ms`, `done`, `cpu_ms`/`main_ms`/`render_ms`, `busy=kind:ms:count` ×3, the
thread's marks), `ARMPORT_STUCK_PC_V1 thread=render|main` (program counter, link register, frame records'
return addresses as `exe+0x..`/`name.dll+0x..`; `SuspendThread`, `GetThreadContext`, the CONTEXT read by its fixed
AArch64 layout, `VirtualQuery` before each record) and three times `ARMPORT_STUCK_REG_V1` (x0..x30, sp). Host:
`stuck_drawing()` → `client_stuck.drawing_in_longest` in a failure's details; `render`, `render_stack`,
`main_stack` (and `_last`) in each episode of a session's notice. To name a place: the run's log has the client's
`executable_sha256` (`armport_client`), and `armport-symbolize.yml` takes `run_id` (the build), `sha256` and
`addresses` (0x140000000 + offset) and prints function and disassembly.

**Seventh build's runs: both game threads wait; a third thread of the client computes.** Probe 52864192576 and the
stage after it (52868451279) passed. A third session with teammates (52873362039, `true-team` by hand) stalled:
windows 14, 15 and 16 of 79 took 227.2, 221.7 and 223.4 s (231.2, 223.6 and 226.3 s of processor time; 0 worker
sleeps and spin hits in the last two). For all 220 s of the first: the drawing thread at `command=7`
(`DRAWCMD_SWAPBUFFER`, `windowUpdateDirect`), program counter and link register at `OPENGL32.dll+0x86408` (the
swap), `render_ms=9260` unchanged; `main_ms` 13590 → 14340; `cpu_ms` 139400 → 354200 (+214.8 s in 210 s). The zone
server dropped the client after 100 s; the two later frames were queued before the client saw that (one frame may
be buffered), so all three can be the same view. A thread gave two places only (the client's code keeps no frame
records), hence the stack scan.

**Eighth build (`078d4ac9c`, build 52881859788): stack scan, every Windows thread, the sampler by thread name.**
Patch 0154 also writes `ARMPORT_STUCK_SCAN_V1` (words of a thread's stack that point into the client's code) and
`ARMPORT_STUCK_THREADS_V1` (tlhelp32: every thread of the client, `all_ms`, the three busiest; the busiest other
than main and render is sampled as `thread=other` at 5 s or more). `armport/app/trap_sampler.py` (the app runtime
workflow's `trap_sampler` input) counts each thread of `CityOfHeroes.exe` by its own name per minute:
`"cpu":{"CityOfHeroes.exe":[[name, task, ms, samples running],...]}`. Probe 52894449420, stage 52898175785 and a
`true-team` session with the sampler (52902519356) all passed without a stall. What the sampler shows of an
ordinary session: 18 threads; `llvmpipe-0` to `llvmpipe-3` (the software renderer's four) with equal shares, up to
48 s each a minute in the world; seven Windows threads (`CityOfHeroes.ex`), the main one and the drawing one at 2
to 9 s a minute; two `audio_client_ti`, one `wine_dsound_mix`. No `gl0`: Mesa's extra calling thread is off there.
Sessions with teammates since the seventh build: 1 stall in 6 (before: 6 in 8).

**Reading (not yet seen directly): the software renderer's anisotropic filter.** The drawing thread waits in the
swap for the renderer's own threads; one thread then computes alone for a time that is the same in every run and
comes in whole multiples (177 to 227 s; 421 and 423 s; 639 s). Mesa's llvmpipe has had anisotropic filtering
since 21.3 (`lp_build_sample_aniso`, `gallivm/lp_bld_sample_soa.c`): it loops over the texels of the filter's box,
`u0 = itrunc(floor(tex_u - box_u))` to `u1 = itrunc(ceil(tex_u + box_u))` (and v likewise), with no bound on the
box; a degenerate pixel (derivatives that are not finite) gives an infinite box, which AArch64's saturating
conversion turns into `INT_MIN` to `INT_MAX`: 2^32 turns of the loop (x86 gives both ends `INT_MIN`: one turn).
2^32 turns in 222 s is 52 ns a turn. The client asks for anisotropy 4 by default on any renderer that offers it
(`gfxGetRecommendedAdvancedSettings`, `rdr_caps.supports_anisotropy`). The GPU renderer (Turnip and Zink) does not
run this code. To see it: a stalled session with the sampler should show one `llvmpipe-N` near 60 s a minute and
the other three near none. To avoid it on the software renderer: start the client there with
`MESA_EXTENSION_OVERRIDE=-GL_EXT_texture_filter_anisotropic` (the client then never asks), not done yet.

**Published (eighth build).** Every stage passed on `078d4ac9c`: the probe gave the gift once at creation and took
it at the reopen (`unearned_gifts_given` 1, `unearned_removals` 1, saved powers one row fewer), made four teammates
in each session, built 13 vendor pages for 110 powers, and held and released the respawn self-test's group at 600 s;
the switch stage's three saved sessions and a further session with teammates (52902519356) had no time without a
frame. `gh api repos/Russianranger/coh-android/releases/latest`: `coh-atlas-gameplay-v14.0.22`, not a pre-release,
target `078d4ac9c`, notes 28 lines; the APK names commit `078d4ac9c` and the client of run 52881859788
(`executable_sha256` 39fda53b…c08d). Patch 0154's watchdog ships in that client and stays off (the app never sets
`ARMPORT_STUCK_LOG`): a timer mark and a drawing command then cost one test each.
Next, with the owner's word: the software renderer's guard (`MESA_EXTENSION_OVERRIDE` for the Software profile, in
`armport_interactive.py`), and until then a stalled CI session is to be read with the sampler's line
(`trap_sampler` input) before it is run again.

## Odin 3, 2026-12-26: research only, in its own handoff

**Owner, 2026-12-25 22:49 EST:** "do research in getting this app setup for compatibility on the Odin 3 which has a
snapdragon elite SOC and put that research into a separately named handoff as well as provide feedback to me here".
The handoff is `docs/odin3_compatibility_handoff.md` (sources linked there). Nothing in the app changed; nothing ran on an
Odin 3.

- *Read in this repository and in the 14.0.21 APK.* The hardware renderer accepts the Adreno 740 only, in three places:
  `a740_chip()` in `android/native/coh-vulkan-gpu-probe.c` (a refused chip fails at stage `kgsl` before its id is
  recorded), `validate_vulkan_probe()` and `validate_manifest()` in `android/guest/client_gpu_profile.py` (chip ids,
  driver version exactly Mesa 26.0.0, `gpu: Adreno740`). The driver package `assets/runtime/hardware-renderer.zip`
  (SHA-256 `55f50f84…6f38`, 2,865,215 bytes) is the 0.13.36 donor's: stock Mesa 26.0.0 from the recipe in
  `tools/android/gpu-runtime/` (last changed 2026-10-08); its binary names `FD830` and holds `0x44050000` once, never
  `0x44050001`. The native Vulkan probe runs before every launch; the Windows probe is skipped when the option "Remember a passed
  GPU check" finds last launch's pass unchanged (`take_remembered_pass()`, 14.0.18);
  Software is held to 10 FPS in the world (`armport_interactive.py`). The picture goes from Mesa's software window
  path into the guest's Xtigervnc and from there through `InteractiveRfbClient.java`: nothing of it depends on the
  device. Nothing else is tied to the Thor: no model check in the Java, generic gamepad sources, every thermal zone
  read with its type name, `CpCompanion.secondDisplay()` returns null on one screen, memory measured live, `targetSdkVersion 35` already.
  `ClientService` (`dataSync`) has no `onTimeout`. The APK's four ELF files are aligned for 16 KB. The game masks
  floating-point exceptions (`SET_FP_CONTROL_WORD_DEFAULT` in `Game/src/main.c` and `rt_win_init.c`). The Thor's report
  records `android_sdk` 33, 15,996,096,512 bytes of memory and `kgsl_chip_id` 1124403713, and no kernel, page size or
  chip name.
- *From sources.* Odin 3: Snapdragon 8 Elite sold as Dragonwing Q8, 2 + 6 Oryon cores, Adreno 830, one 6" 1080p 120 Hz
  screen, 8 to 24 GB, Android 15, kernel 6.6 (the Portal's is a 4 KB-page build). Adreno 830 chip ids `0x44050001` and,
  on some devices over KGSL, `0x44050000`. Of the Adreno 8xx family, Mesa 26.0's Turnip covers the 840 and X2-85, and the
  author of the community patches wrote that upstream 26.0 does not support the 830; the 830's base support over KGSL was in
  Mesa main by the end of April 2026 (the 26.2 line); the builds in use on Android in December 2026 are Mesa main plus
  a patch stack, marked experimental (`TU_DEBUG=sysmem` for picture faults on the 830; Mesa merge request 46551 for the
  8xx is in main only since 2026-11-20). FEX runs on 4 KB pages only; FEX 2605, 2610 and 2612 work around an Oryon random-number defect (the app's FEX is
  of October 2025). On Android 15 a `dataSync` service of an app targeting 35 gets six background hours in 24.
- *Proposed order (nothing started).* 0: install 14.0.21 on the device and export a report (proves PRoot, PostgreSQL,
  Wine, FEX; software renderer). 1: reports record kernel, page size, chip and GPU id, the probe records a refused
  chip, `onTimeout`. 2: a second driver package for the 8xx from pinned sources, chosen by chip id, the Thor's driver
  untouched. 3: the game on the GPU. 4: fallbacks. 5: a newer FEX if needed.

## Build fix, 2026-12-26: one job of the build downloaded from a release the cleanup had deleted

**Owner, 2026-12-26 12:57 EST:** yes to this fix on `main` and the two x86 working branches, as one small commit with
no release.

- **What broke.** `armport-build.yml`, job `server-metrics-source`, ran `tools/android/interactive/map_startup_inputs.py`,
  which downloads `COH-Atlas-Gameplay-0.13.31.apk` from release `coh-atlas-gameplay-v0.13.31` whenever the job's cache
  (`armport-metrics-animation-inputs-465d…`) is cold. The release cleanup of 2026-12-25 (next section) deleted that
  release; its reviewed list did not catch this reference. The job never read that APK: `server_metrics_producer.py
  stage` takes `server-animations.pigg` and `server-animation-manifest.json`, members of the Base part of
  `coh-assets-v1.0.0`.
- **How it showed.** The first build on a branch without caches: run 51972055913 on `odin3` (2026-12-26). Every client
  and server job passed, then this job stopped with "HTTP Error 404: Not Found". The proof chain of 2026-12-26
  (51886672353 on `x86/perf-round1`) had passed on a warm cache, and so would every build here until its cache had
  gone a week unused.
- **The fix.** `tools/android/interactive/metrics_animation_inputs.py` stages only the two files, with
  `map_startup_inputs`'s own `download`, `checked` and pins, into the same folders, and the job calls it.
  `map_startup_inputs.py` is unchanged: its bytes (`4569c16039…`) are named by recorded evidence under
  `native-android/`. `armport/tests/test_metrics_animation_inputs.py` (6 tests) also holds that the three chain
  workflows name no release of this repository other than `coh-atlas-gameplay-v0.13.36` and `coh-assets-v1.0.0`.
- **Checked.** The other names of deleted releases in the tree are in the per-release builders under
  `tools/android/interactive/` (`build_client_*_apk.py` and their kind), which no chain workflow and no script of
  `armport/app` or `armport/scripts` runs. On `odin3` the same change is
  `f7c6ffc3b`; its build 51984926737 ran the fixed job with a cold cache ("Cache not found for input keys"): the
  Base part was downloaded, both files were staged against their pins, the stage step ended `stage_complete`, and
  the job passed in 2 min 11 s.
- **Checks.** armport/tests 992 OK; tools/android 210 OK; interactive 101 failed / 71 errors (the known state; one
  known process-scan test failed in the full run and passes alone); javac 244 classes; sparse guards failed: 0.

## Housekeeping, 2026-12-25: everything on `main`; 122 old releases deleted from a reviewed list, seven kept; 180 old workflows archived; a proof chain; 30 old branches deleted

**Owner, 2026-12-25 16:02 and 16:36 EST.** "Let's focus on housekeeping first, I would like this on main and want to
clean up my releases since I have a lot of them", then yes to: bring in pull request #12's document, move `main` and
`x86-track` forward, add the release-cleanup workflow and run it in dry mode only. At 17:16 he asked whether the asset packs stay (they do:
`coh-assets-v1.0.0` whole, and map pack 1.2.0, whose manifest holds every one of the 128 files of 1.0.0 and the 192 of
1.1.0 with the same SHA-256), and at 17:18: "Yes please run the cleanup for real".

**The survey (nothing changed by it).** 64 branches; `main` stood at `04d62616e` (2026-09-25) and was a strict ancestor
of `x86-track` (1,192 commits ahead, 0 behind), itself a strict ancestor of the working branch (439 more), so `main`
could move by a plain push: no merge commit, no force. 32 branches are wholly contained in the working branch, 31 hold
commits of their own (27 `codex/` experiments). 191 workflow files: the release chain uses six (`armport-build`,
`armport-app-runtime`, `armport-thor-apk`, `armport-external-maps-dbserver`, `armport-pinned-inputs`,
`armport-zone-beacons`); 180 belong to the two frozen tracks, and 19 of those can start on a push to `main` that lacks
`[skip ci]` (9 name `main`, 10 have path filters only); none is scheduled. 74 files under
`tools/android/interactive` name those old workflow files (12 tests and 62 scripts; I first wrote "74 test files read
them", which was wrong: see below). 129 releases with 67.0 GB of files.

**`main`.** Pull request #12's branch (`claude/solo-experience-handoff`: one commit, `docs/solo_experience_handoff.md`, 921 lines of
2026-11-25, which keeps the notes the owner supplied word for word) was merged into the working branch as `5e0104cc5`. On
2026-12-25 at 22:03 UTC plain pushes of `9066aebb1` moved the working branches, `x86-track` (`91e36a3be..9066aebb1`) and
`main` (`04d62616e..9066aebb1`, 1,634 commits): no force, and the head commit carries `[skip ci]`, so no workflow started
(the newest run stayed the APK run 51753563607). GitHub closed pull request #11 as merged at 22:03:42 and #12 at
22:03:50. `main` now holds the commit of every release; no tag moved. `x86/perf-round3` and `x86/perf-round1` stay the
working branches until they are renamed (`armport-external-maps-dbserver.yml` and `armport-pinned-inputs.yml` name
`x86/perf-round3` in a push trigger), and `main` is moved forward to them by the same kind of push.

**Releases: seven stay, and five of them only look like leftovers.**
- `coh-atlas-gameplay-v0.13.36`: every APK is built on top of its APK (`build_thor_apk.py` `DONOR_ASSET_ID` 635975286;
  `armport-build.yml`, `armport-thor-apk.yml`, `armport-modern-runtime.yml`).
- `pipeline-inputs-v1`: the 15 pinned inputs, 16 files fetched by id (`armport/ci-inputs/pins.json`).
- The draft `reference-assets-2026-09-25` (release id 396839391): `armport-build.yml`, `armport-app-runtime.yml` and
  `armport-reference.yml` restore the reviewed game data from its file 588984151 when the cache is gone. Its second
  file, `coh-reference-assets.partial-invalid.zip` (541 MB), is an incomplete upload the documents say to ignore.
- `coh-assets-v1.0.0` and `coh-navigation-maps-v1.2.0`: the packs the app imports (`AssetPackStore.java`).
- 14.0.21 and 14.0.20.
- Outside this repository: `armport-build.yml` takes Wine and the base runtime from the releases `runtime-fex-v3` and
  `runtime-probe-v1` of `Russianranger/lsb-android` (`android/runtime-lock.json`). They must stay too.
To delete: 122 releases, 50.62 GB: 45 APKs of October (0.11.0 to 0.13.35, 40.2 GB), 53 APKs 0.13.48 to 0.13.100,
19 APKs 14.0.1 to 14.0.19, the map packs 1.0.0 and 1.1.0, three builds of the frozen native track.

**The tool.** `tools/release_cleanup.py`, the list `armport/housekeeping/release-cleanup.json` (each release to delete
with its id, tag, file count and bytes as surveyed), `armport-release-cleanup.yml` (dispatch only; `dry-run` is the
default). Rules: only a listed release that is still as surveyed is deleted; a release published later is "unlisted"
and left alone; a release holding a file the build fetches by id is never deleted, whatever the list says; while a
release to keep or such a file is missing, nothing is deleted; `delete` needs the phrase the dry run printed
("delete N releases") and runs from the default branch only; a dry run sends GET only (the token may write because a
draft is listed for no other). Git tags stay. `armport/tests/test_release_cleanup.py`: 40 tests at the end of the day,
and 24 deliberate breaks of those rules (the request with the text alone among them) each fail at least one.

**The dry run.** Run 51854753272 on `main` at `9066aebb1`, mode `dry-run`: the 32 tests passed there; the plan step printed `would
delete 122 releases (50.62 GB) and 1 other file (541 MB); 7 releases stay with 15.83 GB`, with no problem, nothing
changed since the survey and nothing unlisted (so the token saw the draft); the two deleting steps were skipped. Its
141 plan lines equal, line for line, the plan made here from the survey's snapshot. Read back afterwards: 129 releases
with the same ids, tags and files (66,988,967,846 bytes), 128 tags, no label written. To carry it out: mode `delete`
with the confirmation `delete 122 releases`, after the owner's word on the list.

**The real run (owner, 17:18 EST: "Yes please run the cleanup for real").** Before it, `16f7f40ab` gave each request that
changes something a second's rest, as GitHub asks, and a bounded wait for an answer that says the client is too fast;
a second dry run (51858104335) printed the reviewed plan again, line for line. Run 51858183146 on `main`, mode
`delete`, confirmation `delete 122 releases`: all 122 releases deleted, the incomplete file deleted, five labels
written, and the run ended red, rightly: its look afterwards found `A release to keep is missing or has another tag:
reference-assets-2026-09-25`. The label had been written into the draft with a request that carried only the new
text, and GitHub then replaces a draft's tag name with its placeholder (`untagged-5105ae5e41ef8f13e80d`, which was
already the address of its page: `docs/ANDROID_ASSET_IMPORT.md`). The draft was still a draft and still held its file.
Checked from outside the tool: 129 to 7 releases, 66,988,967,846 to 15,825,850,780 bytes (51.16 GB freed), the seven
with the same files by id, name and size, the latest release still 14.0.21, 128 tags. File 588984151 was downloaded:
615,541,018 bytes, SHA-256 `28b4aa8f…cc07`, as `assets/reference-inputs-receipt.json` says; the donor APK 635975286
too: 42,076,692 bytes, `14d88da1…b12f`, as the builder says. The build fetches both by id, so no build depended on
the name.

**Repair.** `0afd1033b`: a label now carries the release's own tag name, and the draft flag of a draft; mode `repair` puts the listed
name back on a draft to keep that shows a placeholder (`tag_name` and `draft: true`, nothing else) and deletes nothing; a
published release, or a draft under any other name, is still a problem and is not touched. Run 51860427522 on `main`,
mode `repair`: `the draft reference-assets-2026-09-25 has its tag name back`, no problem afterwards, seven kept, 122
gone. Checked from outside again: release 396839391 has the tag name `reference-assets-2026-09-25`, is a draft and
holds file 588984151; the seven hold the same files as before the cleanup by id, name and size; five carry the label;
the latest release is 14.0.21; 128 tags. Lesson for any later tool that edits a release: send the tag name with
every change, and `draft: true` for a draft.

**Old workflows, test sheets, README and roadmap (owner, 19:15 EST: "Yes, move onto the next housekeeping part").**
- *Workflows.* The 180 files that are not `armport-*` (91 `native-*`, 71 `android-*`, 18 others) moved, unchanged, to
  `archive/workflows` (`archive/README.md`); 12 `armport-*` stay, and none has a trigger that `main` matches, a schedule,
  or a call of a moved workflow.
- *What the chain reaches.* From the 12 workflows and the 136 test files they run, following imports by name, files loaded
  by path and every string that names a tracked file: 654 files (`scratch/hk/step3/closure3.py`). Four name a moved
  workflow and none opens it: `armport/notes/M3-PLAN.md`, one evidence record, and `generate_atlas_beacons.py` and
  `test_zone_beacons.py`, which carry the path as the record of a past run (unchanged). With only the move in place
  `armport/tests` (941) and `tools/android` (210) passed. **My first list (279 files) did not follow loads by file path**
  and missed `tools/android/interactive/build_apk.py`, which `armport/app/interactive_host.py` reaches through four of them.
- *The old tracks' tests.* I had told the owner "their 74 test files": a miscount (12 test files and 62 scripts mention an
  old workflow's name). Measured with the files moved: 69 tests in 34 files of `tools/android/interactive` failed with
  `FileNotFoundError`, 51 on a read in the test and 18 inside `build_apk.py`; none of the 34 is a file a workflow runs.
  They hold 613 tests and 14 also test modules the build uses, so they stay, and the reads go through the new
  `tools/android/interactive/archived.py` (`located(path)`: the path, or `archive/workflows/NAME` for a workflow that
  moved): 45 reads in 29 test files, `build_apk.file_pin` and `checked_file`, two reads in
  `tools/android/atlasgame/test_qualify_published_server_caches.py`.
- *A blind spot of the local comparison, closed.* One of the 69 failed only in two subtests. `allsuites.sh` compared
  FAILED and ERROR lines with the known list and never SUBFAILED ones, so its list of new failures was empty while the
  count read 103 failed against the known 101. The count gave it away; the script and the known list (now 172 lines:
  93 failed, 71 errors, 8 subtests) compare subtests too. **Read the count as well as the list.**
- *`build_apk.py` gets no new import.* My first form put `import archived` at its top; loaded by path that failed
  (`No module named 'archived'`) and `test_client_interactive_evidence` and `test_client_session_contract` could not
  load. The local suite caught it before any commit. Final form: `build_apk.located()` returns a path that exists as it
  is and loads `archived.py` from its own folder only for a path that does not exist.
- *Guards.* `armport/tests/test_workflows_on_main.py` (4 tests): no file with the name of an archived workflow stands in
  `.github/workflows` (`native-*`, `android-*` and the 18 other names, listed in the test so that it works in the build
  job's partial checkout, which has no `archive/`); no `armport-*` workflow is scheduled, lacks a start by hand, or has
  a push or pull-request trigger that `main` matches; the archive holds the 180. Twelve cases on temporary folders are
  in the test; eight wrong versions of it each fail. `tools/android/interactive/test_archived.py` (5 tests; five wrong
  versions of the builder change each fail one).
- *Another line of work appeared meanwhile.* At 00:30 UTC on 12-26 a branch `steamos` was pushed by another session: one
  commit on `main` at `4e9bc5214` (`steamos/`, 32 files, and `steamos-client.yml`, which starts on pushes to that branch
  only; its run 51871187768 passed). The guard as first written allowed only `armport-*` files, so merging that branch
  into `main` would have turned the Android build's unit tests red; `a85390108` narrowed it before anything was pushed.
  A workflow that is neither archived nor `armport-*` is not judged. Nothing of that branch was changed or merged; it
  still has the 180 old workflows in `.github/workflows`, and a merge with `main` keeps them moved (it did not touch them).
- *Not changed.* The frozen `native-android` tree: 4 of its tests and 42 of its scripts name a moved workflow at the old
  path; nothing runs them. The release pages of 14.0.20 and 14.0.21 name their sheet without the new folder (this
  session cannot edit a release).
- *Test sheets.* The 72 `THOR-TEST-<version>.md` moved from the root to `docs/thor-tests/`; 33 links in them and three
  in `HANDOFF-X86.md` and `X86-THOR-TEST.md` follow; the release notes name the sheet with its folder from the next
  release on (`armport-thor-apk.yml`, `test_release_notes.py`). **A new sheet is written to `docs/thor-tests/`.**
- *README and roadmap.* The old `README.md` (the test apps of September and October) and `ROADMAP.md` (the native
  experiment, 2026-10-21) are in `docs/history/` with their links corrected. The new README: what the app is and does,
  install in the app's own order (import the packs, then "Set up / update runtime"), layers, layout, how a release is
  built, the releases the build needs, tests. The new ROADMAP: the six goals with "done when" and where each stands,
  what is left, housekeeping.
- *Checks.* `7a120b1bb` (workflows), `c2c8b05fe` (sheets), `fef24d81d` (README, roadmap), `a85390108` (guard). Local on that tree:
  `armport/tests` 945 OK, `tools/android` 210 OK, the app's suite 101 failed and 71 errors as known (172 lines compared,
  subtests included: 0 new, 0 gone; 3,610 passed), javac 244 classes; the build job's 20 guard commands pass in a partial
  checkout of `a85390108` (945 tests, no `archive/` there). Pushed 2026-12-26 about 01:29 UTC by plain pushes: the working
  branches and `main` `4e9bc5214..a85390108`; every commit carries `[skip ci]` and no workflow started (the newest run
  stayed 51871187768, the other session's). Read back: 12 files in `.github/workflows` on `main`, 180 in
  `archive/workflows`, 14 files in the root (86 before). **No build has run since the releases were cleaned or since
  this move; the next chain is the proof.**

**Proof chain and branch dry run (owner, 20:36 EST: "Yes" to one build chain without publishing and to a branch-cleanup
workflow run in dry mode only).**
- *The proof chain.* `scratch/chainproof.sh` (build, one runtime stage, dry APK; the script has no publishing stage) on `x86/perf-round1` at
  `4a20c4625`, which was `main`'s head when it started. Build 51878713473: all 10 jobs passed, 01:39 to 03:07 UTC (88 min).
  Runtime stage 51888189042: passed in 31 min; its verdict (`passed: true`, no failure in the creation or the reopen session,
  20 notices) reads like that of 14.0.21's stage 51743052952. Dry APK 51891567940: job `apk` passed, job `release` skipped;
  `COH-Atlas-Gameplay-14.0.21.apk`, 94,560,934 bytes, version code 136, signer certificate `92955353…c282`, the same added and
  replaced members as the published APK. Its SHA-256 `99a9420f…c315` is not the published `cab2ae85…9e9d`: other run and
  commit ids are inside (the artifact itself cannot be downloaded here, so that reason is the expected one, not a read one).
  2 h 02 min in all. Afterwards: 7 releases, latest 14.0.21 of 12-25 08:17 UTC, 128 tags, 65 branches.
- *What it proves and what it does not.* Taken from the kept releases in this chain, each with its checksum: six pinned inputs from `pipeline-inputs-v1`
  (`coh-client-asset-closure-assets` and the 3.9 GB `coh-assets-resource-inputs` in the build, `coh-client-interaction-apk`
  in the runtime stage, the signing input, `coh-navigation-maps` and the DbServer of run 51721607244 in the APK stage); the
  donor APK by id 635975286 from `coh-atlas-gameplay-v0.13.36`; Wine from `runtime-fex-v3` of `Russianranger/lsb-android`.
  **Not exercised: the restore of the game data from the draft `reference-assets-2026-09-25`.** Every job found the cache
  `armport-reference-assets-28b4aa8f…cc07`; that file was downloaded and hash-checked by hand on 12-25. Two more pinned
  inputs were skipped on a cache hit (talloc), and the client's build cache was warm. A chain on a branch without caches
  would exercise all of it and take longer; it has not been run. No stage read anything that the archive step moved.
- *Branches, surveyed 2026-12-26 01:42 UTC* with GitHub's comparison of each branch against `main`, and with git here for the
  contained ones: 65 branches. `main`; `x86/perf-round3` and `x86/perf-round1` on the same commit; 31 with commits of their
  own (27 `codex/`, `steamos`, `x86/probe-1402`, `x86/spare-supervisor-wip`, `x86/spare-zone-wip`); 31 wholly contained in
  `main`. The "32 contained" of the first survey counted `main` and `x86/perf-round1`; pull request #12's branch became
  contained when it was merged. No branch is protected and no pull request is open.
- *Checked before listing.* Every commit the build names by id is in `main`: 11 ids, among them `c86a57962`, which five
  workflow steps check out. Seven kept workflows have a push trigger that matches only listed branches (`armport/**`,
  `COH-ArmPort`, `armport/m4-runtime`, `armport/m5-thor`, `armport/mapserver-modern-runtime-qualification`); each starts by
  hand too. `armport/scripts/startup_ci_chain.py` names `armport/mapserver-startup-60s` for run records of November.
- *The list.* `armport/housekeeping/branch-cleanup.json`: 30 to delete, each with the commit it stood on; to keep: `main`, the
  two working branches, and `archive/native-evidence-2026-10-20`, which is contained too but which `EVIDENCE-MANIFEST.json`
  and `native-android/combined-client/DIAGNOSTIC-STATUS.json` name as the place of the removed native evidence (the owner
  can add it). The survey as read is `armport/housekeeping/branch-survey-2026-12-26.json`.
- *The tool.* `tools/branch_cleanup.py` (`plan`, `apply --confirm "delete N branches"`) and `armport-branch-cleanup.yml`
  (dispatch only; `dry-run` is the default and its job has no token that may write; `delete` is a second job, from the
  default branch only). A branch goes only if it is listed, still stands on the surveyed commit, GitHub says `main` lacks
  none of its commits (compared by commit id as both stand at that moment), it is not protected and no open pull request
  starts or ends on it; it is read once more just before it goes. An unlisted branch is never touched. Nothing goes while
  a branch to keep is missing, the default branch has another name, or `main` lacks a commit of a listed branch that has
  not moved. No commit is lost; `git push origin <commit>:refs/heads/<name>` puts a branch back, and the plan prints each
  commit in full. `armport/tests/test_branch_cleanup.py`: 41 tests; 41 deliberate breaks of the tool and the workflow each
  fail at least one. One break made a test's command line build a real API object (one read request for a placeholder
  repository name, refused by this session's proxy); those tests now refuse to build one.
- *The dry run.* Run 51882312364 on `main` at `5aebe58a0` (02:12 UTC): the 41 tests passed there; `would delete 30 branches,
  each wholly contained in main (5aebe58a0); 35 other branches stay`, no problem; job `delete` skipped. Its 65 branch
  lines name the same branches and commits as the plan made here. Read back: 65 branches. The list went to the owner as
  `branch-cleanup-list.md`. To carry it out: mode `delete` with `delete 30 branches`, after his word.
- *Commits.* `5aebe58a0` (tool, list, workflow), `be5e08852` (wording), on `main` and `x86/perf-round3` by plain pushes while
  the chain ran; `x86/perf-round1` stayed on `4a20c4625` until the chain ended. Local each time: `armport/tests` 986 OK,
  `tools/android` 210 OK, the app's suite at its known 101 failed and 71 errors, javac 244; the build job's 20 guards pass
  in a partial checkout.

**The 30 branches deleted (owner, 22:49 EST: "Yes, delete the 30 branches listed in branch-cleanup-list.md").** A plan made
here just before read the same: 30 to delete, no problem. Run 51892894733 on `main` at `295b0d714`, mode `delete`,
confirmation `delete 30 branches` (03:51 to 03:54 UTC on 12-26): job `plan` passed; job `delete` deleted the 30, none had
moved, none was refused, and its look afterwards found nothing wrong. So the workflow's token (`contents: write`) may delete
a branch. Checked from outside the tool: 65 to 35 branches; the 30 that are gone are exactly the 30 listed, and each stood
on its listed commit; no other branch moved or appeared; `main`, the two working branches, `steamos` and
`archive/native-evidence-2026-10-20` stand where they stood (the owner answered for the 30 only, so that one stays); all 30
commits are ancestors of `main` in git here; 128 tags, 7 releases, latest 14.0.21; pull requests #7 and #12 still show
their branches' commits. To put one back: `git push origin <commit>:refs/heads/<name>`, with the commit from
`armport/housekeeping/branch-cleanup.json`.

**Open.** Each waits for the owner's word: the 31 branches with commits of their own (27 `codex/`, three x86 trials; `steamos`
is another session's work); a chain on a branch without caches, the only thing that would exercise the restore from the
draft release; `STATUS.md` in a shorter form; the app's large suite (101 failures and 71 errors in 37 test files that no
build runs; most belong to the 44 per-version APK builders, whose donors are deleted releases: 358 links in 121 files point
at those); the working branch's name (two workflows name `x86/perf-round3`); `ARMPORT.md`, `PORT-PLAN.md`,
`SHORT-HANDOFF.md` and `X86-THOR-TEST.md` to `docs/history/`. Seen and left alone: five of the `armport-*` workflows of the
release track last ran in October and November (`armport-reference`, `-modern-runtime`, `-range-discovery`, `-shaders`,
`-symbolize`), and seven have a push trigger that now matches no branch; `armport/modern-runtime/test_modern_runtime.py`
has 3 errors at this head.

## 14.0.21 (136): the Keyboard box, traders for more items, the vendor as pictures, teammates' share, store accolades, the merit box, second screen powers, the hero to get ready

**Owner, 2026-12-24 21:45 EST**, after the analysis of his 14.0.20 session (below): teammates "should take 10% per
teammate in the party, up to 50% max. Please make the changes You mentioned plus these", then his notes of
2026-12-23 (release notes of 50 lines or fewer; vendor menus "more GUI based rather than text based, where there are
icons for the powers to buy"; "reduce the click box for the traditional merit vendor menu by 75%"; second screen:
"manually add the powers I want, up to 20, all on the same screen without having to scroll"; "Unlock all content"
split so that "the actual powers you obtain through accolades or veteran rewards should be in 'experimental'").
"You may start development now".

**The Thor session of 2026-12-23 (14.0.20, session `1a525135…`, 19:57:23 to 20:05:07 UTC; exports `20261223-200515`
(setup only) and `-200532`).** Ralakar (hero 1, villain, level 5), Mercy Island, quit from the game's menu with the
save read back.
- Worked on the device: 7 of 8 probe folders removed in 4.4 s; both console tails readable; ownership scan 30 of 30
  samples; 14 PostgreSQL processes (74), DbServer 259 MiB (427); graphs ahead 10.9 s of processor time; 40 FPS held.
- Teammate: the Tank was made a second after the vendor's choice (level 5, `GenericVillains_Brute_SS_11-20`); 7
  activations, 7 hits; enemies targeted it 5 times and the hero once; both kills paid the hero in full (a pet's kills
  are its owner's).
- Auction: the request that ended 14.0.19's server came again (`ARMPORT_AUCTION_REQUEST_V1 refused inf=0 items=0
  price=0 other=1`) and was refused. **Its cause is the app's Keyboard box**: its ticked "chat line" option types
  Enter, the text, Enter, and Enter in the auction window's price field places the bid (`uiAuction.c`, "if enter is
  pressed, send bid", with no check of the price; only the Make Offer button is greyed for 0). `chat_line_dispatch
  characters=3` is in the same second as the refusal, and in 14.0.19's session in the same second as the assertion.
  The second Enter then placed the real bid, twice: 2 × `11 S_Amulet 0` at 500 hold 1,000 of his 1,131 inf.
  `S_Amulet` (and 14.0.19's `S_Orichalcum`) are base salvage, which the price table did not cover: such a slot
  waited for good.
- Accolades: his `Badges[0].Owned` bits 1963…1979 are the ten villain `StoreBought*` badges
  (`defs/badges/badges_update2500.def`: `<ctpsac..> Productowned?` at level 3, `Revoke 0`, the reward of the earned
  accolade). 14.0.9 stopped owning those products; nothing took them from a hero that already had them.
- The zone prepared at start was another hero's in four sessions of four (the hero played last is expected; he
  plays a different one each time): 48.8 s from selection to the world.

**App.**
- Keyboard box (`ClientActivity.showChatInput`): no tick box; **Chat line** (Enter, text, Enter) and **Into a
  field** (the text alone). `ClientInput.keyboardSendsChatLine(value, asked)`: a number (`[0-9]+([,. ][0-9]+)*`)
  is never a chat line, whichever button or the keyboard's own Send key sent it.
- Options: `unlock-all` is labelled "Unlock all power sets/costume options"; new **Experimental** option
  `accolade-powers` ("Accolade and veteran reward powers for every hero", `COH_ACCOLADE_POWERS`, off). 38 options,
  23 ticked in a new install.
- Play tab: **Hero to get ready** (`ClientRuntime.savedHeroes`, `expectedHero`, preferences `saved-heroes` and
  `expected-hero`; `COH_EXPECTED_HERO=<id>`, 0 for the hero played last). The list is the guest's new
  `saved_heroes` event (ID and name of every saved hero, in the expected order).
- Second screen (`CpCompanion`, new `CpCompanionPowers`): the Powers page is a grid of the powers chosen for the
  hero (at most 20, kept in `second-screen-powers` by `hero-<id>`), in a container beside the scrolling list with
  rows of equal weight, so nothing scrolls; "Choose the powers shown here" opens a scrolling chooser. With nothing
  chosen the hero's first 20 powers are shown.

**Zone server, patch 0005** (eight files now: `Common/account/AccountData.c` and `MapServer/src/TeamReward.c`
joined; `SOLO_PLAY_SOURCES` has `TeamReward.c`; contract `SOLO_PLAY_PATCH = 65cb281d…389c`; scratch tree
`/home/claude/scratch/v21/solo`). The claim has `store_accolades`, `vendor_pages`,
`teammates.share_of_a_defeat` and `auction_request.untraded_abort`; `environment_variables` has
`ARMPORT_ACCOLADE_POWERS`.
- Vendor pages (`pnpc.c`): a page is a table in the dialog's own text. `armportPageTile` writes
  `<td …><a href=LINK><img src=ICON width=40 height=40 border=2 highlight=2></a><BR><link COLOR><a href=LINK>name</a></link>…</td>`;
  the client answers a link in the text with its number (`uiContactDialog.c`, `SelectionCallback`: `atoi`). Icon:
  `BasePower.pchIconName` (the texture the tray draws; `white.tga` without one); a teammate's is its archetype's
  (`archetypeicon_Tanker.tga` …). Home: a tile for each list and for Teammates (3 columns); a list: 12 powers a
  page (4 × 3), lines "Next page", "Take all in this list", "Give back all in this list", "Back to the lists".
  Every piece goes through `armportPageAppend` (bounded by the 20,000 characters of `dialog`). Each page has a
  builder (`armportVendorHomePage`, `…TeamPage`, `…ListPage`) apart from its sender. `pow:` as an image source is
  not used: the client dereferences an unknown power there.
- Teammates' share: `armportTeammateKeepPercent(e)` is 100 less 10 for each teammate present on the map, never
  under 50; `rewardTeamMember` multiplies a defeat's scale (and prestige) by it for `REWARDSOURCE_DROP` only and
  logs "ArmPort:Teammates take N% of this defeat".
- Store accolades: `armport_accolade_powers()` (`ARMPORT_ACCOLADE_POWERS=1`) owns the `ctpsac*` products;
  `armportAccoladeLogin` runs at every login where the vendor is on: without the switch each `StoreBought*` badge a
  hero holds is revoked (`badge_Revoke`) and its accolade power removed unless the earned badge is held too
  (table of 18: bought badge, earned badge, power; a test compares it with the definitions); with the switch the
  catalogue's veteran reward powers are given. Console `ARMPORT_ACCOLADES_V1 removed|given`.
  `ARMPORT_ACCOLADES_SELFTEST=1` (CI): the hero is given one store accolade, the pass takes it
  (`selftest`, `removed`, `after` lines), and every page of the vendor is built and none sent
  (`ARMPORT_VIP_VENDOR_V1 pages built= longest= room= powers= without_icon= responses_most=`).
- Auction: in `MapHandleXactAuctionFinalize`, an Abort of "put this in" whose result is still Waiting is the local
  market's refusal of an untraded item: `sendDialog` "No trader here deals in that item…".

**Game client, patch 0152** (`Game/src/gameComm/itemselect.c`, `cursorFind`; the series has 152). The merit
vendors, which the server names "VIP Vendor", stand in an unseen box of the map (`Omni/Door_Boxes/
_misdirected_portal_door` with `Property "Workshop" "Worktable_Merit"`); a click on the box opens the merit
window, and `entCursorFind` leaves out an entity further than the point the ray met. For that worktable only: an
entity under the pointer within the box's own size past its face is picked; the box answers only where the hit is
in the middle half of the two other axes of the face (`armportMeritBoxMiddle`, in the group's own space).
No switch.

**Database server and prices.** `wine_local_market.c`: an ADD whose identifier is in no row of the table is
answered with an Abort whose result is Waiting (`COH_MARKET_REQUEST_REFUSED`; nothing was taken), console
`untraded ident= item=`; `slots written heroes= slots=` at each write. Build input `436e020a…4534`. Price table
(`local_market_prices.py`): base salvage as common invention salvage (what a store pays × 4), and the enhancements
stores trade (291 kinds at level indexes 0 to 52) at the middle of `items.def` Buy and Sell, floor what a store
pays, cap 85 % of a store's price. 55,641 rows, `ff50f0ed…9754`. Still without traders: event salvage, attuned and
special enhancements, dual and team inspirations, the transporter powers.

**Guest and CI.** `solo_play_environment`: `COH_ACCOLADE_POWERS` and `COH_ACCOLADES_SELFTEST` (both need the
vendor). `EXPECTED_HERO_ENV`, `expected_hero_choice()`; `capture_baseline` puts the choice first
(`heroes.expected_by`, `player_choice`). `note_local_market`: `slots_written`, `last_slots_written`,
`untraded_refused`, `slots_file.present_at_last_look` and `bytes_at_last_look`. `character_zoning.solo_play_lines`:
`accolade_*`, `vendor_pages`. `interactive_host.require_solo_play` (the single-player probe) requires the accolade
self-test and the pages line.

**Tests.** `test_solo_play.py` (a second C harness: pages, accolades, share, under the server's string rule; the
blocks are cut from the patched `pnpc.c`), `test_merit_click_box.py`, `test_release_notes.py`,
`test_second_screen_powers.py` (the rules run on a desktop JVM), `test_several_heroes.py`, `local_market.py`
(two inert rows for the custody scenarios; the untraded refusal), `test_local_market.py`.

**CI at `c76868e56`.** DbServer 51721607244 (at `a8553b998`: `DbServer.exe` `7112887e…5b3c`, 1,699,328 bytes; the
market scenarios under MSVC with the desk's figures, 38 console lines and 470 stops in 4,800 steps), pinned by
51722544594 (asset 938452497; `pins.json` has 15 inputs). Build 51722741228: client Release and OptDebug with 0152,
MapServer with 0005 (in the changed files only the old C5287 at `AuctionClient.c(1100)`). Primalist 51734963834 with
both self-tests: `StoreBoughtAtlasSet` known, badge and power owned, not earned; `removed badges=1 powers=1`; after
it neither is owned (the hook is the account-information handler, so it runs more than once for a login);
`pages built=13 longest=3232 room=20000 powers=109 without_icon=0 responses_most=5`; four teammates at each
zone-server start; the DbServer's `prices rows=55641 bytes=3369125`. Mission and controller 51738663304 (default
options: no removal for a new hero, no pages line), runtime 51743052952, dry APK 51747228669, two heroes 51747610545
(`expected_by` `last_played`, `player_choice` null: CI never picks a hero). APK 51753563607: release
`coh-atlas-gameplay-v14.0.21` (latest), 94,560,934 bytes, sha256 `cab2ae851aaf6774e4645ff6f0346f35ce0dc23b24f6f2649106b4d34f9d9e9d`;
read back from the file: 54 guest files equal the commit, `startup-dbserver.exe`, `market-prices.txt`, the Fast
server's `MapServer.exe` with ten new strings of 0005 (the 0.13.36 one has none), `classes.dex` with
`CpCompanionPowers` and the new labels. Lost on the way: `a44ac736d` was pushed with one sparse guard failing (the
class-icon test read `upstream/i24/data/defs/classes` unguarded; `sparseguards.sh` reports in its last line, its
exit status does not stop a chain); fixed in `a8553b998` before any workflow ran. Local at the code commit:
`armport/tests` 901 OK, `tools/android` 210 OK, interactive at its baseline (101 failed, 71 errors), javac 244.

**Release notes.** From this release the notes are the release's own changes, 50 lines at the most
(`test_release_notes.py`); the block of earlier versions is gone from the workflow.

**Not seen.** The vendor's pages, the click area and the second screen's grid have not been seen drawn. No bid, no refusal of an
untraded item, no fight with a teammate and no hero picked on the Play tab ran on the real servers (desk tests and
harnesses only). The forty
costume powers share one icon in the game's data. The removal of store accolades tells the hero nothing.

## 14.0.20 (135): the auction crash, probe folders removed, less background work, solo task forces and teammates (test)

**Owner, 2026-12-22 23:51 CST**: "Yes - please do 14.0.20 with the GPU folder fix, the two record fixes, the
background-work savings, and the two task force switches as a test option. Also work on the framework for AI
teammates that can be recruited from the VIP Vendors." **Owner, 2026-12-23 00:40 CST**, with two exports of 14.0.19:
"As FYI I attempted the auction house. But it did not list anything and then the server/client crashed. Please fix
in this next release as well". The plan he answered is the sweep section below.

**The Thor session of 2026-12-23 (14.0.19, session `96db31ca…`, 06:31:52 to 06:38:24 UTC; exports
`20261223-063836` (setup report only) and `-063850`).**
- "Did not list anything": the app's "Auction house" option was off (`local_market_requested` false in the Android
  report, guest `local_market.reason` `not_requested`; `options_off_recommended` = frame-cap-40, mission-maps,
  unlock-all, primalist, supergroup-bases). It was a Test option, off by default. The game's window then opens and
  the DbServer has nobody to relay to.
- The crash: Atlas Park's MapServer (map 1) printed `Assertion failed … AuctionClient.c Line: 1060 Expression:
  !!itm->infStored ^ !!itm->amtStored` at 06:38:17 and ended; the session's failure is "Atlas exited during
  character creation" (the stage's name, not what the hero was doing). The entity log has Prima's request of
  06:35:59 (bid, amount 1, price 100, `11 S_Orichalcum 0`) and no line for a second one: `VerifyAddInvItem` (caller
  at line 708) reached its `devassert` before `acLog`. What that request held is not recorded.
- Why a check ends the server: `devassert(exp)` is `(exp) || (assertIsDevelopmentMode() ? superassert : AssertErrorf)`
  (`SuperAssert.h`), and `assertIsDevelopmentMode()` is `isDevelopmentMode()`, true whenever `./piggs/texts.pigg`
  is absent, as in our server tree. A live server logged and went on.
- Also read there: Play to the login screen 108 s (146 s on 12-22), GPU state `selected_after_remembered_probes`
  (0.126 s of prerequisites); the 11 graph checks ahead were all reuses (19.3 s, 8.1 s of processor time).

**Server patch `patches/mapserver-single-player/0005-solo-play-and-auction-request.patch`** (six files, only added
lines; the client series is unchanged at 151). Producer: `SOLO_PLAY_PATCH`, `SOLO_PLAY_SOURCES` (contactDialog.c,
taskforce.c, AuctionClient.c, SuperAssert.c), applied after the waypoint patch, receipt key `solo_play_patch`,
`CONTRACT['solo_play']`. Guest contract: `SOLO_PLAY_PATCH = 40382138…8c9d`, `solo_play_changed(build)` in
`_authenticate`, `solo_play_available()`. Regenerate from the scratch repository's working tree and recompute the
hash after any change; then `armport/evidence/mapserver-startup-retained-host-checks.json` (it binds the source).
- `Common/auction/AuctionClient.c`, `VerifyAddInvItem`: before the `devassert`, a request with neither or both of
  `infStored` and `amtStored` is refused: `acLog("AuctionClient:Put", … "Refused: AuctionAddInv stores %s")`,
  `sendInfoBoxAlreadyTranslated(e, INFO_AUCTION, "The auction house needs a price and a count of at least 1.")`
  for a hero's own request, and `ARMPORT_AUCTION_REQUEST_V1 refused inf= items= price= other= from_server=` on the
  console. Always on. The file does not include `file.h`, so the line is flushed through
  `armportConsoleFlush()` in pnpc.c (`printf` is `printf_timed`, which writes to `fileGetStdout()` and flushes
  only for Cider).
- `libs/UtilitiesLib/src/utils/SuperAssert.c`: `ARMPORT_SOFT_DEVASSERT=1` (read once) makes
  `assertIsDevelopmentMode()` return 0, so `devassert` takes its live branch and `onlydevassert` is 0. Its only
  users are those two macros. The live branch is `AssertErrorf` → `serverErrorfCallback` (`serverError.c`): the
  line on stderr, the log and the error queue. It would put up a blocking dialog for a local server only
  (`db_state.local_server`); every MapServer the guest starts has `-map_id`, which clears that.
- `MapServer/src/storyarc/contactDialog.c`: `armport_solo_task_forces()` (`ARMPORT_SOLO_TASK_FORCES=1`, read once);
  in `PlayerCantFormTaskForce` a team smaller than `contact->minTaskForceSize` counts as that size.
  `taskforce->minTeamSize` is stored and never enforced elsewhere, and `teamCreate(player, CONTAINER_TEAMUPS)`
  already puts a solo player on a team before `TaskForceCreate`.
- `MapServer/src/taskforce.c`, `TaskForceIsScalable`: true for a hero in task force mode with the switch. Its
  users: mission.c:341 (spawns), notoriety.c:167 (difficulty) and task.c:937.
- `MapServer/src/storyarc/pnpc.c`: the teammates. `ARMPORT_TEAMMATES=1`. Four roles with definition names built
  as stem + level band + ending from `defs/villains/genericheroes.villain` and `genericvillains.villain` (all
  `Class_Boss_Grunt`, rank Boss): Tank `GenericHeroes_SS_Tanker_{11-20…41-54}` / `GenericVillains_Brute_SS_…`;
  Melee `GenericHeroes_MA_Scrapper_{6-10…41-54}_Female` / `GenericVillains_Stalker_MA_…_Female`; Ranged
  `GenericHeroes_Energy_Blaster_{01-10,11-15,16-20,20-25}` / `GenericVillains_Corruptor_Fire_{01-10…41-54}`;
  Support `GenericHeroes_Radiation_Defender_{21-30,31-40,41-54}_Female` / `GenericVillains_Corruptor_Radiation_…`.
  The band is the highest that starts at or below the hero's combat level, else the lowest
  (`GetVillainLevelDef` then takes the nearest level it has and `character_CreateArenaPet` forces the level
  asked for). The roster is bits 8 to 11 of the value of the vendor's reward token (`TestToken`; a token's value
  is saved as `RewardValue`). `armportTeammatesTick()` is called from `dbComm()` and looks once a second at every
  active player: a recruited role with no pet is made with `character_CreateArenaPet` (name and `petName` = the
  role; first stance `StanceDefensive`); a role let go, or made for another combat level, is removed with
  `character_DestroyPetByEnt`; a defeated one comes back after 30 s; one gone while standing at an unchanged
  level counts as sent away until the hero's `EntityRef` on that map changes; nothing is made while the hero is
  down. Console: `ARMPORT_TEAMMATE_V1 made db_id= role= level= def= made= removed=`.
  `ARMPORT_TEAMMATES_SELFTEST=1` (CI): the first hero seen recruits all four, `ARMPORT_TEAMMATE_V1 selftest
  db_id= roster= level= villain=`. Vendor: home line "Teammates (N with you)" (`ARMPORT_VENDOR_LINK_TEAM`
  0x41550000 + choice × 256), page `armportVendorTeam` (four role lines, "Recruit all four", "Let all go").
- Engine facts this rests on (read, not changed): arena pets are `commandablePet` and `petDismissable`, die with
  the hero's entity (`character_DestroyAllArenaPets` from `character_Destroy`) and are not saved with the hero
  (only pets of an `EntCreate` power are); the Pet behaviour resummons a far pet.
- `MapServer/src/dbcomm/dbcomm.c`: the tick's one call.

**Guest and app.**
- `local_character_server.solo_play_environment(environment, map_package, vendor=…)`: `COH_SOLO_TASK_FORCES`,
  `COH_TEAMMATES` (+ `COH_TEAMMATES_SELFTEST`), `COH_SOFT_SERVER_CHECKS` become the `ARMPORT_` switches only for a
  metrics MapServer whose contract says it knows them; teammates only with the vendor on (it is on with every
  Fast server, not only with "Unlock all content"). Report `solo_play`.
- App: prefs `solo-task-forces` and `teammates` (Test, off), `soft-server-checks` (Recommended, **on**: my decision,
  put to the owner on the sheet), `local-market` default **on** and moved to Recommended. 37 options, 23 on.
- `character_zoning.solo_play_lines(output)` per zone server generation (`TEAMMATE_MADE`, `TEAMMATE_SELFTEST`,
  `AUCTION_REFUSED`).

**GPU probe prefixes** (`client_gpu_profile.py`). On the Thor the cache made a new 0.97 GB generation after each
device restart and removed none; at eight (`GPU prefix retained generation bound reached`) it kept none and every
check paid the whole Wine start (25 s against 5; the sweep section below has the exports).
`prune_probe_prefixes(owner)` runs in `apply_profile` before the checks: a generation no receipt names goes when
every receipt parses, the folder is owned and older than 10 minutes, its key's lock is free, its Wine endpoint is
absent, and the census finds no process with that prefix; when the census cannot complete, only if nothing in it
changed since before this boot. A census that finds a process always keeps it. `PRUNE_SECONDS` 6 a launch;
`remove_tree_until` never follows a link and stops at the deadline; a cut-off removal leaves
`.armport-being-removed` (removed last), is finished first at the next launch and is not asked about again.
Record `probe_prefix_housekeeping`. App: `StorageSweep` item `graphics-check`.

**Records.** `MapLaunchHistory.collect` ran twice a session and the second pass refused the first one's files
(every Thor report since 10-27: console `available` false, `DiagnosticError`): a tail it wrote itself (same
device, inode, size and times) is replaced, any other existing file is still refused.
`client_startup_diagnostic.cache_inventory` format 2 names links under `linked` and never follows or refuses them.

**Background work.**
- `game_device_diagnostic.observe_live_lineage`: resumable (the pid list is kept and popped from its end; a group
  that runs out of the sample's second is pushed back; a fresh own identity at the end, written groups dropped on
  a mismatch), and the diagnostic's own identity and namespace link are read once a sample. Thor 12-22: 30,348
  namespace proofs in 155 samples, 152 of them cut off at the same place. Caching "not ours" was rejected: a
  child between fork and exec has no token yet.
- `zone_travel.likely_zones(near, visits, available)`: the last six zones entered (`zone-visits.json`, 32 kept)
  and up to eight one step from `near` (`NEIGHBOURS`, 57 zones, generated by
  `tools/android/interactive/generate_zone_neighbours.py` from the zone files' `GotoMap` doors and six transit
  lines). `character_zoning.graphs_ahead_order`; `COH_GRAPHS_AHEAD=all` restores the old order. Why the cost was
  high: each app version makes a new `character-server-data` generation, so every directory receipt fails
  (`directory_changed: .`) in the first session after an update: 40 installs on 12-22 (11.9 s, 5.6 s of processor
  time each). That is unchanged; fewer zones pay it.
- DbServer: `Common/sql/sqlconn.h` `SQLCONN_MAX (4+1)` (stock 64+1; `sql_fifo.c` needs a power of two of workers)
  in `patches/external-maps/0001`; `sql_connections_contract()` in the receipt;
  `EXTERNAL_MAPS_BUILD_INPUT_SHA256 = 677d5603…d40a`. CI gate `require_few_database_processes`: at most 24
  PostgreSQL processes in a session whose DbServer says four workers (`program_cpu`; the Thor had 74).

**CI changes.** Every stock-travel session runs with the market and the soft-check switch, as a new install does;
the single-player probe also runs the two test switches and the teammates' self-test, and its reopened session
must show a self-test with roster 15 and a teammate of every role (`require_solo_play`). Notices "solo play" and
`database_processes`.

**CI at `19686c32c`** (every stage passed at its first run once the build compiled).
- DbServer 51280455066 at `6aa5dcad6`: `DbServer.exe` sha256 `310194c9…59f6`, 1,698,816 bytes, the same 16
  compiler warnings as 51153610346. Pinned by 51282930956 (release asset 926672492, tar sha256 `34a5822d…fbf1`;
  `pins.json` 14 inputs, the release's own file).
- Build 51306950091: the MapServer compiled and linked with patch 0005, no warning on its lines. The Fast
  server's `MapServer.exe` is 7,511,040 bytes, sha256 `c05a259c…`.
- prim 51324021480 (1345.4 s): all four switches applied in both sessions. Creation: one zone server,
  `selftest db_id=1 roster=15 level=1`, four made at level 1: `GenericHeroes_SS_Tanker_11-20`,
  `GenericHeroes_MA_Scrapper_6-10_Female`, `GenericHeroes_Energy_Blaster_01-10`,
  `GenericHeroes_Radiation_Defender_21-30_Female` (the lowest band of each, forced to the hero's level). Reopen:
  two zone servers, eight made, two self-tests: each server recruits by itself, so the roster's own survival of a
  restart or a trip is not shown. The game travelled, saved and logged out with them there. Market on,
  acknowledged, login answered; `/ah` typed: 40,044 price rows, inventory batch 259,524 bytes.
  **PostgreSQL processes 14 in both sessions (74 in 51218284683, 14.0.19's same stage)**; the DbServer's share
  of a core unchanged (2.7 and 2.2 % against 2.8 and 2.2 %), so the gain is processes and threads, not processor
  time; no memory figure.
- mps 51329550641 (1599.9 s): only `ARMPORT_SOFT_DEVASSERT` applied; no teammate on three zone servers; market
  on; 14 processes.
- rt 51336253514 (1650.5 s): the plain start, none of the switches.
- apkdry 51343122052: 94,401,190 bytes, signer `92955353…c282`.
- sw 51343712546 (2329.7 s): four sessions; the market on in this stage for the first time; soft check
  applied; 14 processes.
- APK 51353193895: release `coh-atlas-gameplay-v14.0.20` (latest), 94,401,190 bytes, sha256
  `9530abfa054f73b11171c3d5bcc60e1b46c894ad50406a9e469b56c2f197a199`. From the downloaded file: 54 runtime
  scripts equal to the commit; `startup-dbserver.exe` is `310194c9…`; `market-prices.txt` `87af7839…`; the Fast
  server's `MapServer.exe` (`game-package-trusted.tar.gz`) holds the patch's strings and the 0.13.36 one does not;
  the binding names patch 0005 `40382138…8c9d`, the commit and run 51306950091; the dex has the three new labels
  with "needs Fast server".
- No development check failed in CI, so `ARMPORT_SOFT_DEVASSERT` was given and never acted.
- Not read from a CI session: `graphs_ahead_zones`, `live_lineage`'s new fields, the console tails' `available`,
  `probe_prefix_housekeeping`. The reports are artifacts this environment cannot download; that code ran in every
  session without failing a stage, and has its unit tests.
- Local at `19686c32c`: `armport/tests` 882 OK; `tools/android` 210 OK; interactive at its clean-head baseline
  (101 failed, 71 errors; the two process-scan tests pass alone); javac 243 classes; sparse guards 0 failed.
- Test sheet `THOR-TEST-14.0.20.md`. Asked there: whether "Zone servers survive their own checks" stays on by
  default and whether the DbServer gets the same.

**Not shown.** A bid, a listing or the refusal in the game (no typed command places one); a task force started
alone and its missions; a teammate recruited at the vendor, in a fight, in a mission, dismissed, or after a
defeat; how strong four Boss-class allies are against the hero's own level, and what they do to experience;
the DbServer's own development checks (the switch is the zone servers'); any saving on the Thor; the probe
folders' removal on the device (CI's GPU profile is software).

**Mistakes of mine in this cycle.** (1) The DbServer workflow's first run (51279331098) failed in its contract
job: `armport/tests/external_map_requests.py` stages the files it lists and the new header was not listed; I had
not run that script locally. `test_external_maps_dbserver` now holds its list to `PATCHED_FILES`. Before
dispatching that workflow run `external_map_requests.py`, `local_market.py` and
`package_external_maps_dbserver.py receipt` and `stage` here. (2) A build (51283829576) was cancelled minutes in:
the Teammates label said "needs Unlock all content"; the vendor needs only the Fast server. (3) Build 51287001776
failed after 85 minutes at the MapServer's compile: `pnpc.c(645,5): error C2124: divide or mod by zero`. The
server's `snprintf`, `strcpy`, `strncpy` and `strcat` are macros over `ARRAY_SIZE_CHECKED(first argument)`
(`stdtypes.h`), which does not compile for a `char *`; a helper of mine took its buffer as a pointer. My desk
harness had the C library's `snprintf` as the stand-in and compiled it. The helper now returns the level band and
the name is put together where its buffer is an array; `test_solo_play` compiles the patch's functions under the
same macros (`CHECKED_STRINGS`, `-Werror=div-by-zero`, with a control that the pointer form fails) and reads every
string call of the patch for an array as first argument. In that failed job every other patched file compiled
(one error in the whole log), so only the link was still unseen. The MapServer is compiled last in the build
(after the hour of `server-run`): a compile error costs about 85 minutes.

## Sweep of 2026-12-23 and the SoloExperienceMod research (analysis only; no code changed)

**What 14.0.20 did of this (section above).** Defects 1 to 3. Of the processor list: graphs ahead for likely zones
only (an install's own cost and its folder walk are unchanged), the ownership scan (resumable; its own identity once
a sample), `SQLCONN_MAX` 4+1 (74 PostgreSQL processes became 14 in CI). From the mod: solo task forces and the
teammates' framework, as two Test options. **Not done:** defect 4, the two samplers' cost, the rtnetlink sockets, the
build-run rule, the mod's other features.

**Owner, 2026-12-22 23:00 CST**: "do another comprehensive sweep through the repository to see if there are any bugs,
conflicting logic or optimizations ... integrate features from the solo experience mod that was on nexus mods ... See
if you can research that further". Tree `3bba98c55`, nothing running. Scripts and tables: `/home/claude/scratch/sweep2`.

**Method.** The device first: every uploaded export (about 70 sessions, 2026-10-27 to 12-22) was read for refusals,
fallbacks and timeouts (`scan_exports.py`, `scan_gpu.py`, `scan_proot.py`), then the code behind each one. Static:
mypy over `android/guest` (893 messages; the 60 of a kind that can be a defect were read: none is one), `javac
-Xlint:all` (6 `[try]` warnings), every switch the app sets against what the guest reads (one is report-only,
`COH_PROOT_CASEFOLD`), wall-clock deadlines (none). Dynamic: `armport/tests` (855) and `tools/android` (210) with their
C harnesses built `-fsanitize=address,undefined` through a `cc`/`gcc` wrapper: all pass (the preloaded realpath cache
with `verify_asan_link_order=0`: 702 calls, exit 0); the market core also under `gcc -fanalyzer -Wconversion -Wshadow
-Wformat=2`: two reports, both about the test's POSIX stand-in. Not swept: the Java UI line by line, the 152
`armport/patches`, the native-android tree.

**Defects found, each on the Thor's own reports.**
1. *The GPU check's Wine prefix cache stops for good at eight copies.* `client_gpu_profile.ProbePrefixCache.checkout`
   makes a new `gpu-probe-prefix-KEY-RANDOM` directory whenever the saved one is refused (after every device restart:
   "boot generation differs"), requires `count < 8` first, and nothing ever removes one. Thor: refused on 11-06, -10,
   -13, -18, -20, -21, -24; seven directories of 970 MB each in the storage report of 12-07 (`largest_kept_session_
   area`); "GPU prefix retained generation bound reached" in all ten exports from 12-15 18:25 to 12-22. The receipt
   still names a copy of an earlier boot, so every later launch is refused again. `wine_probe_initialization_and_
   execution_seconds`: median 5.4 with reuse (64 exports), 25.0 without (20): about 19 s of every full GPU check (the
   29 s gap after `client_all_zone_audio` on 12-22) and about 7.8 GB. 14.0.18's remembered pass skips the probe on most
   launches and so hides it. `StorageSweep` does not list these folders (open since 14.0.1). The 12-21 review saw
   "18 s in November, 30 s now" and did not find this.
2. *The session's evidence is collected twice.* `client_login_diagnostic.save_evidence` and the `finally` of
   `character_creation_diagnostic.main` both call `local_server.collect`; `MapLaunchHistory.collect` refuses a console
   tail that exists, so every device report since 10-27 says `console: {available: false, reason: DiagnosticError}`
   for every zone server and `complete` false, and the files hold the state before cleanup
   (`sweep2/repro_double_collect.py`). Evidence only; no gate reads it.
3. *`cache_inventory` has never run on the Thor* (`client_startup_diagnostic.py:896`): one of `data/{bin,server/bin,
   geobin}` is a link there; `observation_failures ["Cache inventory: Linked private cache directory refused"]` in
   every session since 10-27. Nothing reads `private-cache-inventory.json`.
4. *Same family, not yet reached:* `ServerDataCache` turns itself off at 16 `character-server-data-*` folders
   (`cache_generation_limit_reached`; only the Storage tab removes them, and nothing tells the player); a launch fails
   at more than 16 `client-work-*` trees (6.1 GB each; storage fills first).

**Where the processor time goes besides the game (12-22, 2,195 s between the first and last `program_cpu` sample;
% of one core).** Client 122; **PRoot 24.2; supervisor 15.4**; display 10.9; wineserver 10.1; DbServer 8.2; other Wine
programs 4.7. PRoot's 11,316,003 stops by program (`PROOT_STOP_COUNTS_V1`): **`python3` 62.7 %**, `wine_sechost_se`
12.3, MapServer 11.9, wineserver 6.2, client 2.9. The supervisor made 1,316,306 `openat` calls (562 a second) and
1.96 M `newfstatat`. In every December session `python3` is 37-64 % of the stops (`scan_proot.py`).
- *Graphs ahead* (the question already open): 40 installs at 11.9 s and 5.6 s of CPU each (median), 231 s of CPU, for
  42 zones of which the hero visited 3. A new data tree (the first launch of 14.0.18) installs every zone again; a
  reuse still costs 2.0 s. Every install walks the shared object library's folders again
  (`zone_beacon_package.scope_rows`; `_check_graph_ahead` drops `state['rows']` after each install).
- *The Wine ownership scan* (`game_device_diagnostic.observe_live_lineage`; every 15 s, one second allowed): 152 of
  155 samples ended "Wine lineage sampling timed out"; 2 or 3 samples a session completed in every December export
  (1 to 21 since 10-27). One thread costs about 21 opens and 4 `readlink` (the supervisor's own identity is read
  again six times in them); each sample starts at the first `/proc` entry, 74 PostgreSQL processes included. The
  only Thor report with the supervisor's call profile (0.13.73, 20261118-165518): 192 thousand of its 242 thousand
  opens were this scan.
  It was needed once on 12-22 (`permission_observations`: `verified_authenticated_worker_lineage`).
- Memory samples 350 x 72 ms; the server metrics sampler 459 x 49.7 ms (over its budget 120 times). The rest is not
  attributed: `COH_CALL_PROFILE` is off on the phone since 14.0.11 and on in CI only with the trap sampler input.
- *Network look-ups:* 55,856 rtnetlink sockets (24 a second) by a Wine service thread; open since 0.13.74.
- *DbServer:* `SQLCONN_MAX (64+1)`: 65 database connections for one hero, 74 PostgreSQL processes (RSS sum
  930-1,000 MiB, shared pages counted in each), 67 DbServer threads. The workers wait on a semaphore (no CPU). The
  memory this holds is not measured (the samples carry no PSS); its console shows 3 s between "dbserver starting"
  and "SQL server connected" in a 21.9 s start.

**CI and housekeeping.** `server_pipeline.check_build_run` wants `head_sha == repository_commit`, so a test-script fix
cost a second 97-minute build in 14.0.19; the package's own `build_input` receipt could decide instead. 191 workflow
files, 6 live; ten legacy ones still start on a pull request (the reason for `[skip ci]`). The interactive suite's
standing baseline (101 failed, 71 errors: tests of superseded milestones) is a list outside the repository. No live
workflow downloads from a fixed old run any more (13 of 13 inputs pinned).

**SoloExperienceMod** (by Dugarr; nexusmods.com/cityofheroes/mods/3; version i1p9, updated 2026-09-19; read from a
stored copy of the page of 2026-10-05). The owner's two files: `SEModBase31_8...zip` (33 programs: an i25 server set
and client) and `i1p93i1p9...7z` ("Page 9": 205 `Parse7` bins, 566 textures, 10 zone event scripts, a pigg-packing
batch file), read as data with `scratch/tools/read7z.py` (no 7z tool here; one LZMA2 folder, every CRC checked).
- **Nothing of it can be used as it is, and nothing is taken.** Its bins are `Parse7`, ours `Parse6` (as on 11-25).
  The page forbids re-uploading or using its assets without the author's permission, and this repository is public.
  Its features are rebuilt from Issue 24's own text data and source, or the author is asked.
- **What it changes** (nine "pages"): team buffs, heals and resurrections become usable on oneself (50 to 60 powers of
  Kinetics, Cold, Force Field, Sonic, Thermal, Empathy, Pain, Poison, Storm, Time, Shield; Medicine, Leadership,
  Sorcery); crashes softened and recharges cut (Unstoppable, Elude, Rage, Kheldians); new inherents (Tanker "LastDitch"
  and "Calculated Risk", Kheldians without a team); pool prerequisites and travel exclusivity removed; power sets on
  more archetypes (Scrapper Super Strength and Energy Melee, Tanker Regeneration and Energy Aura, Dominator Illusion);
  every task force, strike force and trial startable alone; archvillains and giant monsters scaled down, seven giant
  monsters as ordinary spawns; contacts to level 50 with their phone at once; indoor missions at the hero's level;
  incarnate trials at level 50 with shorter phases (BAF 40 to 20 defeats, Lambda 60 to 30, Keyes 30 minutes, MoM one
  final phase, Magisterium 250 to 50); buyable AI teammates in five roles that follow through zones; a store of
  permanent buffs; a new control set; the Primalist; third-party map and icon packs.
- **Already in this app:** the five origin pools (in `defs/powers/pool.powersets` behind `ctppexpe`, `ctpppsio`,
  `ctppgadg`, `ctppsorc`, `ctpputbe`; "Unlock all content" opens them); the Primalist (0.13.85; not compared with the
  mod's later tuning); archvillains as elite bosses for a hero alone outside task forces (`difficultyDoAVReduction`);
  flashbacks, which never check team size.
- **Two small server switches** (our MapServer patch set, no data, no client change): skip the team-size test in
  `PlayerCantFormTaskForce` (`contactDialog.c:2326`; 41 of 76 contact files ask for 3 to 8 players), and treat a hero
  alone in a task force like a flashback in the three archvillain tests of `Common/gameComm/VillainDef.c` (1264, 1472,
  1771; `IgnoreReduction` critters stay). `g_encounterForceTeam` is no substitute: it also sizes every spawn.
- **Data through the content folder** (`armport/content/single-player`, the Primalist's path: the server parses text,
  CI compiles the client's bins): the powers, inherents, pools, contact levels (706 contact files; `MaxPlayerLevel`,
  `FriendCP`), trial scripts (the knobs are in our own 43 scripts: `Count`, `StageActiveRequires ZonePlayers count>`,
  `SetMaxPlayerLevel`, `EventSize`; the mod's ten differ from ours in 2 to 3,090 lines) and `defs/turnstile_server.def`
  (53 events; `MinimumPlayers` 4 to 12, `LevelShift 4`). Missions at the hero's level also need the engine's level
  clamp looked at (`VillainDef.c:1251`); not examined further.
- **Needs a service this app does not run:** incarnate, low-level and holiday trials start through the queue
  (TurnstileServer, 3,055 lines; the DbServer's relay `turnstileDb.c` 1,289). It can be answered inside the DbServer
  for one player as the market is, or run as one more Wine process.
- **Would be written from nothing:** the AI teammates (critters, AI, summon powers, a vendor: Issue 24 has no "P2W"
  vendor), the buff store, the new control set. The map and icon packs belong to other authors.
- **Order suggested:** the two switches (opens the 41 task force and trial contacts); then the team powers, set by
  set, starting with what the owner plays; then contacts and mission levels; then the trial queue and trial tuning;
  the teammates last. None of it can be played by CI; each step needs the Thor.

## 14.0.19 (134): the auction house, answered by the DbServer itself

**Owner, 2026-12-22 11:51 CST**: "Please start work on the auction house based on your recommendation below;
Recommended: a small local market inside DbServer. ... I have verified the auctioneer NPCs are active by the way".
The recommendation (of the 2026-12-21 review) as he quoted it: no new process and no cost while the window is closed;
no client patch; slots in one small file per saved game; a reference price per item from the game data, an NPC ask
above it and an NPC bid below, both moving each in-game day by a repeatable amount; a bid at or above the ask buys at
once, a listing at or below the NPC bid sells, anything else waits; the game's own fees; the ask always above the bid
by more than the fees and never below what a store pays; about one release.

**What the stock code does (read in `upstream/ouroboros`, never edited).** The map server sends the DbServer
`DBCLIENT_AUCTION_REQ_INV`, `_REQ_HISTINFO`, `_XACT_REQ`, `_XACT_UPDATE`, `_XACT_MULTI_REQ`, `_PURGE_FAKE` and
`DBCLIENT_SEND_AUCTIONSERVER_CMD`; `DBServer/src/auctionservercomm.c` relays them to an AuctionServer, and without
one answers `DBSERVER_AUCTION_XACT_FAIL` / "auctionhouse not connected". A transaction has two phases
(`Common/auction/AuctionClient.c` `MapHandleXactCmd`): at **Run** the map server checks the item against its own
dictionary (`auctiondata_Init`: identifiers `"<type> <name> <level>"`, salvage 11, recipes 12, inspirations 2,
enhancements 5 with the level index of a recipe that makes them) and applies the hero's half (takes the items, the
bid or the posting fee; gives items or inf less the sale fee), sets `auctionPersistFlag` and answers Yes or No; at
**Commit** or **Abort** it only updates its copy of the slot (by id; `bDeleteMe` removes it). A hero who is on no map
gets no answer at all. `FulfillAutoBuy` / `FulfillAutoSell` commands show "sold" / "bought" and update a slot's
figures. Fees are the map server's: `calcAuctionSellFee` = max(5, 5 % of the asking price) per item at posting,
`calcAuctionSoldFee` = max(5, 10 % of the inf − that fee × items) at collection (`defs/auctionconfig.def`). Trading
needs the store product `coliauch`, and `/ah` away from an auctioneer the loyalty node `RemoteAuction`: both only
with "Unlock all content". The client asks `auc_loginupdate` once per launch, opens with an inventory request and
repeats it every 30 s while the window shows. **No typed command places a bid or a listing**
(`ent_AddAuctionInvItemXact` is reached only from the window's packets in `parseClientInput.c`).

**The layer** (`database/external-maps`, the on-demand zone layer's DbServer; commit `4a82c2713`).
- `overlay/DBServer/src/wine_local_market.c` (1,415 lines) and `.h` (161): the market, free of DbServer headers
  (`windows.h` and the C library only), so that it also builds on a desk. `wine_local_market_db.c` (445) and `.h`
  (30): the DbServer's packets in, `Common/auction`'s answers out; one `STATIC_ASSERT` holds the header's numbers to
  the game's enums.
- `patches/external-maps/0001-external-map-requests.patch` (235 lines; 11 hooks): `CMakeLists.txt` (two sources);
  `dbdispatch.c` (the seven dispatch cases become `if (!cohDbLocalMarketX(pak,link)) stock(pak,link);`, and
  `cohDbLocalMarketHeroSaving(list_id, id)` before `handleContainerUpdate` in `handleContainerSet`); `dbinit.c`
  (`cohDbLocalMarketTick()` after `auctionMonitorTick()`); `clientcomm.c` (`cohDbLocalMarketHeroDeleted(db_id)` in
  `deletePlayer`). `auctionservercomm.c` is not patched. `PATCHED_FILES` six, `OVERLAY_FILES` + four,
  `local_market_contract()` in the receipt; `EXTERNAL_MAPS_BUILD_INPUT_SHA256 = 2ccd585c…e817`.
- Off (`cohMarketMode()` 0: variable absent; −1: a setting, the table's head or the slots file unusable, said once
  on the console, slots file left as it is): every function returns 0 without touching the packet and the stock
  code runs.
- Variables `COH_WINE_DB_LOCAL_MARKET=1`, `_PRICES` (the table), `_STATE` (the slots file); ack
  `COH_WINE_DB_LOCAL_MARKET=1 active: this DbServer answers the auction house itself`; console lines
  `COH_LOCAL_MARKET_V1 <kind> key=value…` (ready, off, prices, inventory, login, run, commit, abort, refused,
  npc_sold, npc_bought, put_back, hero_saved, undone, dropped, slots not saved / saved again).
- Run 51153610346 (first compile of the glue and the hooks, passed): `DbServer.exe` sha256 `99c1d5cb…5f31`,
  1,698,816 bytes (+26,112). The glue's only warnings: four C5287 (the `STATIC_ASSERT` compares the game's enums
  with the header's). Seen in that log and not changed: `dbinit.c(1822)` C4133, an earlier layer's
  `fprintf(stderr, …)` in `main` that `file.h` turns into `x_fprintf` (a failed loopback init would fault instead
  of printing). The glue's own includes do not reach `file.h` (checked by walking them), so its
  `fprintf(stdout, …)` is the C library's.

**Prices** (`armport/server/local_market_prices.py` → `armport/content/local-market/market-prices.txt`, committed,
`-text`; 40,044 rows, 2,299,233 bytes, sha256 `87af7839…8745`; staged as `assets/market-prices.txt`).
- `ask = max(floor, ceil(ref × 1.15 × f))`, `bid = min(cap, floor(ref × 0.85 × f))`,
  `f = (850 + mix(fnv1a(lower(identifier)) ^ (day × 0x9e3779b1)) % 301) / 1000`, day = SS2000 / 1,800.
- `ref`: invention salvage `SellAmount` × {Common 4, Uncommon 10, Rare 20} (108 rows); Drop recipes
  `SellToVendor` × {Common 2, Uncommon 20, Rare 50, VeryRare 2,000}, `Respec_Recipe` 10,000,000 (19,989); a
  crafted enhancement 1.1 × its cheapest route at reference prices (19,917); inspirations by the store markups
  (30). `floor` = the most a store pays (+1); `cap` = 85 % of the least a store or worktable charges.
- Asserted by the builder for every row: the lowest ask of any day ≥ floor and ≥ the highest bid of any day; bid
  ≤ cap; and for the 20,175 recipes whose inputs the NPC seller offers, 90 % of the product's highest bid + 1 <
  cost (tightest: 1,099 per mille gross, 98.9 % after the fee).
- **Four loops found in the data while building it, each now a rule**: common enhancements have Memorized recipes
  (half the fee, no recipe to buy): "buy salvage, craft, sell to the NPC" paid about 200,000 inf a craft until the
  enhancement was priced from its cheapest route; Base salvage converts to brainstorm ideas (left out);
  Praetorian worktables sell 24 salvage items for 2,000 / 10,000 inf (caps 1,700 / 8,500); stores buy Medium and
  Large inspirations (floors).

**Trading** (`cohMarketRequest` / `cohMarketUpdate`): a bid ≥ today's ask fills at once at the hero's bid (whole
amount); a listing ≤ today's NPC bid sells at once for the NPC bid (whole stack); others wait and are held against
each later day (first fitting day, at most 336 days back) at an inventory request, at `auc_loginupdate`, and at a
day change for heroes on a map. History reply: today's ask and bid, yesterday's ask and bid, the day before's ask.
Items outside the table can be stored, listed and bid for; no NPC answers. Fake-seller requests are read and
ignored. No reply ever forces an offline hero online (`sendToEnt(NULL, ident, 0, …)`).

**The slots file follows the hero's own saves** (`<saved game>/local-market.txt`; temp file, flush, rename; last
line a count and an FNV-1a of every byte before it).
- First version: written at every commit. Its own stop test showed the cost: of 493 random stops, 356 doubled
  something (an item put in seconds before a crash was in the file and, the hero's save not yet written, still
  with the hero).
- As built: the file holds each hero's slots as of the moment that hero's record last left for the database. It is
  written just before `handleContainerUpdate` queues the record, and again when
  `sqlIsAsyncWritePending(CONTAINER_ENTS, id)` is false. What the hero took out before that save stays noted on
  the slot (two generations) until then; a market that starts with a note puts the amount back.
- A stop with no save under way leaves hero and slots exactly as at the last save. A stop between the two writes
  can double a thing; none loses one. A map server that stops alone (hero on no map, slots changed since the save)
  has the live slots undone to the file's (`cohMarketHeroLeft`). A Run is never timed out; it is aborted when the
  hero's lock id is no longer the asking map link's. A failed write is retried each second and blocks only what
  would put value in.
- Slots belong to a character: its number and its record's `DateCreated` (a deleted character's number is given
  again). 200 slots at most where the map server sets no size (access-level heroes).

**Guest** (`local_character_server.py`): `dbserver_local_market_environment` gives the three variables only with
`COH_LOCAL_MARKET=1`, a layer whose contract names them, the table at its pinned size and hash, and paths of at
most 199 characters; report `local_market` (requested, supported, enabled, reason, acknowledged, ready, off, lines
by kind, last_prices, last_inventory). `tick_local_market` reads the console's new bytes every 10 s
(`between_polls`), at `collect` and with the other acknowledgements. The whole console is in the export
(`local-dbserver-console.txt`).

**App**: option "Auction house" under **Test**, off (`local-market`; `COH_LOCAL_MARKET`); a note under it while
"Unlock all content" is unticked; 34 options (21 recommended on, 13 off). Test, not Recommended: no hero has
traded in it, and trading hangs on the Test option "Unlock all content".

**CI**: the single-player probe (whenever it has Unlock all) and the mission probe run with the option
(`local_market_requested`); such a session must show the market given, acknowledged, ready and one `login` line
(`require_local_market(report, wanted)`); the reopen of the single-player probe types `/auc_getinv`, `/ah`, `/ah`
before its trips. `armport-external-maps-dbserver.yml` runs `armport/tests/local_market.py` on Linux and, in its
own step, under MSVC.

**Tests**: `armport/tests/local_market.py` (the market against a model of the map server's half, written from
`AuctionClient.c`: settings, untrusted files, every transaction type, both NPCs, custody across saves, 12 × 400
random steps with stops, 900 NPC trades) and `test_local_market.py` (19: the table equals what the game data
gives, guards on every day, C rules = table rules, contract, guest, app, CI, and every command of every action
list typed through the reopen driver's own method).

**Three finds on the way to CI, each by a local tool**: the harness wrote changed files with `write_text`, which on
Windows writes "\r\n" (four "table begins right" cases would have failed under MSVC); a test read
`.gitattributes`, which the build job's partial checkout does not hold (`sparseguards.sh`, which itself missed a
new folder until it asked `git sparse-checkout check-rules`); the release name test caught the workflow still
naming 14.0.18.

**CI.** DbServer run 51153610346 at `4a82c2713` (first compile of the glue and the hooks; passed first time): "PASS:
local market (MSVC, Win32): 12 settings cases, 9 untrusted slots files, every transaction type and both NPCs at the
table's prices (37 console lines), the slots file (failing writes: POSIX only), batch text 2045465 bytes, 470 stops
in 4,800 random steps (280 with no save under way: hero and slots exactly as saved; 190 during a save: 105 doubled
something; none lost anything; 222 stops of the map server alone: exact), 900 NPC trades (1266292803 inf spent,
491815094 back)", the POSIX stand-in's figures to the last digit. Pinned by run 51159138783 (13 inputs; `51d4d0ff9`,
`95cd37e24`); read back from the release file: `DbServer.exe` `99c1d5cb…5f31`, `external_maps_build_input` hashing
to the guest's `2ccd585c…e817`.
- **First chain, `95cd37e24`.** Build 51160240037 passed (97 min). **Primalist 51180749106 failed** in the reopen at
  the market probe's first command: "ValueError: Unexpected graphical fixture text". `market_probe_actions()` listed
  `/auc_getinv` and `/ah`; `ReopenInteraction.fixture_text`, the driver's list of the commands it may type, did not
  hold them. My test had checked that the actions were listed, not that the driver would type them. `7e676a92e`:
  `MARKET_PROBE_COMMANDS`, and `test_the_driver_types_every_command_its_action_lists_name` (21 action lists typed
  through the method; fails with the stage's error on the old list). A guard in `test_character_reopen_host.py`
  reads the method's source line, so that line keeps its text. That stage's two sessions had already shown the
  market up: acknowledged, "ready heroes=0 slots=0 put_back=0", `login` 1, table at its pinned size and hash.
- **Second chain, `7e676a92e`, released.** Build 51190508406: its `server-run` job **failed** once ("ARM64 client
  did not reach Atlas"): the DbServer's log has `successful login for "coha24c32d96ac" AuthID 594674421` (the
  protocol fixture) and then `successful login for "oha24c32d96ac" AuthID 94259768` (the client): the script's typed
  account name lost its first letter, fake auth opened another account, and the client sat at an empty character
  list ("stage 6 ... player 0 of 0" for 41,817 frames). `rerun-failed-jobs` (attempt 2, same run and commit) passed.
  Stage order changed to put the two market stages first (`chain19c.sh`, bounded foreground steps: a background task
  ends after two hours).
  - Primalist and unlock, market on, 51218284683 (1,380.3 s): creation `lines {login 1, ready 1}`; reopen `lines
    {inventory 1, login 1, prices 1, ready 1}`, `last_prices {rows 40044, bytes 2299233}`, `last_inventory {ident 1,
    slots 0, batch_bytes 259524}`: the typed `/ah` opened the window, the DbServer read the table at that first use
    and sent the slots and the batch; both trips, `/stuck`, logout and save followed.
  - Mission and controller, market on without unlock, 51223206771 (1,626.3 s): creation `login` 1; reopen `login` 2
    (the client asks again after the character list).
  - Runtime 51228952596 (1,634.6 s); dry APK 51234332661 (the first APK built with the pinned keystore step); two
    heroes with both switches 51234794759 (2,324.9 s); APK 51242154834: 94,384,806 bytes, sha256
    `685cddfb4ea25d47609182adcdeb6aa6ae5e55d3a992b8f8e8029371c5be6496`, signer unchanged, 54 guest files equal the
    commit.

**Not shown anywhere**: a hero's bid, listing, collection or cancellation with the real client and zone server;
the window's item list, counts and history as drawn; a waiting order filled on a later day in a real session; the
slots file across a real crash. Not examined: enhancement converters as a way around the price guards. The C is
about 2,050 lines in four new files where 1,000 to 1,500 were estimated; the DbServer's own files change in about
22 lines. Released file read back: `assets/runtime/market-prices.txt` at its pinned hash and in the runtime
manifest, `startup-dbserver.exe` = `99c1d5cb…5f31`, the option's strings in the dex.

## 14.0.18 (133): pipeline inputs that do not expire; less work in the world; a shorter second start

**Owner, 2026-12-21 18:02 CST**, after a review of the repo and the 14.0.16 session of 2026-12-20: "Commence the
pipeline input fix, and also do the power and start up work, but hold the auction work for the next go around."

**Pipeline inputs (commits `8cccac01c`, `5e3f776bc`).** Ten inputs of the live workflows were Actions artifacts of
old runs, deleted 90 days after upload: `coh-diagnostic-runtime-inputs` and `coh-proot-android-source-and-build`
(run 36364550345, 2026-12-27), `wine-dbserver-package` (36460867428, 12-27), `coh-client-interaction-apk`
(36920583713, 12-30; unconditional in every runtime stage), `coh-navigation-maps-mission-parts` (46808367434,
2027-01-01), `coh-client-asset-closure-assets` (37249488856, 01-03), `coh-assets-resource-inputs` (38112251836,
3.87 GB, 01-09), `armport-server-donors` (39782080360, 01-20), `armport-external-maps-dbserver` (41883310382,
02-02), `coh-navigation-maps` (46808367434, 03-02).
- `.github/workflows/armport-pinned-inputs.yml` (dispatch; a push trigger on its own path on `x86/perf-round3`
  made the first run possible off the default branch): jobs `release` (prerelease `pipeline-inputs-v1`,
  `--latest=false`), `copy` (matrix; `tools/pinned_inputs.py pack`: tar parts of at most 1,900 MiB), `pins`
  (`pins.json`), `verify` (a fresh machine fetches every input back and compares the trees).
- `tools/pinned_inputs.py fetch ARTIFACT RUN DEST [--optional] [--verify-tree]`: each part downloaded (3 tries),
  bytes and SHA-256 checked, streamed into `tarfile`, regular files only. `armport/ci-inputs/request.json`,
  `armport/ci-inputs/pins.json`; `armport/tests/test_pinned_inputs.py` (14).
- Run 50937131706: 10 inputs, 11 parts, 6,892,144,640 tar bytes; verify "PASS: every input came back from the
  release as its artifact (10 inputs, 6891918249 bytes)"; `releases/latest` unchanged.
- 20 steps in `armport-build.yml`, `armport-app-runtime.yml`, `armport-thor-apk.yml`,
  `armport-external-maps-dbserver.yml`, `armport-zone-beacons.yml`: 13 fixed-run downloads became `fetch`; 7
  input-driven ones (`EXTERNAL_MAPS_RUN_ID`, `NAVIGATION_MAPS_RUN_ID`, `RESOURCE_RUN_ID`) got a preceding
  `--optional` fetch (`fetched=true|false`) and keep `actions/download-artifact` for a run that is not pinned
  (seen: `{"artifact": "armport-external-maps-dbserver", "pinned": false, "run_id": 50944397153}`).
- Seen in the chains: the build's `assets` job took both inputs from the release (532 MB in 17 s, 3.87 GB in
  115 s); every runtime run took `coh-client-interaction-apk` from it.
- Its push without `[skip ci]` started three legacy `pull_request` workflows on PR #11; cancelled.

**The review's measurements** (export `1dbe701e-...204632.zip`, in the world at 60 FPS, % of one core): client
156-166 (main 44.6, render worker 31.0, Mesa `gl0` 32.0 + `gdrv0` 32.9, WSI 5.6, audio ~9.5), Xtigervnc 26.5
mean / 31.7 median, wineserver 23.2 (sys 19.3), DbServer 19.6 (sys 13.7, steady), zone servers 7.9 and 13.6
(29.5 ticks/s also when empty). RFB: 1,025 rectangles a frame on average, 2,078 at most (TigerVNC's comparing
update tracker; the app sends no compress level). Start-up 147-158 s on normal days (Dec 3-18): GPU check
29.5-36 s of it.

**Two review claims were misread, and both were found only by going back to the client's own lines.**
- "The zone finishes just as the login does": the first zone server is ready 38-45 s after its launch
  (`ready_before_the_game_asked`); the 73-108 s `ready_seconds` are stamped when the game asks. Earlier zone
  preparation dropped.
- "Atlas Park took 25 s to load beside a client drawing 60 frames (12-15 s alone)": that wait was the hero switch
  at the character list. `armport_stdio.txt` there: `ARMPORT_FRAME_RATE_V1 fps=10.03 ... maxfps=60 menu=10` until
  `map.start`. The waits in the world that day (`xfer.wait` to `xfer.address`): 2.2 s (base) and 0.5 s (back).
  A 10 FPS hold during zone waits was built on it and is **off on the device** (`trip_fps_cap()` is None unless
  `COH_TRIP_FPS_CAP` names a cap; only CI does). Not measured: a cold wait in the world beside a 60 FPS client.
- "It drew 60 frames a second in the background" was read from the code (the game's window is always in front
  for the game, so its own inactive cap never applies), not measured.

**Changes.**
- **One writer for the client's cap file** (`character_zoning_scheduler.FrameCap`, record format 2). Client patch
  0121: the file is read once a second in `engine_update` only (not during `doMapXfer` or a first connect), a
  value is applied once and no changed value is followed while one is applied. So: the lowest cap any reason
  asks for; a different value only after the client has let go of the one before, which is known from either of
  two things it prints: its cap lines (`ARMPORT_FPS_CAP_V1 event=applied|restored|kept_user_change`, found
  anywhere in a line) or its frame-rate line (`ARMPORT_FRAME_RATE_V1 ... maxfps=N`, every 5 s of frames) naming
  another cap than the one taken away. A frame-rate line with the file's own number stands in for a missed
  "applied"; one with a lower cap written before, while the file names a higher one, has the file taken away
  once more (`lower_cap_let_go`). Only lines printed after the look that followed the file's last change count.
  The same value may be written again at once; a file removed by a new client start is written again; a cap at
  or above the client's own is never written. `record['recent']`: the last 24 steps with seconds.
- **Reasons** (`character_zoning.tick_frame_cap`, from `ready_line_peek`, so only between the announced login
  and the announced save): `choice` (`COH_FRAME_CAP=40`, the app's "Hold 40 FPS in the world"; 120 Hz / 40 = 3
  refreshes a frame); `background` 10 FPS while `state/app-visibility.json` says the app is not on screen;
  `station` as before; `trip` only where a cap is named (CI). 10 is the game's own menu rate.
- **App**: `ClientRuntime.noteAppVisibility` (called by `ClientService` beside `setUiVisible`; a writer thread
  per change, only the newest answer writes); `ClientFrameRate` (own class: `Surface.setFrameRate(rate,
  FIXED_SOURCE)` on Android 11+, at `surfaceCreated` and at each session; `ClientSurface` is untouched, its Java
  harness tests compile it against stubs); options and report fields below.
- **Display**: `presentation_diagnostic.start_wine` starts Xtigervnc with `-CompareFB 0` unless
  `COH_DISPLAY_COMPARE=1`; report `display_frame_comparison`.
- **DbServer idle wait** (commit `fc3fd2fca`, on-demand zone layer): `msgScan()` calls
  `NMMonitor(cohDbIdleWaitMs(sqlFifoWorstQueueDepth(), GetTickCount()))`; `COH_WINE_DB_IDLE_WAIT_MS` 2..50
  (the guest gives 15 with `COH_SERVER_IDLE_REST=1` and a layer whose `idle_wait_contract` names it); 1 ms
  while SQL is in flight and 200 ms after, 1 ms for 50 ms after an early network wake; ack line read at
  `server_ready` and again from the half-second look (`tick_dbserver_acknowledgement`, at most 20 looks).
  `PATCHED_FILES` now four (`dbinit.c` added); `sql_fifo.c` and the merger unchanged (pinned by the level-up
  layer). `EXTERNAL_MAPS_BUILD_INPUT_SHA256 = d7a8c491…4bf8`. Run 50944397153: DbServer.exe sha256
  `f08d6a03…f370`, 1,672,704 bytes.
- **Remembered GPU check** (`client_gpu_profile`): `gpu-check-pass.json` in the guest root; identity = runtime
  lock, driver archive and manifest, `os.uname()`, FEX rootfs, game program, Wine command hashes, driver
  environment, Vulkan device and driver versions; read once (removed), 30 days at most; written by
  `remember_pass` after `client_startup_observed` only when the game's own `graphics_observation.renderer`
  equals the probe's `gl_renderer` (both "zink (Turnip Adreno (TM) 740)" in the 12-20 report). State
  `selected_after_remembered_probes`, `wine_gl_probe.remembered`, `pass_memory`; the app's
  `gpuProfileReportMatches` accepts it only marked and with the option on. The native Vulkan probe runs every
  launch.
- **Kept compiled bins** (`single_player_content.keep_compiled_bins` / `seed_kept_bins`, folder
  `single-player-bins-<key>` in the guest root): identity = content, imported game data contract, zone server
  program (`map_contract.producer.mapserver_sha256`). Seeded right after a first pass dropped the stale ones
  (`drop_single_player_stale_bins`); kept by `character_zoning.tick_compiled_bins` 20 s after any zone of a
  tree is ready: the Thor's reports hold no `map_startup_observation` rows for zones started on the game's
  request (12-20: none), which is where the first version hooked it. Known limit: both use the tree marker's
  `dropped` list; a tree whose first pass dropped nothing (CI: 2 bins checked, none dropped) keeps nothing.
- **CPU by program** (`scheduler.program_cpu`, `program_cpu_sample`): every 30 s with the memory trace, 240
  samples then `latest`; labels client, zone_server, dbserver, wine_server, display, postgres, proot,
  supervisor, wine_other, app, other (PRoot is named before the app: it is started from the app's library
  folder). An oversized report drops it with the other optional sections.
- **`diagnostic.WineProcessOwner`**: `ProcessLookupError` beside `FileNotFoundError` at every /proc read (a
  process ending between open and read ended the scan: "Cannot verify Wine descendant ownership").
- **Options**: Recommended + `gpuCheckMemory`, `serverIdleRest` (21); Optional + `frameCap40` (2); Test +
  `displayCompare` (5). `COH_FRAME_CAP`, `COH_DISPLAY_COMPARE`, `COH_GPU_CHECK_MEMORY`, `COH_SERVER_IDLE_REST`.
- Release notes: the line "after 14.0.3 (119 after 118)" had been wrong since 14.0.4; corrected. Their last
  paragraph still says "supergroup bases are not served" (stale; not touched here).

**CI.** Four chains before the released one; they are the record of three mistakes of mine.
- `945a565a3`: build 50954884844, sw 50968713687, mps 50975741836, rt 50980556308, prim 50985996342 passed;
  **APK 50991005109 failed** (`java_sources`: "Donor 24-source set plus ClientAudio and overlay/controller
  sources differs": `ClientFrameRate.java` was not in `ADDED_JAVA_SOURCES`). Nothing was published. `78edea434`,
  with a test on the real tree.
- `78edea434`: **build 50994774801 failed** after 2 min: that test called `java_sources`, which reads helper
  sources the `libraries` job's sparse checkout does not hold. `a3db06b4f`; `sparseguards.sh` reproduces that
  job's checkout.
- `a3db06b4f`: build 50996283782, sw 51012103939, mps 51020266495 passed, and I stopped the chain: in sw's reopen
  no "restored" had been read for 788 looks after the wait at Enter Game, so the player's own cap was never
  written again. `bd047876f`: the second witness, the prefix found anywhere in a line, `recent`, the notice
  "client frame caps". Build 51030460941 at `bd047876f` was cancelled for `f81df35ef` (the zone-wait hold off).
- **`f81df35ef`, released.** Build 51035031363; sw 51052664146 (2,396.6 s); rt 51062113805 (1,671.5 s); dry APK
  51069388307; mps 51070042132 **failed**, rerun 51075259887 passed (1,644.3 s; mission 915 ready 2.05 s, hero
  back in the zone 8.1 s after its server left); prim 51082929911 (1,311.8 s; attributes `56412/56412`, 65
  auth bits); APK 51089744141: release `coh-atlas-gameplay-v14.0.18`, 94,192,216 bytes, sha256
  `39af49afa9a532c2429387dba9fd2b66d324af5c7193c31cf14a578ed9601103`.
- The failed mps (creation session, before any mission or controller step): "Character logout delivery does
  not match this ready client or its save window"; the script typed `/quittologin` at 479.7 s, the client drew
  2.26 fps (`cpu_user_ms` 11,370-11,420 per 5 s, `worker_sleeps=0`), `client_logout_keys` kept 0 aborted 0, no
  Atlas logout line, the zone server's console still at `Reading Car_Compact.txt` / `Car_Lux2.txt` when the
  session ended. The signature of 48170235092, 49429946626 and 49825084631; `link_seconds` 80.2 against 80.6 in
  the passing rerun, so link time does not separate them here. The cap record of the failed session and of the
  rerun agree to 0.2 s (written 9 at 0.0, applied 1.1, removed 244.7/244.9, written 9 at 254.5/254.6). Cause
  still not shown.
- Read in the notices "power" and "client frame caps" (`armport/app/interactive_host.py`; CI's stock-travel
  sessions set `COH_SERVER_IDLE_REST=1`, `COH_FRAME_CAP=9`, `COH_TRIP_FPS_CAP=8`; its client's own cap is 10):
  - idle wait `requested true, supported_by_the_dbserver true, milliseconds 15, acknowledged true` in both
    sessions of sw, mps and prim (rt does not ask: its DbServer is the base one);
  - `display_frame_comparison.server_argument "-CompareFB 0"` in all eight sessions; CI's observer reads the
    picture over the same RFB connection the app uses;
  - sw reopen `recent`: written 9 at 0.0, applied 1.1, removed 63.0, restored 63.5, written 8 at 63.5, applied
    64.6, removed 86.6, restored 97.3, written 9 at 97.3, applied 100.0; the client's own lines: 5, the fourth
    glued to unfinished output (`[36281, 'event=restored cap=8 saved=10 maxfps=10', True]`), which is the line
    the `startswith` reader of the third chain never saw; `maxfps` runs 10, 9, 10, 8, 9. mps and prim reopen:
    the same five lines. Creation sessions: written 2, removed 1, applied 1, restored 0 (the removal falls into
    the first zone load, where the client does not poll, and the same value is written again);
  - `program_cpu.percent_of_one_core` (reopen): client 229-250 (software drawing), zone_server 5.4-6.2,
    dbserver 2.1-2.4, wine_server 2.7-3.3, display 0.6-0.7, proot 5.5-7.0, supervisor 9.3-9.5;
  - prim: `compiled_bins_kept {"1": {"status": "nothing_compiled_to_keep", "folder":
    "single-player-bins-cc5370fd2f4cd48401299355"}}` (first pass `seeded_bins_only`, dropped `[]`).
- The released APK: `verify_release.py`: 14.0.18 in the manifest, 54 runtime scripts equal to `f81df35ef`;
  `classes.dex` holds `ClientFrameRate`, the four option labels and the four environment names;
  `assets/runtime/startup-dbserver.exe` 1,672,704 bytes, sha256 `f08d6a03…f370` (run 50944397153).
- Local at `f81df35ef`: armport/tests 822, tools/android 210, interactive at its baseline (101 failed, 71
  errors, none new), `test_power_and_startup.py` 77, javac 243 classes, sparse guards 0 failed.
- Not exercised anywhere but in desktop tests: 40 FPS, the background hold, `Surface.setFrameRate`, the
  remembered GPU check, the seeding and keeping of compiled bins. No power or temperature figure exists.

**Found on release day: the signing keystore was an expiring artifact too; now a release file** (commits
`77cd519cf`, `a9eed42b0`, `67940b82f` and the one after it). Every APK is signed with
`coh-client-interactive.jks` of the artifact `coh-client-interactive-signing`; the builder refuses any other
certificate (`SIGNER` `92955353…c282`, "the installed app lineage"). Its one copy (bootstrap run 36731428735 of
2026-09-30, `android-client-signing.yml`, artifact 11105441661) was to be deleted on 2026-12-29T14:44:45Z. After
that no build could have installed over the app on the Thor, and an uninstall deletes the saved heroes. The
review of 2026-12-21 listed ten expiring inputs and missed this one.
- It is a development identity (`production_signer: false`) whose keystore password stands in the public
  workflow (`COH_INTERACTIVE_KEYSTORE_PASSWORD`), in an artifact any signed-in GitHub user could download. A
  release file is public for good all the same, so the copy waited for the owner.
- The identity in `armport/ci-inputs/request.json` `signing` and `pinned_inputs.py signing-check DIR`: exactly
  `certificate.der` (1,074 bytes), `coh-client-interactive.jks` (3,560) and `signing-identity.json` (631), tree
  digest `02e0f9b2…eec0`, computed from the sizes and SHA-256 the bootstrap run printed (its job log; the receipt
  file is that print), and the certificate the builder requires. Nothing of the files is printed but sizes and
  digests.
- First, without the owner's word (`77cd519cf`, run 51098275216): the same three files uploaded again as an
  artifact (17562418977, until 2027-03-22T15:38:19Z); `signing-check` passed on the bootstrap copy, so the
  digest worked out from the log was exact.
- **Owner, 2026-12-22 10:10 CST: "Yes please copy the apps signing keystore into the pipeline inputs release
  so it can no longer expire".**
- `67940b82f`, **run 51110079450**: the keystore is a requested input like the others
  (`coh-client-interactive-signing`, 36731428735). The copy job ran `signing-check` on the downloaded artifact
  before packing or uploading anything; release file 922669488 `coh-client-interactive-signing-36731428735.tar.000`,
  20,480 bytes, sha256 `34357538…4b82`; `pins.json` 12 inputs, the 11 earlier entries unchanged; the verify job
  fetched it back on a fresh machine (`tree_verified`) and `signing-check` passed there as well;
  `releases/latest` is still 14.0.18. The renewal jobs (`signing`, `signing-verify`) and `signing-source` are
  removed.
- Checked here on the release file: the part's sha256 is the pin's; the three files pass `signing_check`;
  `keytool -list` opens the keystore with the workflow's password (PKCS12, one `PrivateKeyEntry`
  `coh-client-interactive`) and its certificate SHA-256 is `SIGNER`; by `openssl` the private key belongs to
  `certificate.der` (subject `O = Russianranger, CN = COH Client Interaction Development`, valid until
  2036-09-27).
- `armport-thor-apk.yml` now takes it with `pinned_inputs.py fetch coh-client-interactive-signing 36731428735
  "$RUNNER_TEMP/coh-retained-signing"` and `signing-check` on that folder; `SIGNER_RUN_ID`, the artifact
  download and the days-left step of `77cd519cf` are gone. That step's two commands were run here as written
  (exit 0, the three files, nothing left beside the folder), and the verify job ran the same two on GitHub.
  **Inside that workflow they have not run yet**: the next chain's dry APK stage is the first.
- **No renewal is needed any more.** Artifact 17562418977 of run 51098275216 lapses on 2027-03-22 and nothing
  depends on it.
- The 47 legacy `android-*.yml` workflows that sign an APK still name run 36731428735 and stop working on
  2026-12-29. None is part of the pipeline.

**Pinned inputs, later runs** (`77cd519cf`). The copy job had a fixed matrix of all ten inputs, so every run
downloaded every artifact again; with the first three deleted on 2026-12-27 no later run could have added an
input. Now `pinned_inputs.py plan` names the requested inputs `pins.json` does not hold (dispatch input
`copy_all` for all of them), the matrix is `fromJSON` of it, `pins --keep` keeps the other pins after checking
each release file by id and size, and `verify` fetches back what the run copied (`verify_all` for all, about
7 GB). Run 51098275216: plan `copy 1, kept 10`; `armport-external-maps-dbserver` of run 50944397153 (3 files,
1,749,077 bytes) as `…-50944397153.tar.000`, release file 922422023, sha256 `05c37b54…550e`; "PASS: 1 of 11
pinned inputs fetched back from the release as their artifacts"; the ten kept entries of the new `pins.json`
equal the old ones; `releases/latest` is still 14.0.18. Checked here as well: the part's `DbServer.exe` is
the released APK's `startup-dbserver.exe` (sha256 `f08d6a03…f370`). `armport/tests/test_pinned_inputs.py` 28.
- A new input: one line in `request.json`; `gh api -X POST repos/$R/actions/workflows/armport-pinned-inputs.yml/dispatches
  -f ref=x86/perf-round3`; the `pins.json` of the release committed. Runs 51098275216 and 51110079450 did that.
- `test_no_live_workflow_still_downloads_a_pinned_artifact_by_its_run` now lets a requested input wait for its
  copy run and requires every literal `pinned_inputs.py fetch` of the five live workflows to be pinned.

**Not done.** Empty zone servers tick 30 times a second (a MapServer patch and its contracts); the app's frame
copy (`pixels.clone()`, `Bitmap.setPixels`); frames over shared memory; Wine waits without its server; a hold
during a zone wait in the world (measure a cold wait first: `program_cpu` and the zone's `ready_seconds` are
now in every export); kept bins by the bins' dependency lists instead of the marker's `dropped` list; the
auction house (held by the owner; the review's design: a local market inside the DbServer, a price table per
item, state in one small file).

**Tools made this cycle** (scratch, not in the repo): `tools/sparseguards.sh [tree]` runs the `libraries` job's
20 Python guard commands in `/tmp/sparse-check`, a git worktree with that job's sparse-checkout patterns (run
it before every push); `chain18e.sh run|resume|publish` (state file, stops before publishing);
`tools/find_cap_lines.py` (cap lines in the owner's uploaded exports); `tools/show_notice.py`;
`tools/read_power.py` (the "power" and "client frame caps" notices of a job log); `tools/apk_strings.py`. Never edit a
chain script while an instance runs: bash reads it by offset (done once here, restored byte for byte in time).

**Thor, 2026-12-22, 14.0.18** (exports `coh-atlas-gameplay-20261222-233921.zip`, the runtime setup, and `-233941.zip`, one
session of 39 min: 23:00:11 to 23:39:10 UTC; options off recommended: `frame-cap-40, mission-maps, unlock-all, primalist,
supergroup-bases`; heroes Ralakar in Mercy Island, then hero 2 in Atlas Park for 26 min, then Trallen in Nova Praetoria;
owner: "performance has improved in terms of temperature").
- **Frame cap**: `frame_cap` written 1, client_applied 1, reasons `{choice: 1}`, `recent [[0.0, written, 40], [0.5, applied,
  40]]`; the client's line `ARMPORT_FPS_CAP_V1 event=applied cap=40 saved=60 maxfps=40`; 406 frame-rate lines at
  `maxfps=40`: median 40.7, p10 40.5, p90 40.7 (the lines under 36 are the character list at 10 FPS and zone loads).
- **CPU by program** (`program_cpu`, 69 samples; % of one core, Atlas Park, 40 windows): client 131.6 (12-20 at 60 FPS:
  156-166), display 11.9 (26.5), wine_server 9.2 (23.2), dbserver 7.5 (19.6), zone_server 12.8 for two (7.9 + 13.6),
  proot 23.5, supervisor 17.8, wine_other 4.4, other 2.5; total 221. The five programs measured on 12-20: 173 against
  247-257. Mercy Island (5 windows): client 150, total 249.
- **Supervisor and PRoot rhythm**: three windows at supervisor 21 / PRoot 27, one at 6 / 11, period about 126 s. Cause,
  from the report itself: `spare_zone.graphs_ahead_cost = {checks 42, installs 40, stopped 2, elapsed_seconds 492.73,
  cpu_seconds 231.251}`: the navigation graphs checked ahead for the spare (0.13.79), one zone about every 42 s, 12-14 s
  elapsed and about 5.5 s of supervisor CPU each (`installed_verified_graph`; the zone tree was new after the update).
  Earlier sessions: 12-18 04:39 4 reused; 12-18 12:40 7 reused and 11 installed; 12-20 3 installed (42.6 s CPU). Both
  trips found their graph ready (`assignment_graph_seconds 0.0`). Not the wait sampler (a burst falls in every window)
  nor the tick probe. `client_observer_metrics.console_and_native_readiness`: 380 calls, 516.5 s, max 14.1 s.
- **Temperature**: the exports hold the battery's only (`battery_temperature_is_cpu_temperature false`): 24 °C to 27 °C
  over 39 min (25 at 14 min); thermal status 0 throughout; `thermal_headroom_10s` null. 12-20 (14.0.16, 60 FPS): 25 to
  29 °C in 15 min.
- **Start**: stages to `actual_client_interaction` 141.3 s (app: `interaction_ready` 145.7 s); GPU profile
  `selected_after_probes`, `pass_memory {used false, reason none_remembered, recorded true}`. Atlas Park (the last
  hero's zone) started early: launched +72.3 s, ready 73.9 s later. Ralakar chosen at about +253 s: Mercy Island
  requested, ready 39.9 s later, hero in the world at +307.9 s (`first_connected_seconds_after_guest_start` 303.6).
- **Hero switches**: to Atlas Park through the spare (warm in 35.1 s, loaded 189 s before the request): ready 13.7 s,
  arrival 27.1 s after the request. To Nova Praetoria through the second spare (loaded 1,500 s before): ready 23.4 s,
  arrival 72.1 s; the client connected 47.2 s after it began to connect.
- **Memory**: MemAvailable 4,455 MiB at least (Mercy Island), 5,810 at the end; SwapFree 2,135 MiB at least of 4,095;
  `memory_pressure` null in all 220 samples; client RSS 3,233 MiB at most, two zone servers 3,212.
- **Other records**: `dbserver_idle_wait.acknowledged true`; `display_frame_comparison.compare_frames false`;
  `compiled_bins_kept` status kept, `classes.bin` and `powers.bin`, 63,314,408 bytes.
- **End**: `session_outcome game_quit_saved_rows_verified` (client exit 0, hero rows read back at login count 5); the
  report's status is "failed" by design. `observation_failures ["Cache inventory: Linked private cache directory
  refused"]`, as in the 12-20 export.
- **Not exercised**: the off-screen hold (the app's lifecycle shows it in front throughout), a remembered GPU check (one
  start), 60 FPS on 14.0.18.

## 14.0.17 (132): the zone left for a base gives way under critical memory pressure; kept zone data not rebuilt at 2 GiB; sampling at the moments that matter

**Thor, 14.0.16.** (The container was replaced on 2026-12-20: scratch exports before that date are gone; the
owner's uploads remain under `/mnt/user-data/uploads`. See "Environment" below.)
- 2026-12-19 02:31-02:37 UTC (uploads `...023826/36/42/47`): Play started (`oversized-guest-output.json`:
  2,289,931 bytes set aside). Ralakar connected in Mercy Island (71) 02:36:16; trim level 15 at 02:36:36 (5,718
  MiB by Android; 145,049 pages of direct reclaim scan and 505 allocation stalls in that 5 s window); Enter base
  02:37:06; arrived 915 02:37:43.87; **Android killed the app 02:37:48.94, `LOW_MEMORY`, importance 100.** Client
  RSS peak 3,280 MiB at 02:36:52 (2.2-2.3 GB on 14.0.15), Mercy 1,842, base 203->1,145 in 30 s; no spare;
  `memory_pressure_response` critical x2 with `spare_released: null`. Review by Astra
  (`0bca12c9-...md`): my "delay after login" would not have applied (50 s connected); `tick_zone_cleanup` never
  retires a zone during a base/mission visit; the 60 s hold expired 6.9 s before the arrival.
- 2026-12-20 20:31-20:46 (upload `1dbe701e-...204632.zip`; owner: CPU 67-72 C, worst in Mercy Island; RAM 9.7 GB
  by Wayfinder): Ralakar 71 -> base (7.1 s, warm spare) -> 71 -> switch to Prima in Atlas (41.5 s) -> Quit. Not
  killed. **`atlas_tree.route = zones`, graph `installed_verified_graph` (5,637 inputs, 494 MB, 34.8 s, ahead),
  beacons loaded: first real-data run of Atlas on the shared tree.** `hero_switch_verified` accepted by the app
  (no `zoning_event_rejected`), `connected_identity_history` 1->2, `session_outcome`
  `game_quit_saved_rows_verified`, report 741 KB (no `report_bound`). One level-15 trim at base entry (5,102 MiB;
  88,483 direct-scan pages, 331 stalls in one window). No Save/Finish on the Thor yet since 14.0.16.
- **CPU** (client's own `ARMPORT_WORKER_V1`, user+kernel per 5 s): median 169% of one core; Mercy Island 180-213%;
  Atlas 165-172%. 14.0.15 session of 12-18: median 156%, zones 140-177%, same client binary. Idle beside it:
  dbserver ~20%, wineserver 21-27%, occupied mapserver 6-9%. Battery 25.0->29.0 C, `thermal_status` 0; the app
  recorded no CPU temperature. `server_metrics` samples the client rarely (budget).
- **Kept zone data** (`zone_tree_preparation.server_data_cache`, read from 30 uploads 11-24..12-20):
  `private_bytes` 0.8 GB after a rebuild, up to 1.9 GB; `reuse_refused: Private Atlas cache byte bound exceeded`
  and `cold_server_data_mirror` 61-68 s on 12-07, 12-15, 12-19, 12-20 (reused, 7-12 s, otherwise). The closes of
  12-15 and 12-19 were rebuild sessions. Play->world 286 / 290 s in the two 14.0.16 sessions.

**Changes** (guest only; Java and both game binaries are 14.0.16's).
- `character_zoning.tick_pressure_handoff` (+ `arm_pressure_handoff`, `_pressure_handoff_row`,
  `PRESSURE_HANDOFF_*`): armed by `memory_pressure_state` whenever it answers "critical"; 180 s; bound to
  `CHARACTER_ID`. In a base (`base_map`), settled (ready, connected, no `pending`, no `stock_starts`, no logout
  file), exactly one other ready static zone, `keep_previous_zone` off, and one `-getstatus` answer with
  connected, not `InMapXfer`, `map_id` == base, `static_map_id` == that zone: `_evict_map(source,
  'memory_pressure_handoff')`. Up to 4 questions per arrival, 5 s apart. Called from `tick_spare` (after
  `memory_pressure_state`) and at the end of `_stock_arrival`. Rows in `stock_travel.pressure_handoff`, event
  `pressure_handoff`. `COH_PRESSURE_HANDOFF=0` turns it off. Missions excluded.
- `character_server_data_cache`: `PRIVATE_BYTES_LIMIT` 2 -> 12 GiB, `PRIVATE_ENTRY_LIMIT` 16384 -> 65536;
  a refusal records `private_bytes_at_refusal`. `local_character_server`: event `zone_tree_prepared`.
- `memory_mark(reason)` (warning, `zone_request_N`, `zone_ready_N`, `arrival_N`, `zone_stop_N`): a sample now and a
  20 s window at ~1 s through `ready_line_peek`'s half-second hook (2 s when a sample took > 200 ms); window
  lines are short (`MEMORY_WINDOW_LINE_KEYS`). `scheduler.process_detail` -> `largest_detail` [pid, anon, file,
  shmem, swap MiB, CPU ticks, threads]; `scheduler.cpu_temperatures` -> `temperatures` on full samples (None when
  hidden); `sample_ms`. `tick_client_markers`: new lines of `armport_stdio.txt` starting with
  `CLIENT_MARKER_PREFIXES` as event `client_markers`.
- Tests: `tools/android/interactive/test_pressure_handoff.py` (in `armport-build.yml`), `test_several_heroes.py`.

**CI at `98d2fac67`, all first try:** build 50747815825, switches 50761429971, mission/controller 50769073324,
runtime 50775122360, APK 50781221979 (94,171,736 bytes, sha256 `3068a2af…e555`; 54 guest files equal, signer
unchanged, the new tests pass on the packaged scripts). CI job logs do not carry guest events, and artifacts
cannot be downloaded from this environment, so the new lines were not seen in CI. **Never run on a device or real
data:** the handoff, the return from a base after it, the 12 GiB bound, any sensor reading.

**Not done.** Heat (client frame pacing / worker spin, patch 0116; idle dbserver + wineserver); the client's
extra 1 GB after a fresh login (now measurable: `largest_detail`); missions in the handoff; Talos scene-stall
markers; a device trace; separate save/cleanup/export outcome rows; base prices.

**Environment (rebuilt 2026-12-21).** Repo clone `/home/claude/coh-android` (remote `origin`); server baseline =
`git worktree` of `c86a57962` at `/home/claude/scratch/server-baseline`; `scratch/tools/javacheck.sh` (javac
against `android-33/android.jar` from github.com/Sable/android-platforms; 241 classes);
`scratch/tools/allsuites.sh` (armport/tests, tools/android, tools/android/interactive compared with
`interactive-baseline.txt`: 101 failures and 71 errors there are old packaging/contract tests);
`scratch/chain17.sh` + `waitrun.sh` (inputs recovered from 14.0.16's job logs: EXT 41883310382, NAV 46808367434;
sw = stock_travel, early_zone, single_player_probe=switch, proot_ioctl_filter; mps = + spare_zone,
mission_probe=NAV, single_player_probe=controller; rt = common only; APK = server_metrics, server_option,
external_maps, navigation_maps, proot_ioctl, publish_release); `scratch/tools/verify_release.py`. Lost and not
rebuilt: the client patch tree `pw99` (re-create with `patchwork.py` before any client patch), `shadowcheck.py`,
`regen_host_checks.py`.

## 14.0.16 (131): Play starts again after an oversized report, save after a hero switch, Atlas Park's route decided after the layout

**Thor, 14.0.15 (owner, 2026-12-18; exports in `/home/claude/scratch/exp1415/a..g`: a setup, b session 1
12:16-12:39 UTC, c the failure carrier of session 2 12:40-13:32, e/f/g three Plays that failed in 3-4 s).**
Review by Astra (`cf329c98-CoH-14.0.15-Thor-Review-for-Claude.md`), checked against the code; it corrected me twice.
- c: Prima -> base -> Atlas; switches to Trallen (36) and Ralakar (71); base; Save character / log out 13:30:46.
  13:32:02 `Saved character differs from the observed graphical connection`:
  `character_creation_diagnostic.connected_identity` was set at the first connection only. Ralakar's rows had been
  read (login count 45 after 44, map 71) a second before. The app: `zoning_event_rejected` x4 (events 3-6), the
  kept connection "Ralakar, ID 1, map 71" with `baseline_character_id` 2 and map name Atlas Park (refused by
  `characterReopenConnectedEvent`). CI never saw it: its switch probe switches back to the first hero before it saves.
- 13:32:07 `Cannot persist character report: Client report exceeded bound` (2 MiB). The exception handler wrote
  the whole document anyway; `ClientReports.preservePrevious` -> `guestSources` -> `regular(latest-report.json,
  MAX_JSON_BYTES)` then refused it at every Play (`Unsafe or oversized diagnostic file`), before retirement, so
  nothing ever removed it. b's report was 1,525,927 bytes after 23 minutes (`processes` 649 KB, of which
  `sql-fixture` 462 KB in 102 entries; `character_zoning` 218 KB).
- **Atlas shared route never tried, and not by design (my first reading was wrong):** `initial_map_preparation` ->
  `zone_tree_for(saved)` -> `shared_route_possible(1)` runs before `local_character_server` sets
  `atlas_preparation_deferred`; the `False` (`atlas_is_this_sessions_own_tree`) was cached for the session.
- b, client clock (Astra): 1->915 44.4 s, 915->1 12.1, 1->Talos 89.9 (35.2 s between `scene.requested` and
  `groups.begin`, cause unknown), Talos->Steel 18.7, Steel->KR 21.7, KR->1 53.9. (I had called Talos "Skyway" and
  quoted guest-clock times.) `loaded_seconds_before_request` 21.7 was measured after 20.6 s of graph work: the
  spare was 1.1 s old. Checks ahead: 18, 191 s elapsed, 11 installs, 2 zones visited.
- No Android close; MemAvailable min 5,333 / 5,215 MiB; Quit read-back verified (count 17); `ui_` and
  `guest_signal` rows present; `held_input_released` 75 of 133 lifecycle rows.

**Changes.**
- `ClientReports.setAsideOversized(state)` (in `preservePrevious` and `writeGuestOutputs`): an ordinary,
  single-link guest output over its limit is renamed in place to `oversized-NAME`; `oversized-guest-output.json`
  (`SET_ASIDE_RECORD`, in `GUEST_FILES` and in `retirePreviousGuestOutput`) is written BEFORE the move. Links,
  directories, hard links, an unsafe thing in the slot: refused as before. The set-aside file stays on the device
  (one slot per name) and is not exported.
- `diagnostic.report_document(report, secrets)`: the one source of `latest-report.json`'s text (six writers:
  `client_startup_diagnostic.persist_report` and its fallback, `client_interactive_diagnostic`,
  `client_login_diagnostic`, `character_creation_diagnostic`, `local_character_server` startup observation).
  Always: successful `sql-fixture` output to its last 256 chars + length + sha256. Over `REPORT_TARGET_BYTES`
  (2 MiB - 64 KiB), in order: output tails 2,048; `REPORT_OPTIONAL_SECTIONS` replaced by their size; outputs
  emptied; `REPORT_MINIMAL_KEYS` + one row per child. Steps in `report_bound`.
- Hero switch: `character_zoning` emits `hero_switch_verified` (character, baseline, map, from, same_map,
  created_in_session, switches, entry_utc_ms) BEFORE `_stock_arrival`, sets `verified_hero_id`;
  `character_creation_diagnostic.observe_console` adopts it (same auth, report names that hero,
  `identity_verified`) -> `connected_identity_history`. App: `ClientAcceptance.switchedConnection` +
  `ClientRuntime` handler: `connectionHistory`, connection rebuilt with the guest's baseline,
  `zoning.character`, `sessionBudget.character`, fresh connected views. `hero_switched` is now a record only.
  CI host (`character_reopen_host_smoke.ReopenEvents`) requires the verified event first.
- `shared_route_possible(1)`: returns False and keeps nothing until `atlas_layout_decided` (set in both branches
  of `local_character_server` after the layout decision).
- `note_quit_outcome` -> `session_outcome` + event `character_session_outcome` (`outcome=`, not `kind=`); app
  title "Game quit, save read back". `memory_pressure_response`: `kind=` -> `response=` (it was a TypeError,
  caught, since 14.0.11: the event was never written). `recordLifecycle` coalesces `held_input_released`.
- Measurement only: `note_save_wait` -> `save_wait` (pending condition per poll after a logout);
  `_graphs_ahead_cost` -> `graphs_ahead_cost` (elapsed + process CPU); spare `loaded_seconds_before_request`
  measured when the request reaches it, plus `loaded_seconds_at_assignment`, `assignment_graph_seconds`.
- CI: `armport-build.yml` checks out `android/recovery/src`, `android/zoning/src`; steps for
  `test_report_bound.py`, `test_atlas_beacon_package.py`, `test_hero_switch.py`, `test_character_guest.py`.
  New tests: `tools/android/test_report_bound.py`, `tools/android/interactive/test_hero_switch_java.py`
  (the Thor's events 0-6 through real `ClientZoning`/`ClientAcceptance`), `setAside*` cases in
  `test_client_report_recovery_java.py`, `Thor14015` in `armport/tests/test_new_hero_in_session.py`
  (includes an AST guard: no `.event(..., kind=...)`).

**CI at `4c9beaa54`, all first try:** build 50321395618 (50318770681 before it failed in the unit-test step: the
sparse checkout lacked `android/recovery`), switches 50339819527 (the real guest emitted `hero_switch_verified`
before `hero_switched`; both heroes on map 1, so no arrival followed a switch; it switches back before saving),
mission/controller 50348242832, runtime 50354995684, APK 50361029409 (94,163,544 bytes, sha256 `c7208faa…27a0`;
54 guest files equal, signer unchanged, packaged Kings Row installer tests 17 pass, packaged `report_document`
12 MB -> 0.9 MB with 700 child rows). **Never run on a device or real data:** the set-aside on the Thor's actual
file, a save after a switch that is not switched back, an arrival after a switch, Atlas on the shared tree.
Local: armport 800, tools/android 210, javac 245 classes.

**Not done.** Client/server markers for the Talos scene stall (C; this build changes neither binary); separate
save/cleanup/export outcome rows; exporting the set-aside file; faster poll after a logout (measured first);
a shorter checks-ahead list (measured first); neutral spare at login; KR->Atlas proof reuse; base prices.
Next Thor export: `oversized-guest-output.json`, `atlas_tree`, `atlas_beacons`, `hero_switch_verified`, the app's
zone events after a switch, `character_saved`, `save_wait`, `report_bound`, `graphs_ahead_cost`.

## 14.0.15 (130): Atlas Park on the shared zone tree, a record for the next Android kill, two review gaps

**Thor, 14.0.14 (owner, 2026-12-17/18; exports in `/home/claude/scratch/exp1414/a..d`: a setup, b session 1
04:24-04:39 UTC, c the recovered interrupted session 2 04:40-04:42, d its guest snapshot).** Base saved and pinch
zoom works (owner; three `Base:Save` lines, the last after `Base:Room:Buy`). `client_quit_save` `rows_verified` true.
- b: Kings Row login on the shared route (graph reused 11.5 s, route 21.2 s; early zone ready 102.3 s, no faster).
  Client clock: 5->7 24.0 s (I first reported the guest's 13.1 s; use `xfer.wait`->`xfer.scene.done`), 7->base 5.3,
  **7->1 249.3 s**: Atlas was on its own `atlas` tree: 118.5 s before spawn (68.3 mirror, 42.6 graph: 5,637 inputs,
  494 MB), 119.6 s spawn to ready; spare #3 dropped `request_for_another_tree`. MemAvailable min 4,217 MiB; one
  level-15 warning at 5,391 MiB.
- c: **killed 04:42:54 UTC, 10 s after Prima connected in Atlas**, gear open -> Commands tab. `ApplicationExitInfo`
  reason 2 SIGNALED status 9 importance 100 (Dec 14/15 were reason 3 LOW_MEMORY); Android 7.4 GB available, no
  trim, one zone server, client RSS 1.1->2.0 GB in 30 s. No failed start, no warning. **Sender unknown; nothing
  here is known to prevent it.**
- `ARMPORT_MAP_LOAD_V1 other_ms` 22-27 s only on a freshly made own tree (Atlas 30.6 s, KR 24.7 s map load); on
  the shared tree KR 8.3-12.5 s, Skyway 5.5-6.8 s, base 0.2 s. No code change; the route change removes it.
- Astra's reviews (14.0.14 build; this session): failed-start branch not followed; a critical warning forgotten
  while memory falls; graph checks ahead should yield to a warning; legacy server when "Fast server" is off; panel
  keeps the previous map picture; sheet repeated the options paragraph.

**Changes** (`android/guest/character_zoning.py` unless named).
- `SHARED_ROUTES` (maps 5 and 1), generic `shared_route_possible`/`_route_shared`/`note_shared_beacons`; the Kings
  Row names are wrappers. Atlas needs `atlas_preparation_deferred is True` (else `atlas_is_this_sessions_own_tree`);
  `zone_tree_for(1)` -> `zones` when possible; map 101 stays `atlas`. Not verified -> own tree, fixed port.
  Report `atlas_tree`, event `atlas_beacons`, file `atlas-shared-tree.json`, row key `shared_route_seconds`.
- `local_character_server.install_atlas_graph_on_zone_tree` -> `atlas_beacon_package.install(..., allowed_extra_any=
  zone + mission collision files)`; `profile_snapshot` takes `allowed_extra_any`. `_check_graph_ahead` covers every
  possible shared route.
- Failed start, failed early start, `discard_prestarted_map`: `_stop_and_follow(..., 'start_failed' |
  'early_start_failed' | 'prestart_failed')`.
- `memory_pressure_state`: a level >= 15 warning stays pending for `PRESSURE_QUIET_SECONDS` and turns critical when
  available falls under the roomy bound; a roomy warning writes `kind: watching` and holds new work;
  `_graphs_ahead_must_yield` true for an unseen warning. `tick_memory_trace`: 2 s cadence for 45 s after an arrival.
- `diagnostic.note_signal`: `guest_signal` line before every TERM/KILL the guest sends.
- Java: `ClientActivity.ui()` -> `ClientService.recordUi` -> `ui_` lifecycle events (ring of 96, checkpoint at
  each): tabs, gear open/close, window focus, activity start/stop, commands. Checkpoint gains `android_app_pid`,
  `low_memory_kill_report_supported`, `last_trim_level`, `last_trim_uptime_ms`. `basesServerNote` when Supergroup
  bases is ticked without Fast server. `CpCompanion.wantMap` clears the picture for a different key.

**CI at `5db338716`, all first try:** build 50233229676, switches 50245771419, mission/controller 50252306873,
runtime 50257955030, APK 50262965070 (94,159,448 bytes, sha256 `49714cd3…5912`; 54 guest files equal, signer
unchanged, packaged Kings Row installer tests 17 pass). CI has no shared tree: Atlas ran on its own tree there.
**Never run on real data:** Atlas on the shared tree (only `test_atlas_beacon_package.py`'s small tree), the `ui_`
record, `guest_signal` on a device, a real warning. Local: armport 795, tools/android 203, javac 245 classes.

**Not done.** A neutral spare at login (measure first); reusing Kings Row's input proof for Atlas (first Atlas
check hashes ~490 MB once, ahead); `_wait_for_room` and tree preparation still block the loop; base prices still
free at access level 9 (owner not answered). Next Thor export: read `atlas_tree`, `atlas_beacons`, `ui_`,
`guest_signal`, `guest_memory_sample`, `low_memory_kill_report_supported`.

## 14.0.14 (129): a base saves at every edit, pinch zoom on the panel map, Kings Row login on the shared tree

**Thor, 14.0.13 (owner, 2026-12-17; exports in `/home/claude/scratch/exp1413/a..d`: a setup, b 11:39 UTC a Kings
Row login then Skyway (options not restored), c 11:48 the main session, d 12:04 a Kings Row login ended with the
game's Quit).** "This run went extremely smooth throughout"; the second-screen map "works wonderfully", powers
"much more responsive"; asked for pinch zoom; the base room was not saved, twice.
- c: `kings_row_tree` route `zones`, graph `installed_verified_graph` (8,396 inputs, 500,747,706 bytes, 57.5 s, by
  the check ahead), `kings_row_beacons` `loaded` for both launches. Client request to arrival: 7->5 19.3 s (warm
  spare, ready 17.1), 5->915 10.8, ->7 43.4 (fresh, `waited_for_room` 0.202), 7->915 17.1, ->5 42.3 (fresh).
  Five stop/stopped pairs. MemAvailable min 5,193 MiB. 0 expression errors. Companion: WANTED on=1, MAP x4, COMMAND x3.
- **Base not saved.** `logs/dbserver/supergroup_*.log`: `Base:Room:Buy ... Studio_3x3_I14 bought for 81250 prestige`
  at 11:56:00; `entity_*.log`: `Base:Save ... 20000 old prestige + 0 prestige diff` at 11:55:47 and none after.
  `sgroup_SaveBase` (`MapServer/src/entity/SgrpServer.c:3177`) saves on an edit only when forced or more than 600 s
  after the last save; the forced save is in `returnAllPlayers` (ordinary shutdown), which a SIGTERM never reaches.
- Prestige: `sgCanAffordPrice`/`sgSpendPrestige` (`MapServer/src/bases/baseserver.c`) are free for
  `access_level >= BASE_FREE_ACCESS`; the heroes have access level 9 (`DefaultAccessLevel 9`). Unchanged; the owner
  has been asked whether to enforce prices.
- b, d: `kings_row_tree` `possible=false`, `needs_the_games_own_zone_travel`: decided at the early zone start,
  before `manual_atlas_startup['external_maps']` exists, and kept. Own tree: preparation 23-25 s (cache reused, no
  stale bins), early zone ready 72-103 s.
- d: `ArmPort dialog: QuitNow`; failure "Actual CoH window or startup evidence disappeared during observation"; no
  `client_quit_save` (the 14.0.12 hook was only before "client exited").
- c: guest passed and saved; app: "The guest completed, but its current-session client evidence did not match this
  APK". `client_windows` title `City of Heroes : City_Zones/City_01_02/City_01_02.txt  PID: 616*`;
  `ClientAcceptance.windowTitle` had no `\*?`. The one cause found (other predicates of `guestAccepted` not replayed).
- One `memory_pressure` row: `critical`, level 15, 7,983 MiB available (no spare to release at that moment).

**Changes.**
- Server patch `patches/mapserver-single-player/0002` == client `armport/patches/0136` (7 files now:
  `MapServer/src/entity/SgrpServer.c` added): `save = true;` after the timer block of `sgroup_SaveBase`.
  `UNLOCK_PATCH` digest `b5e9331d…eb87b`, `SGRPSERVER` in `prepare_server_metrics_source.py`, `UNLOCK_SOURCES` in the
  contract, host checks regenerated.
- `CpCompanion.MapView`: `ScaleGestureDetector` (1x to `MAX_ZOOM` 8x about the focus), `GestureDetector` (drag when
  zoomed, double tap resets), `clampPan`, clip to the fitted rectangle, reset when `mapPicture` changes.
- `kings_row_shared_possible`: `stock['requested'] is True` instead of `stock_travel_active()`.
- `character_creation_diagnostic.read_back_after_quit` in the session's `except Exception` handler, for both
  `QUIT_FAILURES`; waits up to 8 s for the client's exit; only code 0 is a quit; once. The call in
  `client_interactive_diagnostic` is removed.
- `ClientAcceptance.windowTitle`: `"\\*?"` after the PID in both patterns; `test_acceptance.py` cases `pid_star`,
  `menu_star` (accepted), `pid_two_stars`, `pid_star_text` (refused), run in the real Java.
- `memory_pressure_state`: a fresh warning is acted on only under `PRESSURE_CRITICAL_ROOMY_MIB`/`PRESSURE_LOW_ROOMY_MIB`
  (7,168; the December closes came at 4.9-5.7 GB); otherwise a row `kind: ignored`.

**CI at `7872f889b`.** Build 50055334115; switch probe 50074271790; mission and controller 50084751492; runtime
50093121898 FAILED in the creation session: host script `ValueError: Costume page (HEAD/WEAPONS/Colors) not reached
after body_next` (zone server load 372 s on that runner; guest only "Cancellation requested"); not explained; rerun
50097990265 passed. APK 50105808317 (94,155,352 bytes, sha256
`253cb83387e10f5b63b14e6b402fbf561abe62a1c4e6d6c7406b64cfc0f7b9aa`, signer unchanged, 54 guest files equal;
`game-package.json` in the trusted server names `SgrpServer.c` and the patch digest; packaged installer tests 17 pass).

**Tests.** `allsuites`: armport 791 OK, tools/android 203 OK (`test_diagnostic.WineProcessOwnerTests` hit a `/proc`
race once here and passed on rerun), javac 245, shadowcheck 0. New: `Thor14013` in
`armport/tests/test_new_hero_in_session.py`, the 14.0.14 block in `test_stock_travel.py`.

## 14.0.13 (128): the Kings Row graph installer runs again, and is tested for real

**Review of 14.0.12 by "Astra" (2026-12-17, read-only, no device test; pasted in the conversation).** P0:
`kings_row_beacon_package.install` did `_inventory=inventory` and then defined a nested `def inventory`, so the name
was local and unset: UnboundLocalError at its first step, with every argument set, in King's Row's own tree and in
the shared one. `_check_graph_ahead` puts map 5 first, so a session with a warm spare could end while the hero stood
in another zone; neither `_route_kings_row` nor the check ahead caught that exception type. **14.0.12 was never
tested on the Thor; the owner was told to skip it.** Why the tests passed: `test_stock_travel` mocked
`install_zone_beacon_graph`, `test_zone_beacons` read source text.

**Changes (guest only; client patches, Java and server are 14.0.12's).**
- The three inventory passes call the module's `inventory(..., allowed_extra_any=allowed_extra_any)` by name.
- `tools/android/interactive/test_kings_row_graph_install.py`: a real manifest, lock, archive and tree (122 inputs);
  nothing of the package mocked. Own tree cold and from its receipt, strict about extras; shared tree with zone and
  mission extras; changed input cold and after a receipt; unknown geometry; missing input; missing manifest; wrong
  lock; interrupted; then through `LocalCharacterServer.install_zone_beacon_graph(5)` with the real
  `zone_index`/`mission_index` lists, and through `_route_kings_row`. 9 of the first 10 fail on 14.0.12's file.
  In `armport-build.yml` ("ArmPort Kings Row graph installer, run for real") and in `allsuites.sh`.
- `/home/claude/scratch/tools/shadowcheck.py` (local, in `allsuites.sh`): a function that reads a module-level
  name before binding it locally. Flags 14.0.12's line 98; the tree is clean.
- `_route_kings_row`, `install_kings_graph_on_zone_tree`, `_check_graph_ahead`: `except Exception` after
  `except base.Cancelled: raise`; recorded with `error_type`; the route falls back, the check ahead stops.
- `_stop_and_follow(role, map_id, owned, reason)`: used by `_drop_spare` (was: forgotten on OSError, "dropped",
  replacement admitted; now tracked, `spare_stop_refused`, row `stop_refused`), by `stop_unrequested_early_zone`
  (was: marked ended while starting) and by the early zone's failure path.
- `_start_stock_map`: evictions, then the King's Row route, then `_wait_for_room`. Rows: `kings_row_route_seconds`,
  `before_launch_seconds`, and at ready `ready_since_request_seconds` (from `requested_utc_ms`); `ready_seconds`
  keeps its meaning (from the launch).
- `note_kings_beacons`: keyed by `launch_utc_ms` (`beacons_launch_utc_ms`, `beacons_verdicts`).
- `read_back_after_client_quit`: a `None` from `validate_character_rows` is "not yet" (`rows_incomplete`).
- Tests: `test_several_heroes` leaked `COH_EARLY_ZONE=1` (a `with` around a fixture that registers its own patch);
  both orders of `test_several_heroes`/`test_dynamic_initial_map` pass now.
- Sheet: "Restore recommended options" unticks the four test options; step 4 says to tick them again.
- Not done: `_wait_for_room` is still synchronous (0.1 s polls, cancel checked; no memory or save handling inside).

**CI at `10fb7862c`**, every run first try: build 50004085959, switch probe 50019537277, mission and controller
50027670299, runtime 50033916692, APK 50040548563 (94,155,352 bytes, sha256
`b4e3cdc37be0b570a6127af035a880cd1b8083e703865402becad7507b4d2140`, signer unchanged, 54 guest files equal the commit).
The 54 runtime scripts were extracted from the released APK and the installer tests run on them: 17 passed.

**Tests.** `allsuites`: armport 788 OK, tools/android 203 OK, javac 243, shadowcheck 0.

## 14.0.12 (127): a trip waits for its slot, Kings Row on the shared zone tree, the second screen's folder

**Thor, 14.0.11 (owner, 2026-12-16; exports in `/home/claude/scratch/exp1411/a` (setup) and `b` (play, session
87b2ff2f, 01:29-01:44 UTC)).** "Supergroup base did work ... going to kings row took forever. The first attempt said
map not available"; then "second screen map did not show. I did not test the powers". A second review by "Astra"
(`7c35da0e-...`, pasted in the conversation) covered the same session; the owner asked for everything in one release.
- Session: Trallen in Nova Praetoria (36; the early zone had guessed Prima's Skyway City 7) -> switch to Prima (7,
  warm spare, 10.4 s) -> base 915 (spare, 1.0 s) -> back to 7 -> Kings Row (5).
- 01:38:41 "Map failed to start": plan `start 5 evict [915]`; `_evict_map` moved 915 to `stopping`; `_spawn_map`
  required `loaded_zone_count() < 2` and saw 7 + the stopping 915: "Duplicate or unreviewed zoning MapServer launch",
  `start_failed`, DbServer delink. 915 exited 3.3 s later. **A 14.0.11 regression.** (My first reading, that the base
  was the occupied zone, was wrong: the hero was back in 7.)
- 01:39:10 second ask: client `xfer.wait` -> `xfer.scene.done` 248.9 s. `kings_row_preparation.phase_seconds`:
  `cold_server_data_mirror` 63.65, `kings_row_beacon_graph` 49.66 (8,396 inputs, 500 MB hashed); stale-bin pass
  `every_bin` dropped `classes.bin` and `powers.bin` (about 57 s of parsing); spare 3 (tree `zones`) dropped
  `request_for_another_tree`.
- Second screen: client stdio has no `ARMPORT_COMPANION_*` line at all. `CpCompanion` was built with `getFilesDir()`;
  the game's files are in `files/s` (`CpController.socketDir`). Wrong since 14.0.9: the panel's powers came from the
  controller's HUD state, so only the map and the game's own lists were missing; 14.0.11's marker went to `files/` too.
- 6,996 "Error evaluating expression: x" (verified count in `armport_stdio.txt`); session marked failed on the
  game's own Quit (`COH_CLIENT_EXIT_V1 exit_code=0`); no memory warning, MemAvailable 5.5-9.7 GB.

**Changes.**
- `character_zoning._wait_for_room(map_id)`: after the evictions in `_start_stock_map`, and after a spare of another
  tree is dropped, polls `tick_stopping` until nothing asked to stop is alive (`STOP_WAIT_POLL_SECONDS` 0.1), kills at
  `STOP_WAIT_KILL_SECONDS` 8, raises "has not exited" at `STOP_WAIT_SECONDS` 25 (`zone_start_waited_in_vain`). Event
  `zone_start_waited_for_room`; start row `waited_for_room_seconds`.
- Kings Row: `zone_tree_for(5)` returns `zones` when `kings_row_shared_possible()` (zone assets, stock travel, graph
  lock, no refusal file, not running from its own tree, env `COH_KINGS_ROW_SHARED_TREE` not `0`).
  `_route_kings_row()` (from `_start_stock_map` and `_spawn_map`) prepares the zone tree and calls
  `install_zone_beacon_graph(5)` -> `local_character_server.install_kings_graph_on_zone_tree`:
  `kings_row_beacon_package.install` on the shared runtime with `allowed_extra_any` = zone and mission collision
  files (`atlas.collision_input_snapshot`: declared inputs all required and hashed; only named extras tolerated).
  Verified: `MAPS[5]['shared_zone_tree'] = True`; else own tree for the session (`MAPS[5]['port'] = 7003`).
  `note_kings_beacons()` (each `tick_spare`): "Beacon file not loaded" writes `<root>/kings-row-shared-tree.json`
  (refused, keyed by the graph manifest sha256). Report `stock['kings_row_tree']`, events `kings_row_tree`,
  `kings_row_beacons`, report key `kings_row_shared_tree_graph`. 5 is first in `_check_graph_ahead`.
  **Never run with a real tree**: CI has no zone assets, so there the route is `no_zone_assets` and nothing changes.
- `ClientActivity`: `new CpCompanion(this,new File(getFilesDir(),"s"),...)`; `CpCompanion.poll` calls `wanted(true)`
  each time; patch 0150 prints `ARMPORT_COMPANION_WANTED_V1 on=N` at every change.
- `_make_room_for_spare`: `spare_room_arrival` gives each `active_since_monotonic` one question regardless of
  `spare_room_next`. `enter_chosen_zone` stops an early zone the game never asked for
  (`the_player_chose_a_hero_in_another_zone`, `initial['unused_early_zone_stopped']`), unless keep-previous is on.
- Client patch 0151 (`Common/bases/basedata.c requirementsMet`): one token `x` returns true without the evaluator
  (it read the word's pointer as a float: non-zero, so true, with an error). Client only; the server is unchanged.
- `read_back_after_client_quit(exit_code)` (hook `client_exited` in `client_interactive_diagnostic`, wired in
  `character_creation_diagnostic`): `validate_character_rows` with the expected LoginCount for up to
  `HERO_SWITCH_SAVE_SECONDS`; report `client_quit_save`. The session still fails "client exited".
- Not done: the own-tree Kings Row path (fallback) unchanged; tree preparation still blocks the loop; the review's
  "repeat visit" measurement needs the owner.

**CI at `53ff686a3`**, every run first try: build 49963744917, switch probe 49977106384, mission and controller
49983092026, runtime 49987623962, APK 49992715109 (94,155,352 bytes, sha256
`8581f2811862720f63f18089b944aa3939b037268ba2e247526bbf70291d4feb`, signer unchanged, 54 guest files equal).

**Tests.** `allsuites`: armport 787 OK, tools/android 203 OK, javac 243. New: the 14.0.12 block in
`test_stock_travel.py` (its `owned()` processes now exit on terminate unless `lingers=True`), `Thor14011` in
`armport/tests/test_new_hero_in_session.py`, `test_tolerated_extra_leaves...` in `test_collision_input_snapshot.py`.
`kings_row_beacon_package.py` added to `CHANGED_RUNTIME`.

## 14.0.11 (126): the second screen's map and taps, the review of 14.0.10

**Thor, 14.0.10 (owner, 2026-12-16; exports in `/home/claude/scratch/exp1410/a,b`).** "Powers on second screen
activate with a delay, map on second screen never loads. I noticed that cpu usage is much less." A review by "Astra"
(`ba940716-CoH-Thor-14.0.10-review.md`, probes in `/home/claude/scratch/CoH-review-probes.py`) came with it; the owner
asked for all of its recommendations.
- Map: the client wrote the pictures (`map_city_01_01` 512x512, `city_02_01/02` 512x1024) but `uiAutomap.c` sent
  `bounds` only from map sections, and city zones have none. Now from `minimap_getMapState()` min/max, sections as
  the fallback (patch 0150).
- Taps: `CpCompanion.use()` typed `/powexec_name` through the chat. Now `tap()` writes `consoleport-command.txt`
  (.part + rename) beside the HUD file; the client (`uiTray.c armportCompanionCommand`, from `armportHudStatePoll`)
  reads and deletes it, accepts only `powexec_name `/`inspexec_name ` + name characters, prints
  `ARMPORT_COMPANION_COMMAND_V1`, runs `cmdParse`. A tap is refused while the previous file is still there.
- In export b the session ended "Actual CoH client exited during startup or observation": not investigated.

**Review items (guest: `android/guest/character_zoning.py`).**
1. `_other_hero_resume` keeps read positions by `(map_id, launch_utc_ms)`; stale keys dropped; entity-log fallback
   when no loaded launch has printed a line.
2. `_evict_map` returns True/False. Refused (`OSError`): the zone stays in `self.maps`, event `zone_stop_refused`.
   Requested: moved to `self.stopping`, event `zone_stop_requested`; `tick_stopping()` (called from the loop and from
   `tick_spare`) emits `<role>_stopped`, asks again every `STOP_RETRY_SECONDS=10`, kills after `STOP_RETRIES=3`.
   `loaded_zone_count()` counts stopping processes; `_spare_wait_reason` has `a_zone_is_stopping`. `switch_hero`
   stops zones only when the hero left was read back saved (`zones_stop_requested`, else `zones_stop_deferred`).
3. `tick_zone_cleanup()` runs every tick, with the spare off too; `stock['last_cleanup']`. Its DbServer answer stands
   for the tick (the spare does not ask again in the same tick).
4. `ClientService.onTrimMemory` -> `ClientRuntime.noteMemoryPressure` writes `state/memory-pressure.json` (levels 10
   and 15). `memory_pressure_state()`: level 10 pauses `_check_graph_ahead`; level 15 or under
   `PRESSURE_CRITICAL_MIB=1024` drops an unassigned spare and holds starts for `PRESSURE_QUIET_SECONDS=60`
   (`memory_pressure_response`, `spare_report['memory_pressure']`).
5. `ClientSurface.setFrameSnapshot` (no clone) for the service's frames; the RFB client's clone is the one copy.
6. `COH_CALL_PROFILE=0`; `python_call_profile` written outside the counters-error handler; the client polls the
   companion only while `consoleport-companion-on` exists; `CpBindFile.Result.hash()` cached.
- Samples: `zone_processes` ([role, map_id, pid]), `memory_pressure`; page size from `os.sysconf`.
- NOT done: spare chosen by the likely trip / release of an unused login zone; worker idle spin; file-staging cache;
  frame buffer pool; one-second samples. Each needs device measurements.

**CI at `96f36e58e`.** Build 49804103896 (the client compiled first try). Switch probe 49825084631 FAILED in the
creation session with the signature of 14.0.9's 49429946626: client 2.2 fps (`menu=10`), `cpu_user` 11.3 s per 5.3 s,
`worker_sleeps=0`, `wait_atlas_connection` gave up at 480 s, "Character logout delivery does not match". New clue in
the job log: the zone server's console was still at `Reading Car_Compact.txt` when the session ended, 5 minutes after
`ready_seconds` 282.9; `link_seconds` 88.8 and 95.5 in the two failures against 52 and 85 in passes. The 311 "Welcome"
dialog lines are normal (`displayHelperStatusPopup` runs every frame until answered). 2 failures in 6 switch probes
since 14.0.9; cause not shown; a starved or stalled zone server after its deferred ready is the lead. Second probe
49830470225 passed; mission 49841323730; runtime 49849678244; APK 49857937277 (94,147,160 bytes, sha256
`db6da719346ef11e684607369e963f75538889584fe7ca601029f0448d65bf88`, signer unchanged, 54 guest files equal the
commit; client has `ARMPORT_COMPANION_COMMAND_V1`, dex has `memory-pressure.json`). The file name
`consoleport-command.txt` is not one string in the binary (the compiler builds it from two constants).

**Tests.** `allsuites`: armport 783 OK, tools/android 203 OK, javac 243 classes. New: six tests in
`tools/android/interactive/test_stock_travel.py` (14.0.11 block), `ReviewOf14010` in
`armport/tests/test_new_hero_in_session.py`. Review probes rerun: findings 1 to 4 and the profiler no longer show; the
probe's `recorded_stopped`/`zone_servers` read the old field names (`zones_stop_requested`, `zone_processes` now).

## 14.0.10 (125): vendor powers off the client's list, the zone left behind stopped, memory evidence, the game's look

**Thor, 14.0.9 (owner, 2026-12-15; exports in `/home/claude/scratch/exp1409/a..e`).**
- A hero made in a session WORKS: Iledrion (db 3, Atlas) played, Trallen (db 4) was made in the creator and entered
  Nova Praetoria (map 36): `hero_made_in_session` 18:15:55.98, `hero_switched` 18:15:58.30 (`from_rows_verified`),
  saved. The companion was on in both sessions; the client wrote `map_p_city_00_01` 1024x1024 on the first try. The
  owner has not yet said how the panel behaves.
- 8 s after the switch Android ended the app: exit record `LOW_MEMORY` (3), importance 100, pss 247 MB, no Java crash;
  MemAvailable 5.7 -> 4.86 GB in the last 10 s, MemFree about 230-290 MB all session, swap 2.8 of 4.1 GB free, zone
  servers [1, 36] loaded, `trim_memory level=15` (critical) recorded by the app shortly before. Same record as
  2026-12-14 (14.0.8, SReclaimable +550 MB in 10 s) and as 0.13.85/0.13.89/0.13.90 (see those sections: the closes
  cluster around a hero's login or a zone/tree preparation). **Cause still not shown.**
- "Trallen still had a lot of costume powers": the server removed 1 catalogue power and gave none
  (`ArmPort:VipVendor first login: 1 ... removed`; 22 Inherent rows saved, no Temporary_Powers), but the client wrote
  picture files for 28 pets/costume/other vendor powers: `Game/src/UI/uiNet.c:1808` calls
  `character_GrantAutoIssuePowers` on the client's own copy, and the client had `ARMPORT_UNLOCK_ALL` without
  `ARMPORT_POWER_VENDOR`. Reward tables also gave `prestige_Jump_Pack_Temp` and
  `Temporary_Powers.Temporary_Powers.LKT-1700_Rocket_Pack` (badges `JumpJetPack`, `KoreanJetPack` by auth bit).
  The "14 came back" of 14.0.7 may have been partly this client-side list.

**Changes.**
- Patch 0136 == server patch 0002: `AccountData.c` `armport_vendor_power(full_name)` with the vendor's 109 names (a
  test keeps it equal to `pnpc.c`'s table); `character_GrantAutoIssuePowers` asks it on client and server (the
  `#if SERVER armportVendorKeepsPower` of 14.0.8 is gone); `character_AddRewardPower` returns NULL for a vendor power
  unless `armport_vendor_granting`. `armport_interactive.py` gives the client `ARMPORT_POWER_VENDOR=1`.
- Guest: `character_zoning.stop_zones_left_behind` after `switch_hero` (`hero_switches[].zones_stopped`): every loaded
  zone but the occupied one and those starting is evicted (`_evict_map`). `character_zoning_scheduler.memory_detail`
  adds `reclaim` (/proc/vmstat: workingset_refault_file/anon, pgscan_direct/kswapd, pgsteal_direct, allocstall_*,
  pgmajfault, oom_kill; None when hidden) and `largest` ([[name, pid, MiB]] of the six largest visible processes).
- App: `ClientActivity.cohPill` / `cohFace` (blue pills, bright rim, white "sans-serif-condensed" bold; headings pale
  blue capitals); `CpCompanion` draws with the same helpers. The speech bubbles of 14.0.8 are gone.

| Run | What | Result |
| --- | --- | --- |
| 49620611998 | build at `9d60aa7a3` | success |
| 49641061644 | switch probe, trusted servers | success, first try |
| 49650383290 | mission on the spare, `controller` | success, first try |
| 49657383103 | trusted (APK source) | success, first try |
| 49664313972 | APK, published (full release, latest) | 94,143,064 bytes, sha256 `d30f790e302cb18ae0c096c8c63f2722b3ba19581d1cf3ccd6c25a4da9f060ed`, signer unchanged; client and `MapServer.exe` in the APK both contain the vendor names and `ARMPORT_POWER_VENDOR` |

**Not shown anywhere.** The client's power list with the switch on. A hero switch between two zones (CI's heroes share
Atlas Park: `zones_stopped` is empty there). That stopping the zone prevents the close. Whether /proc/vmstat is
readable on the device. The look on a screen.
**If the close returns:** read `largest` and `reclaim` in the last `guest_memory_sample` lines and `trim_memory` in
the checkpoint. Ideas not built: keep the per-session map data links between launches (0.13.91 "Next"), throttle
bursts of file work, a smaller spare-zone policy on this device.

## 14.0.9 (124): second-screen companion, a new hero after one has played, accolades earned

Owner, 2026-12-14 16:13: "execute all 3 phases of the companion, and also include" the new hero and the accolades.
**Thor, 14.0.8 (2026-12-14 15:02):** the level command and supergroup creation worked. Android closed the app
(exit record LOW_MEMORY, no Java crash, 5.9 GB available; SReclaimable 557->1111 MB and ActiveFile +1 GB in the last
10 s: a large file-tree read of unknown origin) while the owner dragged wheel up / wheel down onto LB/RB in the
arranger. Not explained, not reproduced; exports in `/home/claude/scratch/exp1408`.

**Companion.** Client patch 0150 (`uiTray.c` `armportCompanionPoll`, called from `armportHudStatePoll`, so only with
`ARMPORT_HUD_FILE`; `uiAutomap.c` `armportCompanionMapLines`): `consoleport-companion.txt` beside the state file, once
a second when changed: `zone`, `bounds` (first section's min/max), `pos` (x, z, forward x/z times 1000), `mark` (static
icons without a `required`, thumbtack, waypoint, active task), `mappic KEY` (the sprite `map_<map file>` written with
the icon writer, up to 1024 a side, 20 tries while a zone loads), `boost`, `spow`/`slot`, `salvage`, `recipe`.
App: `CpCompanionState` (parser; `onMap` mirrors x as uiAutomap does), `CpCompanion` (a `Presentation` on the first
other display that is on and not private; window `FLAG_NOT_FOCUSABLE`; option "second-screen-companion" in
`client-launch-options`, off by default; tabs Powers, Inspirations, Map, Items, Controller), `CpHudState.inspirations()`,
`CpIconStore.parse(data, MAP_SIDE)`, `ClientCommands.USE_POWER` / `USE_INSPIRATION` ("/powexec_name", "/inspexec_name",
names by `CpAction.nameProblem`; the transport's own copy in `InteractiveRfbClient.gameCommandAllowed`).
Not sent: contacts and other `activeIcons` (built only while the map window draws), fog, mission-interior maps.
**New hero.** Client patch 0149 (`uiLogin.c`): with `ARMPORT_HERO_SWITCH=1` the creator opens after a hero has played
(not in a launch whose first hero was made in the creator). Guest: `LocalCharacterReopenServer.set_aside_new_heroes`
(rows not in the baseline are hidden from every check once a hero has connected, recorded as
`heroes.made_in_session`); `character_zoning.switch_hero` takes such a hero when its `logincount` is > 0 (first save),
adds it to the baseline, sets its known count to 0, `hero_made_in_session` in the report and the proof (the proof
check allows `before_login_count` 0 with it). Until then `switch_hero` returns False every poll: the session still
follows the hero that was left. **Untested end to end**; unknown: Save / log out before adoption, the new hero's zone
if the session did not start it, a tutorial start.
**Accolades.** `AccountData.c` `armport_accolade_sku`: with unlock-all, codes beginning "ctpsac" are not owned
(`badges_update2500.def` StoreBought* badges gave the accolade powers at level 3). Existing heroes keep theirs.

| Run | What | Result |
| --- | --- | --- |
| 49411923861 | build at `7c16b71d8` | success |
| 49429946626 | switch probe | **failure**, creation session: "Character logout delivery does not match this ready client or its save window"; client at 2 fps (`cpu_user_ms` 11,300 per 5 s, `worker_sleeps=0`) when the logout was typed; a map-1 server console still "Reading Car_*.txt" at the end. HUD file off in this run (patch 0150 code not running). Cause unknown |
| 49433983870 | switch probe again | success |
| 49441177012 | mission on the spare, `controller` (HUD file on: the companion poll runs) | success |
| 49445886523 | trusted (APK source) | success |
| 49450903799 | APK, published (full release, latest) | 94,138,968 bytes, sha256 `167c86ce09e26310c12fea345be4dc4f1d88aa6518362e5166abc0de9f874918`, signer unchanged; the client in the APK contains `COHCOMPANION`, `ARMPORT_COMPANION_MAP_V1`, "a new hero is made after one has played" |

**If 49429946626's failure returns:** it is not flakiness until shown (14.0.4 lesson). Suspects not ruled out: a zone
server restarted mid-session (two consoles for map 1), CPU contention at logout. Print the client's fps tail and the
zone console in passing runs too, to compare.

## 14.0.8 (123): vendor powers stay away, Set level, Controller tab, comic menu, asset checklist

**Thor, 14.0.7 (owner, 2026-12-12/13; exports 20261213-003230/-003240, extracted in `/home/claude/scratch/exp1407`).**
The vendor works in Mercy Island and Atlas Park (name "VIP Vendor", prompt on clicking the NPC; the workbench with
the blue hand beside it is the game's own merit table). First login removed 73 (Ralakar, db 1) and 71 (Prima, db 2)
powers. About 14 were on the heroes afterwards; every one the owner gave back by hand is in the catalogue
(`ArmPort:VipVendor gave back …` in the entity log). Cause: their BuyRequires read `<Pack> auth> <code> productOwned? ||`
and the local account has the old auth bits, so `character_GrantAutoIssuePowers` gave them again (it also runs from
`giveRewardToken`, i.e. right after my own removal mark, from badge awards and level-ups).

**Changes** (patch 0136 == server patch 0002, now 6 files: + `Common/entity/character_base.c`, `MapServer/src/cmdparse/cmdserver.c`;
the file lists are in `prepare_server_metrics_source.py`, `armport_server_metrics_contract.py`, `test_single_player_unlock.py`;
the patch must only add lines, a test checks it):
- `character_GrantAutoIssuePowers`: `#if SERVER && !armportVendorKeepsPower(ppowBase)` (pnpc.c: 1 for a catalogue power
  while the vendor switch is on). The vendor gives with `character_AddRewardPower`, which does not pass there.
- `cmdOldServerInit`: with `ARMPORT_LEVEL_COMMAND=1` (set by the guest beside the vendor switch) `levelup_xp` gets access
  level 0. App: `ClientCommands.Command.SET_LEVEL` ("/levelup_xp N", N 2..50, `levelProblem`), the transport's own copy
  of the rule in `InteractiveRfbClient.gameCommandAllowed`, Commands tab "Set level…" (`showSetLevel`).
- App: fifth tab Controller (`buildControllerPage`; tabs in two rows), `comicBubble`/`comicFace` (speech-bubble
  buttons, "casual" family, no font file), `AssetPackStore.checklist/releaseFile` (each volume by release file name).

| Run | What | Result |
| --- | --- | --- |
| 49223296422 | build at `f365da3f2` | success |
| 49237108659 | switch probe, trusted servers | success, first try |
| 49243911364 | mission on the spare, `controller` | success, first try |
| 49250375305 | trusted (APK source) | success, first try |
| 49256534325 | APK, published (full release, latest) | 94,118,488 bytes, sha256 `538ef82f336d4baf667919c2eac67b679cfdaff735097b86097efd618c787bd0`, signer unchanged; `MapServer.exe` in the package contains `ARMPORT_LEVEL_COMMAND`, `levelup_xp`, "VIP Vendor" |

**Not shown anywhere.** A hero holding the 14 powers (CI heroes are new; whether the CI account has the auth bits is
unknown, so CI does not show the fix working, only that nothing broke). `/levelup_xp` typed into the game (the access
change is compiled, never exercised). Every app change on a device. The vendor conversation.
**Not done, still on the owner's list:** (a) create a new hero from the character list without Save / log out (client
patches 0141/0147 refuse it today; guest `switch_hero` handles saved heroes only); (b) accolade powers: the owner wants
to earn them; the Accolades set has 20 powers with no BuyRequires and his heroes hold few badges, so which powers he
means is unknown; he was asked for names. Heroes already marked (`TestToken`) are not cleaned a second time.

## 14.0.7 (122): the VIP Vendor

Owner, 2026-12-12 08:32: "Take everything as planned … build the vendor as planned" (plan: "VIP Vendor: the plan"
below). Not yet tested on the Thor; neither is 14.0.6.

**What it is.** All in client patch 0136 == `patches/mapserver-single-player/0002-unlock-account-content.patch`
(now 4 files: AccountData.c, dbcomm.c, contactInteraction.c, pnpc.c). Switch `ARMPORT_POWER_VENDOR=1`, set by
`local_character_server.map_metrics_environment` wherever the trusted server is used (no app option).
- `pnpc.c`: catalogue `armport_vendor_powers[]`, 108 powers in 5 lists (costume 40, travel 21, pets 28, veteran 9,
  other 10; source list `/home/claude/scratch/vendor_catalogue.json`, checked against the power definitions by
  `test_single_player_unlock.py`). PNPCs `Merit_Vendor_Atlas_Female`, `Merit_Vendor_Atlas_Male`,
  `Merit_Vendor_Mercy_Male` are named "VIP Vendor" and `PNPCTouched` opens a contact dialog built in code
  (`armportVendorHome/List/AllPage`, links `0x4150xxxx`-`0x4154xxxx`, 8 a page); `ContactDialogResponsePkt` hands
  links to `armportVendorAnswer`. Take = `character_AddRewardPower`, give back = `character_RemoveBasePower`.
- `AccountData.c`: with the switch on, the 77 product codes behind those powers are not owned
  (`armport_vendor_sku`), except while the vendor itself is giving (`armport_vendor_granting`), so
  `character_GrantAutoIssuePowers` gives none of them, with or without "Unlock all content".
- `dbcomm.c`: `armportVendorLogin(e)` after the auto-issue: once per hero, removes every catalogue power held.
  **The mark is reward token `TestToken`** (`ARMPORT_VENDOR_TOKEN`). A token is stored only when
  `rewardtokens.reward` defines it; my first name (`ArmportVipVendorReset`) was silently not stored and the
  removal ran at every login. TestToken is a defined player token nothing else in the data uses.
- CI only: `COH_VENDOR_SELFTEST=1` (set by `interactive_host.py` in stock travel sessions) makes the login take
  and give back the first costume power and take the first veteran power, printing `ARMPORT_VIP_VENDOR_V1 selftest`.
- Guest: `vip_vendor_change_recorded()` records `vip_vendor_changes` and does not fail a session whose only
  changed table is `powers` while the switch is applied (the first login on 14.0.7 legitimately changes it).
- Console rule: `fflush(fileGetStdout())`, never `fflush(stdout)`, in map-server patches.

| Run | What | Result |
| --- | --- | --- |
| 48987815066 | build at `05507cfda` | success |
| 48998147121 | switch probe | **failure**: guest "Committed existing character rows changed after reopen: powers". Console: `reset db_id=1 removed=1 known=108 catalogue=108`; `selftest … costume_taken=1 costume_after_give_back=0 veteran_taken=1` |
| 49001953703 | build at `c92d9aee5` (guest accepts recorded vendor changes) | success |
| 49011520752 | switch probe | **failure**: host "Saved powers differ from the pre-reopen baseline"; reset and selftest lines repeated at every login (token not stored) |
| 49015584831 | build at `026017846` (token TestToken) | success |
| 49025383011 | switch probe, trusted servers | success, first try |
| 49030115050 | mission on the spare, `controller` | success, first try |
| 49033362557 | trusted (APK source) | success, first try |
| 49036879896 | APK, published (full release, latest) | 94,114,392 bytes, sha256 `8048b060eb8e51902b07457d2979bec57bbabaf60beef9313667e2f372a4bab4`, signer unchanged; `MapServer.exe` in the package contains "VIP Vendor", `ARMPORT_VIP_VENDOR_V1`, `TestToken`, the catalogue names |

**Not shown anywhere.** The conversation (no test talks to the NPC; the self-test calls the same take/give-back
functions). The removal on a hero holding dozens of these powers. Mercy Island. That the passing runs ran the
removal once (their console is not printed; concluded from equal saved powers). Giving all 108 one by one.
`removed=1` on a brand-new hero in 49011520752 is most likely the self-test's veteran power from the login
before (the token was not stored then); not confirmed, the line does not print names.
**Known:** the client may still label the NPC "Merit Vendor" (minimap/client string); removed powers leave empty
tray slots and controller buttons. **If the owner reports powers returning at login:** look for which product
code is missing from `armport_vendor_sku`. **If the removal repeats:** the token.

## 14.0.6 (121): actions as bubbles, rings arranged slice by slice; the vendor is researched, not built

**Thor, 14.0.5** (owner, 2026-12-12 03:51 CST, no export): "This worked". So on the device: a second hero
saved in another zone enters, each hero keeps its controller layout, three rows of powers, tap names.
Requests in the same message: keep this handoff current; "work on removal of powers that are granted as
veteran rewards and place them on vendors like we discussed"; "similar to the power sets, to have those
actions as bubbles that can be dragged and dropped, and the ability to edit the radial menus easily. There
are some radial menus that incorporate several travel powers at once when in reality a hero will likely only
have one or two"; pause at 97% usage and resume Monday 2026-12-14 00:30 CST (a resume message is scheduled
for this session; I cannot read the usage meter).

**App (this release).**
- `CpHudView`: `showActions(boolean)`: the list shows `actionRows(perRow)` (every `CpAction.catalog()` entry,
  one `group` a row) instead of the hero's powers. A list bubble carries `Spot.action` (an action id;
  `power:NAME` for a power); dropped on a block it is set for the trigger set shown.
- `setEditRing(id)`: the eight slices of a ring replace the buttons (`editRingDraw`, centre at the lower
  middle, slice 0 at the top, clockwise). List bubble onto a slice sets it (a ring is refused: "A ring cannot
  open another ring"); slice onto slice exchanges; a slice let go beside the ring is emptied; the HUD cannot
  be moved in this mode. A tap on a slice: `describeSlice` ("Travel ring · slice 2: Super Speed · this hero
  does not have it" when the game lists powers and that one is missing); a tap on the chosen slice:
  `EditListener.sliceTapped`.
- `CpScheme.Draft.keepPowers(ring, names)`: empties the slices with a power by name that is not in `names`.
- `CpHudEditor`: bar buttons "List: powers / actions" and "Arranging: buttons / NAME ring" (`chooseRing`,
  which also offers "Empty the slices with powers this hero does not have" while a ring is arranged);
  `sliceTapped` menu (a power of this hero, another action, a power or an inspiration by name, nothing).
  Menus address a slice as `@ring#index` in `where` and `assign`.
- Tests: `ringedit` case in `test_consoleport_java.py` (rows, drops, refusals, exchange, emptying, the
  arranger's bar and clean-up, saved result).

| Run | What | Result |
| --- | --- | --- |
| 48961675626 | build at `277719ba2` | success |
| 48969708980 | switch probe, trusted servers | success, first try; both switches, left rows verified twice, `other_hero_entered` 2, final `LoginCount` 5 |
| 48973700295 | mission on the spare, `controller` | success, first try |
| 48977095571 | trusted (APK source) | success, first try; zone 378.9 s / 20.3 s |
| 48980524902 | APK, published (full release, latest) | 94,106,200 bytes (the size of 14.0.5; another file), sha256 `b0c81ecc839ddce9b0e8e2143c70f1cc1539136b2b14d1d9d3b708c175a474af`, signer unchanged, downloaded and hashed; 54 guest files equal the commit; 12 of 106 entries differ from 14.0.5; the dex has "List: actions (tap for powers)", "Arranging: buttons (tap for a ring)", "this hero does not have it", `keepPowers` |

Not shown: anything on a device (no Android code runs in CI). Sheet: `THOR-TEST-14.0.6.md`.

**The vendor: what the data says (nothing built yet).**
- The powers a hero has today come from `ARMPORT_UNLOCK_ALL` making every store product owned. Thor export
  20261210-045439, hero 2: 107 saved power rows, 42 in the Temporary_Powers category and about 65 Inherent.
- `defs/powers/temporary_powers_temporary_powers.powers`: 40 costume powers (`Alt_*_Costume`) with
  `AutoIssue kTrue` and `BuyRequires CODE productOwned?` (codes `cuvg*`, `cuvb*`).
- `defs/powers/inherent_inherent.powers`: 40 powers with `BuyRequires ... productOwned?` (prestige travel
  powers and jump packs `cucp*`, vanity and combat pets, `Alt_*` travel powers `ctps*`, Mystic Fortune,
  Secondary Mutation, self destruction, Team_Transporter, `cotrjepa` rocket pack, and others; several also
  accept an auth bit).
- The loyalty tree's own powers (Sands of Mu, Nemesis Staff, Blackwand, the axe, base and team teleports,
  pets) are given through reward tables (`defs/reward/vet*.reward`, `choices.choice`, `tables.itemset`,
  tokens such as `TokenVSandsOfMu`), not through `productOwned?`.
- Stores (`defs/stores`, `items.def`) sell items, not powers. A dialog page can give reward tables
  (`MapServer/src/storyarc/dialogdef.c`: `DialogPageDef` has `Rewards`, `AddTokens`, `RemoveTokens`), and
  reward tables can give powers. Persistent NPCs are placed by a `PersistentNPC` property in a map layer
  (`maps/City_Zones/City_01_01/City_01_01_layer_PersistentNPC.txt`) naming a `.npc` under `scripts.loc`.
- Open design questions: (1) data route (a `.npc`, a contact with a `DialogDef`, reward tables, and a map
  layer entry in Atlas Park and Mercy Island) changes definition and map files, which the trusted bins and
  the external maps pipeline are built from; (2) code route (server patch 0003: create the NPC at zone
  start on maps 1 and 71, answer its click with a dialog built in C, grant with the server's own power
  functions) leaves the data alone. (3) Taking the powers away: stop `productOwned?` answering true for the
  codes these 80 powers use (an `ARMPORT_POWER_VENDOR` switch beside `ARMPORT_UNLOCK_ALL`), and find out
  whether the server revokes an auto-issued power whose `BuyRequires` fails or whether saved rows must be
  removed once. The vendor has to exist before the powers are taken away.

### VIP Vendor: the plan (owner asked for research and a plan, 2026-12-12 07:56 CST; NOT approved, nothing built)

Owner: "Other City of Heroes servers utilize the Merit Vendor which exists outside in Atlas Park by the
statue (not too far from Ms Liberty) and rename her as the VIP Vendor."

**Facts read from the source and data.**
- The Merit Vendors are already placed: `StoreNPCs/Merit_Vendor_Atlas_Female.npc` and
  `..._Atlas_Male.npc` in `maps/City_Zones/City_01_01/City_01_01_layer_PersistentNPC.txt`,
  `V_StoreNPCs/Merit_Vendor_Mercy_Male.npc` in the Mercy Island map. Their `NPCDef`s
  (`scripts.loc/contacts/storenpcs/merit_vendor_atlas_female.npc`) hold only `Model`, `AI PL_StandStill` and
  `DisplayName "P1376590276"`: no store, no contact, no dialog. A click does nothing today.
- `PNPCTouched` (`MapServer/src/storyarc/pnpc.c:319`) already builds a dialog in C for one case
  (`ContactResponse`, `AddResponse(&response, text, link)`, `SERVER_CONTACT_DIALOG_OPEN`,
  `ContactResponseSend`). It sets `storyInfo->interactEntityRef` to the NPC before anything else.
- The answer comes back in `ContactDialogResponsePkt` (`storyarc/contactInteraction.c:115`): an integer link,
  passed to `ContactGeneralInteract(player, interactTarget, link)`. A dialog holds 11 answers
  (`MAX_CONTACT_RESPONSES`), 100 characters each, 20,000 of text.
- A power is given with `character_AddRewardPower(pchar, basePower)` (`Common/entity/character_base.c:2178`),
  which goes through `character_BuyPowerEx` and refuses a power whose `BuyRequires` fails
  (`character_IsAllowedToHavePowerHypothetically`). Taken away with `character_RemoveBasePower`.
- Nothing takes a power away because its `BuyRequires` fails later. Powers come by themselves in two
  places: `character_BuyPowerSet` (powers free in a set, at creation) and `character_GrantAutoIssuePowers`
  (login `dbcomm.c:1419`, level up, a few others), both only when the requirement passes.
- `ProductOwned?` in a requirement is evaluated in `Common/entity/character_eval.c:1211`.
- Three groups of powers: 40 costume powers (`Temporary_Powers.Temporary_Powers.Alt_*`, `AutoIssue`,
  `BuyRequires CODE productOwned?`); 40 in `Inherent.Inherent` with `BuyRequires ... productOwned?` (prestige
  travel and jump powers, pets, the store's travel powers, a few utilities); and about 30
  `Inherent.Inherent.prestige_*` veteran powers without a requirement, given by reward tables
  (`reward/tables.itemset`: Sands of Mu, Nemesis Staff, Blackwand, the axe, base teleport, team recall,
  self resurrection, reveal, the sprints, eleven pets).

**Design: server patch `patches/mapserver-single-player/0003-vip-vendor.patch`, switch `ARMPORT_POWER_VENDOR=1`.**
No game data and no map changes; the client is not changed.
1. *Catalogue*: a table in C of the full power names in five lists (costume powers, travel powers, pets,
   veteran attacks and utilities, other), built from the three groups above; a test compares it with the
   definitions, as for the creation sets. Names shown are the powers' own display names.
2. *No more automatic grants*: in the `ProductOwned?` evaluation, a product code that a catalogue power's
   `BuyRequires` names answers false, except while the vendor is giving that power (a flag set around the
   call). Costume pieces, power sets and everything else that asks the account directly are untouched.
3. *The vendor*: in `PNPCTouched`, an NPC whose definition is one of the three Merit Vendors opens the
   vendor dialog. In `ContactDialogResponsePkt`, an answer while `interactEntityRef` is such an NPC goes to
   the vendor code. Pages: the five lists; a list eight powers at a time with Next and Back; each line
   "NAME: take" or "NAME: give back" by whether the hero has it; "Take all in this list", "Give back all in
   this list"; Leave. Free. The NPC's name over its head becomes "VIP Vendor" (set where `pnpc.c` names it).
4. *Existing heroes*: at the first login with the switch on, every catalogue power the hero has is removed
   once, marked by a reward token on the hero (`ArmportVipVendorReset`), and a line is logged with the count.
   The owner asked for the removal; it happens in the same release as the vendor.
5. *Guest and app*: the guest sets the switch for zone servers when the admitted MapServer has the patch
   (digest in `armport_server_metrics_contract.py`, host evidence regenerated), as for the creation sets.
6. *CI*: the click itself needs a hero walked to the statue, which CI cannot do today. A server command for
   tests only (`armport_vendor take|giveback NAME`, the same functions as the dialog) lets the reopen session
   take one power and give it back; the guest reads the server's log lines and the saved power rows: the
   reset count at first login, the power present after "take", gone after "give back", and still gone after
   a relog (no automatic grant). The dialog over the NPC is then shown only on the Thor.

**Risks to check while building.** (a) A requirement beside the product (level, `accesslevel`) refusing a
grant: the dialog says so. (b) The minimap label stays "Merit Vendor" (a client string). (c) Whether the
veteran powers are on heroes today at all is not known from the exports (rows hold ids, not names); the
reset removes them if they are. (d) Tray slots and controller layouts that used a removed power go empty.
(e) The two Atlas vendors and the Mercy one all become the VIP Vendor; no merit function is lost because
they have none in this data.

## 14.0.5 (120): a second hero in another zone, a layout per hero, three rows of powers, tap names

Owner, 2026-12-09 22:58 CST, 14.0.4 on the Thor (exports 20261210-045418 setup, -045439 session): "I tried
logging into a second character, but it crashed right when the zone loaded. Also - we need a way to setup
control templates per character. The current setup means it has to be reconfigured every time there is a
character change. The power set categories work, although I would like powers to be displayed up to 3 rows,
and that tapping on a power or existing control puts a message showing what the power name or action is".

**The export.** Launch with hero 1 saved in Mercy Island (71), 52-55 FPS. 04:52:29 character list; client
"ArmPort heroes: another saved hero enters"; stock travel started map 1 (ready 68.1 s); 04:53:44 the client
connected to it and was loading. Guest failure: "The game started Mercy Island for Prima, who is saved in
Atlas Park; nothing was moved; export this report". `heroes.switches` empty, `other_hero_entered` 1.

**Cause.** `switch_hero` calls `capture_baseline(switch_to=, entered_map_id=)` before `_stock_arrival`, so
`active_map_id` is still the zone of the hero that was left; `use_hero_baseline(chosen, switched)` called
`character_position(activate=False)`, which requires `same_zone(active_map_id, saved zone)`. The zoning
override dropped `entered_map_id` for a switch. CI's two heroes are both in Atlas Park; the unit test of
"another zone" replaced `capture_baseline`. I had listed this case as not shown.

**Fix (guest).** `character_position(..., entered_map_id=None)`: the comparison uses the entered zone when
given; `use_hero_baseline` passes it for a switch (both classes). Test
`test_the_saved_zone_of_the_hero_that_entered_is_compared_with_the_zone_it_entered` runs the real check with
active 71, saved 1, entered 1 (accepted), without it and with entered 71 (refused).

**App.**
- `CpHeroSchemes` (new, no Android classes): `consoleport.json` is the default layout;
  `consoleport-hero-ID.json` a hero's own (ID: the game's database id from the state file's `game` line);
  `consoleport-heroes.txt` keeps names for labels only. `load(hero)`: own, else default, else built-in; a
  refused file stays and the default is used.
- `CpController`: `schemeHero`/`schemeOwn`; `refresh` calls `useHero(heroId)` when the game names another
  hero than the one whose layout is in use and no editor is open; `applyScheme` configures the input,
  rewrites the bind file and sets the next launch's entry look (the game follows the file by patch 0146;
  `CpFollow` holds the commands until it does). `saveScheme(next, alsoDefault)` saves for
  `saveHero()` (the hero in the world, else the default). `Host.heroName()` from
  `ClientRuntime.currentHeroName()` (set where `characterName` is).
- `CpHudEditor`: Save with a hero asks "For NAME only" / "For NAME, and as the default…"; "Copy from…".
- `CpHudState.powerPages(perRow, rowsPerPage)`, `powerPageOf`; `CpHudView.PALETTE_ROWS` 3, rows 70 units
  apart from y 176, each under its set's name, page count under the right arrow.
- `CpHudView`: `editInfo` drawn in a plate in place of the hint line; a tap on a power: "NAME · SET · drag
  it onto a block"; a tap on a block: `describe` (alone, LT, RT, LT + RT, the set shown in brackets) and
  `chosenButton`; a tap on the chosen block calls `blockTapped` (the menu). This changes 14.0.4, where the
  first tap opened the menu.
- `build_thor_apk.ADDED_JAVA_SOURCES` lists `CpHeroSchemes.java`.

| Run | What | Result |
| --- | --- | --- |
| 48478278267 | build at `6f337222c` | success |
| 48490510480 | switch probe, trusted servers | success, first try. `HERO_SWITCH_V1`: THORHERO to HEROTWO and back, left rows verified twice (`LoginCount` 4 and 2), `other_hero_entered` 2, refused 0, final `LoginCount` 5 |
| 48497268281 | mission on the spare, `controller` | success, first try. Bind file `52b1bea4` to `d78d26c9` followed, answers 6, chat 1 / 0; `SCREEN_LAUNCH_V1` 1280x720 box [160,0,1119,719]; mission 915 finished, arrival 8.531 s after its server left; `RELOG_PROBE_V1` logins 2, `LoginCount` 1 to 3 |
| 48502720397 | trusted (APK source) | success, first try; zone 369.2 s / 20.3 s |
| 48508479768 | APK, published (full release, latest) | 94,106,200 bytes, sha256 `3f76b4b89ea1372e447e1cf1e041336ee78184fa66457b9819437b4c92758e0d`, signer unchanged, downloaded and hashed; 54 guest files equal the commit; 14 of 106 entries differ from 14.0.4; the dex has `CpHeroSchemes`, `consoleport-hero-`, "Copy from", "drag it onto a block"; `character_zoning.py` in it has the entered-zone comparison |

Not shown: anything on a device; a switch between two zones as a played session (CI has none; a CI probe
that moves one hero to another zone before the switch would close this); `CpController.useHero` and
`saveScheme` running (source assertions; `CpHeroSchemes`, the pages, the tap words and the arranger's Save
and Copy run on a desktop JDK); the game following the bind file at a switch (the mechanism of Save,
confirmed on the Thor in 14.0.3). Known limits: a layout is kept by database id (a new hero in a deleted
hero's slot id would use its file); the entry look is per launch (from the layout used last); a name saved
within seconds of a switch can be the previous hero's (labels only).
Open: the vendor for veteran rewards and costume powers; the CI shortcuts are not chosen; as in
"14.0.4 (119)" otherwise. Sheet: `THOR-TEST-14.0.5.md`.

## 14.0.4 (119): another saved hero from the character list in the same launch; creation power sets always open; the arranger's powers by set

**Owner, 2026-12-08 23:39 CST.** "Vendor price free, Atlas Park and Mercy Island for location. Start with 1 and 2
and 4 in the same release. You may start development" (1: another hero from the character list; 2: creation power
sets; 4: powers by set; the vendor, 3, is next and not in this version). The question about shorter CI was not
answered: the full chain ran.

**1. Another saved hero (client patch 0147, guest `character_zoning.switch_hero`, app `hero_switched`).**
- Client (`uiLogin.c`): `ARMPORT_HERO_SWITCH=1` beside `ARMPORT_ONE_HERO=1`. `armportOtherHero` lets a saved
  hero enter after another has played ("ArmPort heroes: another saved hero enters") unless the creator was opened
  in this launch (`armportMadeHero`, set in `createCharacterAndStuff`); the refusals at the creator and at delete
  stay (new text when the switch is on); `armportRememberLaunchHero` names the hero that was in the world last.
- Guest: `COH_HERO_SWITCH=1` (the app for the ARM64 client with the game's own travel; CI's host with stock
  travel). `_poll_stock_logs` asks `_poll_hero_switch` first: a `ARMPORT_CLIENT_READY_V1` line of another name of
  the account on an owned ready zone server, later than the last arrival (each console is read once, from where
  the last poll ended; servers without the line: the entity log, twice a minute, only while no server has printed
  one). `switch_hero`: pending returns of the hero left are settled; the inventory must be the baseline's heroes
  and the name one of them; the hero left is read with `validate_character_rows` against its baseline (identity,
  powers and costume complete, `LoginCount` = before + logins of this session); rows not there yet or a
  `DiagnosticError` are asked for again for `HERO_SWITCH_SAVE_SECONDS` (20) and then reported
  (`from_rows_verified` false, `from_rows_problem`), never a failure of the session;
  `LocalCharacterReopenServer.capture_baseline(switch_to=...)` reads every hero again and
  `use_hero_baseline(..., chosen=True, switched=True)` binds ID, name and rows; `hero_login_counts` keeps each
  hero's count before its next login (a count read one higher, because the zone saved the hero since it entered,
  is replaced by the known one); the entry's console record becomes `client_ready_evidence`
  (`stock_zone_binding` binds the app's logout to it), `client_ready_observed_utc_ms` now, `logins_in_session` 1,
  `character_id`; in another zone `_stock_arrival` (an arrival like a trip's: the app's map follows).
  Report: `character_reopen.heroes.switches[]`, `switch_policy`, `hero_switches`; event `hero_switched`.
  Not followed: a hero made in this launch (`created_in_session`; the client refuses the next one), more than 32
  switches.
- App (`ClientRuntime`): `hero_switched` after the connection rewrites the kept connection record's
  `character_id`, `name` and `map_id` (the acceptance binds the save to it), `characterName`, lifecycle
  `hero_switched character_id= from= map_id= left_saved=`; relocation and logout requests take
  `sessionCharacterId()`.
- Zones: the DbServer asks for the hero's static map and the supervisor starts it like a trip's destination; no
  hero is put anywhere else (the Atlas Park rule).

**2. Creation power sets (client patch 0136 and server patch 0002, identical on `Common/account/AccountData.c`).**
`ARMPORT_CREATION_SETS=1`: `AccountHasStoreProduct` answers true for 34 codes named in the patch (after the
Primalist's `ctatprim`, which keeps its own switch): the 28 `SetAccountProduct` / `SetAccountRequires` codes of
`upstream/i24/data/defs/powers/*.powersets` (23 `ctps*`, 5 `ctpp*`) and the 6 archetype `ProductCode`s (`ctat*`).
A test compares the list with those files where they are checked out and checks that no power, badge or reward
table asks for a listed code. **The first build (`4c6bba69c`) answered by prefix and was wrong**: other `ctps*`
codes gate store travel powers (`inherent_inherent.powers` `BuyRequires`: hover board, magic carpet, void skiff,
coyote, cheetah, panther, team transporter, frisbee), ten badges and a reward table, so the map server gave
those to every hero; the client then stopped for about 250 s some 18 s after entry, sent nothing (frames over
5 s: `control_state.mapserver_responding` 0, `game.c:360`), typed commands were lost and the server dropped the
link after 100 s (`svrTickCheckDisconnect`, 400 unacknowledged reliable packets). Fixed in `2390bf03f`. Always
set for the client; for zone servers where the admitted MapServer has the unlock patch. Contract digest
`2fbc20a3…`; host check evidence regenerated (`tools/regen_host_checks.py` of the scratchpad). Auth bits are unchanged (still with "Unlock all content").

**3. Powers by set (client patch 0148, app).** State line `pset NAME` before the first listed power of a set;
160 powers (96). `CpHudState.powers()` rows `{name, key, set}`, `powerSets`, `powersOf`, `powerRows`,
`powerRowOf`; `CpHudView.drawEdit` shows one row of `powerRows` with the set's name, `showPowerSet`;
`CpHudEditor`: "Power set…" in the bar, the block menu's "A power of this hero…" by set.

**CI.** `switch` probe (heroes + return): `SwitchInteraction` in the first-hero session: quit to the list, the
other slot, Play, wait `hero_switched` 1, quit again, own slot, Play, wait `hero_switched` 2, then the reopen's
stuck, logout and save for hero 1; `switch_probe_validate` (`HERO_SWITCH_V1`). The plain return probe no longer
asks for the other hero.

| Run | What | Result |
| --- | --- | --- |
| 48244374121 | build at `9dccd5d44` | success; switch probe 48258689089: creation, reopen, second hero passed; first-hero failed "Reopen budget differs from the validated native character connection" (fixed: `SessionBudget.identity` follows a counted switch, `171e1700e`) |
| 48266523813 | switch probe, side branch `x86/probe-1404` at `171e1700e`, stock servers | both switches and the stuck recovery passed; host "Stuck recovery preceded the zone travel round trip" (fixed: the switch session uses `ReopenEvents`, `4c6bba69c`) |
| 48278045448 | build at `4c6bba69c` (creation sets by prefix: wrong) | success. Nine runs from it, seven failed: switch 48292991239 and 48303779765 (creation: typed `/quittologin` no effect), 48296601086 (first-hero reopen: `[Disconnect:TickCheck]` 100 s after `ResumeCharacter`, client "Lost connection to server"), 48308576907 (second hero: typed logout no effect); mission 48325510020 (reopen: TickCheck 100 s after resume); runtime 48343048152 and 48351047852 (reopen: typed `/stuck` no effect; client `ARMPORT_FRAME_RATE_V1 fps=0.04 frames=11` and `12 seconds=268`, `ARMPORT_WORKER_V1 cpu_user_ms=273450` and `272570`, after 18 s at 2.3 to 2.5 FPS). Passed: switch 48315882795, mission 48335519130. Nothing published |
| 48360627772 | build at `2390bf03f` (34 codes named) | success |
| 48381793996 | switch probe, trusted servers | success, first try. `HERO_SWITCH_V1`: THORHERO to HEROTWO (left rows verified, `LoginCount` 4; other before 1), HEROTWO to THORHERO (left rows verified, `LoginCount` 2), client `other_hero_entered` 2, `other_hero_refused` 0, final `LoginCount` 5 |
| 48391409725 | mission on the spare, `controller` | success, first try. `CONTROLLER_FOLLOW_V1` `52b1bea4` to `d78d26c9` in 0.204 s, answers 6, chat 1 / 0; `SCREEN_LAUNCH_V1` 1280x720 box [160,0,1119,719]; `SCREEN_DIALOG_V1` welcome answered, shown, gone; `MISSION_FINISHED_V1` arrival 8.865 s after map 915's server left; `RELOG_PROBE_V1` logins 2, `LoginCount` 1 to 3; `account_unlock.applied` [`ARMPORT_CREATION_SETS`], client `creation_sets` true |
| 48398358843 | trusted (APK source) | success, first try; zone 372.1 s / 20.2 s |
| 48405253896 | APK, published (full release, latest) | 94,102,104 bytes, sha256 `5693d6fdc9782f6422772c0ef095f09f67b5d1f8511e7dda99814a7e88af5bbd`, signer unchanged, downloaded and hashed; 54 guest files equal the commit; 17 of 106 entries differ from 14.0.3; `CityOfHeroes.exe` has "ArmPort heroes: another saved hero enters", `pset `, `ARMPORT_CREATION_SETS` and the code list (no `ctpshove`); `MapServer.exe` has the list; the dex `hero_switched` and "Power set" |

**The stall, as far as it is understood.** With frames longer than 5 s `commCheckConnection` answers
not responsive every frame (`timerCpuSeconds() - comm_link.lastRecvTime > 5`), `game.c` then sends no
input packet (typed server commands ride in it) and no acknowledgement; the map server drops a client with
400 unacknowledged reliable packets (`svrTickCheckDisconnect`). What the client computed for those four
minutes was not measured; the grants are the only difference between the two builds and the failures stopped
with them. The same mechanism would lose input on a device whenever the game stalls for more than 5 s.
Run 48170235092 (14.0.3, typed logout without effect) had no such stall in its log and stays unexplained.

Not shown: anything on a device; a formerly locked set chosen at creation (CI's heroes use open sets); the
`pset` lines read by CI (the state file is read, its sets are not reported; the app's grouping runs on a
desktop JDK); the arranger (no Android code in CI); a second hero in another zone (both CI heroes are in
Atlas Park); heroes that got the travel powers from the unpublished build exist only in CI.
Open: the vendor for veteran rewards and costume powers (free, Atlas Park and Mercy Island) is next; the
CI shortcuts offered on 2026-12-08 are not chosen; as in "14.0.3 (118)" otherwise. Sheet: `THOR-TEST-14.0.4.md`.

## 14.0.3 (118): the game follows the controller's bind file by itself; the app types nothing and waits for its word

**Owner, 2026-12-08 13:36 CST, 14.0.2 on the Thor.** "The resolution is working, no issues there.
When attempting to edit the consoleport ui, the movement worka, but after saving it the controls
mess up, the mouse doesnt engage mouse look, the chat box continuously gets typed into, its like
thw controls shift".

**Owner, 2026-12-08 22:53 CST, 14.0.3 on the Thor.** "The fix seemed to have worked." No export of a 14.0.3
session came with it (the two files attached are the 14.0.2 exports again, same sha256), so which of the
sheet's steps were tried (second save, B on an open chat line) is not known. The owner also asked which
implemented features still lack a Thor test, and for shorter CI and less release paperwork; no development
until answered.

**Owner, 2026-12-08 23:34 CST, 14.0.3 on the Thor (exports 20261209-052118 setup, -052137, -052846; screenshot of
the character list with "This launch is playing Prima ..." over Ralakar).** "Still no development, just analysis
for now with some things to keep in mind for the next step. For powers, there is A LOT that get unlocked with
veteran rewards. There should be a way to change the powers to drag and drop based on power set. Also for
veteran rewards, these should be offered from a specific vendor in game. The homecoming server made a VIP vendor
that you could purchase them from. We should do the same for the costume powers and such. Powersets at character
creation should always be unlocked. Also we need the ability to log out to character screen and play a different
character, I'm still blocked there. Otherwise it's looking better."
Exports: -052137 (hero 2, 1280x720, 60 FPS median): `binds_files` [`f500ddad`, 0 reloads], [`06c33e1f`, 1 reload]
(a Save, followed by the game; no `load_binds` in the lifecycle), `look_on` 7 after it; `one_hero_per_launch`
`other_hero_refused` 1 (the screenshot); ended "Actual CoH client exited" (the game's own Quit, known).
-052846 (hero 1): `binds_files` [`06c33e1f`, 0] (the saved layout loaded at entry), `look_on` 5; ended the same
way. Both carry `observation_failures` "Cache inventory: Linked private cache directory refused" (not looked
into). Asked for next, nothing built: (1) power picking grouped by power set; (2) veteran and costume powers from
an in-game vendor instead of all at once; (3) creation power sets always unlocked; (4) another hero from the
character list in the same launch (lift the 0.13.100 refusal).

**Export 20261208-193224 (14.0.2, Prima on Atlas Park, 1280x720).** `client_screen` 1280x720,
`created` 1280x720, the game's X window 1280x720; 58 to 67 frames a second delivered in the
world; 192.4 s from Play to the world. Lifecycle, counted from the hero's connection: 62.6 s
`held_input_released` (the menu, the arranger); 212.3 s `game_command_queued name=load_binds`,
`dispatch` in the same millisecond, `submitted` 3.242 s later (twelve taps of 240 ms and the
350 ms after the first Enter: the whole line went out); no second `load_binds`. Guest:
`controller_consoleport.client` `entry_on` 1, `entry_binds` 1, `entry_looks` 1, `look_on` 1,
`look_off` 1, `looks` one entry (`command`, 310 frames): after Save the game never ran
`stick_look` again, though CpInput presses CTRL+F11 (the same line in every bind file) 4.5 s
after `/bind_load` was asked for and again every 0.8 s, then 5 s. So binds did not run: the
chat line had the keyboard. The hero's position in the server's entity log does not change
after 19:28. Which key of the typed line went wrong is not in the export (the report keeps no
key log, the game's console no chat). The other export (193206) is the runtime setup.

**Cause (the design, not the key).** `CpBindFile.generate` gives the scheme's commands their
chords from the pool in `commands(scheme)` order (sets, then buttons, then rings): a swap of two
blocks exchanges their chords, an added or removed command shifts every later one, and about
twenty of the default scheme's chords are SHIFT+letter. `CpController.saveScheme` configured
`CpInput` with the new scheme at once, wrote the file and set `bindsDirty`; `refresh` then typed
`/bind_load` through the Commands route and set `loadedFor` when the request was accepted, not
when the game had loaded anything. A line that did not arrive whole left the game on the old
file (every changed chord runs another command) and, with the last Enter lost or an extra one,
the chat line open (binds do not run; SHIFT+letter chords are typed).

**Fix.**
- Client patch 0146 (`Game/src/UI/uiTray.c`, with `ARMPORT_HUD_ENTRY`): `armportHudBindsHash`
  (FNV-1a over the bytes of `<game folder>/keybinds.txt`, opened with all three share modes; 0
  for none, empty or 32 KiB and more). At the hero's entry the file is summed, then loaded; every
  second state poll afterwards (0.4 s) it is summed again and `bindListLoad(NULL, 1)` runs when
  the sum changed. `ARMPORT_HUD_BINDS_V1 hero=N hash=XXXXXXXX reloads=N`. State lines
  `bindsfile XXXXXXXX` and `chat 0|1` (`chat_mode()`).
- App: `CpBindFile.hash`, `CpHudState.bindsFileKnown/bindsFile/chat`, `CpFollow` (new, no
  Android classes): capable = the state names a loaded file for the hero in the world
  (`bindsFileKnown`, `bindsHero == heroId`); then `matched` = the game's sum is this scheme's.
  `CpController.refresh`: `input.setBindsReady(!follows||matched)`, look ready = `matched`, and
  the typed path returns while `follows`. Not matched while the state is read: the file is
  written again after 5 s, and after 12 s the wait is given up for that hero in that session and
  `/bind_load` is typed as before (`load_binds` in the lifecycle is that fallback now).
  `CpInput`: a command or a ring without `bindsReady` shows "The game is loading this layout";
  with `chatOpen` it shows "The chat line is open: B closes it", the look is not wanted, and B
  (no trigger) taps Escape and, 700 ms later if the line is still reported open, Enter. Natives
  (menu, keyboards, look switch) are not held back.
- Guest: `controller_consoleport.client.binds_files` (last eight `ARMPORT_HUD_BINDS_V1`).
- CI (`character_reopen_host_smoke.py`): after the five chords `binds_follow` writes a second
  file (CTRL+F3 "nop", CTRL+F5 "interact_nearest") beside the first and renames it over it,
  types nothing, and waits up to 30 s for the state's `bindsfile`; then CTRL+F5 and CTRL+F3 are
  pressed; the state is read while the chat line is open for the `/screen` request. Host
  (`require_controller_probe`, `CONTROLLER_FOLLOW_V1`): six answers (five and the moved chord),
  `follow.before` = the first sum, `reported` = `written`, `binds_files` = first with 0 reloads
  and second with 1, `chat` 1 with the line open and 0 in the world.
- Version 14.0.3 / 118; `CpFollow.java` in `ADDED_JAVA_SOURCES`.

| Run | What | Result |
| --- | --- | --- |
| 48150584853 | build at `a210d625e` | success (patch 0146 compiles for ARM64) |
| 48170235092 | mission on the spare, `controller` | failed in the creation session, before any controller step: the script's typed `/quittologin` (Enter, the line, Enter, at 2.2 FPS) had no effect; guest "Character logout delivery does not match this ready client or its save window"; no bind file exists in that session (`ARMPORT_HUD_BINDS_V1 hero=1 hash=00000000 reloads=0`). Not explained |
| 48175024861 | the same, again, nothing changed | success. `CONTROLLER_FOLLOW_V1`: first `52b1bea4`, written and reported `d78d26c9` after 0.407 s, client `binds_files` [first, 0 reloads], [second, 1 reload], answers 6 (five and the moved chord), chat open 1 / after 0. `CONTROLLER_ENTRY_V1` taken over 0.002 s after the connection; looks command yaw 126, command yaw 180, silent. `SCREEN_LAUNCH_V1` frame 1280x720, box [160,0,1119,719]. `SCREEN_FIXED_V1` fixed 1, asks 1, last 1280x720, kept 800x600; `SCREEN_DIALOG_V1` welcome answered, shown false (not found by OCR this time; report-only). `MISSION_FINISHED_V1` arrival 9.049 s after map 915's server left. `RELOG_PROBE_V1` logins 2, `LoginCount` 1 to 3 |
| 48181490837 | trusted (APK source) | zone 377.4 s / 20.5 s |
| 48187805140 | APK, published (full release, latest) | 94,093,912 bytes, sha256 `cf2ffb4cc4eea4df2f69e1da51f0b0cdd9313af39ff003713fbf6a299d2f5d6c`, signer unchanged, downloaded and hashed; 54 guest files equal the commit; 13 of 106 entries differ from 14.0.2; the client has `ARMPORT_HUD_BINDS_V1 hero=%d hash=%08x reloads=%d`, the dex `CpFollow` and both hints |

A guess, not shown: `uiChatStartChatting(..., bGobbleFirst)` drops the next key in the buffer
when the key that opened the line is no longer there in that frame; a dropped "/" would send
the rest as chat text. It would fit a line that "arrives" without effect (the Thor's Save, CI
run 48170235092, the one CI logout without a save of 46560073691), but not by itself an open
chat line.

Not shown: anything on a device; the arranger and its Save (no Android code in CI);
`CpController.refresh` itself (pins; `CpFollow`, `CpInput` and `CpHudState` run on a desktop
JDK); B on an open chat line against the real game (Escape then Enter is from reading
`chatEditInputHandler`); the left stick's W A S D into an open chat line (not held back); the
12 s fallback; the cause of the typed line's failure. The other typed lines are unchanged
(`/quittologin` of Save and log out, the Commands tab, the keyboard dialog, the FPS buttons).
Open: as in "14.0.2 (117)". Sheet: `THOR-TEST-14.0.3.md`.

## 14.0.2 (117): the launcher kept the game's window at 800x600; the size is kept at the launch's, and chosen for the next launch

Owner, 2026-12-07 17:27 CST, 14.0.1 on the Thor (storage report 20261207-201302, exports
20261207-232528 setup and -232545 play, a screenshot of 17:23): "The storage fix worked great,
much better. The resolution however, did not. The screen is off center, see screenshot and
fix".

Then, 20:16 CST, after my suggestion to use the app's own
setting on 14.0.1: "i tried that and it didnt work" (screenshot 20:15: "1280 x 720 (wide)" in
the Options list, the frame 1280x720, the picture 800x600 in the corner, measured to the
pixel).

**Cause.** `android/native/client-launcher.c` `position_owned_window`: every pass of the
launcher's loop put the game's window (class `CrypticWindow`) back to 0,0 800x600
(`SetWindowPos(..., 800, 600, SWP_NOZORDER|SWP_NOACTIVATE|SWP_ASYNCWINDOWPOS)`). 14.0.1 gave
the launcher `-screen W H` and left this guard. So at any other size, from the app's setting
or from the game's options, the X display had the size and the game's window (and with it
the GL window) was 800x600, showing the lower left 800x600 of a picture laid out for the
size. Found in CI, not by reading: probe branch `x86/probe-1402`, run 48003530049, four
launches at 1280x720 with the X window tree from the guest and Wine's `+x11drv,+xrandr,
+x11settings` lines: the game's window is created and configured at 1280x720, X confirms it
(`window_configure_notify ... (0,0)-(1280,720)`), then `X11DRV_WindowPosChanging ...
swp_flags 0x5016 ... (0,0)-(800,600)` arrives, again after each of the game's own steps to
1280x720. A launch in which the guest resized the X windows filled the display; unmanaged
windows (registry `Managed=N`) did not. Two causes I named before that were wrong: a missing
window manager holding Wine's request back (17:27 analysis); the picture keeping the size the
window was created at (20:16 analysis, commit 46501a42c).

**Exports of 14.0.1.** `client_screen` asked 800x600 in the session of 23:17 UTC; 1280x720
was chosen in the game's options; `source_width`/`source_height` 1280x720;
`observed_windows` at the end lists the game's X window at 800x600. Also: storage
73,604,110,336 bytes removed in 691,212 entries after one 66 s scan, `failures` empty,
34.8 GB allocated after; `entry_on` 1, `entry_binds` 1, `entry_looks` 1, first look
`command` after 2,589 frames (yaw 160); Prima on Atlas Park 258.3 s Play to world,
`native_ready_to_observation_ms` 1394 (67,479 on Dec 7), `ready_records` console 7, entity
log 0; frame rate median 51.8 of 45 samples.

**Fix.** Launcher: the guard keeps the launch's size (`owned_width`, `owned_height` from
`COH_CLIENT_SCREEN`). Client patch 0145 (`ARMPORT_SCREEN_FIXED=WxH`, the launch's size, set
by the guest for every ARM64 launch; `ARMPORT_SCREEN_SIZES` = the six sizes): `windowInit`
creates the window as a popup at 0,0 WxH (`ARMPORT_SCREEN_V1 created=`); in
`checkFullScreenToggle` the start-up's own steps to WxH and to full screen pass (the settings
of the last run are applied before the command line: the first version of the patch took
1024x768 of a new profile for the launch's size and undid the step to 800x600, run
47964948506), any other size, a switch to a window, or another refresh rate once WxH is
reached, is undone; for a size or mode request the client prints `ARMPORT_SCREEN_V1
asked=WxH kept=WxH mode=N` and shows a dialog (`DLGFLAG_NO_TRANSLATE`): "The screen size is
set when the game starts. The next launch will use W x H." or "... The launcher does not
offer W x H. Choose a size on its Options tab."; `/screen` moves the window only to the
launch's size. Guest: `client_screen.game` = `{fixed, asks, last, offered, created}`;
`COH_SCREEN_PROBE_MODE` (CI only) records the X window tree and, with "trace", Wine's lines.
App: `ClientRuntime.adoptGameScreen` (in `publish`, ARM64 client only) saves an offered
`last` as preference `client-screen`; report field `game_screen_adopted`;
`ClientActivity.syncClientScreen` shows it in the Options list; `COH_CLIENT_SCREEN` is passed
as 800x600 unless the ARM64 client is chosen (the x86 launcher in the APK is the donor's and
passes `-screen 800 600`).

**CI.** Host: `SCREEN_LAUNCH=(1280,720)`, one launch right after the creation session when
the controller probe is on (`COH_SCREEN_LAUNCH_PROBE=0` switches it off): handshake, frame
at the login screen, `content_box`, the X window tree (`SCREEN_TREE_V1`), stop; required:
frame 1280x720, box right edge >= 1000, bottom >= 700, top <= 20, >= 20,000 lit pixels
beyond x 800 and below y 600. Controller probe: `/screen 1280 720` typed in the world after
a new hero's "Welcome!" dialog is answered ("None"); required: `client_screen.game` fixed 1,
asks 1, last 1280x720, offered, frames 800x600; the dialog is reported
(`SCREEN_DIALOG_V1`), not required. Frames are printed as `ARMPORT_FAILURE_FRAME_V1`.

| Run | What | Result |
| --- | --- | --- |
| 47964948506 | mps at 51ac80baf (patch v1) | failed: 63 x `asked=800x600 kept=1024x768`, creator not reached (the patch took the settings' 1024x768 for the launch's size) |
| 47984060425 | mps at 7f7bf50c1 | everything passed but the host's exact-dict check; launch at 1280x720: box [160,0,799,599] = the Thor's picture |
| 47996182255 | probe-1402, window created at size and old creation | both box [160,0,799,599]: the creation size is not the cause |
| 48003530049 | probe-1402, four launches (as built, guest resizes X windows, `Managed=N`, Wine trace) | as built and unmanaged: corner; resized by the guest: box [160,0,1119,719]; trace: `WindowPosChanging ... (0,0)-(800,600)` `swp_flags` 0x5016 after each 1280x720 |
| 48010864107 | probe-1402 at 216e9d76f, launcher fixed | `SCREEN_LAUNCH_V1` frame 1280x720, box [160,0,1119,719], game window and GL child 1280x720; `SCREEN_FIXED_V1` kept 800x600; dialog shown, gone after OK |
| 48016584265 | build at `67638b662` | success on attempt 2 of `server-run` (attempt 1: "Reviewed archive identity differs", a damaged artifact download) |
| 48036785533 | mission on the spare, `controller` | success. `SCREEN_LAUNCH_V1` frame 1280x720, box [160,0,1119,719], `beyond_800` 229,203, `below_600` 100,387, ready 45.6 s; `SCREEN_FIXED_V1` fixed 1, asks 1, last 1280x720, offered, created 800x600, frames 800x600; `SCREEN_DIALOG_V1` welcome answered, shown, gone. `CONTROLLER_ENTRY_V1` taken over 0.002 s after the connection; looks: command yaw 126, command yaw 216, silent 0; chords 5; pictures 5. `MISSION_FINISHED_V1` arrival 5.607 s after map 915's server left. `RELOG_PROBE_V1` logins 2, `LoginCount` 1 to 3 |
| 48042399650 | trusted (APK source) | zone 370.9 s / 19.8 s |
| 48048508898 | APK, published (full release, latest) | 94,089,816 bytes, sha256 `d6fb65da67e18602cc2453ef3dcb254eb2576b0044eceeb78725a2637be2e483`, signer unchanged, downloaded and hashed; 54 guest files equal the commit; 15 of 106 entries differ from 14.0.1; `armport-launcher.exe` in it has one `mov w,#800` and one `mov w,#600` fewer than 14.0.1's (2 and 2 for 3 and 3: the guard's constants); the client has the three `ARMPORT_SCREEN_V1` lines and both messages |

The login picture is 4:3 and the game centres it at a wide size (160 dark pixels left and
right at 1280x720): box x 160..1119 is "filled" there.

Not shown: anything on a device (the Thor's driver at a larger size, touch, the HUD's place,
frame rate); the game's options window itself (`/screen` goes through the same
`checkFullScreenToggle`); `adoptGameScreen` and the Options list on Android (desktop-Java
pins); any size but 1280x720; the hero in the world at 1280x720 (the launch stops at the
login screen); a live size change with the fixed launcher (not tried: the game still keeps
its size); the x86 client at another size; the i686 reference build of 0139 to 0145; two
heroes, base and account probes. Open: as in "14.0.1 (116)", and `gpu-probe-prefix-*`
(7 x 0.97 GB on the Thor) is not in the storage sweep. Sheet: `THOR-TEST-14.0.2.md`.

## 14.0.1 (116): arrange the controller HUD, side colours, look at entry, one-scan storage, game screen size

Owner, 2026-12-07 00:27 CST, 0.13.100 on the Thor (exports 20261204-032709 setup, -032742
play, 20261207-060612 play; storage report 20261204-033439; a screenshot of the game's
options at 1280 x 720 under "Session finished"): what each controller block holds, by drag
and drop or a menu ("power slot 1 ... on action bar 1/2/3"), "preferably both similar to how
console port does it"; "a lag between when the character entered the world and when I could
effectively use mouse look. Preferably this would be initiated prior to world entry"; storage
"blocked", "requires a full scan every time", "only removes part of it"; "I tried to switch
the screen to 1280x720 - this caused the session to crash"; the add-on "repositioned",
villains red, heroes blue, "maybe ... an opacity", "ultimately this will replace the power
bars"; "release this as a main release as version 14.0.1". The version name is the owner's;
the version code goes on (116). Tag `coh-atlas-gameplay-v14.0.1`, `--latest`, not a
pre-release.

**Exports.** Dec 7 (Prima, Atlas Park): app error "Local display connection failed: RFB
framebuffer size exceeds bounds: 1280x720" (`InteractiveRfbClient` took at most 1024x768);
client connected 06:02:19, hero observed 06:03:26 (`native_ready_to_observation_ms` 67479:
`character_zoning.native_ready_record` used `legacy_ready`, the entity log, for map 1);
binds typed at +370.8 s, look 4.5 s later; Play to world 363 s (the early zone was 71, the
last saved hero's; Prima's is 1). Dec 4 (Ralakar): passed, 188 s, `look_on`/`look_off` 7,
`icons_written` 41. Storage report: `complete` false, `cleanup_allowed` false, "errno=13
... at m2/runtime-6e58e908458ad4fd/rootfs/opt/coh-navigation" (a PRoot mount point folder
without permissions), 59.1 GB allocated in 1,117,467 entries, `client_state` 38.5 GB, old
runtimes 11.3 GB counted before the stop, 59 candidates. Guest `state_inventory`: 51
`local-login-server-*`, 45 `-zones`, 9 `-atlas-park`, 20 `character-map-payload-*`, 7 + 4
`character-server-data-*`, 2 `shared-server-data-*`. Also: Primalist `Upheaval` (Hunter,
Primal, Prowler forms) are PowerRedirectors without valid powers (server log; game data);
`ServerDataCache` makes no new copy at 16 generations (11 there).

**Screen size.** `COH_CLIENT_SCREEN=WxH`, one of 800x600, 1024x768, 1280x720, 1280x960,
1600x900, 1920x1080 (the same list in `diagnostic.CLIENT_SCREENS`, the launcher's
`client_screens` and `ClientInput.SCREENS`; anything else is 800x600). The guest starts
Xvnc with that `-geometry`; `armport-launcher.exe` passes `-screen W H`. App: preference
`client-screen` (Options, "Game screen size for next launch", only while idle);
`InteractiveRfbClient` and `ClientInput` take frames up to 1920x1200, so a size chosen in
the game's own options is followed. The evidence capture is the top-left 800x600 (all of a
smaller desktop); the app's PixelCopy samples stay 800x600.

**Look at entry** (client patch 0144). `ARMPORT_HUD_ENTRY=N` (from `COH_CONSOLEPORT_LOOK`,
the app's saved look setting: "0" binds only, 60 to 360 a speed): in `armportHudStatePoll`,
for each new hero id in the world, `bindListLoad(NULL, 1)` and `inpArmportStickLookEntry(N)`
(cursor to the window's middle, look on, 4,000 ms of counted time before the silence watch
of 0143 applies; the first pointer change ends the grace). Lines `ARMPORT_HUD_ENTRY_V1 on=1
look=`, `ARMPORT_HUD_ENTRY_V1 hero= binds=1 look=`, `ARMPORT_STICK_LOOK_V1 entry=1 speed=
grace_ms=`; state lines `binds ID` and `side 0|1|2`. App: `CpController` writes the bind
file when the session starts and takes `binds ID` for the typed `/bind_load` (which stays as
the fallback and for changed binds); `CpInput.lookTick` adopts a look the game reports.
Guest: `owned_console_ready(1, ...)` before `legacy_ready` for Atlas Park.

**Arranging, colours, place** (`CpHudEditor`, `CpHudView` arrange mode, `CpScheme` `x`, `y`,
`theme`). Setup, "Arrange the controller HUD (on the game)": tap a block for a menu (tray
slot, a power of this hero from the `power` lines, another action, a ring, a power or an
inspiration by name, nothing); drag block onto block to swap; drag a power from the row
onto a block (`power:NAME`); drag elsewhere to move the HUD (`x` up to 0.5, `y` up to 0.85
of the view); size, opacity, colours in the bar. Colours follow `side` (hero 0xff3399ff,
villain 0xffd23c3c, Praetorian 0xff9a9aa6) unless `theme` says hero or villain.

**Storage** (`StorageSweep`, `StorageSweepFiles`, `ClientService.STORAGE_SWEEP`,
`STORAGE_SWEEP_REMOVE`, `ClientActivity.showStorage`). One scan, tolerant of unreadable
folders (`Fs.open` = chmod 0700 and retry); items `runtime:<name>`, `sessions`,
`server-data`, `server-programs`, `reports`, `downloads` (not ticked); removal of the ticked
items from the plan without a rescan, each path checked by `allowed(item, path, current
runtime)`, going on past failures and listing them. Kept: newest 2 sessions, newest 3
reports, generations the last 3 sessions used, the newest payload. `StorageAudit` stays for
its other callers.

**CI at `d210da4cd`** (pack run 46808367434, 1.2.0, unchanged; `8659c16c0` is the same code
with one wrong word in the release notes, its build 47773062687 cancelled while queued):

| Run | What | Result |
| --- | --- | --- |
| 47773192265 | build | success (0144 compiles, ARM64) |
| 47788392571 | trusted (APK source) | zone 367.0 s / 23.6 s |
| 47794609592 | mission on the spare, `controller` | success. `CONTROLLER_ENTRY_V1`: 0.002 s after the connection the state had `look 1`, `binds 1`, `side 0`; taken over, `look_while_held` 1, `look_after_off` 0; client `entry_on` 1, `entry_binds` 1, `entry_looks` 1. `looks`: command 18 frames yaw 108 pitch 0 (the entry look, 2 s at full push), command 14 frames yaw 198 (4 s), silent 8 frames yaw 0. No `/bind_load` typed; five chords `interact_nothing` 5. Pictures 5 written. `MISSION_FINISHED_V1` arrival 9.692 s after map 915's server left. `RELOG_PROBE_V1` logins 2, `LoginCount` 1 to 3. `ready_records` from the console 2 and 33, entity log 0 |
| 47800620135 | APK, published (full release, latest) | 94,085,720 bytes, sha256 `407aabde05065cd24754c78bd2278978219b5c3ba938c3826d67ae7bd6ed5e43`, signer unchanged, downloaded and hashed; 54 guest files equal the commit; 18 of 106 entries differ from 0.13.100; descriptor in the APK `13660e1a…332d` |

Not shown: anything of the Android side (arranger, storage screen, colours, the size list:
desktop-Java tests with stand-ins for Android's views and for the file system); the game
started at another size than 800x600 or switched while it runs (no CI path: the host script
reads fixed places; tests: the receiver accepts 1280x720 mid-stream, the three size lists
are equal, the launcher's parser compiled with gcc); `owned_console_ready(1)` in the Thor's
case, a hero on Atlas Park while another zone is the early one (CI's Atlas hero already went
through the console route; `test_stock_travel` only); `side` 1 and 2; the x86 client at another size (`assets/runtime/client-launcher.exe` in the
APK is the donor's and still passes `-screen 800 600`; only `armport-launcher.exe` in
`armport-client.zip` has `-screen %d %d`, checked in the published APK); the i686 reference
build of 0139 to 0144; two heroes, base and account probes. Open: Play to world 363 s for a
hero who was not saved last (the early zone is the last saved hero's); the look is not
restarted by the game when the same hero returns from the character list (the app does it);
the game's own trays are still drawn; the 16-generation limit of `ServerDataCache`; sweep
items do not cover `gpu-probe-prefix-*`, `armport-native-*`, `armport-client-*`,
`gpu-profile-*` (the plan's `kept` and `largest_kept_session_area` show their size in the
next export). Sheet: `THOR-TEST-14.0.1.md`.

## 0.13.100 (115): the game's pictures on the controller HUD; mouse look

Owner, 2026-12-03 13:46 CST, 0.13.99 on the Thor (exports 20261203-194010 setup, -194024
play, and a screenshot of the HUD): "The implementation of the controls is great, but we
need to tweak it a bit. I would like powers to maintain the graphics you would see
normally. I also need a way to alternate the cursor from a mouselook mode and a free cursor
mode. I know with other controls that utilize mouse look, the cursor needs to pin itself in
the middle and hide itself while in mouselook mode, so implement something similar here".

**Export (0.13.99, play).** Layer on, binds linked, `load_binds` typed; Interact twice,
nothing in reach; one return from the character list counted (`logins_in_session` 2, left
19:38:42, resumed 19:39:15); 60 FPS median of 88 samples. The session ended through the
game's own Quit ("ArmPort dialog: QuitNow", client exit 0): the app reports that as failed
and verifies no save. Not changed; offered.

**Pictures** (client patch 0142; `CpIconStore`, `CpHudState`, `CpHudView`, `CpController`).
The client writes `consoleport-icon-KEY.rgba` beside the state file: `COHICON1`, width,
height (u16 LE), four zero bytes, RGBA rows from the top; KEY is the sprite's name in lower
case (`[a-z0-9_-]{1,40}`). `armportAtlasSpritePixels` (textureatlas.c) loads the raw
texture on the main thread, copies and unloads it; a texture still queued is left for a
later poll (`load_state[1] != TEX_LOADED`: `texUnloadRawData` asserts otherwise). At most
two files per 200 ms poll. State lines: `icon KIND SLOT KEY` (powers, inspirations, macros),
`power KEY NAME`, `insp KEY NAME`; `ARMPORT_HUD_MAX` 12288. Client line
`ARMPORT_HUD_ICON_V1 key= width= height= written= total= refused=`. The guest removes the
files at launch. The app reads them on its reader thread (up to five tries, 2 s apart) and
draws them clipped to the slot's circle; initials until a picture is there.

**Mouse look** (client patch 0143; `CpLook`, `CpInput`, `ClientSurface`, `ControllerManager`).
The app's pointer is absolute (RFB), so a held stick cannot keep sending motion. Command
`stick_look N` (0 off, 30 to 720 degrees a second) sets `control_state.canlook`;
`armportStickLookFrame()` in `inpUpdate` replaces the mouse's motion with a rate read from
the cursor's offset from the window's middle: reach = two fifths of the client height, rest
= a tenth of that, yaw N, pitch 0.6 N. The lowest bit of each offset is a 2-bit counter the
app steps about every 120 ms; unchanged cursor time is counted in frames (at most 100 ms
each): 400 ms without a change stops the turning, 1,500 ms ends the look (`why=silent`), so
a menu, a closed app or a switched-off layer cannot leave the camera turning. Lines
`ARMPORT_STICK_LOOK_V1 on=1 speed=` / `on=0 why=command|game|silent frames= yaw= pitch=`;
state line `look 0|1`. App: chords CTRL+F11 (`stick_look <speed>`) and CTRL+F12 (`stick_look
0`), pool 70 of 72; the pointer is parked at the middle before the on chord and the cursor
hidden while parked; `native:LookToggle` on R3 (nearest enemy to LT + R3; 0.13.99 schemes
are migrated by `Draft.addLookToggle`); settings `look` (default on) and `lookSpeed` (60 to
360, default 180); a dialog (`ui 1`), the app's menus or a touch free the cursor.
The game's default profile already strafes on A and D, so the left stick needed no change.

**CI at `96e38c197`** (pack run 46808367434, 1.2.0, unchanged):

| Run | What | Result |
| --- | --- | --- |
| 47198193909 | build | success |
| 47218822023 | trusted (APK source) | zone 382.8 s / 24.6 s |
| 47225104159 | mission on the spare, `controller` | **failed** on "The stick look did not follow its chords": both looks `why=silent`, 4 frames, yaw 0. The script's actions are RFB frames apart (seconds in CI) and it sent no pointer event between them, so the client's watch ended the look before the turn. Before that: `icons_written` 5, `icons_refused` 0, 15 `icon` and 5 `power` lines, 5 pictures valid 32x32, first `archery_quickarrow` (printed, decoded, viewed: correct); `MISSION_FINISHED_V1` `ended` [915, exit 0], `server_left_first` [`returned`, 8.922 s] |
| 47232827294 | `controller`, own servers, on `x86/probe-100` (`dc164a523`: the look as one self-timed action with a pointer event every 0.1 s; client and data of build 47198193909) | success. `CONTROLLER_LOOK_V1`: `look 1` after 0.10 s; 4.07 s at offset 240, 40 pointer events: first look `why=command`, 19 frames, yaw 234, pitch 0; off after 0.10 s; second look `why=silent`, 5.3 s after the last event; pictures as above; `RELOG_PROBE_V1` one counted row, `LoginCount` 1 to 3 |
| 47238012172 | APK, published | 94,057,048 bytes, sha256 `f7e9339dd29d568ffed9a6514c1d1f95573e439f357b0f91e2d09dccc1d72abb`, signer unchanged, downloaded and hashed; 54 guest files equal the commit; 13 of 106 entries differ from 0.13.99; descriptor in the APK `13660e1a…332d` |

234 degrees in 4 s is 13 frames of 18 degrees: CI's client draws about three frames a
second and a frame counts at most 100 ms. Below 10 FPS the turn is slower than set.

Not shown: anything of the Android side (the parked pointer, the hidden cursor, R3, the
pictures drawn, the settings: desktop-Java tests only, with the real `ClientSurface`); how
the look feels at 20 to 60 FPS; inspirations' and macros' pictures (the CI hero has none);
the i686 reference build of 0139 to 0143; two heroes, base and account probes for this
version. Open: the app's menu ends the look (it returns about a second after closing); the
game's own Quit ends the session as failed; a picture that failed five tries is not asked
for again until the state changes. Sheet: `THOR-TEST-0.13.100.md`.

## 0.13.99 (114): the controller layer, and the character list in a session

Owner, 2026-12-03 00:25 CST, 0.13.98 on the Thor (exports 20261203-060353 play, -060332
setup): "I did have to restart the mission but completed it successfully and returned to
mercy island after the fix." Asked for: the controller layer staged in PR 13 ("make sure
there is a function to bring up the keyboard in one of the radial menus", "review and
correct any potential bugs"), and "if i switch heroes mid session by using the in game log
out to character screen, will there be any issues? If so, please rectify that."

**Export.** `missions.server_left_first`: `returned`, 8.814 s; navigation data reused
(879 beacons); `committed_save_observed: true`. 0.13.98's fix works on the device.

**Controller layer** (`4b96ffe2d` as staged, `71bb68aa8` review). Design, the findings of
the review and what was added: `docs/consoleport_controller_handoff.md`, section 0. In
short: `Cp*.java` (off by default: Setup tab, prefs key `consoleport-controller`); commands
reach the game as spare key chords bound by a generated file (`files/s/consoleport-keybinds.txt`,
linked as the client's `keybinds.txt`, loaded with `/bind_load` for each hero that enters);
client patch 0139 `/interact_nearest`, 0140 the HUD state file (`ARMPORT_HUD_FILE`); the
keyboard is `native:ChatEntry`, top of the Windows ring and LT + L3.

**The character list in a session.** Before: the hero could quit to the list and enter
again, and the save check at the end failed (`LoginCount` was one more than expected);
entering with another hero left the session following the first.
- Same hero (`ca80d2e17`, `83fdbfa3f`, `2aa1c0093`): `character_zoning` counts a login when
  the hero's "[Disconnect:Logout timer expired]" line stands on the map he left between the
  last arrival and a resume line (`_poll_reentry`, `_note_resume`, `_settle_resumes`;
  pending up to `REENTRY_LOGOUT_SECONDS = 150`). `character_reopen.logins_in_session`,
  `character_zoning.reentries[]`; the save check expects `before + logins_in_session`
  (guest `local_character_server`, app `ClientRuntime`). A resume without that line leaves
  an uncounted row (`no_logout_line_before_this_resume`) or, when it is the arrival's own
  line, none.
- Another hero (client patch 0141, `ARMPORT_ONE_HERO=1`): the client remembers the hero
  that entered (`armportRememberLaunchHero` in `quitToLogin`) and refuses any other slot
  with a dialog ("This launch is playing %s. …"). Making a hero there gets the same
  dialog, and the delete button is off. Not followed: that needs the guest's save check, baselines and zone
  bookkeeping and the app's state rebound to the other hero while the game runs.

**CI probes** (workflow at the 25-input limit: values of `single_player_probe`):
`controller` (bind file, `/bind_load`, five chords, state file; plus the return probe) and
`switch` (heroes probe with the return probe; the last session asks for the other hero).
Lines: `CONTROLLER_PROBE_V1`, `RELOG_PROBE_V1`.

**What the first chain found** (build 47060501976 at `83fdbfa3f`):
- 47081651651 (mission run) failed on a second, uncounted row: the mission arrival was
  read from the DbServer's status 0.93 s before the mission server's own resume line, which
  then looked like a return. `2aa1c0093`: the first line after an arrival read without its
  line is the arrival's (`stock_own_line_due`), and a logout before such an arrival is
  settled against the map that was left.
- 47088145838 (two heroes): refusal and message seen; then the script could not read the
  first hero's name while the other row was selected. `a7e5f3d7d`: it clicks the hero's own
  row first.
- 47098674682: both return probes passed; `heroes_probe_validate` still expected one login.
  `3d8576989`.

**CI at `3d8576989`** (pack run 46808367434, 1.2.0, unchanged):

| Run | What | Result |
| --- | --- | --- |
| 47121246029 | build (attempt 2; attempt 1: an artifact download stalled into the job's 20 min limit) | success |
| 47149445455 | trusted (APK source) | zone 370.5 s / 24.5 s |
| 47157146785 | mission on the spare, `controller` | `CONTROLLER_PROBE_V1`: 5 chords, `interact_nothing` 5, `interact_found` 0, binds linked, state file 438 bytes, 0.94 s old, `game` [1, 1], 3 trays, 15 slots; `office_30_layout_01_02` `installed_verified_graph` (bucket 13, 1,612 beacons, 0.053 s), ready 2.105 s (spare loaded 105 s before); `MISSION_FINISHED_V1`: `ended` [915, exit 0], `server_left_first` [`returned`, 9.599 s]; `RELOG_PROBE_V1`: one row, counted, console route, `LoginCount` 1 to 3 |
| 47109731222 | `switch` (client and data of build 47060501976; client source unchanged since) | reopen: one counted row (entity-log route), 1 to 3; first-hero: `other_hero_asked`, `other_hero_refused` 1, message found, one counted row, 3 to 5; all four sessions verified their saves |
| 47164455795 | APK, published | 94,040,664 bytes, sha256 `8386e1f19f18c740d4e5f1927273bdb7fcfe58ef5f0e1fdf0abe59cd75a1e585`, signer unchanged, downloaded and hashed; 54 guest files equal the commit; 15 of 106 entries differ from 0.13.98; descriptor in the APK `13660e1a…332d` |

Not shown: anything of the Android side of the controller layer (gamepad events, the HUD's
drawing, the bindings editor, the keyboard dialog: desktop-Java tests only); `/interact_nearest`
finding something; recharge and toggle display; the i686 reference build of 0139 to 0141
(`armport-reference` not run); a hero refused on the Thor; base and account probes for this
version. Open: Save / log out pressed while the list shows types into the list; geometry
doors need the cursor. Sheet: `THOR-TEST-0.13.99.md`.

## 0.13.98 (113): leaving a finished mission ended the session

Owner, 2026-12-02 15:15 CST, 0.13.97 on the Thor (exports 20261202-211306 play,
-211351 setup): "I was able to do the mission, nav data worked and npcs and pet were
able to move, but after doing mission objectives and leaving, it crashed to the
launcher menu immediately".

**Export.** Pack 1.2.0 complete on the device (`navigation_map_pack.complete: true`,
no missing part: the Android import of Part-2 and Part-3 worked).
`hidden_longbow_base`: `installed_verified_graph` (bucket 29, 879 beacons, 0.139 s),
`beacons: loaded`; own spawn, ready in 30.1 s (the hero took the door 28 s after
arriving in Mercy Island, before a spare existed). First Thor report of NPCs and a pet
moving inside a mission. Then: 21:12:41.2 mission server 915 "Mission Completed",
"0 players in map", "Quitting:" (exit code 0); 21:12:41.4 map 71 "Reading player.txt";
21:12:42.9 session failed "Atlas exited during character creation".
`committed_save_observed: false`: the hero's state after the stop is not in the export.

**Cause.** Upstream `svr_player.c svrCheckMissionEmpty`: an empty mission whose
`MissionCompleted()` is true shuts its server down at once; an unfinished one lingers.
`local_character_server.health()` required the process of the map the hero is counted
in to be alive, and the hero's arrival in the zone had not been observed yet. CI never
saw it: its probe left unfinished missions.

**Fix** (`6a6d421b7`, `8d1d58216`):
- `health()` calls `map_process_exited()` (base: the old failure).
  `character_zoning` overrides it: for a mission map with exit code 0 it records
  `missions.server_left_first[]` (`map_id`, `utc_ms`, `returned`, then `to_map_id`,
  `seconds_until_arrival`), emits `mission_server_left`, and waits up to
  `MISSION_RETURN_SECONDS = 300` for `_stock_arrival`; time in which a zone server is
  starting (`stock_starts`) is not counted. Any other exit code, and any non-mission
  map, fails as before. `health()` also ticks missions when a non-active mission map
  is owned, so `missions.ended` fills promptly.
- Probe: `character_reopen_host_smoke` types `/completemission` after the mission
  trip and before `/exitmission`; `interactive_host.require_finished_mission` prints
  `MISSION_FINISHED_V1` and requires an `ended` row with exit code 0, one return, and
  every `server_left_first` row `returned`.
- The first wait was 120 s. Probe 46974448234 (own spawn) saw the arrival 79.6 s after
  the server left: own-spawn CI runs detect a return that late (72-83 s in earlier runs
  with unfinished missions; 8-9 s with the spare), so the wait became 300 s.
- Tests: `test_stock_travel` (`test_a_finished_missions_server_may_leave_before_the_heros_return_is_seen`,
  `test_the_wait_for_the_return_ends_and_other_exits_fail_as_before`),
  `test_mission_navigation_probe` (`test_a_finished_mission_must_end_its_server_and_the_hero_must_be_back`),
  `test_character_reopen_host` (command order).

**CI at `8d1d58216`** (version commit `432c0d752`; pack run 46808367434, 1.2.0, unchanged):

| Run | What | Result |
| --- | --- | --- |
| 46981906569 | build | success |
| 47001921559 | trusted (APK source) | zone 373.5 s / 23.7 s |
| 47006807606 | finished mission, spare on | spare 1 `assigned` map 915 (loaded 51.9 s before the request), `office_30_layout_05_02` `installed_verified_graph` (bucket 4, 1,240 beacons, 0.050 s), `beacons: loaded`, ready 2.32 s; `MISSION_FINISHED_V1`: `ended` [915, exit 0], `server_left_first` [`returned`, to map 1, 8.219 s], 1 arrival, 1 return; zone 178.1 s / 81.1 s |
| 47011513110 | finished mission, own spawn | `office_30_layout_02_02` `installed_verified_graph` (bucket 25, 2,284 beacons, 0.105 s), `beacons: loaded`, spawn to ready 69.9 s; `ended` [915, exit 0], `server_left_first` [`returned`, to map 1, 79.551 s], 1 return; zone 206.4 s / 86.7 s |
| 47016527937 | APK, published | 93,991,512 bytes, sha256 `cd43efea572096b1c301ca2e1f8c3bf6b9e424f20477c819ece743ab469d049b`, signer unchanged, downloaded and hashed; 54 guest files equal the commit; 13 of 106 entries differ from 0.13.97 (`character_zoning.py`, `local_character_server.py`, manifests, rebuilt archives); descriptor in the APK `13660e1a…332d` |

Not shown: a mission finished by play (CI uses `/completemission`: rewards, the exit
prompt and the contact were not looked at); the hero's state after the stop on the
Thor; a second mission in one launch; a hero in a large (series-b) map; base and
account probes for this version. The 79 s return latency of own-spawn CI runs is
unexplained (it predates this change). Sheet: `THOR-TEST-0.13.98.md`.

## 0.13.97 (112): navigation data for the large mission maps

Owner, 2026-12-01 10:42 CST, to the question in the 0.13.96 sheet (all 276, some
groups, or none): "Start the large maps now".

**Generation.** Run 46694687415 at `740a3fecd`: `mission_select=large`,
`mission_batches=64` (4 or 5 maps and 12-13 MB of map text a batch),
`mission_map_timeout=9000`, generator reused from 46552840398. 276 attempted: 274
passed, 2 failed, 0 not attempted; 10,714,854 beacons, 2,462,969,432 graph bytes;
batches 0.2-3.8 h (56 h in all, 10.4 h of wall time at 8 jobs); generation 82-548,029
beacons, median 221 s, longest 7,778 s (`iom_st_martial_yinfinale`, 117.6 MB). My
estimate for the owner (30 h, 4-7 GB) came from the largest `small` maps and was about
three times too high in time and five in size. The two failures are
`v_mayhem_peregrine_island` and `v_mayhem_talos_island`: `beaconHostMissingGroup`,
group `Streets/shoreline/piers/_pier_stripe_90in_sm_strps`.

Batch 21's job failed before generating ("Zone archive pin differs": a corrupt
download of `armport-zones.tar.zst`); `rerun-failed-jobs` ran it again and it passed
4 of 4. GitHub then held five records for that job's second attempt: 143168824513
(completed, success) and four that stay `queued` (143168824286, …432, …451, …549);
the default listing (`filter=latest`) shows …549. The pack job read that listing and
would have dropped the batch without a word. It now asks with `filter=all`, and
`collect_missions` counts a batch when any completed record of its job passed
(`4ea9f94a6`; `test_mission_pack`
`test_a_batch_that_passed_on_a_rerun_counts_whatever_else_github_lists_for_it`).

**Pack 1.2.0: a second series of archives** (`b1d073e75`). Adding 276 maps to the 32
buckets of 1.1.0 would have changed every one of them, and the phone would have had
to import Part-2 again. So `mission_beacon_package.SERIES = {'': 32, 'b': 16}`:
- file names `runtime/mission-beacons-NN.*` (first series) and
  `runtime/mission-beacons-b-NN.*`; a series-b manifest carries `"series": "b"` and
  `"buckets": 16`; the first series' manifests are unchanged (no `series` key);
- `package_navigation_maps.base_pack` keeps a base pack's mission archives as they are
  and returns the maps they hold; `build` puts passed maps that the base lacks into the
  first free series (a map the base holds stays there); `plan_volumes` gives zones and
  each series volumes of their own, in that order; the report's `mission_maps` has
  `series` (`from_pack` for a kept one), totals, and the merged `maps_without_graph`;
- guest `source()` asks every series the descriptor names, `b` first: `found` for the
  series whose manifest holds the map; `part_not_imported` only when no imported
  series holds it; `no_graph_for_this_map` when the pack has mission graphs but no
  bucket for the map; `navigation.series` is in the report row for a series-b map;
- `stage_app_assets.navigation_maps` and the workflow summary read both report
  shapes (`mission_buckets`); the probe artifact `coh-navigation-maps-mission-parts`
  carries the first series' part and the smallest part of each later one.
Pins: 128 zone + 64 + 32 = 224 of the 256 the app allows; a third series needs a new
entry in `SERIES` (the builder refuses: "No free mission graph series").

Run 46808367434 (published `coh-navigation-maps-v1.2.0`): Part-1 1,440,504,511 bytes
and Part-2 794,037,558 bytes (every one of 1.1.0's 192 pins is in the new descriptor
unchanged; the volume files differ only by the descriptor each carries); Part-3
1,025,772,390 bytes, sha256 `d172672f…f32b` (16 archives, 274 maps, largest
152,333,018 bytes); descriptor 37,528 bytes, sha256 `13660e1a…332d`; 2,520 mission
maps, 16 without a graph (the 14 of 1.1.0 and the two mayhem maps).

**CI at `4ea9f94a6`** (version commit `b11724406`):

| Run | What | Result |
| --- | --- | --- |
| 46809519405 | build | success |
| 46820233697 | trusted (APK source) | zone 379.9 s / 23.9 s |
| 46825166709 | mission probe, spare on, pack 1.2.0 (Part-2 and Part-3 bound) | spare 1 `assigned` map 915 (`office_30_layout_05_02`, loaded 51.9 s before the request): `installed_verified_graph` (first series, bucket 4, 1,240 beacons, 0.148 s), `beacons: loaded`, request to map ready 2.50 s, to client world 7.41 s, 1 arrival, 1 return; zone 178.1 s / 81.2 s |
| 46829641623 | mission probe, own spawn | `office_30_layout_03_02` `installed_verified_graph` (bucket 9, 1,604 beacons, 0.056 s), `beacons: loaded`, spawn to ready 77.1 s; zone 227.1 s / 106.7 s |
| 46834768904 | APK, published | 93,991,512 bytes, sha256 `656bde7912d6c6876aec5237a010b83ad9487e2c801b91c6d95d6fcafedf77e7`, signer unchanged, downloaded and hashed; 54 guest files equal the commit; 14 of 106 entries differ from 0.13.96 (`mission_beacon_package.py`, `character_zoning.py`, the descriptor, manifests, rebuilt binaries); the descriptor in the APK is the published one |

Not shown: a hero in any series-b map (CI's mission is an `office_30` layout, first
series; the lookup of a series-b map and its `part_not_imported` answer are shown by
`test_mission_pack` only); NPC and pet behaviour; memory and load time of a zone-sized
mission map on the device; the Android import of Part-3; base and account probes for
this version.

Open: the 15 maps that name geometry the data lacks and `tunnels_hostage`. Stock
`groupfileload.c` only `Errorf`s for a missing group and keeps the `groupDefFuture`
placeholder; the generator's `beaconHostMissingGroup` stops. Allowing it there changes
patch 0001 and with it `producer.expected()`, which every batch's `build_input` is
checked against at pack time, so it needs a second patch and producer (or a pin list of
accepted build inputs), a relaxed `check_record` that names the missing pieces, and a
third series. Offered to the owner in the sheet; not started. Sheet:
`THOR-TEST-0.13.97.md`.

## 0.13.96 (111): navigation data for mission maps

Owner, 2026-11-30 19:00 CST, with exports 20261201-005805 (setup) and -005827 (play)
of 0.13.95: "The mission maps are missing beacon data, please work on adding that
for all. If there are questions please ask".

The export: with "Start mission maps" the hero entered Operative Kuzmin's mission
from Mercy Island (map 915, `maps/missions/unique/i21_unique_maps/mercy_island/
operative_kuzmin/hidden_longbow_base.txt`, served by the waiting spare: arrival
4.9 s after the request), stayed 107 s and left; the server ended with exit code 0.
Its console: "loading beacons.. Beacon file not loaded for map: MAPS/MISSIONS/UNIQUE/
I21_UNIQUE_MAPS/MERCY_ISLAND/OPERATIVE_KUZMIN/HIDDEN_LONGBOW_BASE.TXT". This is the
first mission seen entered on the Thor since 0.13.91's fix. The export holds no
`game_command_*` line (the Commands tab was not used in it) and no `ARMPORT_QUIT_V1`.

- **Which files are maps** (`tools/android/interactive/mission_maps.py`):
  `upstream/i24/data/maps/missions` holds 5,105 `.txt` files; 2,569 are layers
  (`..._layer_...`: 1,913 imported by another file with `Import`, 656 no longer
  imported), 2,536 are maps (`mission.mapspecs` names 1,844 of them). A map's inputs
  are its file and the layers it imports (54 of those belong to a city zone).
  Selections: `small` 2,260 maps (own and imported text under 1 MB), `large` 276,
  `pilot` 43.
- **Generator** (`patches/zone-beacons/0001`, regenerated as a diff of the
  Atlas-patched sources): `COH_ZONE_BEACON_MAP` may name `maps/missions/...` (24 to
  200 characters, `-` allowed, no `..`); for such a map the verification asks for
  one beacon and counts connections and routes, where a zone keeps more than 1000
  connected beacons and 32 routes. One compile serves zones and missions.
- **Batches** (`generate_mission_beacons.py`, job `missions` of
  `armport-zone-beacons.yml`, inputs `mission_select`, `mission_batches`,
  `mission_only`, `mission_map_timeout`; up to 8 jobs at once): one job builds the
  zone generator's world plus `mission_index.COLLISION_FILES` once (about 6.5 min)
  and makes its maps one after another: generation with three owned workers, then
  one fresh process (collision CRC against the date file, graph readback, routes).
  A failed map is recorded with the native line that names it; maps that cannot
  start before the job's budget (5 h 10 min) are recorded as not attempted. The
  artifact `coh-mission-beacons-<select>-<batch>` holds the graphs, a manifest
  (each map's graph, date file, map files and native witness) and the world's
  input list; `validate_batch` checks it.
- **Pack** (`package_navigation_maps.py`): `--base` takes a published pack's zone
  files byte for byte; `--mission-runs` adds passed batches as 32 archives
  (`runtime/mission-beacons-NN.zip` and `-manifest.json`; a map's archive is
  `sha256(name)[:8] % 32`, so no index is needed). Zone and mission files never
  share a volume: `maps-1` is the zones, `maps-2`... the missions
  (`COH-Navigation-Maps-<version>-Part-N.zip`). Pack job inputs `pack_base_version`,
  `pack_mission_runs`; artifact `coh-navigation-maps-mission-parts` for CI.
- **Guest** (`android/guest/mission_beacon_package.py`, shipped):
  `character_zoning.install_mission_beacon_graph` runs before a mission's server
  gets its map, on its own start (`_spawn_map`) and when a spare is assigned
  (`_assign_spare`). The APK's descriptor pins the archive's manifest; the manifest
  pins the map's graph, date file and map files. The tree's map files (found in the
  tree's own letter case, read through their links to the game data) must equal
  the pins; then `data/server/<map>.v8.bcn` and `.date` are written (the name
  `beaconGetBeaconFileName` asks for). Anything else leaves the mission as before.
  Report: `stock_travel.mission_maps.starts[].navigation` (status, beacons,
  bucket, seconds), `.beacons` (`loaded` / `not_loaded`, from the server's console at
  the arrival or the return) and counters under `mission_maps.navigation`.
  A supergroup base has no map file and no graph.
- **App**: `AssetPackStore.objectsOfImportedParts`: a session binds the parts that
  are imported while a new part is still missing (the guest checks every object it
  uses), so the zones keep their navigation after the update; the status line names
  the file still to import. `stage_app_assets.navigation_maps` admits the mission
  archives and records `mission_maps`.
- **CI probe**: `armport-app-runtime.yml` is at GitHub's limit of 25 inputs, so
  `mission_probe` is now text: `true`, or a pack run id, whose descriptor and
  mission parts the host binds at `/opt/coh-navigation` (`navigation_objects`).
  `require_mission_navigation` then asks for an installed graph and the server's
  "loading beacons.. done" (`MISSION_NAVIGATION_V1` in the job log).

Tests: `test_mission_beacons` (12), `test_mission_beacon_guest` (20),
`test_mission_pack` (8, one with the shipped `AssetPackArchive`: after pack 1.0.0
only `maps-2` is missing, and importing it completes the pack),
`armport/tests/test_mission_navigation_probe` (5).

The guest module imports only the standard library, `mission_index`, `zone_index` and
(inside `_resolve`) `atlas_world_assets`: CI's guest has no `atlas_beacon_package`
(probe 46564264423 failed on that import), so the module has its own atomic write, and
the hook also turns an `ImportError` into `not_installed`.

CI at `78adbcbcb` (generator compiled once in the pilot, 46552840398 at `82ce93598`):

| Run | What | Result |
| --- | --- | --- |
| 46552840398 | pilot, 40 interiors + 3 large | 40/40 passed (879 to 10,197 beacons, generation 8-200 s, median 13 s); the large batch was cancelled: its smallest map (`granite_caves_harvan`, 1.0 MB text) had over 82,600 beacons after 24 min |
| 46559252753 | pilot pack 1.0.1 (not published) | Part-1 1,440,496,493 bytes, Part-2 8,446,811 bytes (40 maps) |
| 46560073691 | probe | failed in the creation session, before any mission: `/quittologin` typed, client at the login screen, no committed save in 76 s. Not repeated; cause unknown; `ARMPORT_FAILURE_HISTORY_V1` lines added for the next time |
| 46564264423 | probe | failed: "No module named 'atlas_beacon_package'" (fixed, above) |
| 46568415300 | probe, pilot pack | passed: `office_30_layout_06_01` `installed_verified_graph` (1,831 beacons), `beacons: loaded` |
| 46572957322 | `mission_select=small`, 8 batches | 2,260 attempted in 2.3-4.4 h a batch: 2,246 passed, 14 failed, 0 not attempted; 9,772,846 beacons, 1,652,812,766 graph bytes; median generation 15-25 s, longest 3,487 s; largest `cp_pcs_sybiltemple` 232,287 beacons, 49 MB |
| 46608790487 | pack 1.1.0, published | Part-1 1,440,498,946 bytes (`maps-1`: the 128 object hashes of 1.0.0's descriptor are all in the new one); Part-2 794,031,993 bytes, sha256 `91c65729…9e4b` (`maps-2`: 2,246 maps in 32 archives); descriptor 31,963 bytes, sha256 `eed77524…08d7` |
| 46610149192 | build | attempt 1 failed in `server-metrics-native` (download of glew-2.1.0.zip failed); the failed job was re-run and passed |
| 46626425394 | trusted (APK source) | zone 380.8 s / 23.7 s |
| 46632492341 | mission probe, spare on, pack 1.1.0 | spare 1 (tree `atlas`, warm after 19.8 s, loaded 51.5 s before the request) `assigned` map 915 (`office_30_layout_04_01`): `installed_verified_graph` at the assignment (bucket 15, 1,175 beacons, 162,718 bytes, 0.025 s), `beacons: loaded`, request to map ready 2.26 s, to client world 4.32 s, 1 arrival, 1 return. The file written after the server started was found (FolderCache's dynamic lookup on a miss) |
| 46637811301 | mission probe, own spawn, pack 1.1.0 | `office_30_layout_08_01` `installed_verified_graph` (bucket 7, 1,150 beacons, 0.043 s), `beacons: loaded`, spawn to ready 72.4 s, 1 arrival, 1 return; zone 212.2 s / 91.9 s |

The 14 maps without a graph (`maps_without_graph` in `navigation-maps-build-report.json`):
13 stop in the generator's `beaconHostMissingGroup` (a group or root geometry that the
data names and lacks; the shipping MapServer loads an empty placeholder there): nine
with `RH32-SlagPit_End_01_128&` of `rikti_slag_pits.txt` (`smoothcaves-rikti` 30_02,
45_02/03/04/07, 60_01/02/03 and `rikticooptaskforce/apocalypse`), `iom_baf`
(a Praetorian building group), `freak_olympic_awards` (`_Graffiti_1to1_sml`),
`croatoa/witchlair` (`_croatmndrk_mandrake01`), `mansion_lobby_01`
(`_mansion_tray_manticore_start`). One, `praetoria/imperial_resistance/tunnels_hostage`,
failed "Fresh process graph/CRC/route witness differs from the generation's" (no retry
for that reason). Not done: the 276 `large` maps (797 MB of map text; estimate 30 h of
CI at 8 jobs with 64 batches, 4-7 GB of archives in 3-4 more volumes), asked of the
owner in the sheet.

Not shown: any behaviour of NPCs or pets with the graph; a hero in a map other than
an `office_30` layout; `hidden_longbow_base` in play (879 beacons, in bucket data, no
Mercy Island in CI); the Android import of Part-2 and its status lines (desktop test
with `AssetPackArchive` only); the base and account probes for this version.

APK 46643850043 at `78adbcbcb`: 93,987,416 bytes, sha256
`a70431d985b6472a1fa7714cec2851221b6756cd213268584b1a80aaae9d67cc`, signer unchanged,
downloaded and hashed; 54 guest files equal the commit (`mission_beacon_package.py`
among them); 15 of 106 entries differ from 0.13.95; `navigation-maps-manifest.json`
in the APK is the published descriptor (`eed77524…08d7`); `classes.dex` (702,268
bytes) holds "imported parts are in use; still to import: " and "Navigation maps
partly imported; missing part(s): ". The client and MapServer binaries are rebuilt
from unchanged sources. Sheet: `THOR-TEST-0.13.96.md`.

## 0.13.95 (110): a Commands tab (create supergroup, enter base, exit base)

Owner, 2026-11-30: "Similar to the save/log out function, could you create a
command that can be activated with a tappable button so one for /sgcreate but
with one additional feature - before the command is entered, the user enters a
name for the supergroup ... Same for Enter Base and Exit Base ... it should be a
'Commands' tab, and we will put any text based input commands into that tab".

The app, and one client patch (0138, below) that the first runtime run asked
for. The guest and the servers are those of 0.13.94.

- `ClientCommands.java` (no Android classes; in `ADDED_JAVA_SOURCES`): the
  commands `CREATE_SUPERGROUP` (`/sgcreate`, takes a name), `ENTER_BASE`
  (`/enterbase`), `EXIT_BASE` (`/exitbase`); `supergroupNameProblem` (3 to 32
  letters, digits, single spaces and hyphens, no space at either end: narrower
  than the game's `ValidateName` with `SG_NAME_LEN` 64, and nothing the chat
  parser could read as more than a name); `line`, `allowed`, the status texts
  `sent`, and `unavailable` (Enter base without the launch's "Supergroup
  bases": the guest would refuse the base's map).
- `InteractiveRfbClient.sendGameCommand(line, epoch)` types a line through
  `sendChatCommand` (Enter, the characters, Enter; what `/quittologin` uses) only
  if its own `gameCommandAllowed` accepts it. The rule is repeated there because
  the transport is compiled without `ClientCommands` by several test harnesses.
- `ClientRuntime.requestGameCommand(command, name)`: the FPS buttons' route and
  gate (`canSendPerformanceCommand`, the `performanceCommandPending` token, the
  session and client PID checked again at dispatch); `supergroupBasesActive()`
  is the launch's `supergroupBasesRequested && stockTravelRequested`.
  Lifecycle lines `game_command_queued|dispatch|submitted name=<safe name>`
  (`native_effect_verified=false`: the launcher does not read the chat).
  `ClientService` passes both through under its own readiness.
- `ClientActivity`: `tabNames` gains "Commands" as the fourth tab
  (`buildCommandsPage`); the tab buttons are single-line with 4 dp side padding
  so four fit the 300 dp panel. "Create supergroup…" opens `showSupergroupName`
  (an `AlertDialog` with one field, like "Send text"), trims, checks and sends
  on "Create"; "Enter base" and "Exit base" call `sendGameCommand`.
  `refreshCommandControls` runs with the FPS buttons' refresh;
  `refreshCommandsNote` shows why Enter base is off (the ticked options before
  Play, the launch's during it). The "Supergroup bases" option's text now names
  the tab.

Client patch `0138-armport-windows-stop-when-the-hero-is-gone`. The first build
(46466818771 at `88f6c1ea3`) failed its runtime run 46487856366: in the reopen
session, 1.4 to 2 s after `/quittologin`, `wine: Unhandled page fault on read
access to 0000000000000038 at address 00000001403D7B84`, exit 0xC0000005. With
the COFF symbols of the 0.13.94 client (same source) that is
`recipeInventoryWindow` + 0x30, `e->pl` with `e = playerPtr()` NULL.
`serveWindows()` checks the hero once before its loop; `commSendQuitGame()`
calls `quitToLogin(0)` at once when `commCheckConnection() != CS_CONNECTED`
(nothing received for more than 5 s), and for `/quittologin` that happens inside
the chat window's code, after which the loop serves the remaining windows
without a hero. This reading fits the address and the "customwindows" line
`resetWindows()` printed just before the fault; it was not reproduced, and why
the link counted as silent is not known (the map server ticked normally, 147
ticks per 5 s). The patch adds only: in `serveWindows()` a flag set where the
stock hero check passed and, after each window's code, a return when the hero
is gone (`ARMPORT_WINDOWS_V1 window=<i> player_gone=1 rest_skipped=1`); in
`commSendQuitGame()`'s immediate branch `ARMPORT_QUIT_V1 immediate=1 abort=
connected= seconds_since_receive=`. `interactive_host.client_logout_keys` adds
`immediate_quit` (the last such lines) when the client printed either.
`test_windows_hero_gone` (4 tests) pins the patch and the summary.

Tests: `test_client_commands_java` (rules, lines, agreement of the two copies of
the rule on 37 lines, source pins), `test_client_sidebar_commands` scenario
`commands` (the shipped `refreshCommandControls` and `sendGameCommand` and the
three button lines against a host service: lines sent, greyed while typing,
Enter base off without the option, the login/saved/dialog/focus gates),
`test_input` `game_command_*` (the shipped transport against a socket: the exact
key events for `/sgcreate Thor 1-A`, `/enterbase`, `/exitbase`; 19 other lines
refused with nothing typed).

CI. First build 46466818771 at `88f6c1ea3` (app change only): runtime
46487856366 failed as above; its mission and APK runs were not started. Second
build 46496063069 at `5b6c6cb4a`:

| Run | Form | Zone server new / reopened | Result |
| --- | --- | --- | --- |
| 46514257968 | trusted (APK source) | 361.2 s / 23.7 s | passed; `client_logout_keys` without `immediate_quit` in both sessions |
| 46520516395 | zc, mission probe | 202.0 s / 86.6 s | map 915 (`office_30_layout_02_01`) spawn to ready 70.7 s, request to arrival 136.2 s, 1 arrival, 1 return, exit code 0 |
| 46527426686 | zc, base probe | 201.3 s / 86.3 s | `/sgcreate`, `/enterbase`: base spawn to ready 70.0 s, request to arrival 147.1 s, `bases` started 1 arrivals 1, returns 1 through `/exitbase` |

No job log of the three holds `ARMPORT_QUIT_V1`, `ARMPORT_WINDOWS_V1` or a page
fault: the client did not take the immediate branch, so the fault was not
reproduced and the guard did not run. The account probe was not rerun (last:
46375385450 for 0.13.94).

Not shown: the Android Commands tab (the page, the name dialog, four tab labels
on the 300 dp panel, the Android keyboard); the guard on a real early leave and
the reason for the early leave in 46487856366; everything listed as not shown
for 0.13.94's bases.

APK 46526799532 at `5b6c6cb4a`: 93,979,138 bytes, sha256
`0c4f912ee7cf6aece8adfc95c070177fb7802a80138cf4ff4c0dcc54c16e5cc2`, signer
unchanged, downloaded and hashed; 53 guest files equal the commit; 12 of 105
entries differ from 0.13.94; `classes.dex` (701,356 bytes) holds
`ClientCommands`, `/sgcreate`, `/enterbase`, `/exitbase`,
`game_command_submitted`; `armport-client.zip` holds `CityOfHeroes.exe`
(22,689,792 bytes) with both new format strings (0.13.94's has neither). Sheet:
`THOR-TEST-0.13.95.md`.

## 0.13.94 (109): a launcher login, quick login, a deleted hero, supergroup bases

Owner, 2026-11-29 (after a planning question on what is left): "look into 4 and
5 ... add these as additional testing options (for the supergroup base) and test
if deleting a hero causes issues. I would also like a launcher ability to create
a login that is not COHLOCAL/offline for the username/password, and ... a quick
login that will take you straight to the character screen".

**The login is an alias, not a rename.** The client runs with `-db`, so its login
goes straight to the DbServer, whose fake auth takes any password and makes the
auth id from the name (`clientcomm.c`: `fake_auth_id`). Every proof in the guest
names COHLOCAL (log patterns, `authname` queries), and the saved heroes belong to
that auth id. Client patch `0137-armport-single-player-login.patch`
(`Game/src/UI/uiLogin.c`) therefore checks at the login screen and then continues
as COHLOCAL:

- `ARMPORT_LOGIN_NAME` (3 to 14 letters and digits), `ARMPORT_LOGIN_SALT` (32
  hex), `ARMPORT_LOGIN_KEY` (128 hex): the typed name must equal the name (case
  ignored) and the typed password's PBKDF2-HMAC-SHA512 key (10,000 rounds, 64
  bytes, `cryptSHA512*`) must equal the key; otherwise a dialog and no connect.
  On a match `g_achAccountName` becomes COHLOCAL. The account field starts with
  the launcher name. Anything malformed counts as no login.
- `ARMPORT_QUICK_LOGIN=1`: `loginFrame` submits once per process as COHLOCAL
  (`armportQuickLoginDue`); a failed attempt leaves the ordinary login screen.
  The first CI run stopped at the one-entry "SELECT A SERVER" list that follows
  a login (login stage 3; a person clicks the entry), so after a quick login
  `armportQuickServer` chooses the first server once (`quick login chose the
  server`).
- The delete button is off while one saved hero is left (`armportSavedHeroes`
  counts the slots of `db_info.max_slots` that are not EMPTY).
- It prints `ArmPort login: launcher login set|malformed|not set|accepted|refused`,
  `quick login submitted` and `quick login chose the server`.

App: `ClientLogin.java` (rules, `key()` with `Mac` HmacSHA512, the status
sentences), `ClientRuntime` (`client-login` preferences: name, salt, key; never
the password; `quick-login`; `COH_LOGIN_NAME/_SALT/_KEY` and `COH_QUICK_LOGIN` on
the guest's command line), `ClientActivity` (section "Game login" above the
option categories; quick login is a login setting, not one of the 29 option
boxes, so "Restore recommended options" leaves it). Guest:
`armport_interactive.client_login_environment` validates and passes the three
values to the client, adds salt and key to the redaction list and reports
`client_login` without them; `client_login_lines` counts the client's lines.
`client_login_diagnostic.observe_console` announces a login only after
`client_interaction_ready` (a quick login can precede it; every reader expects
readiness first).

**A deleted hero.** Before: `observe_chosen_hero`, `session_identity`,
`verify_current_identity` and `login_evidence` all compare the account's rows
with the launch's baseline, so a hero deleted in the character list ended the
session with "preserve all characters". Now
`LocalCharacterReopenServer.inventory()` calls `accept_deleted_heroes`: a
baseline hero that is gone is accepted before a hero has entered, never all of
them, and only with the DbServer's line for that ID and name in its `delete_*`
log (`handleDeletePlayer`: `account "COHLOCAL" deleted "NAME" (ID)`; waited for
up to 15 s, the log is buffered). It leaves `baseline`, `hero_baselines` and
`heroes.order`; `heroes.deleted` names it; event `hero_deleted`. A deleted hero
that the launch expected stays the session's name until another enters, so the
entrant is followed as `another_saved_hero`. Nothing is written to the database
by the guest.

**Supergroup bases (test option).** The DbServer asks for a base like a mission
map (`mapxfer.c startInstancedMap`): a non-static container
`Base(supergroupid=N,userid=0)` with the info `B:N:0`. `character_zoning`:
`base_supergroup`, `register_base` (an instance map without a file: world
`supergroupid=N,userid=0`, instance 0, `mission` and `base` both true),
admitted by `admit_mission_request` under `COH_SUPERGROUP_BASES=1`
(`supergroup_bases_not_enabled` otherwise; a mission door still needs
`COH_MISSION_MAPS`); `parse_map_status` reads a base's container name;
`current_client_title` accepts `supergroupid=N,userid=0` and, what the client
really shows in a base (CI runs 46340903734 and 46350231354 lost the window to the old rule; the second recorded the title), a
title without a map name: `City of Heroes :   PID: <pid>`. The shared zone tree
gets the mission leaves with either option: a source closure of
`object_library/V_COV/Bases` and every group in `defs/v_bases` is 256 geometry
files, 243 retained, 7 among the zone leaves, 6 among the mission leaves, none
beyond. No registrar or level is needed on this server: `DefaultAccessLevel 9`
lets `/sgcreate NAME` (`sgroup_CreateDebug`) and `/enterbase` (`SGBaseEnter`)
through, and fake auth makes the account a VIP (`AccountCanCreateSG`).

CI. Probes while the code was written used build 46326544279 (`b6c385685`, the
patch before `armportQuickServer`): account 46336130054 (quick login stopped at
the server list), 46345102781 (the script's whole-frame OCR missed the heading;
it now reads region 540,175-760,205 as one line) and 46357337778 (deletion
followed and the first hero saved; failed only on the missing server line);
base 46340903734 and 46350231354 (window lost to the title rule), 46353574165
(passed, leaving with `/mapmove 1`). Final build 46363168601 at `e8b94be5f`:

| Run | Form | Zone server new / reopened | Result |
| --- | --- | --- | --- |
| 46375385450 | zc, account probe | 193.0 s / 85.9 s | second-hero: `launcher_login_set` 1, `accepted` 1, `refused` 0; delete-hero: `quick_login_submitted` 1, `quick_login_chose_server` 1, `heroes.deleted` [2 HEROTWO, `was_the_expected_hero`], chosen 1 as `another_saved_hero`, save verified |
| 46382240407 | trusted (APK source) | 374.7 s / 23.7 s | passed |
| 46387339886 | zc, mission probe | 207.4 s / 86.4 s | map 915 (`office_30_layout_04_01`) spawn to ready 70.3 s, request to arrival 136.7 s, 1 arrival, 1 return, exit code 0 |
| 46394106591 (`f0576b03a`) | zc, base probe | 197.6 s / 86.4 s | map 915 `Base(supergroupid=1,userid=0)` `B:1:0`, spawn to ready 69.1 s, request to arrival 142.7 s, `bases` started 1 arrivals 1, returns 1 through `/exitbase`, `ended` [] |

`f0576b03a` changes CI's base script only (`/exitbase`, i.e.
`SCMD_MISSION_DEBUGEXIT` -> `leaveMission`, in place of `/mapmove 1`); the job
log does not print typed commands, so `/exitbase` is known from the script at
that commit and the recorded return. The probe's login is the name COHLOCAL
with password "offline" and a fixed salt (the CI script types those), so the
running client's PBKDF2 was matched against Python's; another name and the
refusal are host tests of the patch's code (`test_single_player_login`, with a
stand-in SHA-512) and of `ClientLogin` on a desktop JVM
(`test_client_login_java`). The account run's `guest_failures` summary lists
creation, reopen and second-hero; the delete-hero session is judged by
`account_probe_validate`.

Not shown: the Android "Game login" section; a name other than COHLOCAL and a
refused password on the running client; the base editor, items, the entry
portal, a second visit to an existing base, prestige against the reward check;
a session ending inside a base; the base's server after the hero leaves (`ended`
is empty in both passing base runs: `-idleExitTimeout` is not passed, so it may
stay until the session ends).

APK 46393050345 at `e8b94be5f`: 93,975,042 bytes, sha256
`021464f9fe6f64ace74dc4acac778fc856ff5ee49142c9d7ac52e33ef8238cd7`, signer
unchanged, downloaded and hashed; 53 guest files equal the commit; 18 of 105
entries differ from 0.13.93; `classes.dex` holds `ClientLogin`, `HmacSHA512`,
`COH_LOGIN_SALT`, `COH_QUICK_LOGIN`, `COH_SUPERGROUP_BASES`;
`armport-client.zip` holds `CityOfHeroes.exe` (22,688,256 bytes) with `ArmPort
login: quick login chose the server`, `launcher login accepted` and the refusal
text. Sheet: `THOR-TEST-0.13.94.md`.

## 0.13.93 (108): the mission marker no longer leads into a lobby

Thor test of 0.13.91, second export, 2026-11-28 23:27 CST (owner): "I tried
the 91 test of abandoning and reaccepting the mission, but same result - no
actual mission map". Export `20261129-052531` (reopen, passed, saved). The
measurements and the graph analysis are in the section "0.13.92 (107)" below
(its correction paragraph); in short: the compass star pointed at the lobby
door because the hero's nearest combat beacon was one of 125 beacons of the
Mercy Island graph that have no connection, each a cluster of one, and
`CLIENTINP_REQUEST_WAYPOINT` answers a request across clusters with the first
door on a cluster path.

Changes:

- `patches/mapserver-single-player/0004-nearest-beacon-has-connections.patch`
  (x86 MapServer):
  - `beacon.c` `beaconGetNearestBeaconHelper`: a beacon with
    `!gbConns.size && !rbConns.size` is never the nearest one. The three
    search radii (50, 300, 5000) are as before, so the lookup widens when
    nothing connected is near. Callers: `entGetNearestBeacon` (the waypoint
    request, `aiCritterDoTeleport`, the AI's door lookups,
    `beaconEntitiesInSameCluster` for script followers) and the request's own
    lookup of the destination. Path finding does not use this function
    (`beaconGetClosestCombatBeacon`).
  - `parseClientInput.c`, the request: the result of
    `beaconGetNextClusterWaypoint` is kept and one line is printed for each of
    the first 64 answers of the process:
    `ARMPORT_WAYPOINT_V1 map_id= from= to= same_cluster= path= answer=`.
    The packet sent to the client is unchanged.
  Always on. Applied after 0001 and 0003 (same file).
- `prepare_server_metrics_source.py`: `WAYPOINT_PATCH`, `BEACON` in `FILES`,
  receipt key `waypoint_patch`, contract entry `waypoint`. Guest contract
  `armport_server_metrics_contract.waypoint_changed` (called when the server
  is admitted; a changed `beacon.c` without the claim is refused).
- `server_metrics_native.py` `waypoint_fixture`: the shipping helper, the
  shipping `beaconGetNearestBeacon` and the shipping request block
  (`case CLIENTINP_REQUEST_WAYPOINT:` up to the next case) compiled with
  stand-ins. Cases: `nearest_beacon_unconnected` (the Thor's place: the lone
  beacon 2.4 ft away is passed over; raised-only counts as connected; the
  search widens; a graph without connections has no nearest beacon),
  `nearest_beacon_connected`, `waypoint_same_cluster` (the Thor's request is
  answered with the mission door), `waypoint_other_cluster` (inside the lobby
  the answer is the way out), `waypoint_no_path`, `waypoint_line_limit` (70
  requests, 64 lines, 70 answers), `waypoint_no_beacon`. The unpatched control
  fails `nearest_beacon_unconnected` on `nearest == &terrace`. Evidence file
  regenerated (50 cases).
- `character_zoning.WAYPOINT`, `waypoint_answers`, `MapLaunchHistory.collect`:
  each zone server's row gets `waypoints` (`count`, `to_a_door_on_the_way`,
  `no_path`, the last 8 answers and the last 8 answers that were doors).
- App: version only.

The patched lookup on the pack's Mercy Island graph (computed outside the
server, `bcn.py` in the session scratch: a reader for version 8 beacon files
that rebuilds blocks, galaxies and clusters as `beaconRebuildBlocks` does):
125 beacons are left out; the hero's login place, the four exit spawn points
and both logout places then have a nearest beacon in the largest cluster (3.7
to 15.7 ft away), the lobby stays its own cluster of 162, the mission door is
in the largest cluster. Of the zone's 210 spawn locations only those four had
an unconnected nearest beacon.

Tests: `armport/tests/test_single_player_waypoint.py` (4),
`test_map_generations` (1 more), `server_metrics_native.py` locally on a
staged tree (all 50 cases and every unpatched control). Local: armport/tests
744 OK, tools/android 203 OK, `test_guest` 28 OK, `test_several_heroes` 17 OK,
app Java compiles (167 classes).

Not shown anywhere: the rebuilt MapServer answering a request on Mercy Island.
CI has Atlas Park only. The function and the request block were run on a Linux
host with stand-ins, and the lookup was simulated on the real graph file; the
server itself was not run with that graph.

CI at `277cf6878` (build 46231416923; `server-metrics-source` log, both
toolchain passes: `waypoint_same_cluster: ARMPORT_WAYPOINT_V1 map_id=71
from=-1453.0,239.0,318.0 to=-2707.5,239.0,152.0 same_cluster=1 path=1
answer=-2707.5,239.0,152.0`, `waypoint_other_cluster: … same_cluster=0 path=1
answer=-1450.5,170.0,320.5`, `waypoint_line_limit: 64 lines`, and `unpatched
negative control: expected missing-nearest_beacon_unconnected assertion`;
`server-metrics-native` compiled `beacon.c` and the rest for Windows):

| Run | Form | Zone server new / reopened | Mission |
| --- | --- | --- | --- |
| 46238190727 | trusted (APK source) | 365.4 s / 23.7 s | |
| 46240866978 | zc, mission probe | 202.2 s / 86.6 s | map 915 ready 68.7 s |

Mission run: `mission_maps` started 1, refused 0, arrivals 1, returns 1,
ended with exit code 0 (`office_30_layout_02_02.txt`, request to arrival
136.7 s). Neither job log holds an `ARMPORT_WAYPOINT_V1` line or a
`waypoints` field: the job log does not print server consoles or the
per-server rows of the launch history, so whether CI's client asked for a
waypoint is not known from these runs.

APK 46243673459 at `277cf6878`: 93,962,754 bytes (the same length as 0.13.92:
the central directory starts at 93,954,048, a multiple of 4096, in both; the
entries before it are 2,309 bytes longer), sha256
`d4086db9060a47498a91a90a806798fcc0f3888638fd1e70bcfbab9f9198c6c5`, signer
unchanged, downloaded and hashed; 53 guest files equal the commit; 13 of 105
entries differ from 0.13.92; `game-package-trusted.tar.gz` holds the rebuilt
`MapServer.exe` (7,489,536 bytes, was 7,489,024; holds `ARMPORT_WAYPOINT_V1`
and `ARMPORT_MISSION_GONE_V1`; `game-package.json` names `waypoint_patch`);
the 0.13.36 server in `game-package.tar.gz` is unchanged and has neither
patch. Sheet: `THOR-TEST-0.13.93.md`.

Open: the unconnected beacons are still in the pack (857 in 31 of 64 zones by
its build report); why the generator leaves them (they sit at encounter and
spawn positions) is not known. Removing them means a new pack.

Next: (1) the owner's test of the marker and the mission; (2) navigation
graphs for mission maps; (3) when the pack is next rebuilt, drop or connect
the unconnected beacons and add a count to the build's acceptance; (4) a CI
session that ends inside a mission, then a reopen; (5) keep the per-session
map data links between launches.

## 0.13.92 (107): a hero whose mission map is gone returns to the mission door

Thor test of 0.13.91, 2026-11-28 20:27 CST (owner): "i logged back into
ralakar and i was in an indoor map, but it was not the mission map. I exited
and it guided me to the building i exited, re-entering only brought me to the
same empty indoor lobby". Exports `20261129-022429` (setup) and `-022450`
(reopen, passed, saved).

What the export shows:

- No mission was requested: `stock_travel.mission_maps` started 0, refused 0,
  `decisions` empty, the client stayed on `City_Zones/V_City_01_01`. So the
  0.13.91 title fix has still not run on a device.
- Before the session Ralakar's row was `mapid` 915, `staticmapid` 71, position
  (-2705.0, 239.0, 151.0) (`saved_inside_instance_map_id` 915): left by the
  session 0.13.90 ended 0.6 s after he arrived in the mission. That position
  is `last_static_pos`, where he stood when he entered the door
  (`DoorAnimEnter`): `MI_Kuzmin_MissionDoor` is at (-2707.5, 239.0, 152.0),
  beside the contact Fire Wire (`v_city_01_01_layer_missiondoors.txt`).
- 15 s after the login the entity log has him at (-1425.0, 170.0, 279.5):
  1,290 feet away, inside `Lobby_Arach_01` (an Arachnos office lobby below
  the bunkers; entrance at (-1455, 239, 318)). Cause: the row still carried
  `DBFLAG_MISSION_ENTER` (set in `dooranim.c` for the transfer, cleared by the
  arriving map in `setInitialPosition`, which the mission map never saved).
  The DbServer logs every hero in on the static map (`clientcomm.c`
  `findBestMapByBaseId(static_map_id)`) and passes the flags as saved.
  `setInitialPosition` on the zone then ran `dbFindSpawnLocation("MissionStart")`,
  which picks at random among the map's spawn points of that name. Mercy
  Island's text map holds 12 `Omni/MissionBeacons/PlayerSpawn` groups (the
  piece a mission map uses once, for its start); three are within 7 feet of
  where he was. Atlas Park has none (there the player gets "Can't find
  MissionStart spawn location" and stays at the saved place).
- The lobby's doors are `LairType MI_Lobby_Arachnos` mission doors (other
  missions). Client log: "You cannot enter." three times (`DoorLocked` from
  `attachTeamupToMission`: no task of his has that door); `Team:Create` at the
  first click (`lockTeamupForDoor`). Stock behaviour.
- The lobby's exit put him outside at (-1455, 239, 318); he went in and out
  once more and logged out at (-1468.1, 239.0, 316.2), map 71, save verified.
  His mission door is 1,250 feet from there. The task's location is the door's
  own position (`storySend.c`: `task->doorPos`); what the compass shows is a
  different thing, see the correction below.
- The stale `MissionMapId` 915 in his task is harmless: `enterMissionDoor`
  asks the DbServer (`CheckMissionMap`) and starts a new map when it is gone.

Changes:

- `patches/mapserver-single-player/0003-mission-enter-flag-on-a-zone.patch`
  (x86 MapServer, `setInitialPosition`): `DBFLAG_MISSION_ENTER` on a static
  map uses the saved static position turned 180 degrees (as a mission exit
  does) and prints `ARMPORT_MISSION_GONE_V1 map_id= name= pos=`. A mission
  map looks for `MissionStart` as before. Always on. Nothing is written to
  the database by the patch; the flag is cleared at the end of the function
  as it always was.
- `prepare_server_metrics_source.py`: `MISSION_RETURN_PATCH`, applied after
  the single player patch (same file), receipt key `mission_return_patch`,
  contract entry `mission_return`. Guest contract
  `armport_server_metrics_contract.mission_return_changed` (called when the
  server is admitted).
- `server_metrics_native.py` `mission_fixture`: the shipping function body
  compiled with stand-ins. `mission_gone` (zone with a MissionStart point:
  not used, saved place, turned, no error, flag cleared, one line),
  `mission_gone_no_spawn`, `mission_enter` (mission map: at its MissionStart;
  without one the old error), `mission_other_arrivals` (plain login not
  turned; mission exit turned). The unpatched control fails `mission_gone`
  on `spawn_lookups == 0 && at(saved)`. Evidence file regenerated (43 cases).
- `character_zoning.MISSION_GONE`, `MapLaunchHistory.collect`: each zone
  server's row gets `mission_gone` (`count`, up to 4 `returns` with `map_id`
  and `pos`), searched over the whole capture.
- `test_several_heroes.test_a_sample_is_recorded_and_sent`: the patched
  reader returned one shared dictionary, so two samples were one record and
  the test failed when a millisecond passed between them. Test only.
- App: version only.

Tests: `armport/tests/test_single_player_mission_return.py` (4),
`test_map_generations` (1 more), `server_metrics_native.py` locally on a
staged tree (all 43 cases and every unpatched control). Local: armport/tests
739 OK, tools/android 203 OK, `test_several_heroes` 17 OK, app Java compiles
(167 classes).

Not shown anywhere: the patched MapServer with a real stale row. CI's
sessions end by logout, and its mission probe leaves the mission before the
save, so no CI run has a hero flagged this way; the function was run on a
Linux host with stand-ins, not inside the server.

Correction from the owner's second export (`20261129-052531`, 0.13.91, one
session 05:22:35 to 05:24:10 UTC, login count 33 to 34; "abandoning and
reaccepting the mission, but same result"): the owner was right that the
marker leads into the lobby building. In that session the client log has
four `Exiting door` lines (lobby in, out, in, out), the abandon dialog,
`ContactInteract:CellCall` to contact 865 and `Task:Add Compound3` at
05:23:25; no `Team:Create`, no mission door.

- The compass star was measured on `android-connected/capture-2.png` of both
  exports (letters 24 px per 45 degrees, strip centre x=400): from inside the
  lobby at (-1425.0, 170.0, 279.5) it reads 149 degrees, from outside at
  (-1453.0, 239.0, 318.0) it reads 223. With north = -z, east = -x (Fort
  Darwin then lies north-east, as in the game) the lobby door marker
  `GotoSpawn Exit_Lobby_Arach_01` at (-1450.5, 239.0, 320.5) predicts 148 and
  225; the mission door predicts 84 and 82. The red and teal "!" in the
  pictures are HUD icons (same screen place in both), not markers.
- Mechanism: the client asks the server for each waypoint
  (`CLIENTINP_REQUEST_WAYPOINT`, `parseClientInput.c`). The server takes
  `entGetNearestBeacon(e)` (nearest combat beacon by plain distance, cached in
  `e->nearestBeacon` until `entUpdatePosInstantaneous`) and
  `beaconGetNearestBeacon(destination)`; when their clusters differ,
  `beaconGetNextClusterWaypoint` returns the source position of the first door
  connection on a cluster path.
- The graph in the pack (`coh-navigation-maps-v1.0.0`,
  `v_city_01_01.txt.v8.bcn`, 93,645,609 bytes, read with a parser written
  from `beaconFile.c`; blocks rebuilt as `beaconRebuildBlocks` does, 38,852
  sub-blocks, the file's own count): 407,059 combat beacons, 125 with no
  connection in either direction, 184 clusters (357,169 beacons in the
  largest, 45,375 in the second, 125 of one beacon). The beacon nearest the
  hero's login place is (-1454.0, 240.0, 320.0), 2.4 feet away, one of eight
  single-beacon clusters within 15 feet of the lobby's four exit spawn points;
  the lobby itself is a cluster of 162; the mission door, Fire Wire and
  Kuzmin are in the largest cluster. So the path is single beacon, lobby
  door, lobby, exit, main cluster, and the waypoint is the lobby door. The
  unconnected beacons sit at encounter and spawn positions.
- The build report of the pack has `combat_beacons` and `connected_beacons`
  per zone: 31 of 64 zones have unconnected beacons, 857 in all (71: 125,
  81: 109, 19: 94, 43 and 14: 55).

CI at `7836280d3` (build 46217676673; `server-metrics-source` log lines
`mission_gone: ARMPORT_MISSION_GONE_V1 map_id=71 name="Hero" pos=-2705.0,239.0,151.0`
and `unpatched negative control: expected missing-mission_gone assertion`):

| Run | Form | Zone server new / reopened | Mission |
| --- | --- | --- | --- |
| 46224426610 | trusted (APK source) | 368.9 s / 23.6 s | |
| 46227043455 | zc, mission probe | 206.9 s / 87.3 s | map 915 ready 71.4 s |

Mission run: `mission_maps` started 1, refused 0, arrivals 1, returns 1,
ended with exit code 0 (`office_30_layout_03_01.txt`, request to arrival
145.0 s): the patched `setInitialPosition` still starts a mission hero at
`MissionStart`. No `ARMPORT_MISSION_GONE_V1` line in either job log, as
expected (no flagged hero).

APK 46229719925 at `7836280d3`: 93,962,754 bytes, sha256
`f880055790f367f07282a840e257f9b170bdded3ea8d053bc9cd1f39280f53ad`, signer
unchanged, downloaded and hashed; 53 guest files equal the commit; 13 of 105
entries differ from 0.13.91; `game-package-trusted.tar.gz` holds the rebuilt
`MapServer.exe` (7,489,024 bytes, with the record prefix; `game-package.json`
names `mission_return_patch`); the 0.13.36 server in `game-package.tar.gz` is
unchanged and does not have the patch. Sheet: `THOR-TEST-0.13.92.md`.

Next: (0) 0.13.93: `beaconGetNearestBeacon` leaves out beacons without
connections, and the server records each waypoint answer; (1) the owner's
mission test at the real door (the title fix);
(2) navigation graphs for mission maps; (3) a CI session that ends inside a
mission, then a reopen (needs a way to end a CI session without a save);
(4) keep the per-session map data links between launches.

## 0.13.91 (106): a mission map's window title no longer ends the session

Thor test of 0.13.90, 2026-11-28 12:30 CST (owner): "Was able to open Ralakar,
Prima and create a 3rd character. When using Ralakar for a mission map, it
crashed to app launcher main menu". Exports `20261128-174252` (setup),
`-174317`, `-175133`, `-181131`, `-182802`.

What the exports show:

- 174317: Ralakar (map 71) chosen with Prima expected (early zone 1):
  `zone_choice` `another_saved_hero`, `left_loaded_zone_map_id` 1, passed.
  Character list 241.5 s after Play, in the world 468.0 s. The launch that
  Android ended on 0.13.89.
- 175133: Prima (map 1) chosen with Ralakar expected (early zone 71), passed;
  list 123.1 s, world 279.2 s.
- 181131: third hero made in the list (Iledrion, `class_dominator`, id 3),
  saved and verified; then `cleanup_failed`: "Wine descendant cleanup: Cannot
  inspect same-UID Wine ownership". `wine_process_cleanup.permission_observations`:
  group 32019, state R, started during the cleanup, `group_inspection`
  errno 13, `unresolved_group_permission_denied`. Its `status` was readable
  (same UID, not hidden), its environment was not. The owner force-stopped as
  told (exit record 18:12:53, reason 10).
- **The close on 0.13.89**, from `android_process_exit_history` (16 records):
  2026-11-27 19:07:44 UTC, `reason` 3 (`LOW_MEMORY`), `importance` 100,
  `pss_kib` 229,611, `description` null. The guest saw the login at
  19:07:40.39. Its last samples (19:07:34): MemAvailable 8,180 MiB, SwapFree
  3,342 of 4,095 MiB, PSI full avg10 0.06. The 0.13.85 close (2026-11-26
  01:09:46) has the same record. Not a crash, and not the other-zone path.
- `trim_memory level=15` (Android's memory factor "critical") twice today
  with 7,760 and 6,786 MiB available: in 182802 7.5 s after the login, about
  0.5 s after "Preparing private map data directories" began (the session's
  zones tree: 36,834 files, 4,434 directories, about 95 s on the main thread
  when the chosen hero's zone is not the prepared one; no memory tick ran in
  it); in 181131 one second before `session_hero` of the created hero. PSI
  full stall over that stretch: 282 ms in 182802 (warning), 12 ms in 174317
  (none). Working theory, not shown: a stall burst there, on a bad day long
  enough for lmkd. Each launch makes these links again (25.7 s for the Atlas
  tree at start); keeping them between launches would remove the stretch.
- 182802 (mission maps on): Ralakar went 71 to 915
  (`MAPS/MISSIONS/UNIQUE/I21_UNIQUE_MAPS/MERCY_ISLAND/OPERATIVE_KUZMIN/HIDDEN_LONGBOW_BASE.TXT`)
  in 8,268 ms on the warm spare; the server printed `ARMPORT_CLIENT_READY_V1`
  and the client the briefing. 0.6 s later the guest failed with "Actual CoH
  window or startup evidence disappeared during observation":
  `current_client_title` wanted `.txt` in small letters and the title was
  `City of Heroes : MISSIONS/.../HIDDEN_LONGBOW_BASE.TXT  PID: 832`
  (`editShowTitle` prints `world_name` as sent). CI's probe mission
  (`L1_P_Clockwork_Mission1`) has a lower-case name. The first mission ever
  entered on the phone.
- The mission server: "Beacon file not loaded for map" (no navigation graph
  for mission maps, as designed in 0.13.84), and three "PowerRedirector but
  links to no valid powers" messages for the Primalist's Upheaval powers.

Changes:

- `client_startup_diagnostic.MAP_TITLE_PART`, `current_client_title`: a map
  path as the server spells it; `.txt` in any case; a name part begins with a
  letter, digit or underscore and may hold space `. , ' & ( ) + -`; no `..`,
  drive, leading slash, backslash or control character.
- `character_zoning.tick_memory_trace(now, busy=)`: with `busy` every
  `MEMORY_TRACE_BUSY_INTERVAL_SECONDS` (2), as output lines only; lines go on
  after the report's 360 samples. `character_zoning_scheduler.memory_detail`
  adds MemFree, Dirty, Writeback, Shmem, ActiveFile, InactiveFile,
  SReclaimable, SUnreclaim and `io_pressure` to the line (not to the report).
  The map data directory loop in `local_character_server` asks for a sample
  every 2 s (`busy` `map_data_directories`); a failure there is ignored.
- `game_device_diagnostic.recheck_unreadable_group`, `unreadable_identity`:
  an unreadable same-UID group is looked at again every 0.1 s for 2 s (within
  the scan's deadline): ended or replaced (`ended_before_recheck`) is nothing
  to clean; readable (`readable_on_recheck`) gets the whole inspection;
  still unreadable fails as before. The observation carries `name`,
  `parent`, `parent_name`, `parent_is_this_session`. No ownership is inferred.
- App: version only.

Tests: `tools/android/client/test_guest.py` (28; the Thor's title, 19
refused variants), `test_several_heroes` (17), `test_game_device_diagnostic`
(the five outcomes of the recheck). Local: armport/tests 734 OK,
tools/android 203 OK, app Java compiles (167 classes).

Not shown anywhere: the Thor's mission title in a real session (CI has no
zone pack, so that mission cannot load there; unit test with the title from
the export); the recheck against the real process (its nature is not known;
the report will name it); the 2 s memory lines on the phone.

CI at `0862c9669` (build 46178065718):

| Run | Form | Zone server new / reopened | Mission |
| --- | --- | --- | --- |
| 46185679720 | trusted (APK source) | 388.5 s / 24.0 s | |
| 46188837614 | zc, mission probe | 212.1 s / 91.4 s | map 915 ready 74.3 s |

Mission run: `mission_maps` started 1, refused 0, arrivals 1, returns 1,
ended with exit code 0; map `maps/missions/office/office_30/office_30_layout_03_01.txt`
(lower case), request to arrival 146.5 s. So the new title rule still accepts
a CI mission's title; it says nothing about a capital-letter name, which only
the unit test covers. The job log prints selected marks, not the guest's
event lines, so the `busy` memory lines are not visible there.

APK 46191999638 at `0862c9669`: 93,958,658 bytes (the same byte count as
0.13.90; 16 of 105 entries differ, none of them a dex), sha256
`2fb7ca9c72301ea37e2ff22ad0b54b8d21ba6970c8facd6fcd6a0d1def990ffd`, signer
unchanged, downloaded and hashed; 53 guest files equal the commit;
`client_startup_diagnostic.py` holds `MAP_TITLE_PART`, `character_zoning.py`
`MEMORY_TRACE_BUSY_INTERVAL_SECONDS`, `character_zoning_scheduler.py`
`memory_detail`, `game_device_diagnostic.py` `recheck_unreadable_group`.
Sheet: `THOR-TEST-0.13.91.md`.

Next: (1) navigation graphs for mission maps (5,105 maps; none today);
(2) keep the per-session map data links between launches (25.7 s at every
start, about 95 s more for a second tree, and the stretch where Android's
memory warnings fell); (3) the cause of the LOW_MEMORY closes, from the 2 s
lines if it happens again.

## 0.13.90 (105): evidence for an app that Android ends (no fix for the close)

Thor test of 0.13.89, 2026-11-27 13:10 CST (owner): "Prima opened without
issue, i was able to see the fps options. Ralakar on the otherhand crashed
the app to android home when trying to enter world with him". Exports
`20261127-190208` (setup), `-190231` (Prima), `-190853` (recovery checkpoint)
and `-190904` (the previous guest's `latest-report.json`).

What the exports show:

- Prima (190231) passed: `removed.opened_trees_sealed_again` 1, the two
  content folders built again (10,715 links, 104 s), 13 folders reused; zone
  server 134.7 s; in the world 420.6 s after Play; save verified. The FPS
  buttons were enabled (owner). The 0.13.89 fix holds on the phone.
- Ralakar (190853, 190904): session start 19:05:29 UTC. Expected hero Prima
  (played last), so Atlas Park (map 1) was the early zone. The guest saw the
  login at 19:07:40.39 and Atlas `map_ready_observed` at 19:07:40.46. Ralakar
  is saved on Mercy Island (map 71): `admit_zone_request` takes its activated
  branch and starts map 71 beside the loaded Atlas. The app's last checkpoint
  is the 120 s sample (19:07:29.1; `system_memory_available_bytes` 7.9 GB,
  threshold 226 MB, `system_memory_low` false); the app was open again at
  19:07:59. The process ended in between.
- The cause is not in the exports. A recovered export of 0.13.89 held no
  `android_process_exit_history` and no trace. The guest report is persisted
  only at map-ready (`persist_startup_observation`), so it cannot bound the
  time further. The app's handlers on this path (`client_login_ready`,
  `session_hero`, `character_initial_zone`) run inside `catch (Exception)`,
  and nothing in the app ends its own process.
- Two candidates. (1) Android stopped the app for memory: the close at the
  character list on 0.13.85 (2026-11-26 01:09:46 UTC) was exit reason 3
  `LOW_MEMORY` at importance 100 with about 11 GB free at setup, so free
  memory seconds earlier does not exclude it. (2) An `Error` or an unguarded
  thread in the app's code.
- Never run before: a saved hero chosen from another zone than the prepared
  one. `test_several_heroes` covers the decision; CI's two heroes are both in
  Atlas Park. The activated branch worked on the Thor for a new hero (0.13.87,
  export 160620).

Changes (all evidence; `is_success_proof` false everywhere):

- `ClientCrash` (new): `install` in `ClientService` and `ClientActivity`
  keeps Android's own handler and first writes `android-crash.json` (thread,
  exception chain, 48 frames per cause, under 48 KiB). `evidence()` builds
  `android-interruption.json` for a recovered export: `last_crash`,
  `exit_history.records` (`reason`, `reason_name`, `status`, `importance`,
  `description`, `pss_kib`, `rss_kib`, `timestamp_utc_ms`) and, for the newest ANR (6)
  or native crash (5), Android's own trace (text to 256 KiB, binary to 96 KiB
  as base64, `trace_truncated`).
- `ClientReports.InterruptionEvidence`: a recovered export carries
  `android-interruption.json` (to 768 KiB) and `operation.log` (to 4 MiB).
- `ClientRuntime.line` writes `operation.log` as it grows (`openLiveLog`,
  `liveLogLine`, `LIVE_LOG_LIMIT` 1200 KiB of characters, flushed per line),
  so the log survives the process.
- `ClientRuntime.EXIT_HISTORY_RECORDS` = 16 (4 before) in every export's
  `android_process_exit_history`, each with Android's `description` (to 240
  characters). Android keeps 16 records per app, and four might not have
  reached back to the close on 0.13.89 after an update and some restarts.
- `ClientService.onTrimMemory` writes lifecycle `trim_memory level=…
  available_mib=… low=…` (the same level at most once in 10 s).
- `recordLifecycle` writes a checkpoint also at `local_login_observed`,
  `session_hero …`, `initial_zone_…` and `trim_memory …`.
- `character_zoning.tick_memory_trace` prints each 10 s sample as a
  `guest_memory_sample` event (MemAvailable, Cached, swap, PSI), which lands
  in the live `operation.log`.

Tests: `test_client_crash_java` (5; record, handler order, live log, 16
records, checkpoint triggers and `trimMemoryEvent` run as shipped),
`test_process_exit_history` (4), `test_client_report_recovery_java`,
`test_several_heroes` (14, `MemorySampleLineTests`), `test_startup_ci_chain`.
Local: armport/tests 734 OK, tools/android 203 OK, app Java compiles against
android-33 (167 classes).

Not shown anywhere: all of the app-side evidence. The Android app does not
run in CI; `ApplicationExitInfo`, `onTrimMemory`, the uncaught-exception
handler and the recovered export's two new files are exercised by javac
harnesses with stubs and by the Thor only.

Not done, on purpose: stopping the idle loaded zone when another hero's zone
is asked for (no CI coverage, and the cause is not known); a CI probe for a
saved hero chosen from another zone (needs a scripted hero saved outside
Atlas Park; CI cannot reproduce an Android process death either way).

Stopped runs: runtime 46057798110 (first try, cancelled for the trace
change), build 46058321213 at `ba23f4bde` with runtime 46068309251 (cancelled
before the APK step for the 16 records and memory records; nothing was
published from it).

CI at `1b4ade867` (build 46069408779):

| Run | Form | Zone server new / reopened |
| --- | --- | --- |
| 46079013570 | trusted (APK source) | 361.0 s / 23.7 s |

One runtime run only: the change on the game side is one output line, and
the rest is app code that CI cannot run. The job log prints selected marks,
not the guest's event lines, so `guest_memory_sample` is not visible there;
the run passing shows that sending it disturbs nothing.

APK 46082470173 at `1b4ade867`: 93,958,658 bytes, sha256
`fd3774d3dd1c215421e2b93866e2b940430ded5bcacb38a3640f8826c361031d`, signer
unchanged, downloaded and hashed; 53 guest files equal the commit;
`character_zoning.py` in the file holds `guest_memory_sample`; the dex holds
`ClientCrash`, `ClientCrash$ExitRecords`, `ClientReports$InterruptionEvidence`,
`android-interruption.json`, `android-crash.json`, `trim_memory level=`,
`getTraceInputStream`, `onTrimMemory`. Sheet: `THOR-TEST-0.13.90.md`.

Next, from the owner's export: the exit record at about 2026-11-27 19:07:45
UTC (`reason`, `description`). `LOW_MEMORY`: stop the idle loaded zone before
the chosen hero's zone starts, or do not start the early zone when more than
one hero is saved; with CI coverage first. `CRASH` / `CRASH_NATIVE` / `ANR`:
the trace names the code.

## 0.13.89 (104): the zone starts again after an update that changes the Primalist's files

Thor test of 0.13.88, 2026-11-26 21:53 CST (owner): "Tried launch A - stated
map failed to load when trying to select Prima". Exports `20261127-035125`
(setup) and `-035141` (launch A).

What the export shows:

- Eligibility passed (`eligible`, `hero_count` 2, `primalist_class_number`
  56412): the 0.13.88 fix for a saved Primalist worked on the phone.
- The early start of Atlas Park failed after 63.9 s:
  `initial_zone.early_start.failure` = "Shared server data tree holds a
  regular file: /state/diagnostic/shared-server-data-0209cdcf4dd35a9b06cd6bf5/
  texts/english/menumessages.ms". Both Enter Game attempts then failed with
  "Earlier Atlas preparation did not complete; preserve data and export"
  (the half-made Atlas tree is never retried), and the game showed "Map
  failed to start".
- Cause: 0.13.88 changed the content identity (the icon's name in
  `pc_primalist.def`; `3fa56ed5…` to `2215c556…`). The phone's only shared
  tree, `0209cdcf…` (all 15 folders, 128,765 files, made by 0.13.85 with the
  old content; reused by 0.13.87 in export 160620), was not among the keys
  `shared_tree_plan` knows for the new identity, so `shared_tree` went to
  remove it. `remove_shared_tree` allowed links only, and a tree with the
  content holds the content's own files as regular files (0.13.85,
  `write_copy`). Its walk had made the root and some folders writable before
  it met the first one. Deterministic: every launch of 0.13.88 fails there.
- No CI run could find it: each starts on an empty machine, so no run had
  met a tree of another content identity. The first content change since the
  Primalist shipped was 0.13.88's.

Changes:

- `single_player_content.IDENTITY_HISTORY` lists every content identity
  shipped (a test ties its last entry to the manifest). `shared_tree_plan`
  takes a sealed tree of all folders made with an earlier content for the
  folders the content does not touch (`all_folders_earlier_content`), as it
  already did for the tree without the content: the update makes 10,715
  links, not 128,765.
- `inspect_shared_tree` walks a tree and changes nothing: owned real
  folders, links, and the content's own files (`single_player_content.
  own_copy`: single-link, owned, read-only with the content's fixed time, or
  a pending file of a stopped write). `remove_shared_tree` checks first, then
  opens and removes; a tree it refuses stays as it was.
- `restore_shared_seals` runs before the plan: a marked tree whose root is
  not read-only is sealed again when it holds exactly what its marker
  counted (`directories`, `linked_immutable_files`, `single_player_files`);
  otherwise the marker is dropped and the tree is an unsealed one. A borrowed
  tree is therefore never built again under a key of another content state.
- `prepare_atlas_runtime` keeps the first failure and later attempts say
  "Earlier Atlas preparation did not complete (<first failure>)".

Tests (`armport/tests/test_single_player_content.py`, on the real staging
code): the phone's state (a whole tree of the earlier content, root and one
folder opened) is sealed again and serves the untouched folders; a content
tree of the earlier version is removed with its content files and a pending
file; an opened tree that lost a link is dropped, not refilled; a file that
is nobody's copy (wrong mode, wrong time, or a hard link) still stops the
removal with every folder mode unchanged. Three of them fail on 0.13.88 with
the phone's message. `tools/android/interactive/test_saved_map_preparation`
covers the named first failure.

CI's update probe (`single_player_probe=update`, `COH_UPDATE_PROBE`):
`interactive_host.earlier_content_folder` rebuilds the content folder of
0.13.87 from this one (one line of one file; the result must be the identity
that version shipped), `stage_app_assets.stage(content_root=)` stages a second
assets folder with it, and `exchange_staged_files` exchanges by rename the two
files that differ (the content archive and the runtime manifest that pins it)
before the creation session and puts them back after it; the reopen runs with
this version's on the same kept state. One folder is bound in both sessions:
the first try (45947520586 at `297d58521`) bound the second folder, both guest
sessions finished, and the host refused the reopen ("World preparation metrics
differ from complete fresh/reused staging") because the guest had verified the
world archive again, being another file than its receipt named.
`update_probe_validate` requires the two identities, a replaced content tree
(`removed.other_identity_trees`) and reused untouched folders;
`ARMPORT_UPDATE_PROBE_V1` carries the trees. It replaces the Primalist probe
in the chain (it makes and reopens a Primalist too).

CI at `ba4f0bc5d` (build 45951872879; `297d58521` was build 45938386864):

| Run | Form | Zone server new / reopened | Trip |
| --- | --- | --- | --- |
| 45962174259 | spare + update probe: Primalist made with the 0.13.87 content, reopened with this one's (`class_primalist` twice) | 214.0 s / 167.8 s | 10.3 s |
| 45966947122 | trusted (APK source) | 368.0 s / 23.6 s | |
| 45971549887 | heroes probe | 197.5 s / 86.1 s | 80.2 s |
| 45979451178 | spare | 167.7 s / 23.5 s | 9.3 s |

`ARMPORT_UPDATE_PROBE_V1` in 45962174259: creation built `content_folders`
(10,715 files) and `untouched_folders` (118,050) in 97.1 s; the reopen removed
one tree of another identity, built `content_folders` again and reused
`untouched_folders`, 12.9 s. `ARMPORT_UPDATE_FILES_V1` names the two exchanged
files. The reopen's zone server compiled the class and power lists again
(167.8 s; request to ready 330 s).

APK 45984057354 at `ba4f0bc5d`: 93,954,562 bytes, sha256
`6be15dfb2dd28d48bc104222b0d98d314a94f5384ea4f132dbe7b4e915298e50`, signer
unchanged, downloaded and hashed; 53 guest files equal the commit;
`local_character_server.py` and `single_player_content.py` in the file hold
`restore_shared_seals`, `inspect_shared_tree`, `IDENTITY_HISTORY`; the content
archive in the file has `files_sha256` `2215c556…`. Sheet:
`THOR-TEST-0.13.89.md`.

Not shown: the phone's exact state in a real session (one tree of all folders,
half opened; unit tests only), the app-side fixes of 0.13.88 on Android,
mission-map navigation on the Thor, a chosen hero saved in another zone, a
villain second hero.

## 0.13.88 (103): a saved Primalist opens again; a hero made in the character list is accepted

Thor test of 0.13.87, 2026-11-26 (owner): "I was able to create a second
character alongside Ralakar, primalist icon did not show in character
creation, when attempting to start with mission maps ticked it failed twice.
… on the new character, the FPS settings were greyed out for its duration in
the world". The Primalist-only saved game is not needed (owner) and is left
as it is.

Exports `20261126-160606` (setup), `-160620` (the hero made in the list),
`-160736`, `-160749` (the two failed starts):

- **The saved game could not be opened once it held a Primalist.** Both
  failed starts stop in eligibility with "Character attribute is absent from
  the accepted mapping: ents.class". Eligibility reads every hero before
  `prepare_runtime` appends `Class_Primalist` to the accepted names, so a
  saved hero of that class had a class number nothing accepted. Mission maps
  had no part in it. No Primalist had been reopened before: the CI hero of
  0.13.85 to 0.13.87 was a Blaster with the option on, and the 0.13.87 sheet
  and issue comment were wrong to say CI "created and reopened a Primalist".
  Fix: `local_login_server.primalist_stored_number()` reads the one stored
  `class_primalist` row; `single_player_content.accept_stored_class_attribute`
  accepts it only if it is the number this version would append
  (`expect_class_attribute`), otherwise the session stops with "The saved
  game holds the Primalist class under another number than this version
  expects". `LocalCharacterServer.initialize` calls it before the heroes are
  read (`eligibility['primalist_class_number']`).
- **The app reported the created hero's session as failed** ("The guest
  completed, but its current-session client evidence did not match this
  APK") although the guest had proved the save. `clientObservationAccepted`
  wants a session budget for a manual session; a created hero has none.
  Fix: `ClientAcceptance.createdHeroObservationAccepted` (manual session,
  finish requested, no budget rows) used by `ClientRuntime.guestAccepted`
  when `heroCreatedInSession`.
- **FPS buttons greyed for the created hero.** Two gates:
  `performanceCommandInputAllowed` needed `sessionBudget.canMove`, and the
  activity enables the buttons on `sessionPhase` connected/grounded. Fix:
  `heroCreatedInSession ||` in the first, `ClientRuntime.menuPhase()`
  ("connected" once a created hero is in the world) for the second; the
  report keeps `sessionBudget.phase()`.
- **No Primalist icon in the creator.** `pc_primalist.def` named
  `archetypeicon_primalist.texture`; the client strips only `.tga` (and
  three-letter suffixes) when it looks an icon up. Now `.tga`; the build
  checks the compiled class list. The content identity changes, so the first
  launch after the update links the content folder and compiles the class
  and power lists once more. The creator's three showcase pictures
  (`archetypeshots_<class>_0..2`) do not exist for the Primalist.

Checking the app side without a device: a small harness
(`Replay.java`, kept outside the repo) runs `ClientAcceptance` over a real
export. On `-160620` every predicate is true except the 0.13.87 observation
rule; with the new rule all are.

CI now makes a real Primalist: with `single_player_probe=true`
`interactive_host.PrimalistCharacterInteraction` picks the Melee play style
and finds "Primalist" in the archetype list by OCR; the save proof names the
hero's class (`creation_report['class_name']`), printed as
`ARMPORT_HERO_CLASS_V1`, and the probe fails unless creation and reopen both
say `class_primalist`.

Tests: `test_character_profile_eligibility.test_pg_saved_primalist_reopen`
(real PostgreSQL; fails with the device's message when the fix is disabled),
`test_single_player_content`, `test_client_zoning_java` "heroes",
`test_client_sidebar_runtime`, `test_several_heroes`,
`armport/tests/test_primalist_probe.py`.

CI at `f48a8a244` (build 45879536548). The first probe, 45875126986 at
`8c9f88ed4`, made and saved a Primalist and failed only in the host:
`armport_validate_observer` compared the steps with the first hero's script
(now it takes the interaction that ran; `primalist_projection`).

| Run | Form | Zone server new / reopened | Trip |
| --- | --- | --- | --- |
| 45889160018 | spare + Primalist probe: Primalist created, saved, reopened (`class_primalist` twice) | 172.7 s / 23.6 s | 9.6 s |
| 45893114240 | trusted (APK source) | 389.5 s / 23.9 s | |
| 45897435657 | heroes probe: HEROTWO made in the list, then THORHERO chosen | 198.1 s / 86.4 s | 78.8 s |
| 45903889193 | spare | 162.7 s / 23.1 s | 9.2 s |

`ARMPORT_PRIMALIST_FRAME_V1` in 45889160018 carries the creator's archetype
list as drawn when the bar was found: the Primalist's bar shows its paw icon
between Scrapper and Brute.

APK 45907324995 from 45893114240, tag `coh-atlas-gameplay-v0.13.88` at
`f48a8a244`: 93,950,466 bytes (the same size as 0.13.87, another file),
sha256 `73b5f7e753dcb6ca68d4e04717fa920bbef902fb5d6bea948064f4d0b27a1af0`,
signer unchanged; downloaded and hashed; 53 guest files equal the commit; the
dex holds `createdHeroObservationAccepted` and `menuPhase` and no "Switch
hero slot"; `data/bin/classes.bin` in the client package names
`archetypeicon_primalist.tga`. Sheet: `THOR-TEST-0.13.88.md`.

Not shown: the app-side fixes on Android (harness and replay only), the icon
on the Thor, a chosen hero saved in another zone than the expected one, a
villain second hero, navigation with mission maps on the Thor, travel by a
hero made in the character list.

## 0.13.87 (102): several heroes in the one account, chosen in the game's own character list

Owner, 2026-11-25: "every account can create multiple characters - I don't
like the whole 'switch hero' method. Ideally, multiple characters should be
able to be created per account without that."

Before: a session followed exactly container 1 of COHLOCAL. A second hero made
in the game's character list stopped the session ("More than one character
exists") and every later reopen refused that saved game. The account's slot
count is account data (`ShardAccountCon.slot_count`), so empty slots cannot be
hidden for a session; a creation inside "Play" has to be followed.

Design (guest; the three layers are the server, the session orchestrator and
the app):

- **The session's hero** is `local_character_server.HERO_ID` beside
  `CHARACTER` (`bind_hero(name, id, replace=)`); every check that said ID 1
  reads it, or checks that the IDs of one record agree
  (`character_session_budget`, the app's `sameHero`).
- **Start.** Eligibility accepts N committed heroes of the one account with
  distinct names. A hero whose first zone never started (name, account, start
  zone; every MapServer field NULL; rows only in Ents and Ents2[0]) is removed
  like the first one, under any ID and without touching the ID sequence
  (`unfinished_hero`, `remove_unfinished_hero`); the single such row keeps the
  explicit "Resume first character creation".
- **Baseline.** `capture_baseline` reads every hero before the client can log
  in (`hero_baselines`: identity, rows, snapshot, login count, saved position,
  enhancements) and expects the one played last (`hero_order`,
  `ents.LastActive`); its zone is the one started beside the client.
- **Choice.** While the session waits at the character list it reads the
  resume lines of its zone servers for any hero name (`entered_heroes`). A
  name other than the expected one is another saved hero
  (`use_hero_baseline(chosen=True)`: ID, name, baseline, saved position; only
  before the first connection) or a new row (`adopt_created_hero`). Guest
  event `session_hero`.
- **A hero made in the character list** turns the running session into
  `LocalCharacterZoningCreatedHeroServer` (the creation's checks: the new row
  is the only change to the inventory, its committed rows at save). The proof
  stays under `character_reopen`, says `created_in_session`, and carries no
  reopen field; the orchestrator and the app read it as a creation (no
  session budget, Save available at once).
- **Zones before the first connection.** Only the expected hero's zone,
  another saved hero's zone, or the start zone of a row that was not there at
  the start may start (`other_hero_zone`; the row is awaited up to 10 s). The
  expected hero's zone, if still loading and never asked for, is stopped; if
  already loaded it stays and the chosen hero's zone becomes the session's
  when the hero resumes there (`enter_chosen_zone`). At connection a saved
  hero must be in its own saved zone (`connection_metadata`).
- **App.** `ClientAcceptance.sameHero`, `heroCreatedConnectedEvent`,
  `heroCreatedVerified`, `heroCreatedAccepted`; `ClientRuntime`
  `heroCreatedInSession`, `reopenedHero()`, `heroId()`, the `session_hero`
  event sets the expected name; `ClientSessionBudget.character(id)`,
  `ClientZoning.character(id)`. Play's hint and Setup's "Swap to the other
  saved game" (the 0.13.85 second slot; saved games are not merged).
- **Not supported:** deleting a hero in the character list (the inventory
  check stops the session); two heroes in one launch (Finish, then Play).

Tests: `test_several_heroes.py` (guest), `test_client_zoning_java.py`
"heroes" (app acceptance), `armport/tests/test_heroes_probe.py`. CI probe:
`single_player_probe=heroes` adds two sessions to a zc-form run: the script
makes HEROTWO in the second slot of the character list during a reopen, then
a reopen enters with the first hero while HEROTWO is the expected one.

CI for several heroes (probe `single_player_probe=heroes`, zc form):

- 45784712557 at `a0430a4cb`: failed in the first creation, "More than one
  character exists": `LocalCharacterZoningCreationServer` inherited the
  reopen class's `session_identity` (a saved hero among an unchanged
  inventory). Fixed in `de0406b28` (the creation rule, and
  `observe_chosen_hero` False); `test_several_heroes.py` gained the case.
- 45788558779: all four guest sessions passed; the host's legacy check of the
  last session expected a one-character profile.
  `character_reopen_host_smoke.validate_report(heroes=)` (`e55222c2b`).
- 45798191917 at `e55222c2b`: passed. `second-hero`: ID 2 HEROTWO, heroes
  count 1, expected 1, chosen 2, `created_in_the_character_list`. `first-hero`:
  ID 1, count 2, order [2, 1], expected 2, chosen 1, `another_saved_hero`.
- 0.13.87 chain at `e55222c2b`: build 45807264231; heroes probe 45821035737
  (same result; zone server 216.9 s new, 87.0 s reopened, trip zone 84.0 s);
  trusted 45830386270 (372.7 / 24.0 s); spare 45836206662 (157.6 / 23.5 s,
  trip 9.7 s); spare with both options 45841519885 (188.1 / 23.0 s, trip
  9.5 s; shared trees content_folders 10,715 + untouched_folders 118,050);
  APK 45847002904 (93,950,466 bytes, sha256
  `dab3e731d3c39b6eef7cf23a875ab3cb782e67f41f57c3d5b47d1126a5c22628`, signer
  unchanged; downloaded and hashed; 53 guest files equal the commit).

Not shown in CI: the app's acceptance of a created hero (the host observer
runs the second-hero session without an event validator and reads only the
guest's proof; the Java predicates are unit-tested against hand-written
records, and were read against `connected_event_data`/`saved_event_data` and
`adopt_created_hero`, which agree); a chosen hero saved in another zone than
the expected one (both in Atlas Park); a villain or Praetorian second hero;
more than two heroes; the awaited-row path (`NEW_HERO_ROW_SECONDS`).

Local PostgreSQL 16 runs in the session container (`pg_ctlcluster 16 main
start`, database `coh_test_startup_bundle`, `COH_REQUIRE_POSTGRESQL=1`):
`test_character_profile_eligibility` 41 tests including 22 real-database
cases, three of them for several heroes (`667cdb541`).

Known leftover in the published APK: `ClientZoning.switchHeroFolders` still
answers "...; Switch hero slot brings this one back." when the other saved
game is empty (the button is "Swap to the other saved game"); corrected in
the source after the release. Test sheet: `THOR-TEST-0.13.87.md`.

## 0.13.85 (100): the Primalist archetype, unlocked content, a second hero slot

Owner, 2026-11-25 (after a review of the "SoloExperienceMod" and a Primalist
definition zip the owner supplied): "Full implementation of the primalist;
unlocking of any power sets that state they need to be unlocked; identify
anything else that is locked and unlock it." 0.13.83 and 0.13.84 are still
untested on the Thor. Both new features are Test options, off by default; with
both off the session takes none of the new paths.

- **What the mod review found.** SoloExperienceMod is compiled i25/SCoRE
  programs and `Parse7` bins; this build is the Issue 24 lineage with `Parse6`.
  Nothing of it is used. Its trial scripts are plain text and differ from ours
  by small edits (noted for later: trials without a player minimum).
- **Locks.** Account locks in the data (1,079 `ProductOwned?`, 1,531 loyalty,
  837 `auth>` lines; 69 `SetAccountRequires` power set entries, 28 names) all
  end in `Common/account/AccountData.c`. `accesslevel char> 0 >=` (298 lines)
  is always true; `> 0` (24) is open to this build's access level 9 account;
  only 13 temporary test powers need more (`> 9`), and stay locked.
- **Unlock (COH_UNLOCK_ALL=1).** Client patch 0136 and server patch
  `patches/mapserver-single-player/0002-unlock-account-content.patch` are the
  same diff: with `ARMPORT_UNLOCK_ALL=1` in the process environment,
  `AccountHasStoreProduct`, `AccountIsVIP` and the loyalty node/tier/level
  functions answer yes; `AccountGetStoreProductCount` is untouched. The
  DbServer config gains 65 `OverrideAuthBit` lines (`game_diagnostic.
  UNLOCK_AUTH_BITS`; every name is one `authUserSetFieldByName` accepts).
  Server claim: `CONTRACT['account_unlock']`, `account_unlock_changed`,
  `account_unlock_available` (old fast servers keep every lock). The game
  then grants store and veteran badges and powers at login and the DbServer
  writes the bits into the character, so a reopen's changed tables are
  recorded (`unlock_all_changes`), not judged.
- **Primalist (COH_PRIMALIST=1).** `armport/content/single-player` (39 files,
  `manifest.json`; never `upstream/`): `defs/classes.def` with the include on,
  the class file (new; its `ctatprim` store lock kept, so the class shows as
  locked without the option), the 18 Primalist power files of the
  zip (own animation bindings, tuned numbers), 17 new `.pfx` files, the class
  name text, a text for its locked tooltip and `PrimalEnergyTip`. The zip's shared files (inherent, pool,
  pets, catalog) carry unrelated changes and are not taken; every text key
  and keyword the files use exists in our data and parser.
  - Client: the content folder is the first data root when CI compiles the
    client's bins (`armport-build.yml`, check: `classes.bin` holds
    `Class_Primalist`). The archetype's product (`ctatprim`) is owned only
    with `ARMPORT_PRIMALIST=1`, never through unlock-all.
  - Device server: `single-player-content.zip` in the app (packed by
    `stage_app_assets.single_player_content`), `android/guest/
    single_player_content.py`. `stage_map_data` writes a private copy in place
    of the link to the import (read-only in the shared tree), the tree
    identity gains the content's identity (trees are prepared again once),
    and after each prepared-cache install the Parse6 bins under
    `data/server/bin` whose file table names a replaced file are removed
    (`drop_stale_bins`; the fast server parses text for a missing bin and
    writes it). `data/bin` is never touched: those are the client's copies,
    staged from the import and listed in the kept tree's receipt. Message bins
    have no file table and are left: the server lacks three display strings.
  - Database: `vars.attribute` gets `56412 "Class_Primalist"` appended in the
    session's runtime copy before the DbServer starts, and the expected rows
    gain it (`append_class_attribute`); the DbServer inserts a trailing new
    name itself. The archetype is active when requested **or when
    `dbo.attributes` already holds the name**: a session without the line
    would fail its schema check. Versions before 0.13.85 fail that check on
    such a saved game (one-way; said in the option's label).
- **Second hero slot.** The app holds one hero (profile folder
  `client/state/diagnostic/android-local-login`). `ClientZoning.
  switchHeroFolders` renames it to and from `.other-hero` (Setup tab,
  "Switch hero slot"); with an empty saved slot "Create fresh character" is
  offered. Run for real in `test_hero_slots_java`.
- **CI probe.** `armport-app-runtime.yml -f single_player_probe=true` (also
  `unlock` or `primalist` for one of the two): both sessions with
  `COH_PRIMALIST=1` and `COH_UNLOCK_ALL=1`; its own notice "single player
  <session>" (`primalist`, `content`, `single_player_stale_bins`,
  `account_unlock`, `class_compiled`, `kept_data_trees`, `unlock_all_changes`,
  `single_player_database`). Use a form with `external_maps_run_id` (the app's
  DbServer), never the bare trusted form: see the first item below.
- **Found by the probe, in order (four builds).**
  1. *CI's 0.10.0 donor DbServer cannot reopen an unlocked hero* (runs
     45587687203, 45599411952): unlock gives a hero 24+ reward tokens; that
     DbServer reads child rows in heap order and then inserts row (1, 0) again
     (`pk_rewardtokens`). The level-up repair layer orders by SubId
     (`patches/levelup-ui-repair/0001-pg-empty-row-witness.patch`) and the app
     always ships it under the external-maps DbServer. Not an app fault.
  2. *The creator script stayed on the Body page* in two of five runs with
     unlock (45582592008, 45595038618; words on screen: Body, HUGE, the
     name). The Next click is sent again after 3 and 8 checks
     (`COSTUME_RECLICK_AT`); not seen again since.
  3. *Every launch with the Primalist prepared the zone data anew* (run
     45627352623: reopen compiled 95 files, zone server 167.5 s instead of
     23 s). Cause one: the mirror's `single_player_files` count was an unknown
     key in the kept tree's receipt ("Atlas cache inventory differs") — now
     `OPTIONAL_STATS`. Cause two (run 45651572658): the first pass removed
     `data/bin/classes.bin` and `powers.bin`, receipt-listed files — now
     `BIN_ROOTS = ('server/bin',)`. Both refusals were silent by design (an
     unusable cache must not block a session); `kept_data_trees` in the
     probe's notice now shows them. `test_a_kept_tree_with_the_content_is_
     taken_again_by_the_next_session` runs the real seal, release, checkout.
  - Diagnostics kept: a failed session prints `ARMPORT_FAILURE_WIDE_V1` (the
    DbServer's first failed statement, the creator's screen words) and
    `ARMPORT_FAILURE_FRAME_V1` (a 32-colour copy of the last screen check,
    base64) as plain log lines; every creation logs
    `ARMPORT_CREATOR_COSTUME_V1`. A notice is cut at 4096 characters.
- **Not covered by CI.** Creating or playing a Primalist (CI's creation clicks
  a Blaster), the menus with unlocks, the hero slot on Android, the rebuild
  time of `powers.bin` on the Thor.
- **Known gaps.** No archetype icon or selection screenshots (the icon in the
  zip is not installed: the client's data view takes bins only), no ancillary
  pools for the class, balance untested.
- **The APK packer's inventory bound.** The first APK run (45700074655, after
  a full passing chain at `6bbb472c3`) stopped in `stage_app_assets`: 97 client
  inventory entries for a bound of 96 that the device checks too
  (`client_startup_diagnostic.verify_assets`). The archive is staged outside
  that inventory (like the zone graphs); the bound is 128 on both sides
  (`CLIENT_INVENTORY_LIMIT`), and `client_startup_diagnostic.py` is in
  `CHANGED_RUNTIME`. The published APK has 96 entries and 106 runtime files.
- **Chain.** Release commit `6bb8db37e`: build 45701470085; trusted
  45715767338 (zone server 387.0 s new, 23.8 s reopened, 0 files compiled on
  reopen); both options with the spare server and the app's DbServer
  45720659785 (172.8 s new, 23.4 s reopened, kept tree reused, 0 files
  compiled on reopen, trip's zone ready 9.3 s, 2 arrivals, save verified);
  APK 45724776095 (93,934,082 bytes, sha256
  `b2dae94d0502a65087481ed4991120989ec537252dd410e9009dde1e038524af`, same
  signer, 53 guest modules equal the commit, content archive members equal
  the repository's, client `classes.bin` holds `Class_Primalist`, both
  switches in the client and the fast server). With the options off, one
  commit earlier (`6bbb472c3`, build 45659793098; the two commits differ in
  the inventory bound, the staging of the archive, tests and notes): zone
  change 45683248678 (trip's zone ready 81.3 s on the 0.13.36 server), trusted
  45689127387, spare 45694752114 (22.9 s reopened, trip's zone 9.3 s), both
  options 45677583511. Earlier builds: 45568455266 (`66fc30b61`), 45612110480
  (`b8bb32c6a`), 45635506344 (`01fa7953e`).

## 0.13.84 (99): mission maps as a test option

Follows 0.13.83 by hours (2026-11-24); neither has been on the Thor. The
design is in the 0.13.83 section's "Mission maps" bullet. What the CI probes
(`armport-app-runtime.yml -f mission_probe=true`, zone-change form: stock
server, no zone pack, mission map in the Atlas tree) added:

- **Probe 45503799391 (failed, arrival not read).** `/startmission
  L1_P_Clockwork_Mission1 *` made the DbServer ask for map 915 (`is_static`
  0, `maps/Missions/Office/Office_30/Office_30_Layout_03_01.txt`, mission
  info `1:0:0:284:284:36:...`): mission ids start right above maps.db's
  static ids, inside the app's 1-999 "static zone" range. The request was
  admitted, the server ready in 67.7 s, the game loaded the map
  (`ready.sent` 0.7 s: 45 group files). The arrival was looked for under
  the log route `<world>_1`; a map outside maps.db logs as `<file name>_0`
  (`staticMapInfo.c` instance 0, `logcomm.c s_getInstNameForLogging`).
  `register_mission` now sets instance 0.
- **Probe 45510289790 (failed after the arrival).** Arrival recorded 146 s
  after the request (the stock server's late log). The next
  `interaction_deadline` ended the session: `SessionBudget.identity` knew
  static zones only. The zoning server now marks the proof (`mission_map`,
  cleared on the way out) and the budget accepts it. The same class of
  defect as Thor 0.13.56 (King's Row); `test_manual_session` now walks a
  mission arrival and return through the deadline check.
- **Probe 45514604480 (passed).** In (`office_30_layout_01_02`), out with
  `/exitmission` to Atlas Park, `/stuck`, save verified. The mission's
  server ended by itself after the hero left (`mission_maps.ended`, exit
  code -11: the process died on a signal while shutting down); it is
  forgotten, as designed.
- **Probe 45544977220 (passed; trusted server, spare, deferred loading: the
  Thor's set).** The warm spare (20.2 s to warm, loaded 50.6 s before the
  request) was assigned map 915 and had it ready 2.1 s after the request
  (server map load 888 ms; deferred beacons 43 ms, PhysX 162 ms). The
  client loaded it in 1,239 ms (`group_load` 867 ms, 51 files) after a
  3.7 s transfer; arrival recorded 5.6 s after the command, the return to
  Atlas Park 10.4 s. The emptied mission server was stopped for the next
  spare (`evictions`: `room_for_the_spare`) before it ended by itself, so
  no -11 exit here. `ready_route` `embedded_dbserver_logserver`,
  `mission_maps` `arrivals` 1, `returns` 1, `refused` [].
- **Not covered by CI.** The shared zone tree with the mission leaves
  (`zone_tree_collision(True)`; CI has no zone pack), a mission entered by
  its door, enemies and objectives, the app's side (`ClientZoning`
  accepts the marked arrival in the Java harness only), saving inside a
  mission, a second mission in one session.
- **Chain.** Build 45521275964 at `ec0c2c48c` (third attempt: 45519716880
  and 45520472353 failed in `libraries`, whose sparse checkout has neither
  the untracked pack manifest nor `docs/`; the audit evidence moved to
  `armport/evidence/`). Zone change 45532798713; trusted 45537091983
  (370.8 s new, 23.9 s reopened, map load 4,843 ms); spare 45541284416
  (arrivals 19.4 s and 10.7 s after the command; 19.5 and 10.8 in 0.13.83);
  mission 45544977220; APK 45549409571 (93,622,615 bytes, sha256 df82f6ae...69f4c7, signer unchanged, 52 guest files equal the commit).

## 0.13.82 (97): citizen names, the hero's arrival read at once, a third zone server

From the Thor test of 0.13.81 (exports 20261124-043617 A defaults, -044655 B
`client_group_bins`, -045740 C both options; all passed) and two owner notes.

- **Thor 0.13.81.**
  - Trips, request to arrival: A 39.8 s (spare loaded 15.8 s before the
    request, not warm), 50.4 and 42.8 s cold (no spare: see below); B 20.0 s
    (warm spare, ready 18.0 s); C 29.0 s (spare loaded 20.9 s before) and a
    warm spare with deferred loading: `db_connect_begin` to `ready_published`
    10.86 s, `ARMPORT_DEFERRED_LOAD_V1 trigger=world_sent waited_ms=3235
    beacons_ms=3938 physx_ms=271`, the client's `map.start` about 10 s and
    `ready.sent` about 16 s after the request by its tick clock.
  - Client group loads, `full_ms`: A 4296/5056/4056/5024; B 9010 (wrote 428),
    5121, 5133; C (all from .bin) 2471/3666/4020.
  - Request pick-up: the game logged "moving to map" in the same second the
    request was seen (`travel_request_ticks.for_new_request` 2).
  - **The session read the hero's arrival 45-74 s late.**
    `native_ready_to_observation_ms` 73 s (A), 74 s (C); C's second trip was
    recorded at 61.3 s, by the two-minute room probe. The record is the
    entity log's "Connection:ResumeCharacter"; `logcomm.c` batches for
    `SECS_LOG_RESEND` 30 s and `log.c` holds lines `LOG_WINDOW` 60 s to sort
    them. Waiting on it: the app's "connected" phase (FPS buttons, Save),
    `_spare_wait_reason` (`character_not_in_the_world`, then 30 s settle), and
    after a trip `_make_room_for_spare`, whose own probe found the arrival
    and then waited `SPARE_ROOM_PROBE_SECONDS` 120 s (eviction 121.9 s after
    arrival in C).
- **Server layer `patches/mapserver-single-player`** (always on, no switch;
  `NpcNames.c`, `parseClientInput.c`, both pristine in the baseline closure).
  - `ReadNameFile` split lines at CR only; `upstream/i24` name lists are LF,
    so `s_NPCNamesMale/Female` and every `RandomNameFile` list were empty and
    `npcAssignName` set nothing. Now `strcspn(s, "\r\n")`. Native cases
    `npc_names`, `npc_names_crlf`; the unpatched control fails `count == 4`.
    The literal "null" the owner saw was not located.
  - `resumeCharacter` prints `ARMPORT_CLIENT_READY_V1 utc_ms= map_id= port=
    name="" auth=""` at its last return. Evidence only.
- **Guest.** `character_zoning.console_ready` builds the same record shape as
  `stock_ready` (`log_route: owned_zone_server_console`, same `source`);
  `stock_ready_now` reads the zone's console first, the entity log otherwise
  (`character_zoning.ready_records` counts both); used for the first
  connection on a non-Atlas zone and for arrivals (`_poll_stock_logs`,
  `arrival_source: zone_console_resume_character`). `stock_zone_binding`
  accepts either route. Atlas Park (map 1) keeps its legacy record.
- **App.** No typed `/maxfps 60` for the ARM64 client (`gameplay_60fps_auto
  skipped=client_starts_at_60`; `sendChatCommand` takes 3.2 s with input
  held). `zone-load-after-ready` defaults on. New `keep-previous-zone`
  (off): `COH_KEEP_PREVIOUS_ZONE`, only with the spare; policy capacity 3,
  `_make_room_for_spare` keeps the zone left last, `_assign_spare` and
  `_spawn_map` allow a third server. 25 options: 19 ticked, 6 unticked.
- **Client** patches 0134 (group-load split) and 0135 (transfer boundaries)
  are in this build.
- **Chain** (published: APK 45382486718 at `4953444f6`).
  - Two failures before it. Build 45334270110 (`70f7a048c`): zoning guards,
    `stock_ready_now` assumed `zoning_report`. Build 45335083041
    (`2acf2f643`) passed and its trusted run 45352283396 failed, "Atlas
    exited during character creation": `fflush(stdout)` in
    `parseClientInput.c` is `x_fflush((FileWrapper *)stdout)` there (`file.h`
    through `storyarcutil.h`; MSVC only warns) and asserted at the first
    `resumeCharacter`. Now `fflush(fileGetStdout())`;
    `armport/tests/test_server_console_flush.py` checks every map server
    layer, the native check requires the new flush.
  - Build 45356454107. Trusted 45371360117: zone server start 371.1 s for a
    new character, 23.9 s reopened (358.8, 23.4), map load 4,770 ms.
  - Spare 45377119759 with `defer_zone_loads` and `keep_previous_zone`:
    `ready_records` 5 from the console, 0 from the entity log. Trip to 101:
    zone ready 10.7 s after the request; client `xfer.wait` to `map.start`
    11.9 s, load 7.9 s. Trip back to map 1, still running: `xfer.wait` to
    `map.start` 2.45 s, no start, no eviction. Arrivals recorded 27.1 s and
    24.1 s after CI typed the command (0.13.81: 78.8 s for the second; its
    first, 13.0 s after the request, was before the client's `CLIENT_READY`
    could have been sent and is not explained). `_poll_stock_logs` still runs
    every `POLL_SECONDS` 5 s. `keep_previous_zone.kept` 0 and one spare
    start: the run ended before a second spare, so three servers together
    are unit-tested only.
  - Zone change 45347675663 (build 45335083041, same client), patch 0134:
    `full_ms` 5,756-6,391, of it `read_ms` 1,586-2,039 and 166 geometry
    loads 492-684 ms; about 4 s is building the definitions. Patch 0135, a
    trip to a running zone: `xfer.wait` to address 0.5 s, disconnect 10 ms,
    connected 0.2 s after the address, `map.start` 1.9 s after that.
  - APK: 93,614,346 bytes, sha256 `625c6cbc...b76eff8a`, signer unchanged,
    51 guest files equal the commit; the client holds the 0134 and 0135
    strings, the trusted MapServer `ARMPORT_CLIENT_READY_V1`.
- **Next.** Read arrivals from the console twice a second (5 s now); a
  console line for logout; Atlas Park's first connection still uses the
  legacy record; where the 4 s of definition building and the 1.9 s between
  connecting and `map.start` go.

## 0.13.81 (96): faster request pick-up, two experimental options (Claude, 2026-11-23)

0.13.81 is 0.13.80 with the request pick-up below (always on), client
patches 0132 (CI switch only) and 0133 (app option), and the server layer
`mapserver-deferred-load` (app option), described in the sections below.
Version, notes and `THOR-TEST-0.13.81.md` at the chain's head.

- **The five-second grid.** `request_to_map_ready_seconds` was 10.08, 10.09,
  10.14 and 15.1 s in CI and 20.21, 20.25, 20.33 and 25.29 s on the Thor:
  always a multiple of five plus the tick's own time. The session inspects
  its evidence every `PROGRESS_POLL_SECONDS` = 5 s
  (`client_interactive_diagnostic`), and `tick_external_maps` (the DbServer's
  request files, the spare's hand-over, a start's readiness) ran only inside
  that inspection. A trip's request waited 0-5 s before anything was started,
  and the recorded request time was the inspection's, so the wait was not in
  any measurement. (Readiness was also only *observed* on that grid, which
  is what made the figures multiples of five; observing costs a trip
  nothing. The one Thor 0.13.79 trip with both ends recorded, 73 to 71 in
  export 20261121-202117: the game logged the move in second 1795292295, the
  request was seen at ...298.270, 2.3-3.3 s.) The DbServer and the source zone server do not wait
  (`waitingEntitiesCheck` runs every `msgScan`).
- **Fix.** `LocalCharacterServer.tick_travel_requests`, called from the
  session loop's 0.1 s pass (`between_polls`) while the character plays:
  twice a second one listing of the request directory
  (`ExternalMapSupervisor.unseen_request`); only for an undecided request,
  or while a started zone is not ready, the ordinary tick runs at once. The
  spare's idle work (`tick_spare`, graphs ahead) keeps the five-second
  cadence. Report: `travel_request_ticks`. Tests: `test_stock_travel`.
- **First measurement of the layers** (run 45153845159 at `4d4dc1043`, both
  options on): the deferred steps ran (creation session: `waited_ms=1290
  beacons_ms=22`; CI's Atlas beacon work is small); creation zone start
  188.3 s to 167.8 s (the mesh cooking moved after ready), reopen stamped
  span 20.15 s to 18.52 s; the trip's "ready" stayed on the grid (10.14 s).
  CI now prints every zone server console's numbers (`zone server loads
  <session>` notice, `interactive_host.zone_server_loads`).

- **Chain** at `ca58343c8` (build 45160491073; runtime runs with
  `server_emulation=x87`).
  - Zone change 45175868959, `client_group_bins=true`: creation
    `text=541 wrote=541 full_ms=9861`, ready.sent 12.2 s; three reopen loads
    `bin=541 text=0 full_ms=5567..5668`, ready.sent 7.15-7.35 s (0.13.80:
    6352..7539 and 8.2-9.5 s). So parsing was about 1 s of `full_ms` and the
    write costs about 3 s once per zone. Zone starts 192.5 / 81.3 / 78.3 s.
  - Trusted 45181648415 (defaults): creation 358.8 s, reopen 23.4 s, map load
    17,823 / 4,523 ms. Its client `full_ms` is 12.4 / 10.4 s (0.13.80's
    trusted run 45125692618: 13.7 / 11.3 s): that run has no
    `proot_ioctl_filter`, the other two do.
  - Spare 45187469113, `defer_zone_loads=true client_group_bins=true`:
    `client_group_bins` absent before creation, present before reopen;
    deferred records, all `trigger=world_sent`: creation `waited_ms=1301
    beacons_ms=23 physx_ms=2717`, reopen `1227 / 19 / 253`, zone 101 through
    the spare `2877 / 14 / 237`. Trip: ready 9.28 s after the request
    (observed within a second now), `request_to_client_world_ready` 12.96 s,
    arrivals 13.2 / 78.8 s (0.13.80: 11.7 / 74.2), no resends. **3.7 s
    between a ready zone and the client's new world is unexplained**
    (suspect: `netSendDisconnect(&comm_link, 5.f)` in `commServerMapXfer`).
  - APK 45193693577: pre-release `coh-atlas-gameplay-v0.13.81`, 93,606,154
    bytes, sha256 `74648e103162bbb2b8b1c0b613097160af0e5cc77757e339dc368eb8790f8ba7`,
    signer unchanged, 51 guest files equal the commit, client holds
    `ARMPORT_GROUP_BINS`, trusted server `ARMPORT_DEFER_ZONE_LOADS`.
- **Prepared for the next build** (round3 only, not in 0.13.81): client
  patch 0134 (`read_ms write_ms geoload geoload_ms` on the group-load line:
  what the 5.6 s left of `full_ms` is; `geoLoad(..., GEO_INIT_FOR_DRAWING)`
  per library file is the suspect) and 0135 (`xfer.wait/address/
  disconnected/connect.begin/connected/scene.done` in the quiet log; the host
  reports them as `transfer_ms_before`). Tests `test_group_load_split`,
  `test_transfer_boundaries`.

## 0.13.81: the client keeps prepared group files (patch 0133; Claude, 2026-11-23)

- **Why 0132 was not enough** (CI run 45148219890, `client_library_bounds=true`,
  see the next section): the kept bounds worked (`kept=341`, then
  `cached=282 / 480 / 506`, `full=147 / 18 / 0`), and `groups.files.done` fell
  from about 7.0 s to 2.3 s after `map.start`. But `ready.sent` only fell from
  8.2-9.5 s to 7.9-8.4 s: the files are loaded anyway, later, by the map
  file (`map_ms` 0.28 s to 2.2 s) and by `finishLoadMap` (0.33 s to 4.6 s:
  `vistrayDetailTrays`, `groupWeldAll` open every tracker). This client
  needs every referenced library file at a zone load; loading them later
  gains nothing. 0132 stays a CI switch (`client_library_bounds`), without
  an app option.
- **The cost is the form they are read in.** The client is a production
  client on loose data (patch 0042); `tools/android/game/prepare_game_data.py`
  forbids `.bin` in imported data; only a development client writes
  `geobin/<file>.bin` after parsing (`groupLoadInternal`). So each library
  file is parsed from `.txt` at every zone load, about 20 ms each. The x86
  server writes and reads these bins: its map load is 18.5 s in the session
  that writes them and 4.8 s after (CI 45125692618).
- **Patch `0133-armport-group-bins-kept.patch`** (`Common/group/groupfileload.c`;
  totals in `armport_group_load_log.h`, `groupnetrecv.c`). With
  `ARMPORT_GROUP_BINS=<absolute folder>`: `makeBinName` names the bin under
  that folder instead of `geobin/`, and a file that had to be parsed is
  written there (`groupWriteGroupAndRootnameToBin`, the development
  client's own writer). Absolute paths bypass the folder cache
  (`fileExists`: one stat). A production client accepts a bin by signature
  and parse-table checksum only (`ParserIsPersistNewer`), no source dates,
  hence the folder per data identity. Totals line: `bin= text= wrote=`.
- **Why not `geobin/`.** The data view's identity (`merge_links`,
  `tree_sha256`) covers every source directory with its times, the private
  `geobin` included. Writing bins there would change it at each launch that
  wrote one: all links revalidated and the saved file list thrown away
  (about 110 s each on the Thor).
- **Guest.** `COH_CLIENT_GROUP_BINS=1` →
  `armport_interactive.client_group_bins_environment`: folder
  `armport-group-bins-<identity[:24]>` beside the saved file list, folders
  of other identities removed, report key `client_group_bins`. CI input
  `client_group_bins`. App option "Keep prepared zone object files
  (experimental, ARM64 client; faster zone loading)", pref
  `client-group-bins`, default off (lists: 18 ticked, 6 unticked).
- **Tests.** `armport/tests/test_group_bins_kept.py`.
- **Not known before the chain's runs:** whether the production client can
  write and read back these files, and how much faster a zone load is.

## 0.13.81: the client keeps object library bounds (patch 0132; CI switch only)

Built and run in CI; a CI switch without an app option (see above).

- **What 0.13.80's measurement showed** (CI run 45121536099, patch 0131's
  line, four loads of Atlas Park by the ARM64 client): `total_ms=6705..7939
  files=508 known=166 bounds=0 full=341 full_ms=6352..7539 map_ms=270..334
  defs=111 defs_ms=0`. Of a zone's 508 group files, 341 object library files
  are loaded in full at every zone load, about 20 ms each, 95 % of the span.
  The engine's shortcut (`objectLibraryLoadBoundsFile`: a `geobin` `.bounds`
  file whose checksum equals the server's lets the file stay unloaded, its
  public definitions only get bounds and are loaded when first needed) is
  refused for all 341. The server's checksum is over bounds its x86 build
  computed; the client has its own private `geobin` and no matching files.
  Whether it has any `.bounds` files at all is not known.
- **Client patch `0132-armport-library-bounds-kept.patch`.** With
  `ARMPORT_LIBRARY_BOUNDS_CACHE=<file>`: after `groupLoadFull` of a library
  file the public definitions' names and bounds are kept (what
  `objectLibraryWriteBoundsFile` would write), in memory and in the file at
  the end of the zone's group files (own format, Win32 file calls, checksum,
  temporary file and rename). At a later zone load a kept file is not loaded:
  `objectLibrarySetBounds` for each kept definition, as the engine's shortcut
  does. The engine's own check still runs first. An entry holds the library
  file's `fileLastChanged` and is not used when that differs. Totals line:
  `cached= cached_ms= kept=`. `groupfileload.c`, `groupfilelib.c` untouched.
- **Guest.** `COH_CLIENT_LIBRARY_BOUNDS=1` → `armport_interactive.
  client_library_bounds_environment`: the file is
  `armport-library-bounds-<identity[:24]>.bin` beside the saved file list,
  named by the data view's identity (`folder_cache_identity`), files of other
  identities are removed; report key `client_library_bounds`. CI input
  `client_library_bounds`; no app option.
- **Not known.** Whether the world is drawn complete and without long
  first-frame stalls when library files load on first need: the retail game
  worked this way, this client never has. CI can show the load times and
  that the session passes; the picture must be looked at on the Thor.
- **Tests.** `armport/tests/test_library_bounds_kept.py` (the store runs on
  the host over POSIX stand-ins in `armport/tests/library_bounds/`, with
  sanitizers when the compiler has them), `test_client_routing.py`.
- **Next.** Build; a stock-travel run with `-f client_library_bounds=true`:
  the creation session keeps (`kept=341`), the reopen session's loads must
  say `cached=341 full=0` and show what `ready.sent` becomes.

## Prepared for 0.13.81: a zone server finishes its load after it is ready (Claude, 2026-11-23)

Not built and not run anywhere yet: written while the 0.13.80 chain ran, host
tests only. Off by default at every level.

- **Why.** Thor 0.13.79, a trip through the spare zone server (zone 72,
  console tail of export 20261121-202117): the server loads 18.8 s after the
  request (map 8.4 s, `loading beacons` 4.7 s, encounter groups 2.1 s,
  collision triangles 1.7 s, `Starting novodex` 1.5 s), is ready, and the
  client connects 0.3 s later, has its world 77 ms after that and then loads
  the zone for about 8 s while the server waits.
- **What.** Server layer `patches/mapserver-deferred-load/0001-finish-zone-load-after-ready.patch`
  (`armport_deferred_load.h`, `groupnetdb.c`, `groupnetsend.c`,
  `beaconFile.c`, one call in `svr_init.c`'s main loop). With
  `ARMPORT_DEFER_ZONE_LOADS=1` the first map load of a process leaves two
  steps for the main loop: the beacon file (until then `beaconReload` runs
  without the file: the state of a zone that has none) and the PhysX world
  with the geometry free after it. They run before a tick, 500 ms after the
  first full world update went to a client, or after 3 s without one, or
  before a later map load. They are the server's own reload paths
  (`beaconreadfile`: `beaconReload`; `beaconCheckBlocksNeedRebuild` pairs a
  rebuild with `dbDoorCreateBeaconConnections`; `nxs_init_world`:
  `nwInitializeNovodex`; every PhysX use is behind `nwEnabled()`). Record:
  `ARMPORT_DEFERRED_LOAD_V1 status=ok trigger= waited_ms= beacons_ms= physx_ms=`.
  Expected: about 6 s off a trip and off a zone start a client waits for.
- **Not known.** Whether NPCs, pets, pedestrians and cars behave the same
  after a late read: no CI check sees them move. The audit of beacon users
  outside `beacon/` and `ai/` found only the door connections (re-made),
  `validate_spawn_points` (off) and a developer banner on the client (the
  world update says "loaded" while the read is pending). It must be played.
- **Switches.** Guest `COH_DEFER_ZONE_LOADS=1` (sets the server variable only
  for an admitted build that has the layer; report key `deferred_zone_load`);
  CI input `defer_zone_loads`; app option "Finish zone loading while the
  game loads the zone (experimental, needs Fast server)", pref
  `zone-load-after-ready`, default off. `START_OPTIONS_V1.deferred_zone_load`,
  `atlas_mapserver_phases.deferred_load`.
- **Tests.** Native fixture cases `deferred_load*` (six, with the unpatched
  control) and call-site checks in `armport/tests/server_metrics_native.py`;
  evidence regenerated with `tools/regen_host_checks.py` of the scratchpad
  (stage `retained_progress` from the baseline root, run the fixture with
  `--negative-control`, write `armport/evidence/mapserver-startup-retained-host-checks.json`).
  The MSVC build of the layer happens first in the next `armport-build.yml` run.
- **Next.** Build; A/B the spare run with and without `-f defer_zone_loads=true`
  (compare `request_to_client_world_ready_seconds` and the Atlas console's
  record); then a Thor test with the option ticked that watches NPCs and a pet.

## Thor test of 0.13.79 and what 0.13.80 does about it (Claude, 2026-11-22)

Exports `coh-atlas-gameplay-20261121-174319` (setup), `-174331` (first launch
after the update), `-202117` (launch A, recommended options, three trips) and
`-203001` (launch B, `server-x87-64bit` off, one trip and back). All 0.13.79,
all `passed`; `ARMPORT_FRAME_RATE_V1` median 61 in the world in each.

- **Trips** (request to the client's "Established successful MapServer
  connection"), all through a spare:
  - A, 71 to 72 (known): 30.7 s. Request to hand-over 7 ms
    (`graphs_checked_ahead` had done 72's receipt check, 1.9 s, ahead);
    spare `group_load_done` 18.79 s (it cooked 1,138 meshes new to the
    0.13.79 server, `cook_ms` 1,118); client 10.9 s.
  - A, 72 to 73 (never visited): **67.7 s**. Request 20:14:38.9, hand-over
    20:15:16.3: 37.4 s in `install_zone_beacon_graph(73)`
    (`launch_receipts.zone_graph_73`: `ran_in_full`, `no_receipt`, 35.6 s),
    then 19.3 s and 10.2 s.
  - A, 73 to 71 (known): 25.6 s (hand-over 3 ms, 15.1 s, 9.4 s).
  - B, 71 to 72: **49.4 s**. Hand-over 16.5 s after the request:
    `zone_graph_72` `ran_in_full`, reason `directory_changed: server`,
    14.6 s; and `zone_graph_71` the same at launch, 11.0 s.
- **Why B's receipts failed.** A receipt lists every directory that holds one
  of the step's leaves, with its listing. `zone_beacon_package.install`
  returned the zone's marker (`data/server/zone-beacons-<id>-installed.json`)
  among the leaves, so every zone's receipt listed `data/server`, and A's
  install of zone 73 added a marker there. Each new zone therefore cost every
  other zone one full run in the next session.
- **Why a full run takes 35 s.** `install` inventories the zone's inputs
  three times (before, after the proofs, before the marker); each inventory
  walks the object library and tricks (8,700 inputs: lstat and stat of every
  entry, stat of every target) for about 9.5 s through PRoot. The scopes are
  the same for every zone.
- **x87 option on the Thor** (A with, B without, 0.13.78 without): Mercy
  Island cold `definitions_done` 22.1 / 18.7 / 19.5 s, `group_load_done`
  17.3 / 17.5 / 17.7 s; Port Oakes on a spare `group_load_done` 18.8 (with
  1.1 s of cooking) / 19.7 / 19.8 s. No difference outside run-to-run
  variation. Cooking: 1,868 meshes in 2.08 s (`cook_ms`) against 9.7 s in
  0.13.78. CI's gain was cooking and does not carry to a start with a cache.
- **B's spare was assigned before the session had marked it warm**
  (`warm: false`, `db_connect_begin` 21.6 s: it had been waiting 21.6 s when
  the assignment came, 51.7 s after its launch). The hand-over was late
  because of the graph install above, not because the spare was loading.
- **The spare starts late after login**: launched 73-76 s after the client's
  connection, because the session records "connected" 69-76 s after the
  client (`observer_seconds_after_client`), then waits 30 s. Not changed.
- **Client zone load** (patch 0130, four loads in A): `map.start` to
  `ready.sent` 6.8-8.2 s; `groups.files.done` at 5.5-6.8 s; then
  `map.finish.done` +0.6 s, `collision.done` +0.35 s, textures +0.4 s.
- **The 174331 launch** connected 452 s after the guest started: the client
  window appeared at 163 s (`texture_header_index` 67.3 s, once after an
  update) and the login was made 272 s later (the login screen was shown
  throughout). The zone server reached its main loop in 48.8 s.

### 0.13.80 (95): what changed

- **The marker is not a receipt leaf**
  (`local_character_server.zone_graph_with_receipt`). The receipt lists the
  directories of the inputs and of the zone's own graph files only.
  `test_a_launch_receipt_spares_a_later_start_the_input_walk` now writes
  another zone's marker and world folder and fails without the change.
- **The shared inputs are walked once**
  (`zone_beacon_package.shared_inventory`, used by `inventory(...,
  shared_store=)` and so by all three inventories of `install`).
  `scope_rows` reads every directory of `data/object_library` and
  `data/tricks`: identity, times and listing, one `lstat` and one `scandir`
  each, no file `stat`. First time: rows, the unchanged
  `atlas.collision_input_snapshot` over the two scopes, rows again (must be
  equal); the fingerprints and rows are kept in memory and in
  `launch-receipts/zone-shared-inputs-<names hash>.json` (identity: the
  declared names and the code of two files; 30 days). Later: rows only, and
  the kept fingerprints if they are equal. The zone's own map folder is
  walked every time. If `scope_rows` cannot run, the plain walk decides as
  before. Not seen by the kept result: an input rewritten in place; a full
  install still stats every input against its proof
  (`test_an_input_rewritten_in_place_is_still_caught_by_a_full_install`).
  A tree of 8,887 linked inputs in 3,242 directories (scratch `bench/`):
  one inventory makes 43,000 path system calls as a plain walk and 6,600
  with the kept result; both return equal values.
- **Receipt checks of several zones share the directory rows**
  (`launch_receipts.reusable(rows=)`): the caller's dict; dropped after 60 s
  and after any install.
- **Every zone is made ready ahead** (`character_zoning._check_graph_ahead`,
  `zone_graph_order`, `GraphsAheadContext`): while a warm spare waits, no
  zone is starting and no request is waiting, one zone a tick: the zones
  with a stored receipt first, then the rest by the distance of their map id
  from the hero's zone. The step is the trip's own
  (`install_zone_beacon_graph`); its `context.check()` also asks every
  0.25 s whether a `map-<id>-<cookie>.json` request the session has not
  taken, or `character-logout.json`, exists, and then raises
  `GraphsAheadStopped` (a `Cancelled`): nothing is remembered, and the zone
  is tried again 20 s later. A full install is followed by a pause of twice
  its length. A result that is not a verified graph is forgotten, so the
  trip decides for itself. Report: `spare_zone.graphs_checked_ahead` (first
  80), `graphs_ahead_done`, `graphs_ahead_stopped`.
- **The receipt identity changes** (two of its three hashed files changed),
  so each zone runs in full once after the update: by the marker, about 4 s
  with the kept shared inventory, and about 15 s for the first one, which
  builds it.
- **None of this runs in CI**: CI's zones (1 and 101) are in the Atlas tree,
  which has no zone graphs. Unit tests and the scale check only; the Thor's
  launch A is the first run.
- **The client measures its group-file span** (client patch
  `0131-armport-group-load-totals.patch`; evidence only). Between
  `map.start` and `groups.files.done` the client runs `clientLoadMapStart`,
  then per library file `groupFileFind`, `objectLibraryLoadBoundsFile` (a
  `geobin/....bounds` read) and, if that is refused, `groupLoadFull`; then
  `groupLoadTo` for the map file and its layers; and `receiveDef` for every
  definition the server sends (`groupLoadRequiredLibsForDef` reads geometry
  files at once). `Game/src/group/groupnetrecv.c` makes the same calls in
  the same order and adds up their time (`armport_group_load_log.h`,
  `QueryPerformanceCounter`); one line per new world, only with
  `ARMPORT_STDIO_LOG`: `ARMPORT_GROUP_LOAD_V1 total_ms= start_ms= files=
  sent= known= bounds= bounds_ms= full= full_ms= map_ms= defs= defs_ms=
  libs_ms= geo= geo_ms=`. In the quiet log the four `library.` records of
  files under `maps/` are kept as well (`armport_zone_trace.h`), which
  splits `map_ms` into reading the bin, adding the definitions and the rest;
  `groupfileload.c` is not touched. CI: `interactive_host.client_zone_loads`
  prints each session's last three loads as the notice "client zone loads
  <session>" (read it in the job log). Tests:
  `armport/tests/test_group_load_totals.py`; the header's two pieces were
  compiled and run with the host compiler against stubs, not with the
  client's toolchain before the chain.
- **Chain** at `eacf78602` (the first build, 44972567765 at `6acb1b18a`,
  was cancelled to add patch 0131): build 44973346854; stock-travel runtime
  45121536099 passed (208.5 / 86.5 / 86.1 s); trusted runtime 45125692618
  passed (creation 358.3 s, reopen spawn to ready 23.6 s, group load 7.28 s,
  map load 4,775 ms); spare runtime 45129721358 passed (trip ready 10.08 s,
  client 10.63 s, reopen arrivals 11.7 s and 74.2 s, no resends); APK
  45133831884 published as pre-release `coh-atlas-gameplay-v0.13.80`
  (93,589,770 bytes, sha256
  `ae01acae65d12267f0b7688739cfab04bcf64021e48cde6ddb357263291f55ec`, signer
  unchanged; downloaded, hashed, 51 guest files equal the commit, the client
  holds 0131's line). The navigation changes did not run in CI (Atlas tree).
- **What 0131 showed in CI** (eight loads of Atlas Park in runs 45121536099
  and 45129721358): `files=508 known=166 bounds=0 full=341
  full_ms=6352..7539 map_ms=267..334 defs=111 defs_ms=0`,
  `groups.files.done` 6.7-7.9 s and `ready.sent` 8.2-9.5 s after `map.start`.
  The span is the 341 full library loads. See "Prepared for 0.13.81".
- Ideas not started: the client's group files (5.5-6.8 s of every trip;
  0.13.80 measures them, see above); the spare's late start after login
  (the 70 s connection observer); the previous zone kept as a third server
  (owner decision, asked on 2026-11-21, no answer yet).

## Thor test of 0.13.78 and what 0.13.79 does about it (Claude, 2026-11-21)

Exports `coh-atlas-gameplay-20261121-051945` (setup), `-051955` (launch A,
recommended options) and `-053448` (launch B, spare zone server). All three
are 0.13.78; both launches `passed`; `options_off_recommended` is empty in A
and `spare-zone-server` in B. Read with the scratch tools `sum.py` and
`mapserver_phases.summary` over the consoles in `guest-report.zip`.

- **Goals on the Thor** (0.13.75 in brackets):
  - Start to playing (5 min): the client connected to its zone 126.9 s after
    the launch request in B and 168.6 s in A, the first launch after the
    update (117-126 s). The zone server no longer gates it: in B its main
    loop began at +88 s and the login screen was reached at +117 s.
  - 30+ FPS: `ARMPORT_FRAME_RATE_V1` 61-62 at the 60 cap in the world in
    both launches (81 and 145 five-second records; 10 is the menu and loading
    cap), also while a spare loaded. Every recommended option was on.
  - Zone server cold start (1 min), server's own clock
    (`elapsed_to_main_loop`): Mercy Island 44.3 s in B; 58.3 s in A and Port
    Oakes 50.6 s in A, which cooked collision meshes once for the new server
    build (9.7 s and 5.4 s; `physx_cooked` hits 0 then 1,348; B: 1,868 and
    2,486 hits, 0 misses). (55-76 s.) `start_trees_not_read_ahead` true,
    `message_bins_trusted` 4, `trusted_bins_reported` 255,
    `object_library_trusted` true in every start.
  - Zoning (30 s), request to the client's "Established successful MapServer
    connection": through the spare 33.9 s (Port Oakes) and 27.7 s (back to
    Mercy Island, second spare); without the spare (launch A) 65.8 s to a
    zone that was not running and 11 s back to a running one (71 s / 10 s).
- **The initial zone's `process_spawn_to_map_ready_seconds` (100.3 s in A,
  70.9 s in B) is not the server's start.** The server printed its first
  line 0.6 s after the spawn and reached its main loop after 58.3 s / 44.3 s;
  the supervisor recorded "ready" 41 s / 26 s later, while it started the
  client. For a travelled-to zone the two agree within 2 s. Nothing waits on
  that record (the client asked for its zone 29-46 s after the server's main
  loop), but the figure must not be read as a server start. The same applies
  to the "14 s of Wine starting its first program" I wrote for 0.13.75.
- **Spare zone server on the Thor** (`spare_zone.starts`): spare 1 launched
  beside Mercy Island with 7,559 MiB available, warm in 35.2 s (6,439 MiB
  available), assigned to Port Oakes after 264 s loaded; Mercy Island's
  server gave way 122 s after the arrival (`room_for_the_spare`); spare 2
  warm in 30.0 s (6,422 MiB), assigned to Mercy Island after 51 s loaded.
  Baseline available memory 10,986 MiB.
- **Where a trip through the spare goes** (Port Oakes, 33.9 s): request to
  assignment 2.3 s (5 ms on the second trip: the supervisor's tick); the
  spare's own work after the hand-over 19.8 s (`group_load_done`): map load
  9.28 s, beacons 5.27 s, encounter groups 2.40 s, collision triangles
  2.17 s, PhysX objects 0.25 s; then the client: `map.start` to
  `textures.done` 8.3 s and 2.6 s more to the connection. Mercy Island:
  16.9 s (map load 6.62 s) and 6.8 s.
- **Map load profile on the Thor** (`ARMPORT_MAP_LOAD_V1`): Mercy Island
  `total_ms` 8,204-8,336 cold and 6,623 on a spare, `other_ms` 5,060-5,098
  (4,145), `model_find_ms` 3,009-3,165 (2,386) for 8,897 look-ups,
  `bounds_files_ms` 23-24 for 403 files; Port Oakes 8,379 / 9,277 with
  `other_ms` 5,137 / 6,029, `model_find_ms` 3,136 for 10,574 look-ups,
  `bounds_files_ms` 27-29 for 475 files. So 0.13.78's change holds on the
  phone, and what is left is x86 code: group files and model headers.
- **A cold zone start by phase** (Mercy Island, B, 44.3 s): definitions
  19.5 s (story arcs 4.7, spawn definitions 3.8, `done loading defs` 4.0,
  reward tables 2.9, encounter groups 2.5, message stores 2.3), group load
  17.7 s (map load 8.2, beacons 5.0, collision triangles 1.2), encounter
  scripts 3.8 s, sequencer info 2.2 s.
- PRoot: 2,419,366 stops in 555 s (A) and 2,937,309 in 854 s (B);
  `socket_stops` false; path cache 25,748 of 26,624 calls fast.
- The one observation note, "Cache inventory: Linked private cache directory
  refused", is in four of the five 0.13.75 exports too.
- **Correction.** CI's runtime jobs run on `ubuntu-24.04-arm` with FEX, like
  the phone. Two entries below called a CI figure "x86-64"; they now say
  "CI ARM64 runner".

### 0.13.79 (94): what changed

- **Emulator settings for the zone servers (roadmap phase 3, item 1).** FEX
  2510 (320c5f18) ran on its defaults. Wine's WoW64 FEX module reads `FEX_*`
  from the process environment (`Source/Windows/WOW64/Module.cpp`,
  `BTCpuProcessInit` → `FEX::Config::LoadConfig(..., _environ, ...)`), so the
  guest can set them for one program. `COH_SERVER_EMULATION` (guest, and CI
  input `server_emulation`) takes `tso`, `x87` or both, for zone servers
  only (`local_character_server.apply_server_emulation`, called from
  `map_metrics_environment`, which every zone server start goes through);
  the report section `server_emulation` and `START_OPTIONS_V1` record what
  was set.
  - `x87` → `FEX_X87REDUCEDPRECISION=1`: x87 arithmetic in 64 bits instead
    of 80 bits in software.
  - `tso` → `FEX_EXTENDEDVOLATILEMETADATA=MapServer.exe:…`: x86 store
    ordering is not emulated for the code of `MapServer.exe` itself; Wine's
    and PhysX's DLLs keep it (`Source/Common/VolatileMetadata.cpp`: a bare
    module name "disables TSO in the module").
- **Measured at `2c458d270`** (build 44872928560; trusted runtime, reopen
  session, Atlas Park; baselines 44727685589 and 44739226760 at `d27dbb7c9`,
  same server sources):

  | | baseline | `x87` (44882642501) | `tso,x87` (44879930368) |
  |---|---|---|---|
  | `elapsed_to_main_loop` | 21.45 / 21.04 | 20.03 | 18.99 |
  | `definitions_done` | 9.76 / 9.71 | 9.53 | 8.88 |
  | `group_load_done` | 8.31 / 8.13 | 7.2 | 7.1 |
  | map load `total_ms` | 5,179 | 4,709 | 4,780 |
  | creation session, `elapsed_to_main_loop` | 391.96 | 358.32 | 362.08 |

  `x87` gives the group load (the part a trip through the spare pays) and
  the first start of a new game folder ("Starting novodex", 16.8 s of the
  baseline's creation start, is no longer among its six slowest steps);
  `tso` adds about 7% on the definitions. `START_OPTIONS_V1` in both runs
  shows the variables set.
- **`x87` is in the app, on by default** ("Faster number emulation in zone
  servers", `server-x87-64bit`, `COH_SERVER_EMULATION=x87`). The game server
  does not compute the map's beacon checksum when it loads a navigation file
  (`beaconGetMapCRC` is called by the beacon server and client and by two
  debug commands only), so slightly different rounding cannot refuse a
  navigation map.
- **`tso` is not in the app.** `libs/UtilitiesLib/src/utils/log.c` hands log
  messages from the writers to `logBackgroundWriter` through a queue whose
  reader takes no lock (`peekMsg`/`getMsg` read `msg_queue_end` and then the
  message): it relies on x86 store ordering, and both sides are
  `MapServer.exe` code. Adopting `tso` needs that queue fenced first (a
  server source layer) and gives about 1.4 s of a 44 s cold start on the
  Thor, nothing on a trip. The guest and CI keep the name for that work.
- **The spare zone server is recommended** (`spare-zone-server` default
  true; the recommended lists are 18 ticked, 4 unticked).
- **Navigation graph receipts checked ahead**
  (`character_zoning._check_graph_ahead`): while a warm spare waits and no
  zone is starting, one zone with a stored `zone_graph_<id>` receipt a tick,
  at most six a session, receipt only
  (`install_zone_beacon_graph(..., receipt_only=True)`); recorded in
  `spare_zone.graphs_checked_ahead`.
- **Client patch 0130** (patchwork): the quiet device log keeps the
  once-per-load zone stages (`groups.*`, `map.finish.*`, `collision.*`,
  `scene.*`, `allents.*`, `textures.*`, `geometry.wait`,
  `texmodels.welded.*`, `texmodels.done`).
- **CI travel**: a trip that has not arrived is asked for again
  (`c39935abb`, "For 0.13.78" below).
- **Chain** (one at a time, all at `3c9812a41`, every runtime with
  `server_emulation=x87`): build 44885921669 (Java, the ARM64 client with
  0130) → stock travel on the default server 44894164205 (passed; 198.3 /
  85.9 / 86.4 s; 208.8 / 95.8 / 101.0 for 0.13.78) → trusted 44897019107
  (passed; reopen `elapsed_to_main_loop` 20.13, `definitions_done` 9.59,
  `group_load_done` 7.32, map load 4,828 ms; creation 377.35) → spare zone
  44899910978 (passed) → APK 44902543863.
- **Spare run 44899910978, reopen**: `warm_seconds` 20.055, `assigned` to
  map 101 after 35.3 s loaded; trip `request_to_map_ready_seconds` 10.09
  (15.15 in 44739226760), client in the zone 10.65 s (16.06); 2 arrivals;
  `TRAVEL_INPUT_V1` `resends` `[]`; reopen `PROOT_STOP_COUNTS_V1` 1,744,481
  stops in 610 s. CI's map 101 has no cooked collision meshes when the trip
  asks for it, so part of those 5 s is PhysX cooking under 64-bit x87; the
  Thor reads its meshes from the cache. `graphs_checked_ahead` is absent:
  CI's spare runs the Atlas tree. Its first run is the Thor's launch A.
- **Published**: pre-release `coh-atlas-gameplay-v0.13.79` at `3c9812a41`,
  `COH-Atlas-Gameplay-0.13.79.apk` 93,581,578 bytes, sha256
  `3af3a9ccf1d92f275856f5eaf62e55f77ea5f2673925e12d0003daed664a812d`, signer
  `92955353…a776c282` (unchanged), version 0.13.79 (94). Downloaded and
  checked: checksum, 51 guest files equal the commit, the app's dex holds
  `COH_SERVER_EMULATION=` and `server-x87-64bit`, `CityOfHeroes.exe` holds
  0130's kept stages (0.13.78's does not). Not yet on the Thor.
- Ideas not started: the previous zone kept beside the current one and the
  spare (three servers, about 1.2 GB more; an owner decision); beacons
  (5.3 s of a hand-over) and the group files (5-6 s) need a profile inside
  them before any change; the client's zone load once 0130 has run on the
  Thor.

## For 0.13.78: library bounds files under the trusted-bin switch (Claude, 2026-11-20; not in 0.13.77)

Written while the 0.13.77 chain ran. Version 0.13.78 (93), release notes and
`THOR-TEST-0.13.78.md` followed 0.13.77's publication; the app and guest are
0.13.76's.

- **Chain** (one at a time, all at `d27dbb7c9`): build 44708966474 (MSVC
  compiled 0004; no warning names `groupfilelib.c`) → stock travel on the
  default server 44722714926 (passed; 208.8 / 95.8 / 101.0 s) → trusted
  44727685589 (passed, 1,683 s) → spare zone 44732475821 (failed, below) →
  spare zone again 44739226760 (passed) → APK 44744229704.
- **Trusted run 44727685589, reopen** (0.13.77's 44698417683 in brackets):
  `map_load_profile` `total_ms` 5179 (6635): `bounds_files_ms` 20 (1837) for
  the same 504 files, other 3336 (3101), model_find 1769 (1647), recalc 30,
  spawn areas 17, scene 2, unbalanced 0. `group_load_done` 8.31 (9.66),
  `elapsed_to_main_loop` 21.45 (22.45), `definitions_done` 9.76 (9.53),
  `process_spawn_to_map_ready_seconds` 24.1 (23.6: the second saved in the
  map load is inside run-to-run variation of the whole start). Creation
  session: map load 19,786 ms (25,623), bounds files 21 ms (7,297).
- **Spare run 44739226760, reopen**: `warm_seconds` 25.232 and 20.096 (the
  second spare), `assigned` to map 101 after 40.5 s loaded; trip
  `request_to_map_ready_seconds` 15.15, client in the zone 16.06 s; 2
  arrivals; reopen `PROOT_STOP_COUNTS_V1` 1,747,255 stops in 615 s
  (1,844,039 in 619 s for 0.13.77).
- **Spare run 44732475821 failed after its measured part** ("Zone travel to
  map 1 did not arrive within 900 seconds"). The hand-over and the trip to
  map 101 passed (spare warm 20.194 s, zone ready 15.07 s, client in the zone
  16.0 s, arrival 12:30:46). The return `/mapmove 1`, typed about 25 s later,
  is not in the server command log (only `mapmove 101`, 12:30:29); the
  DbServer got no third map request; the client stayed on map 101 (the
  server kept spawning there until 12:41) at about 1.5 FPS, 0.32 FPS at the
  end; map 1 was stopped for the second spare 120 s after the arrival, as
  designed. So the typed command was lost in the CI client, not the trip.
  CI change for the next chain (`c39935abb`, not in this one): a trip that
  has not arrived is asked for again, Enter alone after 300 s, the command
  and Enter after 450 s, recorded in `stock_travel_resends`, the failure
  detail and a `TRAVEL_INPUT_V1` log line.
- **Published**: pre-release `coh-atlas-gameplay-v0.13.78` at `d27dbb7c9`,
  `COH-Atlas-Gameplay-0.13.78.apk` 93,585,674 bytes, sha256
  `ffc6e7bcd1d5460965a0b0fbd4dcf3cb0f07609514a577b82021269559a87c04`, signer
  `92955353…a776c282` (unchanged), version 0.13.78 (93). Downloaded and
  checked: checksum, 51 guest files equal the commit, the trusted
  `MapServer.exe` (sha256 `db1b0ecee2dd4719…`) holds the three 0.13.77
  record prefixes, the binding names patch 0004's hash. Not yet on the Thor.


- **What the first map load profile showed** (0.13.77 trusted run
  44698417683, CI ARM64 runner, Atlas Park reopen): `ARMPORT_MAP_LOAD_V1`
  `total_ms=6635 other_ms=3101 model_find_ms=1647 model_finds=9562
  bounds_files_ms=1837 bounds_files=504 recalc_bounds_ms=29 scene_ms=2
  spawn_areas_ms=15 ref_activate_ms=0 unbalanced=0`. 28% of the map load is
  `objectLibraryWriteBoundsFileIfDifferent`: for each of the 504 library
  files a map loads, `geobin/<file>.bounds` is read and parsed only to be
  compared with the bounds just loaded (creation session, cold file cache:
  7,297 ms of 25,623).
- **`patches/mapserver-trusted-bins/0004-trusted-bounds-files.patch`**, under
  `ARMPORT_TRUSTED_BINS=1`: the checksum of the loaded defs is still
  computed; the library entry's `bounds_checksum` and each public def's
  bounds (`objectLibrarySetBounds`) are set from the loaded defs, which is
  what a matching bounds file sets; the bounds file is neither read nor
  written. Reopen sessions already write no bounds file (`bin writes reopen`
  0 in every trusted run). The checksum the server sends to the client
  (`groupnetsend.c`) is the loaded defs' as before.
- **Wiring.** Receipt `bounds_files_patch`, contract `trusted_bounds_files`,
  guest admission `bounds_files_changed` (the receipt, the entry and the
  object library claim together), host fixture cases `bounds_files` and
  `bounds_files_disabled` (the shipping function over recorded shims; the
  unpatched control fails `bounds_reads == 0 && bounds_writes == 0 &&
  bounds_set == 2`), evidence regenerated.
- **Still in the map load:** `other` 3.1 s (reading and assembling 500 group
  files) and `model_find` 1.6 s (9,562 look-ups); not broken down further.

## For 0.13.77: start folders under the trusted-bin switch, map load profile (Claude, 2026-11-19; not in 0.13.76)

Written while the 0.13.76 chain ran. Version 0.13.77 (92), release notes and
`THOR-TEST-0.13.77.md` followed 0.13.76's publication; the app and guest are
0.13.76's.

- **Chain** (one at a time, all at `3e78d005e`): build 44683537682 (MSVC
  compiled both layers; no warning names their files) → stock travel on the
  default server 44693667939 (passed; 233.0 / 106.7 / 101.0 s) → trusted
  44698417683 (passed, 1,640 s) → spare zone 44703232069 (passed) → APK
  44708151316.
- **Trusted run 44698417683, reopen** (0.13.76's 44673984201 in brackets):
  `process_spawn_to_map_ready_seconds` 23.6 (32.4), `elapsed_to_main_loop`
  22.45 (26.48), `definitions_done` 9.53 (13.15), `group_load_done` 9.66
  (10.01); `start_trees_not_read_ahead` true, `message_bins_trusted` 4,
  `map_load_profile` `total_ms` 6635 (other 3101, model_find 1647 for 9,562
  look-ups, bounds_files 1837 for 504 files, recalc 29, spawn areas 15,
  scene 2, ref_activate 0, unbalanced 0). Creation session (bins built
  there): `message_bins_trusted` 0 (the text fallback, as designed),
  spawn to ready 386.3 s (369.9), map load 25,623 ms (bounds files 7,297).
- **Spare run 44703232069, reopen**: `warm_seconds` 19.927 (24.978 in
  0.13.76's 44678714431), `assigned` to map 101 after 35.0 s loaded; trip
  `request_to_map_ready_seconds` 15.16 (15.07),
  `request_to_client_world_ready_seconds` 15.83 (16.88);
  `PROOT_STOP_COUNTS_V1` reopen 1,844,039 stops in 619 s (2,131,961 in
  613 s), creation 10,901,950 in 950 s (10,876,252 in 891 s). No sign of
  repeated failed look-ups from the folders no longer read ahead.
- **Published:** [coh-atlas-gameplay-v0.13.77](https://github.com/Russianranger/coh-android/releases/tag/coh-atlas-gameplay-v0.13.77)
  (pre-release, target `3e78d005e`), 93,581,578 bytes, sha256
  `dd8beb337ca77f3ce254125ea23be903dcaf9fa0b616613ab89e017f2271d042` (equal
  to the `.sha256` asset; downloaded and hashed), version 0.13.77 (92),
  signer unchanged; 51 guest Python files equal to the commit; the
  `MapServer.exe` in `game-package-trusted.tar.gz` holds the three new
  record prefixes.

- **Where the time is.** Thor 0.13.75 launch B, Port Oakes start (54.4 s to
  the main loop, console `character-zoning-map-72-console.txt`): `Caching
  relevant folders` 7.83 s (`Defs` 2.9 s, `Menu` 3.6 s, four animation
  folders 1.3 s) and the first message store 2.53 s, 2.45 s of it the first
  listing of `texts`. Mercy Island in the same launch: 13.2 s of folder
  read-ahead. After the read-ahead the console requests no tree but `texts`
  (every request prints its name): with trusted bins nothing lists `Defs` or
  `Menu`.
- **`patches/mapserver-trusted-bins/0003-trusted-start-trees.patch`**, under
  `ARMPORT_TRUSTED_BINS=1` (the Fast server option; no new option):
  - `cacheRelevantFolders` (server only) does not request `Defs` and `Menu`
    and prints `ARMPORT_START_TREES_V1 status=not_read_ahead trees=Defs,Menu`.
    The four animation folders are still read ahead. A loader that lists
    either folder still requests its tree in `fileScanAllDataDirs`, and a
    single file not in the tree is looked up on disk (`FolderCacheQuery`,
    dynamic mode), as `object_library` files have been since 0.13.75.
  - `LoadMessageStore` reads a prepared bin that `msReadBin` accepts (version,
    two string tables, message count) without `msGetDirFilesList` and the
    date comparison, and prints `ARMPORT_MESSAGE_BIN_V1 status=trusted
    bin=...`. A missing or refused bin, a reload, forced bins and a load with
    no bin list the folders and load the text files as before (the list is
    then read in the fallback).
- **Wiring.** Producer receipt `start_trees_patch`, contract entries
  `trusted_start_trees` and `trusted_message_bins`, guest admission
  `start_trees_changed` (both files, the pinned patch hash, both entries off
  by default on the trusted-bin variable). Host fixture: the shipping
  `cacheRelevantFolders` and `LoadMessageStore` bodies over recorded shims,
  five cases (`start_trees`, `start_trees_disabled`, `message_bins`,
  `message_bins_disabled`, `message_bins_fallback`), unpatched control fails
  `requests == 4 && listings == 0 && date_checks == 0`; evidence regenerated
  (`armport/evidence/mapserver-startup-retained-host-checks.json`). Phase
  summary fields `start_trees_not_read_ahead`, `message_bins_trusted`.
  `armport/tests` 624 pass.
- **`patches/mapserver-load-profile/0001-map-load-profile.patch`** (measurement
  only, with `ARMPORT_SERVER_METRICS=1`, which the guest already sets for this
  server). `loading map` was 11.66 s of the 22.1 s after the DbServer
  connection in that Port Oakes start (beacons 5.12 s, encounter groups
  2.35 s, collision triangles 2.14 s), and a spare zone server still has all
  of it to do when a trip begins. One record after the load:
  `ARMPORT_MAP_LOAD_V1 status=ok total_ms= other_ms= model_find_ms=
  model_finds= ref_activate_ms= ref_activates= recalc_bounds_ms=
  bounds_files_ms= bounds_files= scene_ms= spawn_areas_ms= unbalanced=`
  (exclusive time per step; `other` is the group files' own reading and
  assembly). State and functions in the new
  `Common/group/armport_map_load_profile.h`, compiled into `groupnetdb.c`;
  calls in `groupLoadMap`, `groupModelFind` (`group.c`) and
  `groupRefActivate` (`groupgrid.c`). `groupfileload.c` is a pinned collision
  source of the navigation map lineage and is not touched. Receipt
  `load_profile_patch`, contract `map_load_profile`, guest admission
  `load_profile_changed`, host fixture cases `map_load_profile` and
  `map_load_profile_disabled` (the shipping header over a recorded clock,
  call sites checked in the staged sources, unpatched control), phase summary
  field `map_load_profile`. `armport/tests` 625 pass.
- **Not measured.** How many single-file lookups under `Defs` miss on disk
  during play (a miss is not remembered, so each repeats). Compare the zone
  server's stop counts and `ARMPORT_SERVER_METRICS_V1` tick times with
  0.13.76's in CI before a release. `FolderCache.c` is a pinned retained
  source of the startup certificate, so no counter was added there.
- **Seen on the way, not changed.** `defs`, `maps` and `object_library` are
  private folders that are not linked in `runtime/serverdata` because tree
  scans would list them twice. `object_library` (since 0.13.75) and `Defs`
  (with this patch) are no longer scanned on the trusted path, so each of
  their files is first looked up and missed in `serverdata/`. Linking them
  there would save one failed lookup per file if no fallback scan lists them
  twice; that needs its own CI comparison.

## 0.13.76 and the Thor test of 0.13.75 (Claude, 2026-11-19)

Owner, 2026-11-19 19:40 CST, with exports 20261120-004147 (setup), -004204
(A), -005042 (B), -012349 (C), -013715 (D): "I did all the tests, the results
are positive, no apparent issues with animations".

- **One option was off in every launch.** `proot_socket_filter_requested`
  false, `armport_proot_ioctl.socket_stops` true in A to D. The last 0.13.73
  launch (20261118-171828, its launch C) unticked "Do not monitor ordinary
  socket traffic" and the preference stayed. Launch C (1,815 s): 26,858,195
  stops, 18,467,622 of them `sendto` (call 206), 17,767,593 by `Xtigervnc`.
  Client `ARMPORT_FRAME_RATE_V1`: 35-61 in A, 40-60 in B, 23-34 for most of
  C, 27-43 in D (0.13.73 with the option: 60 at the cap).
- **Zone server start** (`process_spawn_to_map_ready_seconds`; main loop in
  brackets; 0.13.73: about 150): A Mercy Island 97.4 (70.9), Port Oakes 64.0
  (59.3); B 75.8 (61.7) and 55.1 (54.4); C, letter-case option off, 64.3
  (51.5) and 63.9 (58.5); D, animations at start, 88.9 (86.4) and 84.1
  (82.0), `sequencer_info_done` 38.2 and 29.7 s against 2.1-2.2 s. The first
  zone's spawn-to-ready is about 14 s above its main loop time (Wine's first
  program of the session); a trip's is under 1 s above.
- **Cooked meshes.** A: Mercy Island `misses` 1868, `cook_ms` 9321, 7,163,008
  bytes added; Port Oakes `hits` 1348, `misses` 1138, `cook_ms` 5186,
  3,772,378 bytes added. B to D: `hits` 1868 and 2486, `misses` 0, `refused`
  0, `bad_records` 0, `create_ms` 46-75, file 10,935,410 bytes.
  `object_library_trusted` true in all eight starts.
- **What is left of a start on the phone** (B, Mercy Island, 61.7 s):
  `definitions_done` 31.5 s, of which folder caching 13.2 s (`Menu` 5.8 s,
  `Defs` 4.4 s, the animation folders 3.0 s; 7.3 s in C and 6.8 s in D, so it
  varies), message stores 3.0 s; `encounter_scripts_done` 3.6 s;
  `group_load_done` 23.1 s, of which the map load 12.8 s and beacons 5.3 s.
  `cacheRelevantFolders` (Common/gameComm/initCommon.c:44) only pre-loads
  trees for the dynamic folder cache, and nothing else requests `Menu` or
  `Defs` in the console: a candidate to skip under trusted bins.
- **Letter case (launch C against B).** No gain on a warm start: C was not
  slower (51.5 s against 61.7 s to the main loop for Mercy Island, 58.5
  against 54.4 for Port Oakes; within the run-to-run spread).
  `casefold_replaced` 50,946, `casefold_absent` 29,071 in B.
- **Start and travel.** The client connected to its zone 159.6 s (A), 125.8 s
  (B), 116.6 s (C) and 135.6 s (D) after the guest started
  (`armport_client_timeline`; 0.13.73: 206.1-259.2 s); it began connecting as the zone became ready
  (B: ready at 117.0 s, connecting at 116.6 s), so the zone server is still
  what the start waits for. B's zone was spawned 41.2 s in: DbServer 10.4 to
  26.6 s, then the zone tree's preparation. A trip to Port Oakes: the
  DbServer's request 3 s after the transfer began, zone ready 55-66 s later,
  client connected about 71 s after the transfer began (B: 00:46:23 to
  00:47:33.8; 0.13.73, 20261118-165518: 170 s); the trip back to the resident zone: 10 s. The supervisor's own
  arrival time (`request_to_arrival_ms` 141-163 s; `character_connected`
  203.5 s in B) comes from the entity log and is 65-76 s late
  (`observer_seconds_after_client` 64.7-72.7; MapServer `SECS_LOG_RESEND` 30
  s plus the log server's own batching), as noted for 0.13.56. It delays
  only what the supervisor does after an arrival (a spare's start).
- **Memory** (B, MiB available of 15,255): 10,552 at the first sample, about
  7,700 with Mercy Island and the client, about 5,800 with both zones.

0.13.76:

- **App: the options that differ from a new install's are named.** A status
  line above the first option ("Options: all at the recommended settings." or
  the count and the names, "unticked: …" / "ticked: …") and a button
  "Restore recommended options" (through each box's own listener; refused
  during an operation). `ClientRuntime.optionsOffRecommended` gives the
  preference keys; the report carries them as `options_off_recommended`
  (read at launch). `tools/android/test_recommended_options.py` holds the
  three statements of the set together: each getter's stored default, the
  report's table, the screen's two lists (16 ticked, 5 unticked).
- **Spare zone server: `-transient` no longer decides the match.**
  `_spare_serves` compared the spare's start options with the request's as
  they are. The DbServer adds `-transient` to some requests (Thor 0.13.75:
  map 72, `transient: 1`) and the zone at Enter Game starts without a request,
  so the two differ by that token alone in ordinary play; CI run 43394425425
  dropped a warm spare for a request of its own tree and did not record which
  condition failed. The server reads the flag in one place
  (MapServer/src/svr/svr_player.c:473), only together with an idle exit
  timeout above zero or `-preloadtransient`; every zone server here starts
  with `-idleExitTimeout 0`. `_spare_option_key` leaves `-transient` out of
  the comparison and gives no key for a request with `-preloadtransient`
  (never served by a spare). CI's notice now carries a spare row's
  `refused_request` and memory fields. Still off by default; no hand-over
  has run anywhere before this chain.
- **Not done.** Skipping the `Menu`/`Defs` pre-load under trusted bins (a
  server patch); starting the zone tree's preparation beside the DbServer;
  the entity log delay.
- **Tests.** armport/tests 623 pass; tools/android 200 (4 new); dbserver as
  before; interactive suite 3318 run / 86 failures / 14 errors / 36 skips: the 86 and 13 of
  before, and `test_client_gpu_profile…escaped_output_worker…` once on a
  `/proc/<pid>/environ` race with another exiting process (it passes alone,
  three of three, and on the unchanged tree). Java: compiled
  against no Android classes here, the only new errors are the missing
  Android symbols of the new lines (`CheckBox`, `TextView`, `Color`,
  `Toast`, `Context`); CI's app-sources job compiles it for real.
- **Chain** (one at a time, all at `df7719461`): build 44659040591 (Java
  compiled by app-sources) → stock travel on the default server 44669805331
  (passed; `process_spawn_to_map_ready_seconds` 233.0 creation, 101.5 and
  101.1 reopen and trip; trip `request_to_client_world_ready_seconds` 181.8)
  → trusted 44673984201 (passed, 1,645 s; reopen 32.4 s spawn to ready,
  `elapsed_to_main_loop` 26.48, `definitions_done` 13.15, `group_load_done`
  10.01; `physx_cooked` creation misses 2265 `cook_ms` 16436 file
  12,815,846 bytes, reopen hits 2265 misses 0) → spare zone 44677885801
  (failed in 5.5 s: "The CI zoning flow needs the CI external-maps
  DbServer"; my dispatch had no `external_maps_run_id`) → spare zone again
  with it, 44678714431 (passed, 1,573 s) → APK 44682583963.
- **First hand-over to a spare** (44678714431, reopen session, CI ARM64 runner):
  `spare_zone.starts[0]` `warm_seconds` 24.978, `outcome` `assigned`,
  `map_id` 101, `loaded_seconds_before_request` 40.064, available memory
  10,350 MiB at its start and 9,138 when warm; the trip's `map_startup`
  entry `request_to_map_ready_seconds` 15.07 and
  `request_to_client_world_ready_seconds` 16.88 (default server, no spare,
  44669805331: 101.1 and 181.8; a cold Fast server start is 27-32 s spawn to
  ready). A second spare loaded in 30.4 s and was dropped at session end.
  The creation session's spare (20.1 s) was never asked for. No
  `refused_request`.
- **Published:** [coh-atlas-gameplay-v0.13.76](https://github.com/Russianranger/coh-android/releases/tag/coh-atlas-gameplay-v0.13.76)
  (pre-release, target `df7719461`), `COH-Atlas-Gameplay-0.13.76.apk`
  93,577,482 bytes, sha256
  `ad05ca47e996b7a148339fee4f4303b5e0c15f58297992e092cde2633610f0be` (equal
  to the `.sha256` asset; downloaded and hashed), version 0.13.76 (91),
  signer `92955353965f118a748f1f2cadc00dfb39b3e8ade0a6cdd7d44058a3a776c282`
  (unchanged). In the APK: 51 guest Python files equal to the commit
  (`character_zoning.py` with `_spare_option_key`), `classes.dex` holds
  `options_off_recommended`, "Restore recommended options" and the status
  line text.

## 0.13.75 (Claude, 2026-11-18)

No new owner test: 0.13.74 was published the same evening and is with the
owner. 0.13.75 comes from 0.13.74's CI runs (section below, **Chain**).

- **What is left of a zone server start in CI** (trusted run 44398992652,
  reopen session, 50.83 s to the main loop): PhysX objects 16.6 s, object
  library 9.1 s, the gap after the `server/db/commands.cfg` callback 5.9 s,
  folder caching 4.1 s. In the stock-travel run 44392083121 the MapServer's
  `newfstatat` is the largest stop row (2,027,296 of 4,856,390 in the reopen
  session), then wineserver's `readlinkat` (503,004) and the MapServer's
  `getxattr` (366,294).
- **Object library (x86 server, `patches/mapserver-trusted-bins/0002`).**
  `UpdateObjectLibraryBin` (`Common/group/groupfilelib.c`) scanned the
  `object_library` tree in development mode and compared every file's date
  with the list inside `bin/defnames.bin` (`FileListIsBinUpToDate`); the
  trusted-bins switch of patch 0001 covers only `ParserIsPersistNewer`. With
  `ARMPORT_TRUSTED_BINS=1` a `defnames.bin` whose signature and parse CRC
  match is now read without the scan and the comparison, and the server
  prints `ARMPORT_OBJECT_LIBRARY_BIN_V1 status=trusted bin=bin/defnames.bin`.
  A missing bin, a CRC mismatch, an unreadable file list or unreadable data,
  and `force_rebuild`, scan and rebuild as before (the scan moved into the
  rebuild path). Production mode is unchanged. No new option: it follows
  "Fast server" (`COH_TRUSTED_BINS`).
  - Why trusting the shipped bin is the stock result: in the stock runs
    (no trusted bins) the creation session's object library gap is not above
    the reopen session's (it is not among the six largest gaps, all at least
    15.9 s, in 44392083121; reopen 13.2 s), so the stock date check accepts
    the shipped `defnames.bin` at a first start and does not rebuild it.
  - Plumbing as for the spare layer: `prepare_server_metrics_source.py`
    (`OBJECT_LIBRARY_PATCH`, `GROUPFILELIB` in `FILES`, receipt
    `object_library_patch`, contract `trusted_object_library`); the host
    fixture (`armport/tests/server_metrics_native.py`) compiles the shipping
    `UpdateObjectLibraryBin` over shims: trusted read with no scan and no
    date check, forced rebuild still scans and compares, production
    unchanged, disabled as before, and missing bin, CRC mismatch and
    unreadable data each scan and rebuild from a real list; the unpatched
    source fails `scans == 0 && date_checks == 0`. Host-check evidence
    regenerated (`armport/evidence/mapserver-startup-retained-host-checks.json`);
    guest admission `object_library_changed` pins the patch
    (501b4a1f…). `mapserver_phases` reports `object_library_trusted`.
- **PRoot patch 0008 (letter-case fallback), on by default in the second
  build.** When a path component is missing and the calling program is one
  of `PROOT_CASEFOLD_PROGRAMS` (`wine`, `wine64`, `wineserver` and the two
  preloaders), `substitute_binding_stat` looks for a directory entry that
  differs only in ASCII letter case and continues with it
  (`src/path/casefold.c`), so Wine's first whole-path `stat` succeeds and it
  does not walk the path component by component. Counters in the stop-count
  header: `casefold_replaced`, `casefold_absent`, `casefold_listed`. App
  option "Find files in any letter case in one step (needs Lighter
  system-call monitor)" (`proot-casefold`, default on; guest
  `COH_PROOT_CASEFOLD`); CI sets it with `proot_ioctl_filter`. Local x86-64
  prototype: `stat`, `open`, `lstat`, `rename`, `unlink` and `chdir` reach a
  file under any letter case for a named program and `ENOENT` for others.
  A missing file still costs Wine its walk; the phone's server folder is
  three folders below the drive root, so a drive letter for it was dropped
  (PERFORMANCE-PATH "After Thor 0.13.73").
- **Cooked collision meshes (x86 server, `patches/mapserver-physx-cache/0001`).**
  `createNxWorldShapes` cooks every collision mesh of the zone at every
  start (`nwCookAndLoadMeshShape`: `NxCookTriangleMesh` into a stream, then
  `createTriangleMesh` from it). With `ARMPORT_PHYSX_CACHE=<file>` the
  function first looks the mesh up in that file by two 64-bit hashes of
  exactly what the cooker would get (counts, strides, vertex and triangle
  bytes); a hit reads the stored stream into the stream buffer and calls
  `createTriangleMesh`; a miss cooks as before and appends the stream to
  `<file>.new`. `nwFreeStreamBuffer` (the end of the world load) appends the
  records of the file as it is then and renames `.new` over it; with no
  miss nothing is written. Only an index of record heads is in memory
  (`Common/NovodeX/armport_physx_cache.h`). Each record has a checksum; a
  record that fails it, or that `createTriangleMesh` refuses, is cooked
  again and its new record comes earlier in the next file. A foreign or cut
  file is used up to its last whole record or replaced; a file that cannot
  be written leaves the game and the old file as they were. The server
  prints `ARMPORT_PHYSX_COOKED_V1 status=ok loaded= hits= misses= refused=
  added= bad_records= old_bytes= added_bytes= written= load_ms= key_ms=
  cook_ms= create_ms=` (the first numbers of how the 16.6 s divide between
  cooking and creating).
  - Guest: `COH_PHYSX_CACHE=1` (app option "Reuse prepared collision meshes
    (faster zone start, needs Fast server)", `physx-cooked-cache`, default
    on); `map_metrics_environment` names
    `state/diagnostic/physx-cooked/meshes-<MapServer sha, 24 hex>.bin`, one
    file for every zone of one server build, only when the admitted build
    carries the layer (`physx_cache_available`); report `physx_cache`. Any
    failure to name the file leaves the start as it was.
  - Two zone servers adding at once: the second `.new` cannot be created
    (no sharing) and that server writes nothing; Wine refuses to rename over
    a file another process has open, so a publish during another server's
    load fails the same way. Either costs one more cooking of those meshes.
  - Plumbing as for the other layers: producer `PHYSX_PATCH`, `NWWRAPPER` and
    `PHYSX_HEADER` in `FILES`, receipt `physx_cache_patch`, contract
    `physx_cache`; guest admission `physx_cache_changed` (5f75cfbc…). Host
    fixture: the shipping `nwCookAndLoadMeshShape`, `nwFreeStreamBuffer` and
    header in C++ over a stand-in cooker and Win32 file shims with short
    reads and writes: first start cooks four and stores three (one model
    used twice), second start cooks none and writes nothing; disabled; a
    changed byte, a refused stream, a file cut in a stream and in a record
    head, a foreign file, a failing write. The unpatched source fails
    `cooks == 0 && creates == 4`.
  - CI asks for it in both sessions of every run (`BOTH_SESSION_OPTIONS`),
    so the trusted run's reopen session reads what its creation session
    cooked; `START_OPTIONS_V1` carries the guest's record and
    `atlas_mapserver_phases.physx_cooked` the server's counts.
  - Not known before the chain: the file's size (the Atlas file is in
    `added_bytes`; at most 1 GiB is kept), and whether MSVC accepts the
    header (the host fixture is GCC).
- **Not done:** the spare zone hand-over; the late arrival log.
- **Not validated:** anything in 0.13.74 or 0.13.75 on a device.
- **Chain at b270ff434** (one chain on x86/perf-round1). Build 44424804176;
  stock-travel runtime 44436543449 (`early_zone=true`,
  `proot_ioctl_filter=true`, sampler; one trip; the letter-case option in both
  of its sessions); trusted runtime 44441077783 (interactive job 1762 s,
  THORHERO; its app-sources job compiled the changed Java). Two earlier builds
  did not finish: 44408167189 at e04c1851c (object library only) was cancelled
  to add the mesh file to the same release, and 44413294971 at 6518d87c7 failed
  in `server-metrics-source` because that job's sparse checkout did not list
  `patches/mapserver-physx-cache`; b270ff434 lists it in both metrics jobs and
  tests for it. APK 44445389436 published `coh-atlas-gameplay-v0.13.75`
  (93577482 bytes, sha256
  47b40206e4e139661442f5b919d06ba1feec2fb90c2962dc2ddda1530f0fcc63, signer
  92955353…, the same as 0.13.50-0.13.73); its guest files match the commit and
  it carries the navigation map pack's descriptor byte for byte. Trusted
  runtime 44441077783, against 0.13.74's 44398992652 (reopen session, Atlas
  Park): the zone server reached its main loop in 26.26 s (50.83) and was ready
  27.3 s after its spawn (56.5); `definitions_done` 13.01 s (21.99) with
  `ARMPORT_OBJECT_LIBRARY_BIN_V1 status=trusted` in both sessions;
  `group_load_done` 9.90 s (25.54). Cooked meshes: the creation session cooked
  2,265 meshes in 16.45 s and wrote 2,014 records, 12,815,870 bytes; the reopen
  session read all 2,265 (`hits` 2265, `misses` 0, `refused` 0, `bad_records`
  0, `create_ms` 50). The Windows build compiled both changes in both server
  variants. Runtime 44436543449 (stock server, so only the letter-case option),
  against 0.13.74's 44392083121: the first zone start, which builds its caches,
  213.7 s (299.9); later zone starts 101.2 and 95.8 s (106.2 and 100.8); PRoot
  served 11.48 million stops in the 943 s creation session and 4.41 million in
  the 775 s reopen session (14.18 and 4.86 million); MapServer's `newfstatat`
  stops 1,540,303 in creation and 1,793,380 in reopen (3,430,953 and
  2,027,296); `casefold_replaced` 426,349 and 127,173. These are CI times; the
  phone's zone start was 1.6 times CI's in 0.13.73.

## 0.13.74 and the Thor test of 0.13.73 (Claude, 2026-11-18)

Owner, 2026-11-18, with exports 20261118-165501 (setup), -165518 (A),
-170550 (B: performance graphics unticked) and -171828 (C: socket option
unticked): "Ive conducted the 3 tests, i noticed that when ticking the do not
montitor socket traffic off, fps was cut in half. With it on, both
performance and non performance graphics were much higher. I looked up at
the sky into the horizon for one hold and ground level in the opposite
direction for the other".

**What the exports show (0.13.73 on the Thor)**

| | A (defaults, one trip) | B (game's own effects) | C (socket option off) |
|---|---|---|---|
| Client connected after the guest started | 259.2 s | 210.1 s | 206.1 s |
| Zone server spawn to ready (Mercy Island) | 177.0 s | 153.3 s | 150.4 s |
| of which attaching animations (`sequencer_info`) | 74.6 s | 64.6 s | 61.8 s |
| Client frame rate, the two holds | 60-62 / 60-62 (the cap) | 52-61 / 54-57 | 28-31 / 48-52 |
| PRoot stops (per second) | 8.26 M in 1,297 s (6,365) | 4.00 M in 593 s (6,749) | 9.77 M in 701 s (13,935) |
| Probe: one send and receive | 4.4-5.1 us, not stopped | the same | 91.65 us, stopped |

- All three passed. `armport_graphics_profile.client_confirmed` true in A and
  C (`effects_off`); B ran `standard`. Socket filter used in A and B
  (`socket_stops` false, rtnetlink descriptor 960; 32,196 and 13,306 sockets
  moved, none refused); in C the descriptor was 4.
- **The owner's observation is what the reports show.** The socket
  monitoring was the frame-rate limit: without it the game holds the 60 cap
  in both directions (its main thread sleeps in `pselect6` about 44 % of the
  time, so there is room above 60). The game's own effects cost a few frames
  (B). In C the display server was stopped in PRoot at `sendto` in 24 % of
  the wait samples and the client's swapchain thread waited in `ppoll` in
  26 % (3 % in A and B); `sendto` from Xtigervnc was 37 % of C's stops.
- **Start.** About 3 min 35 s from the tap to the world in B and C (5 s tap
  to guest start). A was the first launch after the update: the zone graph
  receipts ran once in full (`inputs_changed`, the identity format changed;
  12.3 s and 9.9 s) and were `reused` in B and C (1.5 s).
- **Trip in A.** Port Oakes, cold: the DbServer's request 4.9 s after the
  transfer began, the server launched 11.8 s later (the first graph check),
  ready 149.5 s after that (spawn to ready 137.8 s); the arrival is read from
  a log that is written late and came 245 s after the transfer began. Back
  to Mercy Island: 16 s.
- **Where a 148 s zone server start goes (B, the server's own phase
  lines):** `sequencer_info` 64.6 s, `definitions` 44.7 s (object library
  18.0 s, folder scans 8.3 s), `group_load` 33.6 s (map 12.4 s, PhysX 10.3 s,
  beacons 5.5 s), `encounter_scripts` 3.9 s.
- **Stops by program in B (593 s, one zone start):** wineserver 1,219,208
  (`readlinkat` 1,011,078, which is 505,539 calls, for 27,423 `openat`);
  Python 1,111,346; MapServer 935,242 (`newfstatat` 715,278, `openat` 68,214,
  `getxattr` 41,202, `fchdir` 29,500); `wine_sechost_se` 334,518 (about 25
  rtnetlink sockets a second, phone only; the asker is not identified);
  client 170,793. MapServer's counts were the same in C: a per-start cost.
- Python call profile (B): the process ownership scan 82.7 thousand opens
  (139 a second; `game_device_diagnostic.py:627/630`), the texture list
  about 57 thousand calls once, the client package check about 29 thousand
  once, `Popen.poll` 24.5 thousand.

**Goals after 0.13.73:** start under 5 minutes met (3 min 35 s); 30 frames a
second met (60, capped); zoning with the destination running met (16-17 s).
Not met: a zone server's cold start (about 150 s; goal 60 s) and therefore
cold zoning.

**Changes in 0.13.74**

- **Zone servers attach animations on first use** (`COH_SERVER_QUICK_START`,
  app option "Load zone server animations when first used", on by default).
  The servers are OptDebug builds without `./piggs/texts.pigg`, which the
  game calls development mode, and they run with `-nosharedmemory`. In that
  mode `seqPreloadSeqInfos` attaches every animation of every sequencer at
  start (`seqAttachAnimations`, more than 5,000 files) and every sequencer, animation
  and FX request looks up its source file's date. The game has two developer
  switches for exactly this, read by `serverStateLoad` from the file that
  `-svrconfig` names, before the sequencers load: `quickLoadAnims 1` (an
  animation is attached when an entity first uses the move:
  `seqsequence.c`, `seqskeleton.c`) and `nofilechangecheck_server 1`. The
  guest writes `armport-svrconfig.txt` in the session's server folder and
  passes it at all three MapServer starts (Atlas, zones, the spare). No
  server rebuild. Not used with the shared-memory experiment: the first-use
  attach is skipped for sequencers in shared memory.
- **wineserver remembers resolved folders**
  (`COH_WINESERVER_PATH_CACHE`, app option "Remember folder locations in the
  Wine server", on by default). Wine's server calls `realpath()` for every
  file it opens (`server/fd.c`, `open_fd`), glibc resolves a path with one
  `readlink` per component, and PRoot stops twice for each. The game's own
  `_AltStat` is a `CreateFile` plus `GetFileInformationByHandle`, so even a
  look-up of a file's date is an open in the server. Wine is prebuilt here,
  so `armport/wineserver/realpath_cache.c` is an `LD_PRELOAD` library (built
  for the guest's Debian bookworm like the audio plugin, checked against
  glibc in the same container, shipped in the client package as
  `armport-native/libarmport_realpath.so`). In a process named `wineserver`
  it resolves a path as glibc does, one `readlink` per component and
  following links, but takes a folder resolved in the last 60 s from a
  table; the last component is always probed; a missing file, a path or
  link target with `.`, `..` or an empty component (other than leading `./`
  and `../` in a link), and any error go to glibc. The session extracts the
  library (checked against the package manifest) before its first Wine
  process. CI builds it and compares it with glibc on a fixed list and on
  60 random trees of folders, files and links (answers and `errno`). Local
  x86-64 PRoot (patches 0001-0007): 20,000 calls on a plain file 21 folders
  deep, 840,209 stops and 25.0 s with glibc, 40,299 and 1.35 s with the
  library; 10,000 calls on files that are links into a store (how the
  server folders are built), 700,044 stops and 20.7 s against 40,118 and
  1.48 s.
- **Early run 44367156833** (stock travel, at c366cffb7 with 0.13.73's build
  44117115718; both options in both sessions; passed: creation, a trip,
  reopen). The reopen session's Atlas server console spans 109.0 s (158.2 s
  in 0.13.73's 44136706377) and the 58.5 s animation gap is gone; PRoot
  served 5.88 M stops in that session (8.52 M). The library's first version
  left links to glibc and answered only 11,615 of 37,888 calls, because the
  server folders are trees of links; it follows links since. The sampler's
  265 MapServer `newfstatat` samples: more than half are the folders above
  the server's own (`state`, `diagnostic`, `local-login-server-...`,
  `dosdevices/z:/state`), which is Wine walking a path component by
  component from the drive root when its first whole-path `stat` fails
  (the samples hold both `Scripts.loc` and `scripts.loc` under
  `serverdata`).
- **CI sampler: which paths.** For MapServer, wineserver, DbServer and the
  client the host sampler now reads the path of a stopped `newfstatat`,
  `openat` or `readlinkat` and whether it was found. MapServer's 357
  thousand `newfstatat` calls per start (about 13 per file opened) are the
  next target and the counts do not say which look-ups fail.
- CI sessions: the stock-travel run uses both options in both sessions; the
  other runs keep the creation session without them, so one run shows the
  same Atlas start both ways.
- The ownership scan reads each `/proc` file with one open and one close
  (`read_proc_text`; `Path.read_text` also asked for the descriptor's
  status, two more stops a file; 82.7 thousand such opens in launch B).
- Not done: the 25 rtnetlink look-ups a second; the late arrival log; the
  spare zone hand-over. Next for the server start: a drive letter mapped to
  the server's folder (the walk then starts there) and a case-insensitive
  fallback in PRoot's path translation.
- **Chain at 2b0ade277** (one chain on x86/perf-round1). Build 44375365630;
  stock-travel runtime 44392083121 (`early_zone=true`,
  `proot_ioctl_filter=true`, sampler; one trip; both new options in both of its
  sessions); trusted runtime 44398992652 (interactive job 1842 s, THORHERO; its
  app-sources job compiled the changed Java). An earlier stock-travel runtime,
  44367156833 at c366cffb7 with build 44117115718, ran the first realpath
  library (it answered 11,615 of 37,888 calls, because the server folders are
  trees of links); 2b0ade277 resolves links itself. APK 44405347043 published
  `coh-atlas-gameplay-v0.13.74` (93561098 bytes, sha256
  0470c429c7531516c4ba5e72b25fe95f722f0f4d7b9e7e7bb03f55820ef84f98, signer
  92955353…, the same as 0.13.50-0.13.73); its guest files match the commit and
  it carries the navigation map pack's descriptor byte for byte. Runtime
  44392083121, against 0.13.73's 44136706377: zone servers ready 106.2 and
  100.8 s after their spawn (162.4 and 161.2), the first start, which builds
  its caches, 299.9 s (443.1); PRoot served 14.2 million stops in the 1,056 s
  creation session and 4.86 million in the 773 s reopen session (20.6 and 8.52
  million); wineserver's `readlinkat` stops in the reopen session 503,004
  (2,255,096); the realpath library answered 117,400 of 133,120 calls in
  creation and 24,347 of 37,888 in reopen. Trusted runtime 44398992652 uses
  both options only in its reopen session: `sequencer_info_done` 39.43 s in
  creation and 0.99 s in reopen (0.13.73's 44144475202: 39.18 and 39.68), and
  the reopen Atlas start reached its main loop in 50.83 s (92.76) and was ready
  56.5 s after its spawn (95.5). Of that start: PhysX objects 16.6 s, object
  library 9.1 s. These are CI times; the phone's start was 1.6 times CI's in
  0.13.73.

## 0.13.73 and the Thor test of 0.13.72 (Claude, 2026-11-17)

Owner, 2026-11-17, with exports 20261117-130710 (setup), -130723 (A),
-131522 (B), -132616 (C, "Draw on the game's own thread") and a storage
report: "Finalized testing of 72. See reports, then continue development.
Load times were decent, frame rate seemed to be in the 20s when looking in
one direction but increased while looking around".

**What the exports show (0.13.72 on the Thor)**

| | A (first after update, one trip) | B | C (GL direct) |
|---|---|---|---|
| Client connected after the guest started (its own log) | 256.7 s | 225.8 s | 219.6 s |
| Tap to guest start | about 4 s | 5.1 s | 5.1 s |
| Zone server spawn to ready | 168.1 s | 154.4 s | 149.4 s |
| Observer later than the client | 61.7 s | 70.0 s | 65.0 s |
| Client frame rate, steady / best 5 s window | 19-26 / 59 | 20-24 / 54 | 19-26 / 54 |
| PRoot stops (per second) | 11.16 M in 802 s (13,915) | 6.44 M in 447 s (14,403) | 8.17 M in 607 s (13,454) |

- All three passed; second PRoot build, probe `listed_commands_only`,
  `getsockopt_stops` false (0.95, 1.17, 0.47 microseconds).
- **Save after travel is confirmed** (A: Mercy Island, Port Oakes, back; saved
  event on map 71, app epoch 2). Trip out 245.7 s by the observer, back 17 s.
- **Frame rate.** `ARMPORT_WORKER_V1` beside each frame-rate line: at 22
  frames a second the client used 4.6 s of CPU per 5 s (0.93 of a core, all
  threads); at 54 it used 9.5 s (1.9 cores). So a frame costs about 35-40 ms
  of CPU across threads either way, and in the slow direction the threads run
  one after another. The 120 s thread samples agree: main 18 %, `gdrv0` 18 %,
  `gl0` 16 %, another 28 % of a core. Not CPU-bound; what they wait on is not
  in the report. C equals B. Game resolution 800 by 600; the display server
  sends each frame Raw in about 130 `sendto` calls (331 rectangles a frame).
- **Stops by call:** `newfstatat` 23-28 %, `sendto` 24-34 %, `readlinkat`
  13-17 %, `recvmsg` 12 %, `close` 4-5 %, `openat` 4 %, `wait4` 3-4 %,
  `recvfrom` 2-3 %. **By program:** Xtigervnc 25-34 % (its `sendto` alone
  22-32 %, 3,000-4,200 a second), Python 19-21 %, wineserver 15-19 %,
  MapServer 12-17 %, client 8-9 %, audio 4-5 %. CI never showed Xtigervnc: its
  viewer reads few frames. The tracer thread used 33-40 % of a core in the
  world and 50-84 % while the zone loaded.
- **Defect: the zone graph receipt (0.13.70) was never reused.**
  `launch_receipts.zone_graph_71`: `no_receipt` in A, `inputs_changed` in B
  and C (12.9 and 14.6 s; 17.0 s in A, 15.3 s for map 72). Its identity held
  the device and inode of the zone tree, and that folder is named after the
  session; only its `data` survives, handed back by rename.
- Memory: about 6.9 GiB available in the world of 14.9 GiB (launch B, lowest
  sample 6,869 MiB). Storage: 51.5 GB allocated, 21.8 GB reclaimable (six
  older runtimes).
- Still in every launch: `observation_failures` "Cache inventory: Linked
  private cache directory refused". Harmless: `cache_inventory`
  (`client_startup_diagnostic.py`) is an evidence-only listing written for the
  x86 client's private cache folders, and the ARM64 work tree links those
  folders, which the listing refuses to follow. Nothing depends on it.

**Changes in 0.13.73**

- **The performance graphics option never reached the ARM64 client.**
  `ClientRuntime` sent `COH_CLIENT_GRAPHICS_PROFILE=standard` for `arm64`
  whatever the tick box said, the guest set `standard` again, and the series
  held no profile patch (the x86 one is `patches/client-graphics`). So every
  ARM64 launch ran the game's own settings; its defaults
  (`gfxGetRecommendedAdvancedSettings`) are WATER_MED (refraction with a depth
  test), bloom, depth of field, desaturation and stencil shadows (the
  client's start log marks WATER, WATER_DEPTH, SHADOWMAP and
  WATER_REFLECTIONS as enabled when the renderer starts, before settings are
  applied). Each of them draws the scene again or copies the frame buffer in
  the middle of a frame. That fits a client that
  waits in one direction on an island, but it is a lead: nothing measured it.
  **ArmPort patch 0129** (`armport/patches`, through `patchwork.py`): with
  `ARMPORT_GRAPHICS_PROFILE=effects_off` `gfxApplySettings` sets water,
  planar reflections, bloom, depth of field, desaturation, shadows, cubemaps,
  ambient occlusion, vertical sync and antialiasing off for the launch, keeps
  the first settings it saw for `gfxGetSettingsForNextTime`, and logs
  `ARMPORT_GRAPHICS_PROFILE_V1 effects_off ...` once. Detail, textures and
  resolution are untouched (the x86 profile is minimum detail at 0.75 scale).
  The app sends `COH_ARMPORT_GRAPHICS_PROFILE=effects_off` for the ARM64
  client when the option is ticked (the default). Its own variable names:
  `armport-launcher.exe` is built from `android/native/client-launcher.c`,
  which resets `COH_CLIENT_GRAPHICS_PROFILE` to the two values it knows, and
  that file's hash is pinned by other tracks. CI: the creation session runs
  `standard`, the reopen session `effects_off`; log line
  `ARMPORT_GRAPHICS_PROFILE_V1 {requested, client_confirmed}`. Report
  `armport_graphics_profile`. `armport/tests/test_graphics_effects_profile.py`
  runs the patch's header on the host.
- **PRoot patch 0007** (`android/native/proot/README.md`). PRoot asks for
  `sendto`, `recvfrom` and `recvmsg` only to serve rtnetlink sockets: the ones
  it substitutes where the host refuses AF_NETLINK (Android), and real ones of
  a tracee that believes it owns a network namespace. With
  `PROOT_NETLINK_HIGH_FDS=1` each such socket is duplicated to a descriptor
  number from 960 before `socket` returns (chained `fcntl(F_DUPFD[_CLOEXEC],
  960)` then `close`), and the filter traces the three calls only from that
  number, for the default ABI. A failed move (soft limit below 961) closes the
  low descriptor and returns EMFILE. `sendmsg` and `close` stay traced
  (fake-id credentials; pipe shadow). Off with `-p`. Chained calls gain a
  result handler (`register_chained_syscall_with_result`).
  Local x86-64 (pinned tree, patches 0001-0007, both with real netlink and
  with it refused to PRoot through a preload so the substituted path runs):
  `if_nameindex`, `getifaddrs`, a hand-made RTM_GETADDR dump, 3,000
  open-and-close rounds (no leak), six threads under a 2 kHz timer signal, a
  child that inherits the socket, a limit of 256 (EMFILE, nothing leaked), a
  full band (lands at 1024) and ordinary sockets at 970/971 all behave as
  with patch 0006 except for the number. A `send`+`recv` pair costs 0.9
  microseconds (52-61 before).
- The stop-count file's first line gains `fd_stats` (stat calls with
  `AT_EMPTY_PATH`: glibc's `fstat`, no path to translate), `moved_netlink_fds`
  and `failed_netlink_moves`.
- **App.** New option "Do not monitor ordinary socket traffic" (pref
  `proot-socket-filter`, default on, used only with the second build); report
  `proot_socket_filter_requested/used`. Guest probe adds `send_recv`,
  `socket_stops`, `netlink_descriptor`. `COH_CALL_PROFILE=1` is now set on the
  phone too, and the profile counts `Popen.poll` (which kept its own
  reference to `waitpid`; the phone made 418-581 `wait4` stops a second).
- **Zone graph receipt.** Identity format 2 without the tree's identity; rows
  start at `data` (`zone_beacon_package.receipt_root`). The test now renames
  `data` into a new session folder, and proves a rebuilt `data` runs in full.
- **Thread wait sampler** (`character_zoning_scheduler.thread_wait_burst`,
  started with zoning). Every 30 s in the world, 40 reads 50 ms apart of each
  thread of the client and of Xtigervnc: state, the system call it is in
  (`syscall`; the kernel may refuse it to a non-ancestor) and the kernel
  function it sleeps in (`wchan`). Files are opened once per burst and read
  with `pread`, so a round makes no stopped call. Report
  `character_zoning.thread_waits`.
- **Server health at most every 0.05 s.** `LoginContext.check()` ran the
  whole health chain on every call, and every loop calls `check()`; the chain
  polls PostgreSQL and the DbServer (`Popen.poll`, two `wait4`, each stopped
  twice). The profile's new `Popen.poll` row (run 44103181482): 527,457 polls
  in the creation session, 68,830 in the reopen session. Cancellation and the
  deadline are still checked on every call.
- **First runtime with patch 0007 on ARM64** (44103181482 at 094430eab, build
  43812957778, before the client patch): probe `socket_stops` false (a send
  and a receive 1.52 microseconds together, `getppid` 0.35),
  `netlink_descriptor` 960; 6 rtnetlink sockets moved per session, none
  refused. Reopen session 8.54 million stops in 892 s (0.13.72: 10.41 million
  in 887 s), creation 21.6 million in 1,220 s (25.8 million in 1,164 s);
  `sendto` and `recvfrom` gone, `recvmsg` 8. Reopen by program: MapServer
  48 %, wineserver 31 %, Python 16 %, client 4 %. `fd_stats`: 599,155 and
  1,101,174, so with their exit stops a stat of a descriptor is 14 % and 10 %
  of what is left. The wait sampler ran 19 bursts in the reopen session; the
  kernel refused the client's `syscall` files (the supervisor is not its
  ancestor) and allowed Xtigervnc's; `wchan` was readable for both.
- **CI log lines:** `LAUNCH_RECEIPTS_V1`, `THREAD_WAITS_V1`; the gate with
  `proot_ioctl_filter` also requires `socket_stops` false and a rtnetlink
  descriptor of 960 or more when the guest could open one.
- **Tests.** armport/tests 596 pass; tools/android 187; dbserver 97.
  `tools/android/test_proot_socket_fd_filter.py` runs the new statements
  through a BPF interpreter. Interactive suite 3317 run: the same 99 as
  0.13.67-0.13.72 plus `test_client_gpu_profile...escaped_output_worker`
  (the /proc race seen before; passes alone).
- **Chain at bc90fb8b1** (one chain on x86/perf-round1). Build 44117115718;
  stock-travel runtime 44136706377 (`early_zone=true`,
  `proot_ioctl_filter=true`, sampler and call profile; one trip; its reopen
  session with `effects_off`); trusted runtime 44144475202 (interactive job
  1824 s, THORHERO; its app-sources job compiled the changed Java). Build
  44115020828 at 5544de92b stopped in its unit test step (a new test read a
  file outside that job's checkout; 595 of 596 passed), fixed in bc90fb8b1. An
  earlier stock-travel runtime, 44103181482 at 094430eab with build
  43812957778, passed patch 0007 before the client patch. APK 44151200472
  published `coh-atlas-gameplay-v0.13.73` (93552906 bytes, sha256
  55451e6acb2170bf26babd619be09716ac90fc13b9509009521ca503432a3dc0, signer
  92955353…, the same as 0.13.50-0.13.72); its guest files match the commit and
  it carries the navigation map pack's descriptor byte for byte. Runtimes
  44136706377 and 44144475202: the client confirmed `effects_off` in the reopen
  session (creation runs `standard`). Runtime 44136706377: probe `socket_stops`
  false, rtnetlink descriptor 960, 6 sockets moved per session and none
  refused; PRoot served 20.6 million stops in the 1,194 s creation session and
  8.5 million in the 891 s reopen session (0.13.72's 43823341031: 25.8 and 10.4
  million), with `sendto`, `recvfrom` and `recvmsg` gone from the counts.
  Reopen by program: MapServer 48 %, wineserver 31 %, the guest's Python 15 %,
  client 4 %. The supervisor's process polls in the creation session: 41,734
  (527,457 before the health interval).
- **Not validated:** patch 0007 has not run on a device. CI's hosts grant
  AF_NETLINK, so CI exercises the move with real sockets, not the substituted
  ones the phone uses; that path ran only locally on x86-64. Patch 0129's
  effect on the frame rate is unmeasured; CI draws in software.
- **Open.** What the client waits on in the slow direction (launch A against B
  on the next test sheet, and the sampler); `newfstatat` and `readlinkat` (now
  the two largest); Python's stops on the phone (twice CI's rate); the 60-90 s
  server log delay; the spare zone hand-over.

## 0.13.72: the supervisor's own /proc scans (Claude, 2026-11-15)

No owner message since 2026-11-12; 0.13.70 and 0.13.71 are published and not
yet tested on the Thor. This continues "pursuing the goals".

- **Why.** PRoot's counts by program (0.13.71, run 43383782947): the guest's
  Python supervisor makes 22 % of all stops in a reopen session and 34 % in a
  creation session. A CI-only counter by caller (`python_call_profile`, on
  with `trap_sampler`; `install_call_profile` in `armport_interactive.py`)
  ran in 43401783716 at 02e6a710d: 527,031 wrapped calls in the reopen
  session, of them `open` 322,845, `readlink` 99,265, `stat` 81,472. By
  caller: `diagnostic.py:326` and `:335` (`status` and `stat` of a process)
  227,721; `game_device_diagnostic.py:636` (`ns/pid` link) 90,322; `:244` and
  `:253` 70,016; `diagnostic.py:395` (`environ`) 15,566: 403,625 in all, from
  `observe_live_lineage`, which `LocalCharacterServer.health()` called on
  every tick (about three full /proc scans a second).
- **Change.** `health()` observes the lineage at most once in
  `LINEAGE_OBSERVATION_SECONDS` (15). `memory_observation` samples every 15 s
  (5 before); each sample is a full ownership scan. Risk taken: a Wine process
  whose leader exits within 15 s of starting while workers live on is not
  authenticated for cleanup; that is a crash path.
- **First attempt, 3 s (build 43798775261, runtime 43808003132 at 6d296ae4e;
  not published).** It moved little: the reopen session's wrapped calls fell
  from 527,031 to 463,868 and PRoot's stops from 11.8 to 11.4 million (Python
  22 % to 19.6 %). The same readers still made 327,602 calls, so one scan
  costs about a thousand calls (every thread of every process) and had been
  running once in about 2.6 s, not on every tick as I had read it. The
  profile now records up to three callers above each line (`format` 2).
- **Creation session** (2,227,812 calls) is mostly one-time checks:
  `character_server_data_cache.py:227/236` 381,754, `local_character_server.py:3193/3244`
  360,971, `armport_client_package.py:186/195/197` 519,015,
  `atlas_world_assets.py:160` 123,669. Not changed here.
- **Tests.** armport/tests 587 pass. Interactive suite 3307 run: the same 99
  as 0.13.67-0.13.71 plus `test_client_gpu_profile...escaped_output_worker`
  once (a /proc race on a process that had just exited; passes alone 3 of 3).
- **Chain at e9f375739** (one chain on x86/perf-round1). Build 43812957778;
  stock-travel runtime 43823341031 (`early_zone=true`,
  `proot_ioctl_filter=true`, sampler and call profile; one trip); trusted
  runtime 43828305781 (interactive job 1892 s, THORHERO; its app-sources job
  compiled the changed Java). An earlier build of this version with a 3 s
  interval (43798775261, runtime 43808003132 at 6d296ae4e) was not published.
  APK 43833348924 published `coh-atlas-gameplay-v0.13.72` (93540618 bytes,
  sha256 4ab62eccbb78bc12759bccdb9032752358d4234801260a3239e15eb587281583,
  signer 92955353…, the same as 0.13.50-0.13.71); its guest files match the
  commit and it carries the navigation map pack's descriptor byte for byte.
  Runtime 43823341031: PRoot served 25.8 million stops in the 1,164 s creation
  session and 10.4 million in the 887 s reopen session (0.13.71's 43383782947:
  27.9 and 11.8 million). Reopen by program: MapServer 40 %, wineserver 25 %,
  the guest's Python 12 % (22 % before), audio bridge 9 %, client 8 %. The
  supervisor's wrapped file calls in that session: 267,606 (527,031 before).
- **Open.** The spare's match (`refused_request`) and a hand-over in CI; the
  60-90 s server log delay; socket reads and writes, `readlinkat`, the second
  stop of `stat`. The PR description is 62.8 kB of GitHub's 65.5 kB.

## 0.13.71: accept is not stopped; stop counts by program (Claude, 2026-11-13)

Continues the owner's "continue the roadmap and pursuing the goals" of
2026-11-12. 0.13.70 is published and not yet tested on the Thor; 0.13.71 is
0.13.70 plus PRoot patch 0006.

- **Why.** PRoot's own counts (patch 0005, CI run 43363707492, reopen
  session): 14.2 million stops in 912 s; `accept` 2,447,700 of them (17 %),
  1,340 calls a second. PRoot stops `accept` and `accept4` only to rewrite, at
  exit, the path in a Unix-socket peer's address (`translate_socketcall_exit`).
- **Patch 0006** (`android/native/proot`, in `PATCH_NAMES`).
  `PROOT_ACCEPT_UNTRACED=1` leaves both calls out of the seccomp filter. Local
  x86-64 build with the app's options: an empty non-blocking `accept` 2.4-4
  microseconds with the switch, 52-56 without; a TCP peer unchanged; a
  Unix-socket peer bound under a binding reads as the host path with the
  switch (`/opt/gb/.../c` without). The stop-count file gains
  `P <thread name> <call number> <stops>` rows (thread name from
  `/proc/<tid>/comm`, re-read every 256 stops; pairs under one stop in 2,000
  are not written).
- **Where it is set.** With the second PRoot build only: the app (now its
  default launch) and CI's `proot_ioctl_filter` input. The host parser reads
  the program rows (`programs` in `PROOT_STOP_COUNTS_V1 {json}`).
- **Tests.** armport/tests 584 pass; dbserver 97; Java as before against the
  local stubs.
- **Chain at ade9f7cde** (one chain on x86/perf-round1). Build 43373369060;
  stock-travel runtime 43383782947 (`early_zone=true`,
  `proot_ioctl_filter=true` with patches 0005 and 0006, sampler reading as
  root; one trip); trusted runtime 43389182271 (interactive job 1847 s,
  THORHERO; its app-sources job compiled the changed Java). APK 43393932170
  published `coh-atlas-gameplay-v0.13.71` (93536522 bytes, sha256
  5b15b2ad747f5f252444343e183dc9405e55f4267f560361195440ed3e1f8d0a, signer
  92955353…, the same as 0.13.50-0.13.70); its guest files match the commit and
  it carries the navigation map pack's descriptor byte for byte. Runtime
  43383782947 with `accept` untraced: 27.9 million stops in the 1,225 s
  creation session and 11.8 million in the 913 s reopen session (0.13.70's run
  43363707492: 32.3 and 14.2 million), none for `accept`. Reopen session by
  program: MapServer 36 % (`newfstatat` 26 %), wineserver 22 % (`readlinkat` 19
  %), the guest's Python 22 % (`newfstatat` 13 %), the audio bridge 8 %, the
  client 7.5 %; creation: Python 34 %, wineserver 25 %, MapServer 19 %, client
  15 %.
- **Spare zone server, first CI run (43394425425 at ade9f7cde; failed, not a
  release gate).** Inputs: `server_run_id`, `trusted_bins`, `stock_travel`,
  `spare_zone`, `proot_ioctl_filter`. Creation passed. In the reopen session a
  spare for the Atlas tree started beside the running Atlas Park, loaded the
  shared part and waited after 100.8 s (`warm`): the first time the spare
  layer has run. The trip to map 101 did not use it: the spare was dropped
  with `request_for_another_tree` although 101's tree is also `atlas`
  (`_spare_serves` also compares the start options; which of the two failed
  was not recorded, and now is, as `refused_request` in the spare's row).
  Map 101 then started cold in 121.3 s. A second spare was warm after 160.7 s,
  but the scripted trip back never began: the client ran at 3.8 FPS using 3.5
  cores (three MapServers and the software-rendered client on a 4-core
  runner), and the session hit its 20-minute bound. No hand-over to a spare
  has run anywhere yet. PRoot's counts with the fast server (reopen, 1,356 s):
  14.6 million stops; MapServer 31 %, wineserver 24 %, Python 24 %, audio
  bridge 10 %, client 7 %.
- **Open.** The Android build with 0005 and 0006 has not run on a device
  (0004 alone has: Thor 0.13.69). Socket reads and writes (15 %), the second
  stop of every `stat` (fake id), `readlinkat` and `close` are untouched.

## 0.13.70 and the Thor test of 0.13.69 (Claude, 2026-11-12)

Owner, 2026-11-12 20:01 CST, with four exports: "I did A, B and C tests.
Definitely some improvement, but not quite there yet. Continue the roadmap and
pursuing the goals plus any fixes from observations in the logs".

- **Exports.** 20261113-012742 (setup), -012755 (A, defaults), -013835 (B,
  ioctl option), -015905 (C, ioctl option and fast server; cancelled by hand).
  All Reopen of Ralakar in Mercy Island (map 71), 0.13.69.
- **Times, from the client's own log** (`armport_stdio.txt`, "Established
  successful MapServer connection", seconds after the guest started; the app
  starts the guest 4-5 s after the tap): A 338.7, B 360.7, C 235.0. The
  observer's `connected` came at 405.0, 436.0 and 306.8, so the app's
  `ui_action_to_client_world_ready_seconds` (408.8, 441.1, 311.9) are 66-75 s
  too long. 0.13.67 was 923 s by the same late clock.
- **Why the observer is late.** It reads the entity log. The MapServer sends
  log lines to the DbServer in batches (`SECS_LOG_RESEND` 30 s,
  `MapServer/src/dbcomm/logcomm.c`) and the DbServer's log server holds every
  line 60 s to sort it (`LOG_WINDOW`, `libs/UtilitiesLib/src/utils/log.c`;
  `disable_sort_log` has no switch). The same delay sits between a logout and
  "Saved character verified" (B: logout 01:36:18, saved 01:37:22; C: 01:52:08,
  01:53:15) and between a zone arrival and its event (62 s and 67 s in C).
  Not fixed: both ends are compiled in, and the DbServer is a layered build of
  its own (armport-external-maps-dbserver.yml).
- **Early start.** Started 89.3/67.1/63.2 s after the guest; the game asked
  at 206.4/181.3/154.4; ready at 322.3/343.2/219.7. Spawn to ready 233.0,
  276.1 and 156.5 s (C is the CI-built server with trusted bins).
  `ready_before_the_game_asked` false in all three.
- **ioctl probe.** A `every_ioctl_stops`: FIONREAD 46.8, TCGETS2 66.7
  microseconds per call (getppid 0.4). B `listed_commands_only`: 0.81 and
  45.96. C: 1.82 and 92.1. So one stop costs about 23 microseconds on the
  Thor and the filter works there.
- **Tracer CPU** (busiest threads, 45 s and 120 s samples): PRoot 74-83 % of
  a core while loading in all three; in the world 47 % (A), 41 % (B), 41-43 %
  (C), 53 % with two zone servers. wineserver 24-29 % throughout, the guest's
  Python 9-12 %, DbServer's main thread 13-15 %. The ioctl filter did not
  move the in-play tracer share: those stops were not its main load.
- **Frame rate** (client's 5 s lines, in Mercy Island): A 30-42 (mean 35), B
  31-54 (mean 39), C 50-61 for 3 min, then 21-37 in Port Oakes and 23-29 back
  in Mercy Island. `ARMPORT_WORKER_V1`: at 25-35 FPS the worker never sleeps
  and the client uses 6-8 s of CPU per 5 s; at 60 it sleeps 200-300 times.
  The rate follows the scene, and the client is CPU-bound, not capped. Lines
  of 10 FPS are the login screen and loading screens (the menu cap).
- **Travel in C.** Mercy Island to Port Oakes: transfer begun 01:46:55, client
  connected 01:50:40 (224 s): navigation map install 56.6 s
  (`installed_verified_graph`, 8,704 inputs walked three times), server start
  145.8 s (sequencer info 52.9, definitions 42.9, the map itself 44.4), client
  load 19 s. Back to the running Mercy Island: 17 s.
- **Defect, fixed in 0.13.70.** In C the owner pressed Save 33 s after
  arriving back in Mercy Island. The guest verified the save (01:53:15,
  `zoning_epoch` 2) but the app never showed it: the arrival event for epoch 2
  came at 01:52:42, after Save, and `ClientRuntime` dropped every
  `character_zoning` event once `saveLogoutRequested` was set; its zone stayed
  72 and the saved event for map 71 failed
  `event.map_id == zoning.currentMap()`. The owner waited 8 min at the login
  screen ("player 0 of 0") and stopped the operation. Now a stock-travel
  arrival is applied after Save (it starts nothing), and under stock travel a
  saved event is accepted for any static zone it names.
- **0.13.70, code.**
  - App: the fix above; "Fast server" (pref `fast-server`, was
    `trusted-bins-test-server`) and "Lighter system-call monitor" (pref
    `proot-call-filter`, was `proot-ioctl-filter`) are on by default under new
    keys, so a stored "off" from the 0.13.69 test does not hide the default.
  - PRoot patch 0005 (`android/native/proot`): `PROOT_STOP_COUNTS=<file>`
    counts translation rounds per call number; `PROOT_GETSOCKOPT_PEERCRED_ONLY=1`
    stops `getsockopt` only for `SOL_SOCKET`/`SO_PEERCRED`. Local x86-64:
    0.3-0.4 against 48-51 microseconds; `SO_PEERCRED` still returns 1000:1000.
    The app sets both with the second build and puts the file's text in
    `proot_stop_counts`; CI sets both with `proot_ioctl_filter`, prints
    `PROOT_STOP_COUNTS_V1 {json}` per session and fails without the file.
    The guest probe adds a `getsockopt` timing (`getsockopt_stops`).
  - `armport_client_timeline` in the report: the client's own connection
    times and `observer_seconds_after_client`.
  - `launch_receipts.zone_graph_<map>`: a zone's navigation map is reused on
    its launch receipt (directory rows) instead of re-reading every input
    (16.2 s per start of Mercy Island on the Thor).
- **Tests.** armport/tests 584 pass (`test_client_timeline.py` new;
  `test_proot_ioctl_probe.py` 13); tools/android 185; dbserver 97; interactive suite 3307 run, the same 99 failing as 0.13.67-0.13.69;
  `test_zone_beacons.py` 40 (receipt reuse, a replaced input, removed graph).
  Java: `javac` against the local stubs gives the same 77 error kinds and
  counts before and after.
- **Chain at a774abd0d** (one chain on x86/perf-round1). Build 43353706777;
  stock-travel runtime 43363707492 (`early_zone=true`,
  `proot_ioctl_filter=true` with patch 0005, sampler reading as root; one
  trip); trusted runtime 43368553729 (interactive job 1862 s, THORHERO; its
  app-sources job compiled the changed Java). APK 43372592357 published
  `coh-atlas-gameplay-v0.13.70` (93532426 bytes, sha256
  aefd2c8c5abc54c401945bb2c20963855f7151885cd1c5aee007aaccd0381b80, signer
  92955353…, the same as 0.13.50-0.13.69); its guest files match the commit and
  it carries the navigation map pack's descriptor byte for byte. Runtime
  43363707492 with the filter: ioctl probe `listed_commands_only`, `getsockopt`
  0.51 microseconds per call (29.59 and `getsockopt_stops` true in the trusted
  runtime, which runs without the switches); PRoot's own counts: 32.3 million
  stops in the 1,244 s creation session and 14.2 million in the 912 s reopen
  session, of the latter `newfstatat` 36 %, `readlinkat` 17 %, `accept` 17 %
  (1,340 calls a second), `recvmsg`/`sendto`/`recvfrom`/`sendmsg` 15 %, `close`
  5 %, `openat` 5 %. Atlas Park's MapServer, spawn to ready: 175.7 s stock,
  94.8 s with trusted bins.
- **Open.** The 60-90 s log delay (needs MapServer and DbServer changes). A
  second idle zone server raises the tracer's share from 41-43 % to 53 %; an
  idle tick is not built. The early start begins 63-89 s into the launch and
  could begin about 30 s earlier. `observation_failures`: "Cache inventory:
  Linked private cache directory refused" in B and C, not looked at yet.
  Launches D (GL-direct) and E (spare zone) were not run.

## 0.13.69, PRoot part: ioctl stops only for the commands PRoot acts on (Claude, 2026-11-11)

Folded into 0.13.69 because its build had to restart at a new head anyway
(the runner package outage below; build 43057175572 then failed in
`client-run1`, where `install_wine_runtime.sh` still called apt directly).

- **Why.** Thor 0.13.67: PRoot's one tracer thread used 647 s of CPU before
  the world appeared and half a core in play. Android builds of the pinned
  PRoot stop every `ioctl` of every guest task twice; the renderer talks to
  the GPU through ioctls.
- **Patch.** `android/native/proot/0004-ioctl-command-filter.patch`, now in
  `tools/android/build_proot.py` `PATCH_NAMES`. Switch:
  `PROOT_IOCTL_COMMANDS_ONLY=1`; without it nothing changes.
- **Local proof (x86-64, this session).** talloc 2.4.3 from the Samba
  repository's tag, the pinned PRoot tree with patches 0001-0004, built with
  gcc, run with `--link2symlink --kill-on-exit --sysvipc -i 1000:1000`. The
  kernel accepted the filter. Per call: FIONREAD 0.16 microseconds with and
  without the switch; TCGETS2 0.13 without, 49.8 with (two stops). Terminal
  attributes through a pty, SIOCGIFINDEX and `ln` behaved the same.
- **Probe.** `armport_interactive.proot_ioctl_probe` times getppid, FIONREAD
  and TCGETS2 on a private pipe at each launch (400 calls each) and records
  `armport_proot_ioctl` (`reading`, microseconds per call). On a phone without
  the option it should read `every_ioctl_stops` and give the Thor's cost per
  stop.
- **CI.** armport-app-runtime input `proot_ioctl_filter`
  (`COH_PROOT_IOCTL_FILTER=1`, needs `proot_seccomp`): the isolation launcher
  sets the switch for PRoot, the network receipt records it, and
  `require_proot_ioctl_filter` fails a session whose probe does not read
  `listed_commands_only`. The Linux build traces no ioctl without the switch,
  so CI shows the filter works, not the phone's gain.
- **APK.** armport-thor-apk input `proot_ioctl`: builds this head's PRoot for
  Android (NDK 27.2.12479018, two jobs) and `build_thor_apk.py --proot-ioctl`
  adds it as `lib/arm64-v8a/libproot-ioctl.so` and `libproot-ioctl-loader.so`
  with its receipt, licence files and corresponding source under
  `assets/proot-ioctl/`. The receipt must name this checkout's patches and
  recipe byte for byte. The donor's `libproot.so` stays byte-identical and is
  the default.
- **App.** Launch option "Graphics calls skip the system-call monitor (frame
  rate experiment)" (pref `proot-ioctl-filter`, off): starts the second
  program with the switch when the fast PRoot mode is on and both files are
  present; report fields `proot_ioctl_filter_requested` and
  `proot_ioctl_filter_used`.
- **First CI reading (run 43065755111 at 094a50a37, ARM64 runner, Linux
  PRoot with the switch).** `listed_commands_only`: getppid 0.39, FIONREAD
  0.58, TCGETS2 29.74 microseconds per call. The run then failed in the
  character creator's automation ("Costume page ... not reached after
  body_next", seen before in r58 and r62 first attempts) before the gate ran;
  the gate would also have failed, because it compared PRoot's own switch,
  which the guest's cleared environment does not show. The launcher now
  passes `COH_PROOT_IOCTL_FILTER=1` into the guest and the gate reads the
  probe's `requested`.
- **Second CI reading (run 43069396512 at ef6f8ce7c, passed; client from
  build 42945013269, the same client patches).** Creation and reopen both
  read `listed_commands_only` with `requested` true (FIONREAD 0.58 and 0.63,
  TCGETS2 30.71 and 30.8 microseconds). Sampler, 35 lines, 7640 rounds: 0
  ioctl stops among 4185 sampled stops. Early start: started, preparation
  2.0 s, ready 176.2 s after it began, the game asked after 115.3 s, so the
  zone was ready 60.9 s after Enter Game.
- **Build 43076418815 at ef6f8ce7c failed in 77 s:** the `libraries` job's
  sparse checkout did not hold `android/native/proot/`, which
  `test_thor_apk_proot.py` pins. The path is in the list now; the unit tests
  pass in a local checkout with exactly that job's 24 patterns (578).
- **Tests.** `armport/tests/test_proot_ioctl_probe.py` (10),
  `armport/tests/test_thor_apk_proot.py` (6),
  `tools/android/dbserver/test_host_dbserver_smoke.py` (one new).
- **Android build (APK run 43104941674, the first).** NDK 27.2.12479018,
  clang 18.0.3: `libproot-ioctl.so` 264,144 bytes, sha256 d1715661…cf26e78,
  16 KiB segments, needs only libdl and libc; its loader came out byte for
  byte the donor's (95a47c09…f0745c). In the published APK the second build
  holds the switch's name and the default `libproot.so` does not; both default
  files have the 0.13.36 hashes; receipt, patches, recipe, source bundle and
  licences match the commit (`verify69.sh`).
- **Root sampler (run 43091944698 at 22d90d987).** Read as root, Wine's
  processes are readable: of 4,325 sampled stops none is an ioctl;
  `newfstatat` 966, `readlinkat` 475 (wineserver 429), `accept` 371
  (wineserver), `getsockopt` 197, `recvmsg`/`sendto`/`recvfrom` 373; 1,001
  left the stop before the call could be read. Table and next steps:
  `armport/PERFORMANCE-PATH.md`, "What PRoot intercepts".
- **Open.** The Android build of the patched PRoot has never run on a device.
  Socket, `close` and fake-id traps are untouched. Drafted, not in the
  repository: patch 0005 (stop counts per call number written to a file;
  `getsockopt` stopped only for `SO_PEERCRED`; local x86-64: 0.3-0.4 against
  48-51 microseconds, the rewritten ids still returned).

## 0.13.69: the early zone start runs on ARM64; fixes from Thor 0.13.67 (Claude, 2026-11-10)

Owner, 2026-11-10 21:56 CST: "Check the logs to confirm and continue
progressing the project to the goals i laid out before". The log is in "Thor
test of 0.13.67" below; 0.13.68's defect is in its own section.

- **Early zone start.** `armport_interactive.start_wine` calls
  `start_early_zone` after `prepare_client_visual_inputs` (0.13.68 called it
  only from the x86 sequence). `interactive_host.require_early_zone_decision`:
  with the `early_zone` input a reopened session without an `early_start`
  record, or with a refusal other than memory, fails the run
  (`armport/tests/test_early_zone_gate.py`).
- **Quick check before the chain.** Run 42964556839 at aad238554 with 0.13.68's
  build 42945013269 (`early_zone=true`, `trap_sampler=true`) passed. Reopen:
  `early_start` `started` true, preparation 1.936 s, ready 170.5 s after its
  start; the game asked for the zone 109.8 s after the start and that request
  was `session_flow` (the zone-servers notice lists a start only for map 101),
  so the zone was ready 60.7 s after Enter Game (0.13.68's run 42955090151:
  141.7 s after the request). The MapServer took 170.5 s from spawn to ready
  beside the client's start, 139.3 s alone: the two share PRoot's tracer.
  MemAvailable 13975 MiB at the decision, 10870 MiB at ready. Creation:
  refused, `new_character_zone_unknown`. Both trips and the save passed; the
  job compiled the changed Java.
- **Stranded cache recovery.** `character_server_data_cache.proot_helper`: an
  untraced process named `exe` whose parent is init is our PRoot's own helper
  when its program file is the tracer's and it started no earlier than the
  tracer; then it is not foreign. Thor 0.13.67 recorded `{"name": "exe",
  "parent": "1", "tracer": "0"}`. Anything unreadable or different stays
  foreign, with the check's facts in
  `stranded_recovery_survivors[].helper_check`. Not yet seen on the phone.
- **Animation step receipt.** `client_animation_pack` runs through
  `receipted_step('client_animation', ...)`: pins
  `client_animation_package.py`, the pigg, its manifest and
  `client-runtime.zip`; bound to the import generation; leaves are the 5878
  loose links (Thor 0.13.67: 13.6 s on every launch, before the saved zone may
  start). `receipted_step` takes leaf paths and `bound` facts.
- **Read-only records.** `wine_priorities.loading_samples` (up to 8, 45 s
  apart, while a zone server loads before the character is in the world) and
  voluntary/involuntary context switches for each program's busiest threads
  (`busiest_threads` rows gain two numbers).
- **Experiment, off.** App option "Draw on the game's own thread (frame rate
  experiment)" (`client-gl-direct`, `COH_CLIENT_GL_DIRECT`):
  `mesa_glthread=false` for the GPU renderer (`armport_gl_threads`). Thor
  0.13.67: the game's two threads and Mesa's `gl0` and `gdrv0` at about 30%
  each, their busy time adding up to the frame time.
- **CI sampler.** `armport/app/trap_sampler.py`, input `trap_sampler` on
  `armport-app-runtime`: on the host, outside PRoot, bursts of /proc reads of
  every guest task; one `TRAP_SAMPLER_V1` line per minute in the job log with
  task states per program and the system calls of tasks in a tracing stop.
- **What the sampler showed (run 42964556839, 35 one-minute lines, 7471
  rounds).** Tasks found in a tracing stop, by program and call: wineserver
  1316 and the client 615 (their /proc `syscall` files are not readable),
  MapServer `newfstatat` 414, guest Python `newfstatat` 388 (and 323 outside a
  call), `getsockopt` 153 (MapServer 77, DbServer 76), `recvmsg` 134 (Xtigervnc
  59, MapServer 40, DbServer 30), `openat` 116, `close` 72, `readlinkat` 54,
  `wait4` 46, `getxattr` 43. The tracer was running in 60-70% of samples while
  a MapServer loaded and 22-32% with the character in the world. wineserver,
  one thread that every Wine process waits for, is the task most often stopped.
- **Why those calls stop (PRoot source, pinned commit 7266fb3e,
  `src/syscall/seccomp.c`).** Besides path calls the base filter traces `close`
  (pipe shadow), `recvfrom`, `recvmsg`, `sendmsg`, `sendto`, `socket`, `clone`,
  `prctl`, `getxattr`, `wait4` and, in Android builds only, every `ioctl` on
  entry and exit (terminal and SIOCGIFINDEX fix-ups); `-i 1000:1000` (fake_id0)
  adds `fstat`, `getsockopt`, `sendmsg` and the id calls. On the phone that
  includes each GPU (KGSL) ioctl of the renderer, each datagram of the servers
  and each X11 reply. CI's Linux build does not trace `ioctl`, so the phone's
  tracer load in the world (52% of a core) is higher than CI's. The first
  such patch (ioctl) is in this release as an option: see "0.13.69, PRoot
  part" above. The socket, `close` and fake-id traps are unchanged.
- **Local evidence.** `armport/tests` 551 pass with
  `ARMPORT_SERVER_BASELINE_ROOT`. Interactive suite: 3304 run, 86 failures, 13
  errors, 36 skips before the last additions, the same 99 as at 0.13.67 (`comm`
  of the sorted lists); the modules changed afterwards (`test_launch_receipts`
  13, `test_character_zoning_scheduler` 19, `test_client_sidebar_runtime`,
  `test_client_controller_java`, `test_server_worktree_reuse`,
  `test_character_zoning`) pass. Java: `javac` against the local stubs reports
  no new kind of error; CI's app-sources job compiled it (42964556839).

- **Chain at 22d90d987** (one chain on x86/perf-round1). Build 43077376317;
  stock-travel runtime 43091944698 (`early_zone=true`,
  `proot_ioctl_filter=true`, sampler reading as root; one trip); trusted
  runtime 43099656030 (interactive job 1856 s, THORHERO; its app-sources job
  compiled the changed Java). Earlier attempts: builds 43038600688,
  43040165696, 43045034484, 43049997166 and 43054851770 stopped because
  ports.ubuntu.com did not resolve on the runners (now `apt_install.sh` with
  signed mirrors); 43057175572 in an install script that still called apt
  directly; 43076418815 in the unit tests (the libraries job's partial checkout
  lacked `android/native/proot/`); runtime 43065755111 at a character creator
  automation step, and its gate compared a variable the cleared guest
  environment cannot see (fixed in ef6f8ce7c; 43069396512 passed there). APK
  43104941674 published `coh-atlas-gameplay-v0.13.69` (93528330 bytes, sha256
  37b0cf1e27ed4ab51b3e690b3991d9d2fc4cc78b954049b496002aea90a9e2bb, signer
  92955353…, the same as 0.13.50-0.13.68); its guest files match the commit and
  it carries the navigation map pack's descriptor byte for byte. Runtime
  43091944698: early start `started`, the game's request 115.4 s later, zone
  ready 60.6 s after it; ioctl probe `listed_commands_only` in both sessions
  (FIONREAD 0.6, TCGETS2 31 microseconds per call) and no ioctl among 4,325
  sampled stops; the trusted runtime, without the switch, reads
  `no_ioctl_stops` (CI's Linux PRoot does not trace ioctl; Android's does).
  Atlas Park's MapServer, spawn to ready: 176.0 s stock, 99.0 s with trusted
  bins.
- **Runner package outage (2026-11-11).** Builds 43038600688, 43040165696,
  43045034484, 43049997166 and 43054851770 at 27aac4c12 all stopped in the
  `libraries` job's "ArmPort test apt": GitHub's ARM64 runners could not resolve
  Canonical's `ports.ubuntu.com` between 14:27Z and 16:14Z (pip and checkout
  worked in the same jobs). `armport/scripts/apt_install.sh` now does the
  update and install for armport-build and armport-app-runtime: when an archive
  host in the runner's sources does not resolve, or the install fails, it
  points the sources at a mirror (MIT, OCF Berkeley, TU Chemnitz), installs,
  and puts the sources back. apt still checks the Ubuntu archive signature, so
  a mirror cannot substitute a package. Tests: `armport/tests/test_apt_install.py`
  (8, with stand-ins for apt-get and getent). Build 43057175572 at 563ca622b
  used the mirror in three jobs (notice "apt mirror": all four ubuntu.com
  archive hosts failed to resolve) and then failed in `client-run1`:
  `armport/scripts/install_wine_runtime.sh` still called apt directly and
  spent 20 minutes on the dead host. It now installs through the helper.

## Thor test of 0.13.67 (user, 2026-11-10; export 20261111-035325)

Owner, 21:56 CST, with exports 20261111-035325 (session) and -035317 (setup):
"I can confirm that mercy island finally had map data and pets could move.
Check the logs to confirm and continue progressing the project to the goals i
laid out before". One launch: the first on 0.13.67, Reopen of Ralakar in Mercy
Island, played about 10 minutes, saved (`committed_sql_verified`, powers,
costume and position preserved).

- **Navigation map.** `zone_tree_preparation.beacon_graph.71`:
  `installed_verified_graph`, origin `navigation_map_pack`, 407059 combat
  beacons, 8711 inputs (565 MB) hashed in 66.5 s (0.13.66: refused after 20.6
  s). The 0.13.67 fix is confirmed on the phone.
- **Tap to world.** Android's receipt: 993.9 s (0.13.66: 845.3 s). The client's
  own line `Established successful MapServer connection`: 918.7 s after the
  guest started (0.13.66: 765.4 s); the guest's `character_connected` follows
  it by 72 s (79 s in 0.13.66), so Android's figure overstates both. The 153 s
  more than 0.13.66: 106 s at the login and character screens (the client was
  ready at 388 s, 380 s in 0.13.66; Enter Game came 136 s later, 30 s in
  0.13.66), 46 s for the texture list (rebuilt because the client executable
  changed: 65.4 s, 19.8 s when reused) and 46 s more for the graph (hashed and
  installed instead of refused); the install steps were 24 s shorter and the
  server data mirror 10 s shorter (65.3 s).
- **One-time work was done and recorded.** `launch_receipts`: all four steps
  `ran_in_full`, `no_receipt`, `recorded` (69 s together). Client file list:
  `index result=miss reason=header`, scan 132.3 s, `index result=written`.
  `server_data_cache.returned_after_owned_cleanup` true (first time on the
  phone). The second launch has not been run; its gains are still unmeasured.
- **Stranded cache recovery is still refused.** `stranded_recovery_survivors`:
  `{"pid": 17807, "name": "exe", "parent": "1", "tracer": "0"}`: PRoot's helper
  detaches, so 0.13.67's parent-chain rule does not reach it. `state_inventory`
  holds 6 `local-login-server-*`, 4 `-zones` and 3 `character-server-data-*-*`
  trees from earlier sessions.
- **Zone start.** Request to ready 378.7 s: preparation 146.7 s (mirror 65.3 s,
  graph 66.5 s), MapServer `Server ready. (took 229.45 s)` (0.13.66: 223.26 s).
  While the client waited it drew 41 frames in 402 s.
- **Frame rate in the world** (cap 60 in effect: `maxfps=60`,
  `worker_sleeps=0`). The client's own 5 s windows: 25-30 FPS for the first 5.5
  minutes, then 20-54 while moving; Android delivered a mean of 30.1 and a
  median of 27.7 over 142 windows (0.13.66, cap 30: 23.7 and 28.6 over 47). The
  client used about 1.3 cores (`cpu_user_ms` about 6100 and `cpu_kernel_ms`
  about 600 per 5 s) across four threads of about 30% each (`CityOfHeroes.ex`,
  `:gl0`, `:gdrv0` and a second client thread): no thread is saturated, so the
  limit is the hand-off between them or waiting, not one core's speed. Their
  last cores were 2-6; core 7 (3187 MHz) is allowed for most threads and almost
  unused.
- **PRoot's tracer.** `wine_priorities` (6 samples, 120 s apart, all in the
  world): the thread named `libproot.so` had used 647 s of CPU at the first
  sample, 990 s after the guest started, and 316 s more over the next 607 s
  (52% of a core). In the same 607 s: wineserver 25%, the DbServer's main
  thread 17%, the guest Python 11%, the MapServer 9%. One thread serves every
  filtered system call of every traced task, so the launch is bound by it;
  which calls keep it busy in the world is not in the report.
- **Memory and server tick.** MemAvailable never below 6527 MiB (11091 before
  the client, 7631 when the zone was ready, about 7000 in the world), pressure
  0.00, swap unchanged. 18 tick probes: 116-118 ticks per 4 s, largest gap 66
  ms.
- **Read for 0.13.68.** Its early start runs the zone's preparation and
  MapServer beside the client's start; both are bound by the same tracer
  thread, so the overlap may save less than the 113 s + 227 s that 0.13.66
  suggested. The phone decides.

## 0.13.68: the saved zone starts beside the client; spare zone server built (Claude, 2026-11-10)

Continues "execute all recommended steps" (owner, 2026-11-10 16:26 CST). Step 9
of the evaluation ([armport/PERFORMANCE-PATH.md](armport/PERFORMANCE-PATH.md))
split in two when the DbServer's own code showed that a static zone needs no
cookie to register; design in
[armport/notes/ON-DEMAND-ZONES.md](armport/notes/ON-DEMAND-ZONES.md), "0.13.68".

- **Early start of the saved zone (9a).** `character_zoning.start_early_zone`,
  called by the client diagnostic once the client's install steps have
  finished: Thor 0.13.66's stage order runs the map stage
  (`local_atlas_startup`, 21:14:45) before `client_visual_assets`,
  `client_all_zone_assets` and `client_all_zone_audio` (until 21:16:12), the
  shared zone tree mirrors the client worktree, and a failed zone tree is
  latched for the session. The saved zone's server starts with no cookie:
  `registerDbClient` (DBServer/src/dbinit.c) refuses only a cookie that
  differs, as the cookie-less Atlas Park and King's Row starts of
  0.13.50-0.13.58 showed. A request the game makes for the zone while it loads
  is `session_flow` in `external_map_supervisor` (never started twice, never
  delinked). `_tick_early_zone` records ready, asked-by-the-game and failure; a
  failure after the game asked delinks that request so Enter Game can ask
  again. Refused, leaving 0.13.59's path: option off, a new character, another
  zone server running, a world's higher instance (Atlas Park 101), a zone this
  build does not serve, MemAvailable unknown or under 3072 MiB. Report:
  `character_zoning.initial_zone.early_start`.
- **Why one zone beside the client is admitted.** 0.13.57's low-memory kill had
  two zone servers loading beside the client (Atlas Park and the saved King's
  Row); 0.13.50-0.13.56 ran one (Atlas Park) beside it on every launch. The
  0.13.67 `memory_trace` records the figures on the phone.
- **App and CI.** Option "Start my saved zone while the game starts (Reopen)"
  (`early-saved-zone`, on by default, `COH_EARLY_ZONE`); `armport-app-runtime`
  input `early_zone` (needs `stock_travel`); the host's guest-timings notice
  carries the decision and times.
- **Spare layer for trips (9b).** `patches/mapserver-zone-travel/0001` adds
  `MapServer/src/svr/armport_spare_server.h` and two lines in `svr_init.c`:
  with `ARMPORT_SPARE_FILE=<path>` a server waits after `cmdCfgLoad()`, before
  `connectToDbserver`, for `ARMPORT_SPARE_ASSIGN_V1 map_id=<n> cookie=<n>`,
  then sets `db_state.map_id`, `cookie`, `base_map_id` and `instance_id` (the
  lookup `staticMapInfosLoad` made). Source reading: nothing else before that
  point reads the map id (every other use is at map load or in play). Applied
  by `prepare_server_metrics_source.py` after 0119 and trusted bins (receipt
  `spare_server_patch`, contract `spare_server`); the host fixture runs the
  shipping header over Win32 shims (assignment after two polls, a clone's base
  map, 13 malformed assignments and local mode refused with exit 3, disabled)
  and the unpatched source fails its assertion; host-check evidence
  regenerated; guest admission `spare_server_changed` pins the patch.
- **Spare supervisor (9b), off by default.** `COH_SPARE_ZONE` (app option "Keep
  a spare zone server loaded for travel (needs Fast server start)"; CI input
  `spare_zone`). `tick_spare` starts one spare (`-map_id 0`, no cookie) once
  the hero has been in a zone 30 s, in a tree already prepared (the shared zone
  tree, or the Atlas tree for a hero in Atlas Park), with the options the
  DbServer adds to every request (Thor 0.13.66: `-maxLevel 50 -aggrocap 17
  -targetcapmode 1`, the MapServer's own defaults; kept in
  `zone-request-options.json`) and MemAvailable of at least 3072 MiB.
  `_start_stock_map` gives a matching request to the spare (the zone's
  navigation graph, then the assignment; the ordinary start's readiness and
  failure handling follow) and drops the spare for any other. After a trip, the
  zone the hero left gives way to the next spare only on the DbServer's own
  answer (`stock_occupied`). CI's trip waits up to 480 s for a warm spare when
  the input is on. Report: `character_zoning.spare_zone`. Not run in CI or on a
  phone yet.
- **Local evidence.** Full interactive suite on the development trees: 3294 run
  / 86 failures / 13 errors / 36 skips with the early start, 3302 run with the
  spare supervisor; no failure new against 0.13.67 (3289 / 86 / 13 / 36). One
  run showed 44 more failures in `test_setup_copy_memory` and
  `test_runtime_setup_reuse`: the work disk had under 5 GiB free, which those
  Java fixtures refuse; both modules pass with space (36 tests). ArmPort
  (`discover -s armport/tests`): 541 run, the same 2 local-only errors. Focused
  on the merged tree: `test_dynamic_initial_map` 22, `test_stock_travel` 15,
  `test_character_reopen_host` 16 and five more modules, 183 pass.
- **Defect found after publishing (2026-11-10): the early start never runs with
  the ARM64 client.** `start_early_zone` was called only from
  `character_creation_diagnostic.start_wine`, after that method's early return
  for launches without `native_responsiveness_candidate`; the ARM64 launch has
  its own `start_wine` (armport/app/armport_interactive.py) and installs the
  client inputs itself. Evidence: the chain's stock-travel run 42955090151
  (`early_zone=true`) passed, its guest-timings notice has no `early_zone` key
  (written whenever `initial_zone.early_start` exists), and its zone-servers
  notice shows map 1 started by the game's request (cookie 2, `decision:
  start`). 0.13.68 therefore behaves as 0.13.67 on the phone. Fixed in
  aad238554: `armport_interactive.start_wine` calls it after
  `prepare_client_visual_inputs`, and
  `interactive_host.require_early_zone_decision` fails a run that asked for the
  early start and holds no decision.
- **Chain at 42728face** (one chain on x86/perf-round1). Build 42945013269;
  stock-travel runtime 42955090151 (`early_zone=true`, two trips; no early
  start was decided, see below); trusted runtime 42959924053 (interactive job
  1873 s, THORHERO; its app-sources job compiled the changed Java). Build
  42943406481 at af208ee1c stopped in its unit tests (the certified-startup
  source test predated the spare layer); fixed in 42728face. APK 42963857636
  published `coh-atlas-gameplay-v0.13.68` (92356261 bytes, sha256
  75272fe931a6e8d6912cf6679f92dd7d136babebee8b2404e1d541c869e6f08a, signer
  92955353…, the same as 0.13.50-0.13.66); its guest files match the commit and
  it carries the navigation map pack's descriptor byte for byte. The
  stock-travel run held no `early_start` record: the ARM64 launch never reached
  the call (fixed in aad238554 for 0.13.69, where CI requires the record).
  Atlas Park's MapServer, spawn to ready: 139.3 s stock, 98.7 s with trusted
  bins.

## 0.13.67: launch work is not repeated; Mercy Island graph fix (Claude, 2026-11-10)

Owner, 16:17 and 16:26 CST: "evaluate the COH Android repo ... identify
optimizations ... that can meet or exceed the goals set in the repo", then
"Add to the roadmap and execute all recommended steps, you are free to develop
and integrate these changes". The evaluation is in
[armport/PERFORMANCE-PATH.md](armport/PERFORMANCE-PATH.md), "Evaluation after
Thor 0.13.66"; its cost model: one path lookup through PRoot costs about
0.8-1 ms on the phone, hashing runs at GB/s, so per-file checks dominate.
Scope is single-player (owner, 2026-11-10). No `upstream/` edit; one new client
patch (0128, made with patchwork).

- **Mercy Island graph (the 0.13.66 defect).** `zone_beacon_package.input_state`
  now follows the per-file link (`os.stat`) and requires a read-only regular
  target, as `collision_input_snapshot` already did. Proofs are keyed by the
  resolved device:inode with size, mtime, ctime and mode, and saved to
  `zone-collision-input-proofs.json` in the session state root, so a later
  start of the zone hashes only inputs whose state changed (`input_files_hashed`
  in the result). 0.13.66's 20.6 s there was the manifest read and the folder
  walk; it refused the first input before hashing anything. That walk remains
  (twice per install), and the first hash of 565 MB is unmeasured on the phone. Tests now build the phone's shape (links into a read-only
  store): `test_zone_beacons.py` 39 pass.
- **Launch receipts** (`android/guest/launch_receipts.py`, new). The Atlas
  world, client visual, zone resources and zone audio steps each re-checked
  every installed leaf (21.7 + 25.2 + 43.0 + 3.0 s in export 20261110-213045,
  0 files installed). A step that passes in full is recorded after every step
  has finished: its pinned inputs (`asset_sha256` of its archive, manifest and
  code), the worktree's identity, and one row per directory down to its leaves
  (leaf directories: identity, mtime, ctime and a hash of the listing's names,
  inodes and types). A later launch reads those directories and no leaf.
  Stated limit: an in-place rewrite of a leaf (same inode) is not seen; leaves
  are read-only and a receipt expires after 30 days. The report's
  `launch_receipts[step]` gives `reused` or `ran_in_full` with a `reason`.
  A reused Atlas world reports `reuse_validation`
  `unchanged_filesystem_receipt` (a value CI's host validator already accepts).
  `test_launch_receipts.py` 11 pass; a guard step runs it in the build workflow.
- **Folder index identity** (`armport_client_package.folder_cache_identity`,
  format 3). It no longer includes the ARM64 archive's, the executable's and
  this file's hashes, which changed with every APK and cost a 133.8 s scan of
  160,114 files after each update (`reason=header`). The archive adds only
  `data/bin`, which the client scans live; `VIEW_LAYOUT` names the layout.
  The first 0.13.67 launch still misses once (the identity's format changed).
- **Zone data cache.** `cleanup_config` releases `zone_data_cache` when the
  zone tree was prepared (only Atlas and King's Row were released before, so
  each zone session mirrored the data again, 75.3 s, and left a stranded
  copy). `foreign_processes` no longer counts a process whose parent chain
  reaches our PRoot: exports 20261108-202611, 20261109-154935 and
  20261110-213045 each show one untraced "exe" 4-5 pids after PostgreSQL
  refusing the recovery. Foreign rows now carry `parent` and `tracer`.
  `test_server_worktree_reuse.py` 39 pass. Whether the returned tree passes
  `verify()` at the next checkout is unmeasured until the phone runs it.
- **Overlap and polling.** The texture header worker is joined after the GPU
  probes instead of before them (19.7 s then 30.9 s in 0.13.66). The
  stop-request file is looked up at most every 0.1 s instead of on every
  loop iteration.
- **60 cap from launch.** Patch 0128 lets `COH_CLIENT_GAMEPLAY_FPS=60`
  through; the app passes `COH_CLIENT_GAMEPLAY_60`, and the guest asks for 60
  only with Turnip selected and that option on. 0.13.66 typed `/maxfps 60`
  75 s after the world was drawn (the connection is confirmed from a flushed
  log on a 15 s poll). `armport/tests/test_client_routing.py` 21 pass.
- **Read-only records for the next round.** `wine_priorities` samples gain
  `busiest_threads` (top 8 by CPU ticks with last CPU and nice),
  `cpus_allowed`, `cgroup`, `guest` and `memory`; `memory_trace` samples
  MemAvailable, swap and pressure every 10 s (360 samples); `state_inventory`
  counts what earlier sessions left in the state root.
- **Not in 0.13.67** (PERFORMANCE-PATH has the reasons): fast server by
  default (the sheet asks for one optional phone run first), spare zone server
  and zone start before Enter Game, cooked PhysX cache, Mesa 26 OpenGL layer,
  fastest-core placement, zero-copy display.
- **Local evidence.** Full interactive suite (`unittest discover -s
  tools/android/interactive`): 3289 run / 86 failures / 13 errors / 36 skips;
  HEAD 08c4b9c79 in a clean worktree: 3273 / 87 / 14 / 36. No failure is new to
  this change (two baseline failures, timing-dependent, did not recur when the
  suite ran alone; scratchpad `ut67-base.txt`, `ut67-new2.txt`). ArmPort
  (`discover -s armport/tests`): 540 run, the same 2 local-only errors as
  0.13.66. A first full run caught 14 errors in the startup-schedule tests,
  whose stand-in step modules name no manifest; such a step now runs in full
  (`inputs_not_pinned`), with a test.
- **Chain at 0c37bef41** (one chain on x86/perf-round1). Build 42922800561;
  trusted runtime 42936024060 (interactive job 1872 s, THORHERO; its
  app-sources job compiled the changed Java). APK 42940665672 published
  `coh-atlas-gameplay-v0.13.67` (92348069 bytes, sha256
  fd966d1a5a13f4dce210927a3090577fedba926e35ac418b0bd0a2b02885b2f9, signer
  92955353…, the same as 0.13.50-0.13.66); its guest files match the commit and
  it carries the navigation map pack's descriptor byte for byte. CI's runtimes
  start only Atlas trees with fresh state, so the receipts' reuse, the zone
  cache return and Mercy Island's graph run first on the phone.

## Thor test of 0.13.66 (user, 2026-11-10; observations only)

Owner, 15:42 CST, with exports 20261110-213045 (session) and -213101 (setup)
and storage report 20261110-214039: "Mercy island did not seem to have the nav
data, pet did not move to attack and npcs were rooted in place." and "Do not
develop further just yet, only analyze and log observations." No code changed;
this section records what the exports show.

- **Session** (Reopen of Ralakar, saved in Mercy Island). Runtime setup
  21:07:53-21:10:26 UTC (153 s, setup export). Session start 21:13:47,
  DbServer ready 21:14:44, client attempt 21:17:15, client main loop 21:20:07
  (172 s). The character list and the map 71 request (Enter Game) were
  observed together at 21:20:37; MapServer spawn 21:22:30 (112.5 s of
  preparation), map ready 21:26:17 (`ready_seconds` 339.3; spawn to ready
  226.8 s), Ralakar connected 21:27:49 (92.3 s after ready), `/quittologin`
  21:29:01, save verified 21:30:06 (`committed_sql_verified`), report passed.
- **The pack was bound.** App report `navigation_map_pack`: complete, no
  missing parts, `bound` true, descriptor sha256 0f5fc5ee… (the published one).
- **Mercy Island's graph was refused.** Guest report
  `zone_tree_preparation.beacon_graph["71"]`: `status` `not_installed`,
  `error` "Zone collision input is not a regular file",
  `navigation_map_pack` `bound`, `elapsed_seconds` 20.585. Its MapServer
  console (`character-zoning-generation-1-map-71-console-tail.txt` line 383):
  "loading beacons.. Beacon file not loaded for map:
  maps/City_Zones/V_City_01_01/V_City_01_01.txt". Without a graph a pet cannot
  walk to its target and NPCs stand still, as reported.
- **Cause (code reading; not yet reproduced in a test).** f7738814e (0.13.66)
  added `zone_beacon_package.proven_input`, which hashes each input once per
  process and first requires `stat.S_ISREG(os.lstat(path).st_mode)`. On the
  phone the shared zone tree holds every read-only input as a per-file
  symlink: `stage_map_data` writes `destination.symlink_to(resolved)`
  (local_character_server.py:3194). `atlas_beacon_package.collision_input_snapshot`
  accepts such links (lines 209-230: it follows each one and requires a
  read-only regular target) and returns the link path, which `proven_input`
  then refuses on its own lstat. Mercy Island's graph lists 8,711 inputs
  (565 MB: 7,098 `object_library`, 1,585 `tricks`, 28 map files; the 0.13.65
  APK's manifest), the first being the map's own `.txt`. 0.13.65's install
  hashed each input with `pin()`, which follows links, and had no such check;
  there is no 0.13.65 phone report, so whether its Mercy Island graph
  installed is unknown.
- **Why CI missed it.** `tools/android/interactive/test_zone_beacons.py`
  builds its zone tree from regular read-only files (line 338: "as the phone's
  tree keeps them"), not links. CI's runtimes start only Atlas trees. The pack
  check (`guestcheck66.py`) ran `sources()` and `read_manifest` on the
  imported objects, not `install` against a phone-shaped tree.
- **Other observations.**
  - The 112.5 s before the spawn ran inside the guest loop (its heartbeat
    `elapsed_seconds` jumped from 201 to 314 at 21:22:30): the private map
    data mirror (progress 21:20:42-21:21:48, 36,595 files by then), required
    geometry 6.7 s, then the refused graph check 20.6 s. The server data cache
    was not reused (`reuse_refused` "Atlas cache identity differs or prior
    owner did not prove cleanup"; `stranded_recovery_refused`
    `processes_outside_this_guest`, survivor pid 28974 `exe`), so the mirror
    was rebuilt.
  - Frame rate in Mercy Island (`ARMPORT_FRAME_RATE_V1`, 5 s windows): 15
    windows under a 30 FPS cap, mean 28.2; then 14 under the 60 FPS cap, mean
    33.0 (26.5-42.0). The wait for the zone was one 356 s window at 0.03 FPS;
    menus ran at their 10 FPS cap.
  - Memory peaks (`server-metrics.jsonl` RSS): client 1,930 MiB, Mercy
    Island's MapServer 1,596 MiB, DbServer 422 MiB; 11.27 GB of 16.0 GB
    available at setup. Thermal status 0 throughout, battery 30-32 °C. No new
    Android process exit (newest record 2026-11-09 17:24 UTC).
  - Tick probe (4 samples, 130-232 s after the map became active): p90 gap
    44 ms, max 115 ms, none over 150 ms.
  - Storage report: 37.65 GB allocated in app storage. Its cleanup removed
    19,429 entries (3.50 GB, one older runtime) and stopped with "A cleanup
    candidate changed. Scan again."; still reclaimable 11.22 GB (three older
    runtimes 10.50 GB, download cache 0.67 GB, old reports 0.05 GB). Packs
    6.23 GB, character, server, Wine and client state 13.22 GB, imported
    assets 3.45 GB, current runtime 3.50 GB.
- **Next (not started; analysis only, per the owner).** Let `proven_input`
  accept a link the inventory already accepted (check the followed target:
  regular, read-only, inside the verified roots) and key its once-per-process
  proof on the target's identity; add a test whose zone tree uses per-file
  links the way `stage_map_data` makes them; then re-test Mercy Island.

## 0.13.66: navigation maps for every zone (Claude, 2026-11-09)

Owner, 2026-11-09 (18:33 CST): "Please work on a solution for every single map
to have a navmap while i test this". Choices (asked): one workflow run with up
to 8 map jobs at once and nothing else running alongside; the maps reach the
phone as a separate pack to import, like the asset pack.

- **Throughput** (f8b44fcef): Mercy Island's single-worker graph took 8413 s
  (run 42678203754): about 15 min of block generation, then two hours of
  "Assigning 20 beacons" batches to the one worker. The host patch fixed the
  sentry's cpuCount at 1 and the sentry ends any client beyond cpuCount + 1.
  `patches/zone-beacons/0001` now takes the owned worker count from
  `COH_ZONE_BEACON_WORKERS` (one digit 1-8; `COH_ZONE_BEACON_WORKERS_V1` in
  the sentry log); `generate_zone_beacons.py --workers` (default 3) starts
  worker, worker2... and records each one's blocks and batches
  (`worker_work`).
- **Every zone**: `zone_beacon_package.WORLDS` holds all 64 shared-tree zones
  (every static zone except Atlas Park 1 and King's Row 5); zone graphs may
  be up to 512 MiB with at least one connected beacon. The six zones whose
  audited source graph lacks sky/moon models or one encounter group are no
  longer refused up front: the native collision load must still report
  `missing_groups=0 missing_root_models=0`. Only an `Omni/EncounterSpawns/...`
  group the data lacks loads as the empty placeholder the shipping MapServer
  makes (7cdf9a879; named in the witness as `noncollision_missing_groups`,
  which the guest checks); any other missing group, reference or root model
  stays fatal.
- **Workflow** `armport-zone-beacons.yml`: `map_ids` (comma separated or
  `all`) and `workers`; job `plan`, one `generator` compile (two compiler
  processes) for all map jobs, matrix `beacons (<map>)` with max-parallel 8
  and fail-fast off. Pack mode (`pack_runs`, `pack_version`,
  `publish_pack`): job `pack` builds the pack from the passed map jobs of
  the listed runs and can publish `coh-navigation-maps-v<version>`.
- **Pack** (f7738814e): `tools/android/interactive/package_navigation_maps.py`
  (descriptor id `coh-navigation-maps`, `navigation-maps-manifest.json`)
  uses the asset pack's volume format: the descriptor first in every volume,
  stored members under `payloads/runtime/zone-beacons-<map>{.zip,-manifest.json}`,
  at most 256 files, volumes under 2 GiB (`maps`, or `maps-1`, `maps-2`...).
  Each map must come from its own passed map job and pass the guest's
  validator, its report and lock, and its archive closure.
- **App** (fe1d9164a): `AssetPackStore.Kind` (`ASSETS`, `NAVIGATION_MAPS`:
  runtime record `navigation_map_pack`, `runtime/navigation-maps-manifest.json`,
  `files/navigation-packs`); "Import asset or map pack part" routes a volume
  by its descriptor's id; a session binds the imported objects at
  `/opt/coh-navigation` with `COH_NAVIGATION_MAPS` only when the APK pins the
  pack and it is fully imported (report `navigation_map_pack`). The APK adds
  only the descriptor (`--navigation-maps`, `navigation_maps_run_id`).
- **Guest**: `sources()` takes each zone's graph from the pack (objects named
  by SHA-256, pins from the APK's descriptor) or, as in 0.13.65, from the
  APK; `_spawn_map` installs the zone's own graph before its MapServer
  starts (`install_zone_beacon_graph`, once per zone and session, recorded in
  `zone_tree_preparation.beacon_graph[<map>]`); inputs another zone proved in
  the same process (same inode state) are not hashed again.
- **Tests**: `test_zone_beacons.py` (35), `test_navigation_maps.py` (11, one
  imports a built volume with the app's own `AssetPackArchive` on a JVM).
- **Pilot run 42731367743** at f8b44fcef (x86/perf-round1, maps 55, 71, 72;
  3 workers): one compile (generator job 00:50-01:01), then three map jobs
  in parallel. Map 55 (`city_06_02`): 1,896 beacons, 13 s of generation, all
  three workers took batches (45/35/35). Port Oakes (72): 411,083 combat
  beacons, CRC 0xecd93487, 4601 s (batches 6932/6914/6919). Mercy Island (71):
  4596 s against 8413 s with one worker (1.8x; the hosted runner's 4 vCPUs
  also run the server), the same world CRC 0x086f500e, 407,059 combat beacons
  against 407,225 with one worker: the split work changes a few beacons at
  block edges; both graphs pass the native readback and 32-route proofs.
  Each large map job takes about 90 min including about 12 min of setup.
- **Full run 42743592550** at 089f712d2 (61 maps: every slot but 55, 71, 72).
- **Full run 42743592550** results: 60 of 61 maps passed in one run (8 jobs at
  once). Rikti War Zone (85) failed: its beacons layer names an encounter spawn
  group the data lacks. Rerun 42798595431 at 7cdf9a879 (the placeholder fix)
  passed: 290,332 combat beacons in 2610 s, two
  `Omni/EncounterSpawns/Universal/...` placeholders named in the witness. With
  the pilot's 3: 64 of 64 shared-tree zones, 13,288,584 combat beacons in all.
  Largest graph: The Chantry (66), 552,758 combat beacons. Native generation
  summed to about 44.3 h across the jobs.
- **Pack run 42808590462** (pack mode: runs
  42731367743,42743592550,42798595431) published `coh-navigation-maps-v1.0.0`:
  `COH-Navigation-Maps-1.0.0.zip` 1,440,488,085 bytes, sha256
  527962038726a4548c7259196820ecad91aa20f07b3d9bcb66c7b1ce6ac586b5; descriptor
  21,102 bytes, sha256
  0f5fc5ee83df63e79c5bbf468e0c03979aa3c5f1bb85594981321960cbb9040e. The
  downloaded zip matched GitHub's digest, passed `verify_volume` and imported
  with the app's own `AssetPackArchive` on a JVM (accepted, no missing part);
  the guest's `sources()` found all 64 maps in the imported objects and
  `read_manifest` accepted each (scratchpad `verifypack.py`,
  `guestcheck66.py`).
- **Chain at d8f417ea8** (one chain on x86/perf-round1). Build 42809195810;
  trusted runtime 42821819932 (1761 s, THORHERO; its app-sources job compiled
  the changed Java). APK 42827583406 published `coh-atlas-gameplay-v0.13.66`
  (92339798 bytes, sha256
  f96b0d9b0dd35373c7dacf4bc91f4d69cd15fe8f784278ab6a0576cfb951dcc7, signer
  92955353…, the same as 0.13.50-0.13.65) with
  `navigation_maps_run_id=42808590462`; it carries the published descriptor
  byte for byte and no zone graph; its guest files match the commit. Against
  0.13.65's APK, only Mercy Island's graph (`zone-beacons-71*`, 42,052,244
  compressed bytes) left and `navigation-maps-manifest.json` came in. Every
  run passed on its first attempt; the runtime's app-sources javac printed the
  same notes as 0.13.65's runtime 42719564293.
- Version 0.13.66 (81); test sheet `THOR-TEST-0.13.66.md`.

## 0.13.65: Mercy Island's navigation graph (Claude, 2026-11-09)

Thor 0.13.63 (owner, 2026-11-09 09:55 CST): "the pet he summoned would not
move towards an enemy when ordered to attack, but would move to follow my
character when ordered, and then would attack if close enough to an enemy".
Mercy Island's MapServer: "Beacon file not loaded for map:
maps/City_Zones/V_City_01_01/V_City_01_01.txt" (see "0.13.64").

- **Cause**: every static zone other than Atlas Park and King's Row runs from
  the shared zone tree (`prepare_zone_runtime`, 0.13.57), built like King's
  Row's with the union of 380 extra collision leaves (`zone_index.py`) and no
  beacon graph, so pets and critters there cannot plan a path.
- **Generator** (24ef62a1b): `patches/zone-beacons/0001` is King's Row's
  host-only producer with the map from `COH_ZONE_BEACON_MAP` (validated
  lower-case `maps/city_zones/<world>/<world>.txt`), so one compile serves every
  zone; it names its map in the native proof (`COH_ZONE_BEACON_MAP_V1`).
  `generate_zone_beacons.py`: King's Row's generator world with the shared
  tree's 380 leaves (a superset of King's Row's 52), master/server/sentry/worker
  roles, then two fresh proofs (cold mirror, reopened world): native CRC,
  full readback and 32 pathfinder routes; package `zone-beacons-<id>.zip`,
  manifest, lock and report. Workflow `armport-zone-beacons.yml` (Windows, two
  compiler processes, 355-minute bound; the compiled generator is kept for
  reuse with `generator_run_id`).
- **Guest**: `zone_beacon_package.py` checks a carried graph against the shared
  tree (exact inventory of `data/object_library` .geo/.txt/.rootnames, the
  zone's own map folder and `data/tricks`, then every input's hash) and writes
  it with a marker; `local_character_server.install_zone_beacon_graphs` runs
  when the tree is prepared (`zone_tree_preparation.beacon_graph`, phase
  `zone_beacon_graphs`). A graph that does not match is recorded
  (`not_installed`, `error`) and skipped; the zone starts as before.
- **APK**: input `zone_beacons_run_id`; `stage_app_assets.zone_beacons` takes
  the archive, manifest and lock only from a successful run of that workflow
  whose generator report names the run's own head; runtime files only (outside
  the bounded client inventory); report `zone_beacons`.
- **First runs**: dispatch failed ("workflow armport-zone-beacons.yml not found
  on the default branch"); a narrow push trigger made the first run
  (42675871153 at e12956ebb), which failed at configure: www.lua.org timed out
  every connection while CMake fetched Lua 5.1.5 ("Each download failed!"), as
  in build 42488979665. `tools/pinned_lua_source.py` gives the generator the
  archive from armport-build's Actions cache (per branch, so the workflow is
  dispatched on x86/perf-round1) or a verified download (official site, then
  mirrors; pinned SHA-256), extracted for CPM's own override
  `-DCPM_lua51_SOURCE`, which still applies `lua-cmake.patch`. The push
  trigger is gone (61c14b729).
- **Tests**: `tools/android/interactive/test_zone_beacons.py` (21: package
  validation, native witness, roles, guest install with read-only leaves, a
  different or extra leaf refused, the server's install/skip/cancel, and APK
  admission from its own run only); `tools/test_pinned_lua_source.py` (7). Both
  run in the build's guard steps and first in the zone job.
- **Graph run 42678203754** at 61c14b729 (x86/perf-round1, map 71): Lua 5.1.5
  came from armport-build's job cache ("Cache hit"; `from_job_cache` true, no
  download attempts). The two-process compile took 6 min; generation 8413 s,
  8450 s with both proofs. Native witness: 407,225 combat / 407,100 connected
  beacons, 4,683,678 ground connections, world CRC 0x086f500e, full readback,
  32/32 routes, missing groups and root models 0, cold and reopened worlds
  identical. Graph 93,662,230 bytes, archive 41,575,415 bytes, 8,711 pinned
  inputs. King's Row's graph: 281,178 combat beacons, archive 23,708,626 bytes.
- **Chain at caf52c828** (one chain on x86/perf-round1). Build 42705346414: the
  libraries job's guard steps ran `test_zone_beacons.py` (21) and
  `test_pinned_lua_source.py` (7). Trusted runtime 42719564293 (1743 s,
  THORHERO): the APK's runtime qualification. CI's runtimes start only Atlas
  Park trees (no all-zone package), so the shared tree, the graph's install and
  a pet's path are first exercised on the phone; the zone-trip and default
  runtimes were not repeated (guest change on the shared-tree path only). Build
  42704278399 at fc3a018a2 failed in the libraries job's first run of the zone
  graph guards (12 of 21 tests could not read `source-target.json`, which that
  job's sparse checkout left out; the zone workflow checks out the whole tree)
  and was cancelled; 37d484a7b adds the file to the checkout, and the chain
  restarted at caf52c828. APK 42724564742 published
  `coh-atlas-gameplay-v0.13.65` (134381308 bytes, sha256
  f34229b0292fe271fbd80a4e54eae347449f2af2d56bdcaf135e85252e95ca97, signer
  92955353…, the same as 0.13.50-0.13.64) with
  `zone_beacons_run_id=42678203754`; its guest files and graph files match the
  commit and the run.
- Version 0.13.65 (80); test sheet `THOR-TEST-0.13.65.md`.

## 0.13.64: display updates above 1024 rectangles (Claude, 2026-11-09)

Thor 0.13.63 (user, 2026-11-09 09:55 CST, exports 20261109-154935 and
20261109-154946): Ralakar reopened in Mercy Island, moved and fought; then "a
sudden crash when my character was looking around with the camera rapidly";
the app seemed frozen and the gear lit up but did not open the menu; also "the
pet he summoned would not move towards an enemy when ordered to attack".

- **What happened**: the reopen connected on map 71 at 15:40:13 UTC
  (`character_connected_event`, name Ralakar). After the guest's last heartbeat
  at 15:46:21.7 the app logged "Client operation: Local display connection
  failed: RFB rectangle count exceeds limit" (`receiver_error`), stopped the
  guest (`postgres-graceful-stop` 15:46:29.9, guest result `cancelled`
  15:46:32.07) and finished the operation at 15:46:32 (run start 15:27:37.5 plus
  1134.6 s). No save in that session (`character_saved_event` null,
  `committed_sql_verified` false). `presentation_timing`: 19080 frames and
  3,359,190 Raw rectangles (176 per update), ~60 frames/s in the last minute.
  The second export is the preceding Set up / update runtime report
  (`setup_complete`).
- **Cause**: `InteractiveRfbClient` refused a FramebufferUpdate above 1024
  rectangles (`MAX_RECTS`). Xtigervnc (TigerVNC 1.12) counts its whole changed
  region into one update because the client advertises no LastRect; fast turns
  fragment that region.
- **Fix**: `MAX_RECTS = 0xFFFF`, the protocol's U16 range; each rectangle is
  still bounded by the framebuffer. New `presentation_timing.rfb_update_rectangles_max`
  (largest count of one update, kept across receiver teardown).
- **Gear**: not explained by the report. When the operation ends the menu
  reopens by itself (`refreshOverlayMenu`), and during the ~10 s shutdown the
  gear's click calls only `setMenuOpen` and the input release; no blocking call
  was found on that path.
- **Pets**: Mercy Island's MapServer console (`character-zoning-generation-1-map-71-console-tail.txt`):
  "loading beacons.. Beacon file not loaded for map:
  maps/City_Zones/V_City_01_01/V_City_01_01.txt". The shared zone tree has no
  graph (`prepare_zone_runtime`: "NPCs there do not path until their graphs are
  generated"); Atlas Park and King's Row use their generated graphs. A pet
  follows its owner but cannot walk to an attack target there. Next: a
  generator per map like King's Row's (`android-kings-row-native.yml`).
- **Tests**: `armport/tests/test_rfb_rectangle_count.py` (2): updates of 4096
  and 65535 1x1 rectangles decode with exact pixels and the largest count, a
  rectangle outside the framebuffer is still refused, the report keeps the
  counter; on 0.13.63's decoder the first fails with Thor's message. ArmPort
  suite: 539 run, 2 errors (the historical-baseline tests that need CI's
  baseline checkout; the same without this change).
- **Chain at 4f9e8eebe** (one chain on x86/perf-round1). Build 42653524766: the
  libraries job's ArmPort unit tests include `test_rfb_rectangle_count.py`.
  Trusted runtime 42668990132 (1780 s, THORHERO): the APK's runtime
  qualification; its `app-sources` job compiles the changed Java against the
  Android SDK. CI's runtimes read the display with their own Python RFB driver
  (`tools/android/client/host_smoke.py`), not `InteractiveRfbClient`, so the
  zone-trip and default runtimes were not repeated for this decoder-only
  change. Every run passed on its first attempt. APK 42674721584 published
  `coh-atlas-gameplay-v0.13.64` (92323241 bytes, sha256
  0201c871b8426f1aa9ed063bfd3de2a91b167f84ba8fcca80ed0d2e1c3d0a0fc, signer
  92955353…, the same as 0.13.50-0.13.63); its guest files match the commit.
- Version 0.13.64 (79); test sheet `THOR-TEST-0.13.64.md`.

## 0.13.63: Reopen any name with the game's own travel (Claude, 2026-11-08)

Thor 0.13.62 (user, 2026-11-08 19:56 CST, export 20261109-015537): "Failed when
trying to reopen hero".

- **What happened**: Reopen of Ralakar (saved in Mercy Island) passed the
  profile check before Wine (`character_profile_eligibility`: eligible,
  `character_name` Ralakar) and stopped in `local_dbserver_startup`: "Station
  travel (Game's own zone travel off) follows only a character named THORHERO.
  Turn Game's own zone travel back on to play Ralakar." The option was on
  (app report `stock_travel_requested` true; guest
  `character_zoning.stock_travel.requested` true). `prepare_runtime` calls
  `initial_map_preparation`, which qualifies the King's Row station route
  (`monorail_qualified`; the all-zone package is installed) and then captures
  the baseline, which binds the name (`bind_session_character`). 0.13.62's
  refusal asked `monorail_enabled()` there, but `stock_travel_active()` needs
  the external-maps DbServer layer, which `install_manual_atlas_dbserver`
  installs only after `initial_map_preparation` returns, so
  `monorail_enabled()` still read True. No SQL game mutation
  (`sql_game_mutations_performed` false); the profile is unchanged. CI's
  zone-trip runtime (OTHERHERO) has no King's Row package (`monorail_qualified`
  false), so it passed.
- **Fix** (`local_character_server.py`): `require_station_travel_name()`
  refuses another name only after `decide_zone_travel()`, which
  `prepare_runtime` calls right after installing the layer; every later bind
  (start()'s second baseline, creation's Enter Game) checks again. The message
  is unchanged (`STATION_TRAVEL_NAME`).
- **Tests**: `test_character_any_name.py` (16): a bind before the layer no
  longer refuses; `ReopenZoneTravelTests` drives the real zoning server in
  Thor's order (Ralakar saved in Mercy Island, King's Row qualified, the game's
  own travel): baseline, layer, decision, second baseline, the DbServer's Enter
  Game request for map 71, ready, connection metadata (`monorail_enabled`
  false, `stock_travel` true) and the reopen identity proof; station travel
  (option off, or on without the layer) still refuses Ralakar once known. On
  the published 0.13.62 guest these tests fail with Thor's message. Full
  interactive suite: 3227 run/86 F/14 E/36 S, the same failures as 0.13.62.
- **Chain at e679031ca** (one chain on x86/perf-round1). Build 42550231650: the
  libraries job ran `test_character_any_name.py` (16 OK,
  `ReopenZoneTravelTests` included). Zone-trip runtime 42558801806 with
  `character_name=OTHERHERO` (2300 s): creation typed OTHERHERO, and the run
  passes only when the guest's connected and saved events and its report carry
  that name; map 1 cookie 2 ready 620.7 s after the stock start (108 bins
  written, spawn to ready 443.9 s); reopen found OTHERHERO by OCR on the
  character list, no zone server before Enter Game (`local_atlas_startup` 0.0
  s), map 1 cookie 2 ready 142.1 s after the stock start, `/mapmove 101`
  (cookie 3) 177.2 s, 2 arrivals before the save. Trusted runtime 42563040886
  (1752 s, THORHERO). The default runtime was not repeated: the change only
  defers a check, and the trusted runtime runs the same THORHERO path (no stock
  travel) with trusted bins. Every run passed on its first attempt. APK
  42566326193 published `coh-atlas-gameplay-v0.13.63` (92323241 bytes, sha256
  8d748cb7a4b75acd9b92b26c325ee2c721ff40dc0006e04fa500c9db9373b508, signer
  92955353…, the same as 0.13.50-0.13.62); its guest files match the commit. CI
  has no King's Row package (`monorail_qualified` false), so only the unit
  tests replay Thor's order.
- Version 0.13.63 (78); test sheet `THOR-TEST-0.13.63.md`.

## 0.13.62: any character name; walking no longer waits (Claude, 2026-11-08)

Thor 0.13.61 (user, 2026-11-08 14:27 CST, exports 20261108-202601 setup and
-202611 session): "I was able to create a villain, but please make it so
controls arent locked and that i can name them something other than Thorhero."

- **What happened**: Resume removed the unfinished THORHERO
  (`unentered_character.removed`), the user created the Mastermind
  **Ralakar** (not THORHERO), and the DbServer started Mercy Island at Enter
  Game: `starting_zone_wait_seconds` 288.3, the first non-Atlas/King's Row zone
  on the phone, about 27 FPS (`ARMPORT_FRAME_RATE_V1`), Arachnos and Skulls
  spawned (entity log). The guest's `character_evidence` filtered the inventory
  by `name == 'THORHERO'`, so it never sampled Ralakar
  (`character_samples` empty, `connected_on_atlas` false); the app never got
  `character_connected`, so `canSaveLogout` stayed false. `canWalk` (the
  on-screen pad and the controller's W/A/S/D/Space, ControllerBridge) and Save
  required it: the "locked controls". After about 15 minutes the user quit
  (`ArmPort dialog: QuitNow`, client exit 0), which the session reports as
  "Actual CoH client exited".
- **Name** (`local_character_server.py`): `CHARACTER` is THORHERO until the
  session reads the real name from SQL: Reopen binds the saved row (ID 1 of
  COHLOCAL, any name) at the profile check before Wine; creation binds the one
  row the DbServer inserts at Enter Game (`bind_session_character`;
  `valid_character_name` = validate_name.c: ASCII, 3-20, no outer or double
  spaces; a session never renames). Every entity-log reader builds its pattern
  from `entity_name_prefix()` (re.escape): ready, positions, logout timer and
  location, rewards, BuyPower, contacts, tasks, and the zoning readers
  (`stock_ready`, `legacy_ready`, `stock_positions`, `stock_logout`,
  `terminal_position`, "Step 1: Ent <name> moving"). The opt-in native console
  producers (wine_character_events.c, the monorail producer) report only
  THORHERO, so for another name `immediate_event_contract()` is None and Atlas
  Park uses the stock entity logs (the legacy route); station travel refuses
  another name. Resume removes an unfinished character of any name; its SQL
  uses `md5(name)` instead of the player's text. Session budget (guest and
  app) carries the session's own name.
- **Ordinary-play save outside Atlas**: `reopen_connection_binding` accepted
  only Atlas (or monorail) ready evidence, so `accept_gameplay_progress`
  could not accept experience gained in Mercy Island. `stock_zone_binding`
  binds a reopen whose ready record is the zone's own stock CLIENT_READY line
  (`current_target_stock_CLIENT_READY_resumeCharacter_success`, embedded log
  route, same map, name and account).
- **App**: `ClientAcceptance.characterName` (the same rule) replaces the
  THORHERO checks; ClientRuntime keeps one name per session
  (`sameCharacter`) and shows it ("Ralakar is saved in Mercy Island"); texts
  say "your character". `canWalk` no longer needs `canSaveLogout`: walking
  follows the ordinary game-input gate and still stops while Save / log out
  runs (`movementSuppressed`; moving cancels the logout timer), after the save,
  during a zone transfer (ClientRuntime refuses gameplay input) and while a
  typed command or the text dialog is pending.
- **CI**: `armport-app-runtime.yml` gains `character_name` (3-15 capitals,
  default THORHERO): the host scripts type it and find it by OCR, so a
  runtime proves the guest with another name (Atlas through the stock logs).
- **Tests**: `test_character_any_name.py` (13: name rules, binding, every
  log reader with `Dr. O'Malley` and with Ralakar's own Mercy Island lines
  from the Thor export, creation binding and save, station-travel refusal,
  the stock-zone binding, the app's name rule and events, the walking gate);
  `test_character_profile_eligibility.py` (+2 unit, +2 real PostgreSQL:
  a named reopen and the md5 removal of an unfinished `Dr. O'Malley`; 38 OK on
  PostgreSQL 16.15); `test_session_budget_guest.py` (+1). Updated for the new
  wording or the bound name: `test_dynamic_initial_map.py`,
  `test_fresh_profile_recovery.py`, `test_manual_session.py`,
  `test_session_budget_java.py` (an invalid name, "X"). The build runs the
  any-name and budget modules. `build_thor_apk.CHANGED_RUNTIME` adds
  `stationary_contact_evidence.py` and `task_gate_evidence.py`
  (`test_thor_apk_runtime_review`).
- **Chain at 75523980e** (one chain on x86/perf-round1). Build 42525269953: the
  libraries job ran `test_character_any_name.py` (13 OK) and
  `test_session_budget_guest.py` (24 OK) after the real-PostgreSQL eligibility
  module (38 OK, PostgreSQL 16.15). Zone-trip runtime 42532830880 with
  `character_name=OTHERHERO` (2257 s): creation typed OTHERHERO, and the run
  passes only when the guest's connected and saved events and its report carry
  that name; map 1 cookie 2 ready 608.1 s after the stock start (108 bins
  written, spawn to ready 438.2 s); reopen found OTHERHERO by OCR on the
  character list, and its connected and saved events carried that name; no zone
  server before Enter Game (`local_atlas_startup` 0.0 s), map 1 cookie 2 ready
  141.2 s after the stock start; `/mapmove 101` (cookie 3) 171.8 s, 2 arrivals
  before the save; `client_logout_keys` kept 0 / aborted 0. Default runtime
  42536520114 (1792 s) and trusted runtime 42543661576 (1737 s) kept THORHERO.
  Default runtime attempts 1 and 2 failed in creation with CI's known flakes.
  Attempt 1, the slow logout (as trusted runtime 42322788540's attempt 1 and
  zone-trip runtime 42397533053): `/quittologin` sent 285 s after the client
  was ready, no Atlas logout line, "Character logout delivery does not match
  this ready client or its save window" (120 s), client 2.1 FPS in the world
  with the new-character help dialog drawn, `client_logout_keys` kept 0 /
  aborted 0 (not the 0127 key race). Attempt 2, the creator (as default runtime
  42316982535's attempt 1): "Costume page (HEAD/WEAPONS/Colors) not reached
  after body_next", OCR checks 144-156 s after ready at 9.4 FPS. Attempt 3, a
  second re-run of the failed `interactive-guest` job, passed. APK 42546944715
  published `coh-atlas-gameplay-v0.13.62` (92323241 bytes, sha256
  4151d44816333900a39889bd94b3451c5ec34ad895a13faa0e59203fad519eef, signer
  92955353…, the same as 0.13.50-0.13.61); its guest files match the commit.
- Version 0.13.62 (77); test sheet `THOR-TEST-0.13.62.md` (in place: Reopen
  Ralakar in Mercy Island, play, save).

## 0.13.61: Resume removes a THORHERO that never entered the game (Claude, 2026-11-08)

Thor 0.13.60 (user, 2026-11-08 07:53 CST, exports 20261108-135104 Resume and
-135110 Reopen): "Failed to even start the character start, both resume
character creation and reopen failed".

- **What happened**: both sessions stopped at the profile check before Wine
  (`character_profile_eligibility`, `checked_before_wine`). The inventory was
  `{"containerid":1,"authid":1353310574,"authname":"COHLOCAL","name":"THORHERO"}`.
  Resume: "First character creation requires a completely empty inventory".
  Reopen read its rows (`ents`: class, origin, level, experience, influence,
  description, motto, datecreated and logincount NULL; `ents2` subid 0,
  influencetype 1, no build; no powers, no costume) and stopped with "Saved
  THORHERO has no committed login baseline". No in-app path remained.
- **Cause**: 0.13.59's villain was not deleted; the 0.13.60 sheet and the
  0.13.60 section below said it was. s_finishHandleChoosePlayer allocates the
  container with `containerUpdate(..., 0)` (just_created stays 1), but
  handlePlayerContainerLoaded -> updateAuthUserData writes
  `Ents2[0].AuthUserDataEx` with `containerUpdate(..., TRUE)`, which clears
  just_created and inserts the whole container (COH_PG_INSERT_CONTAINER
  reserves ID 1) before setNewMap asks for the zone. When Mercy Island
  failed, doneWaitingChoosePlayerFailed took its unload branch (0.13.59
  DbServer error log: "setNewMap failed MapFailed", then "Someone unloaded a
  player during map transfer", which only containerUnload logs) and kept the
  row with Active 0. Only a MapServer writes class, origin, powers, costume
  and LoginCount, so this row never entered the game.
- **Fix** (`local_character_server.py`): `unentered_creation` (read-only)
  recognizes exactly that row: the accepted identity (ID 1, THORHERO,
  COHLOCAL); every field a MapServer writes NULL (`UNENTERED_NULL_FIELDS`,
  LoginCount included); at most Ents2 subid 0 without a build; no powers or
  costume; rows for ID 1 only in Ents and Ents2 among all 48 tables of the
  verified schema's `ents.template` (`ents_family_tables`, the set
  sqlDeleteContainer clears); ID high water exactly 1. Resume first character
  creation then runs one DO statement (`remove_unentered_creation`). It
  deletes those Ents2 and Ents rows under the same conditions and raises
  (rolling back) unless exactly those rows went and no row for ID 1 or any
  other character remains. Only then does it run `setval(ents sequence, 1,
  false)` (setval is not transactional) and require high water 0. The
  inventory and high water are read again afterwards. The eligibility
  record gains `unentered_character` (identity, row counts, start map, the
  kept fields of the removed rows, `removed`) and
  `sql_game_mutations_performed: true`. Anything else (a logged-in
  character, one power or badge, a second ID) is refused with the earlier
  message. Reopen of such a row says it never entered the game and to use
  Resume, and changes nothing. A creation session whose first zone fails now
  says Resume will create THORHERO again (`failed_creation`).
- **Tests**: `test_character_profile_eligibility.py`. Unit: the removal,
  16 refusals, the Reopen message, a failed removal, and the accepted
  48-table template (`run_generated_schema.template_columns`). Real
  PostgreSQL with the guest's own psql invocation: a DbServer-like row is
  removed (sequence `1:true` -> `1:false`, high water 0, the next DbServer ID
  is 1); Reopen changes nothing; a badge row refuses. Local PostgreSQL
  16.15: 34 tests OK, also in a copy limited to the libraries job's sparse
  checkout. The build now starts the runner's PostgreSQL 16
  (`armport/scripts/pg_fixture.sh`) and runs the module with
  `COH_REQUIRE_POSTGRESQL=1`.
- **App**: the Resume dialog says an unfinished THORHERO is removed first and
  the report keeps its rows; the ready-profile text mentions a first zone
  that did not start.
- Not changed: the DbServer (its unload is upstream behaviour; the guest
  handles the row at the next Resume). CI's sessions still start from a fresh
  profile, so the removal is proven on real PostgreSQL in the build, not in an
  app runtime; Thor is its first device run.
- **Build fix (Lua download)**: build 42488979665 at a4799e843 passed every
  job except `server-metrics-native`, which failed in both attempts (job logs
  128774761485 and 128778888649). That job builds two MapServer variants and
  CMake fetches Lua 5.1.5 from www.lua.org for each (`Lua.cmake`, CPM,
  URL_HASH). The first variant's fetch succeeded (4 s, then 15 s); the second,
  7 minutes later, timed out on all six connections ("Each download failed!").
  0.13.60's build fetched both in 4 s and 3 s. Placing the archive in the
  sub-build does not help: CPM deletes the sub-build before populating
  ("remove timestamps so CMake will re-download"). `server_metrics_producer.py`
  now gives a later variant a fresh extraction of the archive the first one
  downloaded (checked against the same SHA-256) through CPM's own override
  `CPM_lua51_SOURCE`, which still applies that variant's own
  `lua-cmake.patch`. The job also keeps the archive in an Actions cache
  (`out/lua-cache`), so later builds need no download at all; the evidence
  record gains `lua_archive`. Tests: 4 new producer tests (12 OK); a local
  CMake 3.28 replica with upstream CPM 0.40.8, the same declaration and a
  synthetic archive configured, patched, built and ran offline with the
  override, and failed without it. No source, game or app change.
- **Chain at bd27744ed** (one chain on x86/perf-round1, each on its first
  attempt; the first build at a4799e843 failed as above). Build 42499066512:
  the libraries job started the runner's PostgreSQL 16.15 (`pg_fixture.sh`)
  and ran `test_character_profile_eligibility.py` with
  `COH_REQUIRE_POSTGRESQL=1` (34 OK, none skipped). `server-metrics-native`
  (job 128805749349) found no cached archive, let CMake download Lua for
  `retained_progress`, configured `thor_certified_startup` with
  `-DCPM_lua51_SOURCE=.../lua-sources/thor_certified_startup` (its
  `lua51.lib` built from the patched `CMakeLists.txt`) and saved the cache
  `armport-lua-5.1.5-2640fc56…`. Zone-trip runtime 42506353321 on it
  (2260 s): creation, map 1 cookie 2 ready 608.9 s after the stock start (108
  bins written, spawn to ready 440.4 s); reopen, no zone server before Enter
  Game (`local_atlas_startup` 0.0 s), map 1 cookie 2 ready 136.1 s after the
  stock start, `/mapmove 101` (cookie 3) 172.0 s, 2 arrivals, same character
  ID and profile; `client_logout_keys` kept 0 / aborted 0. Default runtime
  42510220143 (1831 s); trusted runtime 42513450368 on the build (trusted bins
  applied, 1716 s); APK 42516615576 published `coh-atlas-gameplay-v0.13.61`
  (92319145 bytes, sha256
  1718a7844d7c1eb8cd16e28afda774938c0b06fbbca186c3142329b7ce4bc88b,
  signer 92955353…, the same as 0.13.50-0.13.60); its
  `local_character_server.py` and `character_zoning.py` match the commit.
- Version 0.13.61 (76); test sheet `THOR-TEST-0.13.61.md` (in place: Resume
  removes the unfinished THORHERO, then a villain in Mercy Island).

## 0.13.60: zones in the shared tree can start (Claude, 2026-11-07)

Thor 0.13.59 (user, 2026-11-07 20:56 CST, exports 20261108-025402 setup and
-025410 session): "Failed to load map when attempting mercy Island".

- **What happened** (operation.log, `character-zoning.json`, DbServer logs):
  a fresh-install villain; 02:47:20 the DbServer asked for map 71 (Mercy
  Island, cookie 2) at Enter Game and the dynamic start admitted it (no zone
  before). `_start_stock_map` -> `prepare_zone_runtime` built
  `local-login-server-<sid>-zones` (cold private mirror, then the shared
  server-data tree, 128704 files, "Preparing private map data directories",
  02:47:25-02:52:16, the guest loop blocked meanwhile), then
  `server_fx_catalog.install` refused the tree:
  `stock_travel.starts[0].failure` = "FX projection is restricted to the owned
  Atlas/Kings server namespace". The start was delinked; the DbServer logged
  `dbid 1 name "THORHERO" setNewMap failed MapFailed`, which deletes a
  just-created character (`doneWaitingChoosePlayerFailed`, `just_created`);
  (corrected in 0.13.61: it was no longer just_created, so it was unloaded
  and its row kept; see "0.13.61")
  the client showed "Map failed to start" and exited (code 0) 02:53:46.
  `initial_zone` still said `requested: false, attempts: []`.
- **Cause**: the FX namespace check (`local-login-server-<32 hex>`
  optionally `-kings-row`/`-atlas-park`) predates the shared tree of every
  other static zone (`-zones`, 5542e3d11, 0.13.57). No session had ever
  prepared that tree: CI's trip goes to 101 (Atlas tree), and the CI runtime
  has no all-zone package (`zone_tree_for` serves `zones` only with
  `zone_asset_document`; the retained 0.10.0 app's client-manifest has no
  zone package pins), so a CI Mercy Island trip would be delinked as
  `zone_not_served`. The unit test of a villain's Mercy Island start mocked
  `_spawn_map`, so preparation never ran there either.
- **Fix**: `-zones` admitted. `armport/tests/test_zone_travel.py`
  (`SessionServerTrees`, run by every build) derives the session tree suffixes
  from `local_character_server.py` and requires each to pass the FX namespace
  and other names to be refused; the released module fails it with the
  phone's message. The FX donor tests (`test_server_fx_catalog.py`, excluded
  from the retained host suites: authenticated public donor) also gain the
  case.
- **Reporting**: a first-zone start that fails before its server runs is an
  `initial_zone.attempts` row (`outcome: failed`, `failure`), `requested`
  true, and a `not_ready` event (the app clears its starting line and returns
  the wait) whose message names the reason. `prepare_zone_runtime` remembers
  its failure; a second Enter Game in the session repeats that reason (the
  partial tree stays where its data-cache receipt expects it) instead of
  "Shared zone runtime already exists".
- **CI**: the build now also runs `test_dynamic_initial_map.py`,
  `test_stock_travel.py` and `test_character_reopen_host.py` (none ran in CI
  before). Native coverage of the shared zone tree still needs the all-zone
  package in the CI runtime (1.9 GB archive plus client-manifest pins); not
  attempted here, so Mercy Island's server start is first proven on the phone.
- Not changed: the zones tree's data cache is never returned at cleanup
  (Atlas and King's Row are); the next session adopts it through
  `recover_stranded` while the old tree exists.
- **Chain at 81b6cdfc0** (one chain on x86/perf-round1, all passed on their
  first attempt). Build 42442419621: the libraries job's "Check bounded M3
  diagnostic reporting" step ran the ArmPort unit tests (`SessionServerTrees`
  included) and the three guard modules. Zone-trip runtime 42448320432 on it
  (2266 s): creation, map 1 cookie 2 ready 620.1 s after the stock start (the
  install's first MapServer start: 108 bins written, spawn to ready 455.8 s);
  reopen, no zone server before Enter Game (`local_atlas_startup` 0.0 s), map
  1 cookie 2 ready 135.7 s after the stock start, `/mapmove 101` (cookie 3)
  171.8 s, 2 arrivals, save passed; `client_logout_keys` kept 0 / aborted 0.
  Default runtime 42451345001 (1788 s); trusted runtime 42453750449 on the build
  (trusted bins applied, 1714 s); APK 42456241853 published
  `coh-atlas-gameplay-v0.13.60` (92315049 bytes, sha256
  3f2761d824bbef9b83450bd80a794bd51fd5b74317c6e16eaebdbf555fca0b67,
  signer 92955353…, the same as 0.13.50-0.13.59). Every CI start used the
  Atlas tree; `-zones` is first prepared on the phone.
- Version 0.13.60 (75); test sheet `THOR-TEST-0.13.60.md` (in place, Resume
  first character creation as a villain).

## 0.13.59: only the character's own zone, at Enter Game (Claude, 2026-11-07)

User, 00:28 CST, after the 0.13.58 test sheet: "I think you misunderstood my
instructions. I want the game to load whatever zone my character is in. Under
no circumstances should characters be transported to Atlas Park unless they
exist in that zone already, especially if I have a villain or other origin
characters that should start in their respective zones." Asked about scope, the
user chose one character at a time (THORHERO, any side) over several characters.
0.13.58 did not move the hero (the DbServer still sent it to its saved zone),
but it started Atlas Park's MapServer for every session and accepted a first
connection there.

- **No zone before Enter Game** (`character_zoning`, `DYNAMIC_INITIAL_POLICY`
  v2, `initial_zone` in the zoning report, `saved_startup.dynamic_start` is the
  same record): with stock travel and the ARM64 client, `initial_map_preparation`
  returns None for every saved map (Atlas Park included), `prepare_runtime`
  defers Atlas preparation (`character_zone_started_at_enter_game`), and
  `start_map` -> `defer_initial_zone` records the `local_atlas_startup` stage
  (the app's stage contract) with `zone_servers_started` 0. The DbServer's
  request at Enter Game (handleChoosePlayer -> handlePlayerContainerLoaded ->
  findBestMapByBaseId -> setNewMap -> startMapIfStatic) starts the zone through
  the zone policy; `tick_dynamic_initial` activates it once it ticks (attempts
  with outcomes, `request_to_ready_ms`, `mapserver_started`, startup timing
  `map_ready_observed`). `native_ready_record` is None until then;
  `poll_initial_map_startup` and `client_startup_assets_allowed` are true (the
  character list and the creator need only the DbServer).
- **Admission** (`zone_travel.ZoneTravelPolicy(admit=...)`,
  `admit_zone_request`): until the character first enters the world only its
  own zone may start: the saved zone or another instance of its world
  (`same_zone`: Atlas Park 1/101), one at a time (`not_the_saved_zone`,
  `initial_zone_already_starting`, recorded in `refused_requests`); a started
  zone of another world stops the session ("nothing was moved").
  `verify_initial_connection` requires the first connection on the activated
  zone. A failed start (900 s) is recorded and Enter Game may ask again.
- **Creation** (`LocalCharacterZoningCreationServer`,
  `character_creation_diagnostic.ZoningCharacterCreationDiagnostic`, chosen when
  COH_STOCK_TRAVEL=1, COH_EXTERNAL_MAPS=1 and the ARM64 client): the zoning
  machinery with the base creation identity (empty account, THORHERO ID 1, base
  rows check); the first request after the creator is the starting zone
  (determineStartMapId: 1 Atlas Park, 24 Outbreak, 71 Mercy Island, 70
  Breakout, 40 Precinct Five, 36 Nova Praetoria, 41 Destroyed Galaxy City).
  `creation_identity`/`creation_save_verified` accept a static zone with
  stock_travel; the zone's wait is added back to the 1200 s creator window
  (`initial_zone_wait_seconds`, bounded 1800 s). The legacy creation (x86, or
  no stock travel) is unchanged.
- **App**: `savedDestinationEvent` dynamic branch: port null, no
  `prepared_map_id`, any static zone; `characterConnectedEvent`/
  `characterCreationVerified`/`characterCreationAccepted` take the
  stock-travel flag for creation (`ClientRuntime.dynamicCreation`);
  `character_initial_zone` events show "Starting <zone>…" and keep it over the
  guest heartbeat until connection; zone display names (`ZONE_DISPLAY_NAMES`,
  `map_name` on connected/saved events, `ClientRuntime.zoneLabel`); messages
  for any side.
- **Trip timing rows**: `_start_stock_map` opens a `stock_travel_request`
  startup-timing row per trip (map ready at the first tick, client world at
  the arrival); before, a trip's spawn relabelled the session's initial row
  (see the 0.13.58 CI bullet). The first zone keeps the initial row
  (`initial_zone_started_by_dbserver_request`).
- CI: the zone-trip runtime now exercises the dynamic start for both sessions
  (CI's hero is a Primal hero, so Atlas Park is started by the DbServer's
  request after the creator and again at the reopen's Enter Game). Other
  starting zones and the saved-zone admission are unit-tested only
  (`test_dynamic_initial_map.py`) until the Thor test.
- **First zone-trip runtime at 18bdea026** (42397533053, 0.13.58 build's client):
  creation failed "Character logout delivery does not match this ready client
  or its save window". The dynamic start worked (request map 1 cookie 2, Atlas
  ready 609.9 s after the request including the deferred Atlas preparation;
  ResumeCharacter 18:06:22); `/quittologin` sent 18:07:53; at the failure
  (137 s later) the client was still in the zone at 2.1 FPS (helper dialog
  still drawn), no logout line. Same picture as r58t 42322788540 attempt 1 and
  shared-heap 41931773800 (all at ~2 FPS in the world).
- **Cause (source reading) and patch 0127** (ARM64 client: `game.c`, `input.c`,
  `input.h`, `clientcomm.c`): `checkLogoutProgress` cancels a logout on any key
  edge once the server's logout timer is back ("Press any key to abort",
  `commSendQuitGame(1)`). The frame order is inpUpdate (DirectInput buffer),
  windowProcessMessages, net, UI, checkLogoutProgress; Wine's dinput keyboard
  hook (dinput thread, `GetCurrentTime()` stamp) queues a press only while the
  window messages are pumped, so the Enter that sends `/quittologin` reaches
  the chat (WM_KEYDOWN) in frame N and becomes a DirectInput edge in frame N+1.
  At 2 FPS the server's logout update is back by frame N+1 and the stock client
  cancels its own logout; at 40-60 FPS (Thor) it rarely is. 0127 records the
  quit request time (`armportNoteQuitRequest`, timeGetTime) and each edge's
  DirectInput time (`inpEdgeTime`); a key pressed at or before the request
  does not cancel (`ARMPORT_LOGOUT_KEY_V1 ... logout_kept=1`), later keys still
  do. Native check `armport/tests/logout_abort_keys.py` (build workflow,
  extracted code, client frame order): patched keeps the logout, original
  fails with "aborted by key: 28" at 2 FPS; a later Escape cancels in both; 10
  FPS with a two-frame reply and Windows order pass in both. CI notices:
  `client_logout_keys` (kept / aborted) in the startup and failure details.
  x86 client (patches/ process) not changed yet.
- **Build 42402626384 at 154d8d814** (client with 0127; native check notice
  "ArmPort logout keys": patched PASS, original FAIL "aborted by key: 28").
  Zone-trip runtime 42410700974 on it: **creation passed** (DbServer request
  map 1 cookie 2 after the creator, Atlas ready 588.3 s after the stock start
  including the deferred preparation, save verified; `client_logout_keys`
  kept 0 / aborted 0, so the race did not occur that time). The reopen stopped
  at the client launch: "Early retry requires the still-live current owned
  native services" (`client_attempt_retry.service_identity` bound the Atlas
  MapServer, which the dynamic reopen no longer has before Enter Game).
  825bae059: the identity leaves the MapServer out only while the
  character's zone is still to start (`initial_zone_pending`) and none runs;
  the retry skips the Atlas tick check then (`zone_server_deferred_to_enter_game`),
  a zone started since forbids it; `client_attempt_retry.py` added to
  `CHANGED_RUNTIME` (`test_thor_apk_runtime_review` caught the omission).
- **Chain at 825bae059** (one chain on x86/perf-round1, all passed on their
  first attempt). Zone-trip runtime 42413409889 (client/data from build
  42402626384, same client source), 2232 s. Creation: DbServer request map 1
  cookie 2 after the creator, ready 579.7 s after the stock start (the
  install's first MapServer start: 108 bins written, spawn to ready 421.8 s).
  Reopen, the first CI run of the dynamic reopen: no zone server before Enter
  Game (`local_atlas_startup` 0.0 s, database server 9.8 s); the DbServer's
  request at Enter Game (map 1 cookie 2) was ready 136.1 s after the stock
  start (spawn to ready 133.3 s; the `initial_guest_service_request` row's
  257.7 s counts from the guest's start, before login); `/mapmove 101` (cookie
  3) ready 172.2 s, 2 arrivals, save passed. `client_logout_keys` kept 0 /
  aborted 0 in every session of the chain (the Enter race did not occur, so
  0127 rests on its native check). Default runtime 42416994465 (1816 s). Build
  42419983392 (native check again: patched PASS, original FAIL "aborted by
  key: 28"); trusted runtime 42426938668 on it (trusted bins applied, 1779 s);
  APK 42429765739 published `coh-atlas-gameplay-v0.13.59` (92315049 bytes,
  sha256 aa704cdf8767a9ccc159d3497d9d2e3fc3766a7f63d030569a9fc7781c316ec9,
  signer 92955353…, the same as 0.13.50-0.13.58).
- Version 0.13.59 (74); test sheet `THOR-TEST-0.13.59.md`.

## 0.13.58: Atlas Park first, the saved zone at Enter Game (Claude, 2026-11-06)

User, 14:59-15:20 CST: 0.13.57 "crashed during startup ... straight to the
Android home screen, no messages. The client splash screen had just appeared";
then "I'm going to completely wipe the app and start fresh ... I want the
initial map to be dynamic so we don't have an instance of this again."
Evidence: export 20261106-205910 is the setup report only (written 20:50Z,
exit history up to 20:47:47Z, reason 10 = the update). Recovered export
20261106-210545 (`previous-guest/latest-report.json`, status running, last
write 20:56:10Z): THORHERO saved in King's Row (`saved_startup` map 5, mapid 5,
staticmapid 5; left there by the 0.13.56 stop); stock travel requested; the
legacy saved start prepared King's Row (beacon graph 29.8 s, preparation
42.2 s) and overlapped the client: King's Row native ready 200.96 s
(20:56:10.258), client launcher started 20:56:09.2, no client window yet. No
guest failure; the Android process ended (no report finalized). Storage report
20261106-211807 has no exit history (format 1 inventory). The user's later
setup export 20261106-220022 has it: **20:58:39.314Z reason 3 (LOW_MEMORY),
importance 100 (foreground)**, app process PSS 242,631 KiB / RSS 364,340 KiB,
pid 32400 (the 20:47:55Z setup service pid), 2.5 min after the client launch.
Android's low-memory killer ended the foreground app while King's Row's
preparation and native start overlapped the client's own startup (Android
reported 10.9 GB available at setup; 0.13.52's per-process figures: client
~2.2 GB, each zone ~1.9 GB, DbServer ~0.4 GB). The 0.13.56 trip (client in
game, Atlas and King's Row resident) survived, which supports moving the
saved zone's start after the client's startup.

- **Dynamic initial map** (`character_zoning`, `DYNAMIC_INITIAL_POLICY`): with
  stock travel and the ARM64 client, `capture_baseline` keeps the saved zone in
  `saved_startup` (+ `prepared_map_id` 1, `dynamic_start`) but prepares Atlas
  Park (`active_map_id` 1), the start of every working session. At Enter Game
  the DbServer finds the saved static map not running (handleChoosePlayer ->
  setNewMap(is_gameclient=1) -> startMapIfStatic, no loading message to a game
  client) and publishes the start; the zone policy starts it like a trip.
  `tick_dynamic_initial` (each `character_evidence`) activates it once ready
  and before the first connection (no epoch, no arrival event), so the manual
  wait's `native_ready_record` reads that zone's stock log; the connection may
  also come on Atlas Park (findBestMapByBaseId for an Atlas instance).
  `start_map` refuses a dynamic start without the external-maps layer; a zone
  the runtime cannot serve stops at baseline. x86 client / station travel keep
  the legacy saved start.
- **Patch 0126** (ARM64 client, `initClient.c`): `dbChoosePlayer` waits 900 s
  (stock 90 s; the DbServer answers only when the map is ready, or with a
  failure message). The client's main loop is blocked during that wait (stock
  behaviour): the screen stays still.
- **Storage** (`ClientRuntime.ownedMountPoint`, `repairRuntimeMountPoints`):
  `/opt/coh/pgsql` is bound inside the `/opt/coh` bind (runtime `assets`);
  PRoot created the missing destination unreadable, the scan failed with
  errno 13 at `m2/runtime-9618983b6f58caae/assets/pgsql`, `complete` false,
  every category non-removable, 14 older runtimes kept (52.7 GB allocated).
  The launch now creates it 0700; a scan first repairs it in every runtime
  (`runtime_mount_points_repaired`) and the scan report carries
  `android_process_exit_history` (with descriptions).
- App: the saved-destination stage accepts `dynamic_start` (no port yet) and
  says the zone starts at Enter Game.
- Not covered by CI: CI's reopen starts with THORHERO in Atlas Park, so the
  dynamic path runs only in unit tests (`test_dynamic_initial_map.py`) until the
  Thor test (sheet step 6). The fresh install is the user's choice (uninstall
  deletes the hero and assets; asset packs coh-assets-v1.0.0).
- CI at 919e23760 (one chain, x86/perf-round1): build 42300265349 (server
  metrics) passed; zone-trip runtime 42312362966 (external maps 41883310382,
  stock travel) passed: `/mapmove 101` start ready 166.6 s (supervisor), 2
  arrivals, save passed. (The row labelled map 101, 192.7 s to map ready and
  339.6 s to client world, was the session's first Atlas Park start: a trip's
  spawn relabelled the initial timing row. 0.13.56-0.13.58's "client in the
  zone N s after the request" figures are those first-start times; 0.13.59
  gives each trip its own `stock_travel_request` row.) Default runtime 42316982535 attempt 1 failed in creation: "Costume
  page (HEAD/WEAPONS/Colors) not reached after body_next" (5 OCR checks,
  144.9-154.7 s after ready, menu 9.8 FPS); attempt 2 (re-run of the failed
  `interactive-guest` job) passed. Trusted runtime 42322788540 attempt 1
  failed in reopen: `/quittologin` sent 315 s after ready, no Atlas logout
  line, "Character logout delivery does not match this ready client or its
  save window" (120 s), client 2.1 FPS in world; reopen startup timings
  matched 0.13.57's r57t within 1 s; attempt 2 passed. Neither path changed in
  0.13.58 (creation UI; non-stock reopen). Both first attempts are open
  flakes, not proof of stability. APK 42329179898 (server metrics, trusted
  runtime, external maps) published `coh-atlas-gameplay-v0.13.58`
  (sha256 4feb75e2cd480f18d88e911c122e7d6c43728addb1c31b6dc77390c01e8dbb87).
- Version 0.13.58 (73); test sheet `THOR-TEST-0.13.58.md`.

## 0.13.57: a King's Row arrival no longer stops the session (Claude, 2026-11-06)

User, 09:22 CST (exports 20261106-152001/152038, screenshot): reached King's
Row by monorail, "Map loading, please wait..." stayed on screen, then a crash.
Evidence (entity log, guest report): Step 1 15:15:07Z (Atlas), supervisor
start of map 5 (cookie 2, tree `kings_row`, ready 185.6 s after launch),
Step 2 15:18:12, ResumeCharacter on City_01_02_1 15:18:33 (the trip worked;
both MapServers ran `-notwostagemapxfer`). The guest read the arrival at
15:19:40 (stock log route: the MapServer resends logs every 30 s) and 1.7 s
later failed the session: "Reopen phase budget lacks the current validated
graphical character".

- **Cause**: `character_zoning.character_identity` kept the station-era rule
  `map_id != 5 or monorail_enabled`; `_stock_arrival` sets `monorail_enabled`
  False (station queue off), so King's Row failed and the session was stopped.
  `SessionBudget.identity` already allowed it (`STATIC_ZONES`); CI's trip goes
  to map 101 and never reached the rule. Now `stock_travel` also qualifies.
  Test `test_stock_arrival_in_kings_row_or_another_zone_keeps_the_session`
  replays the device proof through the real `_stock_arrival` and
  `interaction_deadline` (fails with the old rule with the device's message).
- **App side** (same rule, would have failed a save or the next login in King's
  Row or any other zone): `ClientAcceptance.supportedCharacterMap`, the budget
  rows, `ClientSessionBudget.apply` and `ClientRuntime`'s proof check accept
  `stock_travel` with a static zone (1-999); the guest's connected/saved events
  carry `stock_travel`. Java case `stockarrival`.
- **Stale "Map loading" text** (patch 0125, ARM64 client): the DbServer sends
  only "loading on" (mapxfer.c, twice) and the load screen turns it off; with
  `-notwostagemapxfer` the load screen comes first, the notice arrived during it
  and stayed over the new zone. It is ignored on the load screen and cleared on
  the map handoff. The shelved x86 client is unchanged.
- **Third zone soon after a trip**: the arrival can be read up to ~60 s late, so
  `active_map_id` may still name the zone the hero left, and the policy could
  stop the zone the hero is on. `stock_occupied` asks the DbServer once
  (`-getstatus 3 1`, only when a request needs room; at most up to query 140 of
  160): the hero's map (still the origin during the request, InMapXfer) is the
  occupied zone, recorded as an arrival if it was unread; unknown → delink (the
  game says the map failed, the hero stays). `stock.occupied_probes` counts it.
- Also: `test_client_gpu_repair_evidence` compiles again (its harness lacked
  0.13.55's `stockTravelRequested`); two legacy 0.13.20 fixtures in it fail with
  or without these changes (not investigated).
- Version 0.13.57 (72); test sheet `THOR-TEST-0.13.57.md`.
- CI at 8050afca8: build 42246645668, stock-travel runtime 42263546136 (trip to
  101: instance ready 181.8 s, client world ready 352.1 s after the request, 2
  arrivals, interactive passed with no failures), default runtime 42270379862,
  trusted runtime 42276008129; APK 42281556221 published
  `coh-atlas-gameplay-v0.13.57` (prerelease; sha256 62221a94…f1c07). CI does not
  reach King's Row or a third zone, so the map-5 rule, `stock_occupied` and patch
  0125 on screen are unit-tested only until the Thor test.

## 0.13.56: zone starts no longer stop the DbServer; CI zone trip (Claude, 2026-11-05)

User, 14:30 CST (export 20261105-202806): logged in, took the monorail to
King's Row; "the client crashed immediately after the character boarded".
Evidence: the box was the **DbServer's** assertion (`weeklyTFcfg.c:120`,
`currentWeek`; built path `out\ex…` = the external-maps layer); the guest then
failed "Local DbServer exited during login"; the supervisor saw 0 requests.
`launcherCommStartProcess` builds every MapServer command with
`WeeklyTFCfg_getCurrentWeek` (launchercomm.c:1619), which devasserts when
`server/db/weeklyTF.cfg` has no entry; the pinned data lacks the file (schema
receipt `absent_in_pinned_data`). No CI run had ever made the DbServer start a
zone, so CI never reached it.

- **Fix** (`local_character_server.write_weekly_tf_config`): with the
  external-maps layer enabled, write one past week, no tokens (no
  `-WeeklyTFTokens`); recorded as `external_maps.weekly_tf_config`.
- **CI zone trip**: the stock-travel reopen (`StockTravelReopenInteraction`)
  types `/mapmove 101`, so the DbServer starts Atlas Park instance 2 through the
  same start path as a door or the monorail and publishes it to the supervisor;
  the host waits for the guest's `stock_travel` arrival (900 s), returns with
  `/mapmove 1`, then runs stuck/logout/save. On the CI donor's legacy MapServer
  the zoning flow reads Atlas CLIENT_READY with its log time (`legacy_ready`);
  the device keeps its immediate events. The failure notice adds the DbServer
  console tail and zone console tails.
- **What the CI trip found next** (round3, each run one fix):
  r56z 42105741978: the DbServer published map 101 (no assertion) but the
  supervisor refused `-productionmode` (shipped `MapServerParams`); r56z2
  42113734763: refused `-idleExitTimeout` — servercfg.c appends
  `-idleExitTimeout 30`, `-idleUpkeep 30`, `-MARTY_enabled` (and on other
  configs `-IsBetaShard`, `-dailyUpkeep A B`); all dropped, the session's own
  MapServers run without them (test rebuilds the whole command from the
  shipped servers.cfg). r56z3 42122856772: 101 started (cookie 2, ready 202 s)
  but the 4 KB notice hid why the hero stayed → "zone diagnostics" notices.
  r56z4 42130378619: the game did the trip (entity log: Step 1 00:08:09,
  Step 2 00:11:01, ResumeCharacter on City_01_01_2) but the guest missed it:
  after the connection is proved the base flow stops status probes →
  arrivals are read from the stock entity log (`_poll_stock_logs`). r56z5
  42136835869: round trip, stuck, logout and save all passed (arrival 101 in
  258.7 s host time, back in 84.2 s); the host's report check wanted the
  `local-character-atlas` process label → `local-character-zoning-1` accepted.
- **Loading screen at once**: the stock MapServer's two-stage transfer kept
  the hero in the world until the destination started; stock-travel session
  MapServers run with `-notwostagemapxfer` (svr_init.c): frozen,
  untargetable, invincible and the loading screen immediately.
- Version 0.13.56 (71); test sheet `THOR-TEST-0.13.56.md`.

## 0.13.55: the game's own zone travel, every zone (Claude, 2026-11-05)

User, 22:46 CST (0.13.54 test passed, temps high 50s/low 60s): a zone trigger
should show a loading screen and take the character out of the world; the
monorail should board at once, then load; open the whole zone list; full
screen 1280x720, launcher options in a floating movable touch icon, controller
mapping like trasc; "The biggest priority is nailing the map/zone server".
Answers: current zone + one spare; open all zones now (game's own rules).
Plan and stock-zoning evidence: `armport/notes/ON-DEMAND-ZONES.md`.

- **Guest** (`COH_STOCK_TRAVEL=1` + external-maps layer): station queue off;
  `external_map_supervisor.py` start policy (`zone_travel.py`: two zone
  servers, stop the idle one, 900 s start budget then stop + delink);
  `character_zoning` starts a request with `-cookie` and its own game options,
  follows arrival from the character status (`_observe_stock_move`).
- **Every zone**: `zone_index.py` (66 maps.db static zones; union of 380 extra
  collision leaves from the all-map closure evidence, all in the pinned
  zones-world-supplement); `prepare_zone_runtime` builds one owned tree for
  every zone other than 1/101/5 (no beacon graph yet); `register_zone`; a hero
  saved in such a zone starts there; reopen budget `static_zones`.
- **App**: `ClientZoning` follows `stock_travel` events (any static zone, no
  four-trip limit, no input block).
- **CI/APK**: runtime input `stock_travel` (reopen runs `--zoning`); APK input
  `external_maps_run_id` (run 41883310382) puts the external-maps DbServer in
  the APK. Version 0.13.55 (70). Chain `r55.sh`.
- **Interface** (merged ac9720c22): the game fills the window (still drawn at
  800x600 and scaled); launcher options in a draggable gear button
  (`ClientOverlayPosition`, Back toggles it); controller mapping
  (`ControllerInput/Profile/Bridge/Manager/Dialog`, 6 layers, deadzone, cursor
  speed; defaults = the 0.13.54 buttons; preset "COH power trays").
- **Published**: `coh-atlas-gameplay-v0.13.55` (pre-release), APK run
  42037755195 at 81e81ddd0, sha256 `bdd05be9…a4f68f00`, built from build
  41980185206, default runtime 41991355281 and trusted runtime 42020227060 (all
  passed at 81e81ddd0).
- **Stock-travel CI run (not a gate)**: r55z 42025310478 passed creation with
  the external-maps DbServer + `COH_STOCK_TRAVEL=1`, then the reopen failed:
  "No module named 'character_zoning'" (the CI guest's retained 0.10.0 donor
  predates the zoning flow). a1434f3ea (CI staging only; `android/` unchanged)
  adds the flow's modules. r55z2 42029819713: the zoning reopen started with
  `stock_travel.enabled` true, supervisor `session_maps` "dynamic", Atlas ready
  192 s, the client reached the world (help dialog), but the connection was
  never proven and the host's 20-minute bound ended it. Cause: the CI donor's
  legacy MapServer has no native events contract; the zoning flow's Atlas
  readiness needs `utc_ms` (`native_ready_record`), which legacy log records
  lack. The device uses the immediate events (export 20261105-043833,
  `character_reopen.immediate_native_events.enabled`). CI zoning coverage
  moves to step 2, which runs the Thor test server (it has the contract).
- Not covered by CI: an actual trip (needs a CI travel trigger; planned with
  the spare-server MapServer layer).

## 0.13.54: save check for ordinary play, shared server memory experiment (Claude, 2026-11-04)

- **Save check** (e6829cbae): `gameplay_progress()` composes the narrow reopen
  verifiers for ordinary play (training with its BuyPower records, automatic
  Inherent powers, temporary powers granted or expired, Inherent set-level
  normalization, slots with a level, experience/influence); see the 0.13.53
  Thor bullet below and `armport/tests/test_gameplay_progress.py` (exact rows).
- **Shared server memory** (3f725c8c9, owner's choice over the spare server):
  `COH_SHARED_HEAP=1` omits `-nosharedmemory` at both MapServer launches; app
  option off; CI input `shared_heap`; `pss_kib` per server every 30 s; console
  decision in `creation_report.shared_heap` / `zoning_report.shared_heap_consoles`.
  Notes: `armport/notes/ON-DEMAND-ZONES.md`.
- Chain at 3f725c8c9 (`r54.sh`): build 41906219190, default runtime 41920974522
  and trusted runtime 41926582700 passed creation and reopen. Shared-heap runtime
  41931773800 failed creation: "Character logout delivery does not match this
  ready client or its save window" (no Atlas logout line in 120 s; server ticks
  normal, client 0.26 FPS for 15 s after the quit; new-character welcome dialog
  twice in the stdio tail). Its console decision read all zeros: the first
  caller prints `initSharedHeapMemoryManager: SMAR_FirstCaller` inside the
  `reserving shared heap space...` load line, so the outcome lands on a later
  line. Cause of the logout miss unknown (shared heap or timing).
- APK 41935584201 failed before signing: "Unexpected runtime additions or
  removals" — `external_map_supervisor.py` (new guest dependency, fd73bc165) and
  `native_training_save.py` (changed) were not in `build_thor_apk`'s reviewed
  lists. Fixed, with `armport/tests/test_thor_apk_runtime_review.py` checking the
  lists against pinned 0.13.36 donor contents (`tests/fixtures/donor-0.13.36-runtime-pins.json`);
  it fails on 3f725c8c9 and passes now. Release notes' version slips corrected.
- Shared-heap evidence v2: the outcome is searched in a 4 KiB window after the
  marker, plus `first_caller`, `disabled_reasons` and a 6-line excerpt; zone
  server evidence (`shared_heap`, `external_maps`) moves to its own CI notice
  "zone servers <session>"; failure detail adds `client_dialogs`.
- **Published** (rerun chain `r54b.sh` at a66b533f6): build 41937339905, default
  runtime 41948749075 and trusted runtime 41952941661 passed creation and reopen;
  APK 41960891294 → release `coh-atlas-gameplay-v0.13.54` (prerelease, APK
  sha256 `9c24ef9e25cf1b35…`, version code 69).
- **Shared heap, CI verdict: not safe.** Runtime 41956900853 (v2 evidence):
  the first caller reserved the shared heap (`reserved 1024 MB`, active), Atlas
  ready 372.5 s / 106.5 s (creation / reopen) vs 357.1 s / 94.0 s without it.
  Creation passed; reopen failed "Ordinary stuck recovery lacked native
  stable-position proof within 180 seconds": client 0.04 FPS for 267 s, then the
  new-character welcome dialog 30 times; server ticks normal (max 27 ms), no
  logout line. With 41931773800 (creation logout lost) that is 2 of 2 shared-heap
  runs failing in session vs 4 of 4 passing without it. The option stays in the
  app, off; the test sheet says leave it off. Likely cause to study: the shared
  (read-only after load) definitions differ in use from private ones; repeated
  map-entry dialogs suggest the server re-sends the player's entry.
- **External-maps DbServer in a CI guest** (runtime 41961253764,
  `external_maps_run_id=41883310382`): the device lineage (manual Atlas level-up
  + map-request hook, layer `b9cb4391…`) passed creation and reopen; supervisor
  enabled, `manual_atlas_ack` true, 0 requests, no anomalies. The DbServer prints
  its acknowledgement only when it decides its mode at the first map start
  (`wine_external_maps.c`), and nothing asked for one (Atlas is the
  supervisor's own start), so `acknowledgement_observed: false` is expected.
  Requests need a zoning flow (CI monorail/zoning check or the Thor).

## 0.13.53: game audio (Claude, 2026-11-03)

User, 21:57 CST: "audio doesn't seem to be working and don't think it ever did
for the ARM client". Built on 0.13.52; its chain runs after 0.13.52's.

- **Cause:** the guest has no playback device. Wine's ALSA driver finds none
  ("Unknown PCM default"), so `DirectSoundCreate` fails and the client logs
  "Couldn't start DirectSound, continuing without audio" (every export since
  2026-10-27). The launcher's `-noaudio 1` is inert: `parseArgs` raises the
  command access level to 9 only in development mode, and the client runs in
  production (pigg) mode, so it is left unchanged.
- **Bridge (reused, device-proven):** the owner's TRASC ALSA plugin and
  protocol, `armport/audio/` (unchanged copies of `native/pcm_trasc.c`,
  `audio-LICENSE` MIT, `tests/audio_receiver.py`, `tests/check_audio_native.py`
  from trasc-server-android@99e8c86; also used by lsb-android on the Thor).
  ALSA `plug` converts to 48 kHz stereo S16_LE; the Android AudioTrack playback
  head is the clock; writes never block.
- **Build:** `armport/audio/build.sh` (runtime workflow, `guest-boot` job) builds
  it in `debian:bookworm-slim` (the guest rootfs release) and runs the native
  check against real alsa-lib (conversion, pause that empties the ring, drain,
  reconnect). Local x86-64 check against alsa-lib 1.2.11: PASS. The plugin
  rides in `armport-client.zip` as `armport-audio/libasound_module_pcm_trasc.so`
  (optional member, AArch64 ELF check on package and unpack).
- **Guest:** `ArmPortClient.client_audio_environment` (with `COH_CLIENT_AUDIO=1`
  and a listening `COH_CLIENT_AUDIO_SOCKET`) writes `armport-asound.conf`
  (includes `/usr/share/alsa/alsa.conf`, then `pcm.!default` → plug → trasc)
  and sets `ALSA_CONFIG_PATH`, `TRASC_AUDIO_SOCKET` and `winepulse.drv=d` for
  the client launch only. Any missing piece leaves audio off and is recorded in
  `client_audio`; it never fails the session.
- **App:** `ClientAudio.java` (lsb-android `AudioBridge`/`AudioPcmSession`/
  `AudioBufferPolicy`, statistics on a leaf lock, no log file) binds
  `<app>/s/audio.sock` (guest `/presentation-socket/audio.sock`, 0600, peer UID
  checked, at most 8 streams), requests game audio focus and reports
  `client_audio_bridge` in the Android report. Option "Game audio" (key
  `client-audio`, default on). The APK builder admits the one new source (25).
- **CI:** `interactive_host.py` runs the TRASC protocol sink (real-time playback
  head) on `work/socket/audio.sock` with `COH_CLIENT_AUDIO=1` (runtime input
  `client_audio`, default true), writes `audio-report.json`, and fails unless at
  least one stream connected without a protocol fault (non-zero samples are
  reported; they depend on what the scripted screens play). This is not
  evidence of audible playback.
- **Memory evidence:** `server-metrics.jsonl` process rows gain `rss_kib`
  (field 24 of `/proc/<pid>/stat` × page size) for the zone servers, DbServer,
  client and wineserver.
- **Independent review (before CI):** nothing serious in the session path.
  Fixed: the sink counted the client's shutdown disconnects (errno 32/104,
  simulated in about 5-67% of kills) as faults, which would have failed the
  chain; the plugin build step captured `step.sh` and hid its log; the
  listener thread outlived each session (now `Os.shutdown` wakes `accept`),
  and one failed connection ended later streams; the bridge no longer starts
  (or takes audio focus) for the x86 client. Left: push-triggered runtime runs
  read `client_audio` as off (same as `shared_server_data`; the chain
  dispatches). First run of the client's sound engine on ARM64 is the Thor test.
- **CI, 2026-11-04 (build 41819619887 at b6bf8dc64):** plugin native check
  PASS. Runtime 41832716509: the game opened one stream through the plugin
  (20.9 M frames, no protocol fault) but every sample was zero, because the CI
  client data has no sound files (reference assets, Atlas and reviewed zone
  supplements: none; "Loading sounds" takes 3 ms). Its creation session then
  failed the save window: logout typed, no save in 120 s (then the usual
  ownership-inspection cleanup symptom). Runtime 41838960420 at 6a8d7a08e
  added a **DirectSound tone probe** to the boot run (`armport/audio/dsound_tone.c`,
  the client's exact audio settings, packaged plugin, CI-only): **PASS, 1 stream,
  71,986 / 71,987 non-zero samples left/right** (1.5 s at 48 kHz). Its creation
  session failed the same way; the new failure-detail notice showed the client's
  last output "Could not find sound Element_Siren_02 … Element_Vehicle_03" and
  its frame rate falling from the 10 FPS cap to 3 and 2 FPS.
- **Cause and fix (patch 0124):** with DirectSound working, `loadSoundScripts`
  (sound_ambient.c) parses Atlas's ambient sound scripts; each script naming a
  sound the data lacks opens `winErrorDialog("Sound Script Errors")`, a modal
  dialog that stops the game's input. With audio off (all earlier runs) the
  loader returns first. The device holds all 6,219 original sounds, but a
  missing or renamed sound must never stop play: 0124 logs the errors
  (`ARMPORT_SOUND_SCRIPT_ERRORS_V1`) and bounds the 1,024-byte error text (a
  script naming many missing sounds overflowed it). Chain restarted at 7f0a59664.
- **CI with 0124 (build 41845880444 at c1b7097e1):** runtime 41868387083
  (default) and 41875359508 (trusted bins) **passed creation and reopen with
  game audio on**. Both: tone probe PASS (71,986 / 71,987 non-zero samples), the
  game opened 2 streams (38.6 M / 38.8 M frames, all silent: no CI sounds) with
  no protocol or teardown faults. The save windows that failed before 0124 now
  pass. The logged `ARMPORT_SOUND_SCRIPT_ERRORS_V1` lines are inside the report
  artifact, which cannot be downloaded here; from fd73bc165 the startup-detail
  notice reports them. Audio costs nothing measurable in CI: Atlas
  request→client world ready, creation/reopen, 1035/350 s and 1020/313 s
  (trusted) against 0.13.52's 1059/352 s and 1032/315 s. Build 41843958974 at
  7f0a59664 had failed its unit tests only (the sparse checkout lacked the
  qualified base DbServer manifest that the external-maps receipt test reads).
  APK 41881139424 (not published), then **published:**
  [coh-atlas-gameplay-v0.13.53](https://github.com/Russianranger/coh-android/releases/tag/coh-atlas-gameplay-v0.13.53)
  (APK run 41881826170 from runtime 41875359508, `COH-Atlas-Gameplay-0.13.53.apk`,
  92,249,277 bytes, code 68, sha256
  `e49b88e0faf003133a708eac8d6fbe1799fe3d01a59f119705a5d84217a02363`).
- **Thor, 2026-11-04 (exports 20261104-193441 and -195518, plus the startup
  export -193423):** the owner reports audio working well, King's Row fixed,
  the second start within target, temperatures mostly under 70 °C (the second
  session reached the low-mid 70s, then fell). Evidence: `ARMPORT_NET_CLOCK_V1`
  16 / 26 lines, King's Row lag 254-357 ms and 19-263 ms, one wrapped bias
  (4294317285) rendered correctly; no `ARMPORT_SOUND_SCRIPT_ERRORS_V1` on the
  device (all sounds present); folder index miss/scan 126.65 s (160,114 files)
  then **hit in 0.257 s**, client start 166.96 s → **40.60 s**; Atlas native
  ready 204.2 s / 149.6 s. King's Row prestart: session 1 rode after 48 s
  (prestarted loading, 134 s), session 2 found it resident (9.3 s to ready,
  return 5.9 s). In-world FPS median 53.2 / 39.2, p10 27.1 / 29.6 (0.13.52:
  36.6 / 43.1). Battery 29-35 °C / 35-38 °C, thermal status 0 throughout.
  **Memory (`rss_kib`, first device figures):** client 2,257 / 2,139 MiB, Atlas
  MapServer 1,814 / 1,782, King's Row 1,875 / 1,877, DbServer 415 / 417,
  wineserver 15; total peak 6,161 / 6,339 MiB with both zones; Android reported
  6,929 / 6,938 MiB available when King's Row started. So each further resident
  zone costs about 1.9 GB.
- **Both sessions report "failed" with the saves correct:** `Committed existing
  character rows changed after reopen: ents` (session 1: trained to level 2,
  bought `805/773`, got 7 stock automatic powers (Walk, Rest, Fitness_Fix,
  the four Fitness), a Day Job temporary
  power `temporary_powers.day_job_powers.day_job_movement_increase_lesser`, and
  XP/influence in the same session) and `: powers` (session 2: that Day Job power
  expired and the stock level-2 auto-set `powersetlevelbought` normalization
  ran). Each change has its own narrow verifier (training, temporary grants,
  normalization, rewards), but no combination is accepted, and expiry is not.
  Not a save failure; fix the comparator before the next APK.

## 0.13.52: King's Row interpolation fix, saved client file list, first-lookup links, opt-in test server (Claude, 2026-11-03)

User, 19:24 CST: "Work on 1 and 2 and 3, stage the update, wait for my results
to add more". 21:57 CST, with the 0.13.51 results: "Look through the reports,
see if there are additional fixes that can be made and integrate that into the
next apk in conjunction with the other updates you worked on". The staging
chain (build 41760267957 at `0395e3c16`, passed, folder-cache index check
included) was stopped before its runtimes and restarted with patch 0123.

- **King's Row NPC jumps** (ArmPort patch 0123, always on). Root cause found in
  `entrecv.c`: `local_time_bias` (U32) maps the client's clock onto the
  server's `abs_time`, and other entities are drawn at `client_abs`,
  `auto_delay` behind the newest update. `doMapXfer` resets the bias to 0; for
  a zone server younger than the client's clock (King's Row, started after
  the client was in Atlas) the correction `local_time_bias += dt * 3000.f` is
  negative. x86 converts that float to U32 modulo 2^32; AArch64 `fcvtzu`
  saturates to 0, so the bias stayed 0, `client_abs` was clamped to the
  newest update and entities jumped at the server's 4 updates per second.
  Atlas started before the client, so its correction was positive (matches
  the report: Atlas smooth on entry and return, King's Row jumpy on both
  trips, never on x86). With 0122 the client can reach its main loop before
  Atlas is ready, which would have exposed Atlas too. Fix:
  `armportWrapFloatToU32` (64-bit signed conversion, then modulo) for the
  bias correction and both `client_abs` computations; `ARMPORT_NET_CLOCK_LOG=1`
  (set by the guest) logs `ARMPORT_NET_CLOCK_V1 ... lag_ms=` every 30 s.
  `armport/tests/net_clock_interpolation.py` simulates Atlas → King's Row →
  Atlas with the extracted code (build step on the AArch64 runner; the
  original must lose the delay there; under `-fsanitize=float-cast-overflow`
  the original reports the -1.68e6 King's Row correction on any host).
  Audit: an IR scan of the ARM64 client and UtilitiesLib found 363 `fptoui`
  sites; the time, network, entity, sound and player ones were read and only
  this clock depends on the wrap (the rest are colours, sizes and UI values).

- **Saved client file list** (ArmPort patch 0122, app option on,
  `COH_CLIENT_FOLDER_INDEX`). `FolderCacheAddFolder("./data")` saves its scan
  to `<root>/armport-folder-cache-index.bin` and rebuilds the same nodes when
  `ARMPORT_FOLDER_CACHE_ID` matches. The identity (`armport_client_package.
  folder_cache_identity`) hashes the per-launch link validation digests (every
  source directory and link-target directory: device, inode, mtime, ctime),
  the link count, the overlay archive and executable, the skip and live lists,
  and the view-building code (`armport_client_package.py`). Installs publish
  new files, so any change moves a directory identity. The client also refuses
  on header, length, checksum or record errors (separators, NUL, long names),
  or when one of 64 sampled files changed size or time. It always scans live the
  overlay's root `bin/` (fresh mtimes every launch) and the writable cache roots
  `geobin` and `server` (`ARMPORT_FOLDER_CACHE_LIVE`; their files can be
  rewritten in place without a directory change), with the full scan's skip
  and exclusion rules. Log: `phase=index result=hit|miss reason=...` and
  `result=written`. `armport/tests/folder_cache_index.py` runs the extracted
  prepared code natively (20 checks; upstream fails) as a build step.
  160k-file fixture: 5.2 MB index, identical tree, 2 listings vs 1,642.
  Independent review (before CI): no serious defect; the CI step's pipe hid a
  failure, the in-place rewrite gap and the view-code identity were fixed.
  Left as is: merged directories carry the previous launch's folder times on a
  hit (nothing found that reads folder times), and the second server archive
  is in the client manifest, so it is hashed every launch.
- **First-lookup links** (`COH_SERVERDATA_FIRST_LOOKUP`, on). `runtime/serverdata`
  is now a directory of folder links (15 shared) plus `bin`, `geobin` and
  `server` linked to `../data/`. The Atlas console requests trees for 14 roots,
  none of these three, so they are looked up one file at a time and each first
  missed in `serverdata/`. Expected: some of the 5-6 s, measured only on the
  device (CI +0.8 s). Writes still land in `data/` through the links.
- **Opt-in test server** (`server_option` APK input, app option "Fast server
  start (test server)", off by default under a new key; the old `trusted-bins`
  key defaulted on). The APK keeps `game-package.tar.gz` byte-identical
  (`build_thor_apk` admits no change to it in this mode) and adds the admitted
  `thor_certified_startup` metrics server (0119 + trusted bins) as
  `game-package-trusted.tar.gz`. `select_game_archive` uses it only with
  `COH_TRUSTED_BINS=1`; the binding then pins that archive and requires the
  Thor variant with the reviewed switch. This server has never run anywhere
  (CI runs `retained_progress`); its first run is the Thor test. The data
  cache identity maps it to its shipping predecessor, so the mirror is reused.
- Chain (one at a time, one head): `armport-build` with `build_server_metrics=true` →
  runtime with the default server (evidence for the file list and links) →
  runtime with `server_run_id`, `trusted_bins=true` (qualifies the server
  package) → APK with `server_metrics`, `server_option`, published when qualified.
- **Published:** [coh-atlas-gameplay-v0.13.52](https://github.com/Russianranger/coh-android/releases/tag/coh-atlas-gameplay-v0.13.52),
  all at `424228d68`: build 41772928339 (interpolation clock notice: patched
  King's Row lag 197 ms; original `lag_ms=0 ... FAIL: no interpolation delay`
  on the AArch64 runner; folder-cache index 20 checks), runtime 41783448453
  (default server; passed; reopen bin writes 0; `phase=index result=written
  bytes=4651426` on creation, `result=hit reason=match seconds=0.127` for
  123,633 files on reopen; `first_lookup_private_folders` bin/geobin/server),
  runtime 41787724875 (`trusted_bins` applied; passed), APK 41791858823
  (`COH-Atlas-Gameplay-0.13.52.apk`, 92,236,989 bytes, code 67, sha256
  `047b0f4115e2c6ebfd51ec41ef40e6ce7c18fdcd17db04cb023086d48824f6a1`). The
  first chain (41760267957, `0395e3c16`) was stopped before its runtimes; a
  chain-script bug (the dispatch helper captured `gh workflow run`'s stdout
  as the run id) stalled the second after its build, and it was resumed from it.

## Thor test of 0.13.51 (user, 2026-11-03; exports 20261104-032856 and -035206)

Two sessions, both passed with proved cleanup; export -032851 is the runtime
setup. User: King's Row NPCs still "porting point to point" on both trips;
device temperature only into the 60s °C (0.13.50: 76 °C); no audio on the
ARM64 client (the x86 game they played before had audio and smooth King's Row).

| | Session 1 | Session 2 |
|---|---|---|
| Guest start → client launched (`startup_elapsed`) | 142 s | 161 s |
| King's Row trip (cold): Python / native ready / transfer | 51 / 238 / 45 s | 51 / 218 / 35 s |
| Return to Atlas (resident) | 8 + 40 s | 5 + 40 s |
| In-world FPS (windows above the 10 FPS cap) | mean 40, 77/111 ≥ 30 | mean 47, 70/72 ≥ 30 |

- **Tick probe:** King's Row completed 117-118 ticks per 4 s window in every
  sample (max gap 64-69 ms, 0-1 gaps over 67 ms), Atlas the same with max
  48 ms. The server was not starving; this led to the client clock (0123).
- **Station cap:** applied and removed twice per session, no error.
- **Priorities and CPUs:** MapServer threads at nice 0 (5 during preparation),
  client 7 of 21 threads at nice 19; CPU clusters 2.0/2.8/3.2 GHz.
- **Audio:** never worked in this app. The launcher passes `-noaudio 1`, yet
  the client still reaches `DirectSoundCreate` in `sndSysInit`, and Wine's ALSA
  driver finds no device in the guest ("Unknown PCM default"; "Couldn't start
  DirectSound, continuing without audio"). Every export since 2026-10-27
  shows the same. A sound path from the guest to Android is needed
  (planned: an ALSA plugin that hands PCM to an AudioTrack in the app); not in
  0.13.52.
- Pre-existing observation note in both sessions (and on 0.13.49/0.13.50):
  `Cache inventory: Linked private cache directory refused`.

## Thor test of 0.13.50 (user, 2026-11-03; exports 20261103-215454 and -220758)

Two sessions, both passed with proved cleanup; export -215435 is the runtime
setup. ARM64 client, fast mode, 60 FPS, shared data and the client skip on.
User report: King's Row reached; device at 76 °C while loading; King's Row NPCs
look laggy while the client is smooth; loading still long.

| | Session 1 (first start) | Session 2 | 0.13.49 session 2 |
|---|---|---|---|
| Tap → Atlas map ready | 762 s | 444 s | 297 s |
| Atlas Python preparation | 537 s (mirror 88, shared tree 282 one-time, beacons 75) | 202 s (mirror 84, beacons 75) | 70 s (checkout 9, beacons 25) |
| Atlas MapServer spawn → ready | 225 s | 242 s | 227 s |
| Client asset installs (incl. client data) | 97 s | 56 s | 98 s |
| Client folder scan | 160,114 files, 106 s | 160,114 files, 114 s | 212,496 files, 138 s |
| King's Row trip (request → in world) | 562 s (cold: Python 244 = mirror 103 + beacons 121; native 280; transfer 35) | not taken | failed |
| Return to Atlas (resident) | 50 s (prep 10, transfer 40) | | |

- **King's Row works:** Python preparation 244 s, inside the 420 s budget (cold
  mirror 103 s on the device, against 360 s+ on 0.13.49). Its cache was sealed
  and returned after owned cleanup.
- **Session 2 regression is a bug of mine:** the Atlas cache was refused with
  `Immutable Atlas child layout changed: .`. When the data root's mtime changes,
  `verify_changed_directories` expects every source top-level folder, but the
  generation omits the 15 shared folders. CI never changed the root mtime, so it
  never ran this path. Cost: cold mirror 84 s and beacon graph 75 s instead of
  checkout 9 s and 25 s. King's Row uses the same validator.
- **Shared tree lookup cost on the device:** Atlas `loading map` 34.1 s and
  King's Row 35.7 s, against 20.8 s on 0.13.49 (CI: +0.8 s). The engine searches
  `serverdata/` first, so every map-geometry open misses there first. Other
  phases are unchanged (story arcs 43-45 s, fx gap 35-36 s). *Correction
  (0.13.52 work): 20.8 s was 0.13.49's warm checkout; its cold copy (export
  -162813) took 29.0 s, and both 0.13.50 sessions were cold copies. The shared
  tree costs about 5-6 s per load, not 13 s.*
- **Client:** the skip saves 24-33 s of scan; the single-pass installs save
  about 42 s. Client preparation still starts only after Atlas's Python preparation.
- **NPC lag:** the King's Row MapServer ticked at 29/s throughout (same as
  Atlas), at 3-25% of one core; client 55-60 FPS there. The stay was about 80 s,
  beginning within a minute of King's Row's server becoming ready (3,768 entity file reads at ready).
  No cause found in the logs; the shipping MapServer does not report tick
  durations.
- **Heat:** the report has only battery temperature (31-35 °C) and Android thermal
  status `none` at Atlas start and ready. During the 9-minute station wait the
  client kept rendering Atlas at 30-60 FPS (dips to 15-20 during King's Row's load).

## Thor test of 0.13.49 (user, 2026-11-03; exports 20261103-162813 and -165322)

Two sessions on 0.13.49, both passed with proved cleanup. **They ran the ARM64
client** (`client_architecture_requested: arm64`, standard graphics, Turnip),
not the x86 client. Fast mode on; King's Row background start and idle priority
off. Export 20261103-162800 is only the post-update runtime setup (153 s).

| | Session 1 (first start after the update) | Session 2 (warm) |
|---|---|---|
| Tap → Atlas map ready | 728 s | 302 s |
| Atlas preparation (Python) | cold mirror 360 s, beacon graph 77 s | cache checkout 9 s, beacon graph 25 s |
| Atlas MapServer "Server ready (took …)" | 204 s | 222 s (.44: 287 s) |
| Client at login screen, from guest start | 850 s | 374 s |
| Client folder scan (212,496 files) | 127 s | 138 s |
| In-world FPS, 60 cap (windows above the 10 FPS inactive cap) | mean 48, median 49, 91% ≥ 30 | mean 45, median 42, 97% ≥ 30 |
| King's Row trip | failed | failed |

- **FPS goal met on the ARM64 client** (.44 ARM64: 25.6 FPS mean). The 60 FPS
  world-entry cap applied (`maxfps=60` windows). The x86 client is still
  unmeasured.
- **King's Row:** both trips failed with "Kings Row Python preparation timed out
  before native startup" at the 420 s Python budget (`python_inputs`). It was a
  cold King's Row mirror both times. Session 1 timed out mid-mirror, so no King's
  Row cache generation was sealed for session 2. Not caused by an unchecked
  option. The background start option has no 420 s cap until a trip is
  requested, so it is the stopgap.
- **Why session 1 was cold:** a generation for this exact identity existed
  (refused `…-6c6678d9…`, prior owner did not prove cleanup). Stranded recovery
  refused with `[Errno 2] … '/proc/26417/status'`: an ancestor exited during
  `foreign_processes`' parent walk. Fix: end the ancestor walk at a vanished
  ancestor (unwalked ancestors still count as foreign, so it stays fail-safe).
- **Mirror cost on the Thor:** cold mirror 360 s against 218-230 s on .44; CI
  shows fast mode does not speed the mirror (99.5 s off, 103.7 s on). The shared
  read-only tree removes it.
- **Prepared caches load on the device** with the shipping MapServer: spawn
  definitions 4 s (CI's retained-progress variant: 110 s).
- **Warm critical path is the client.** Session 2: Atlas ready at 297 s from
  guest start, client login screen at 374 s. The client waits for Atlas's Python
  preparation (client assets start at +70 s), then spends about 117 s on
  per-session asset installs (visual 28 s, animation 10 s, all-zone assets 48 s,
  audio 4 s, client data 8 s), then 190 s to start (138 s folder scan).
- **Wine priorities** (`character_zoning.wine_priorities`, one sample each,
  `RLIMIT_NICE` 40): `CityOfHeroes.exe` 14 threads at nice 0 and **7 at nice 19**;
  MapServer, DbServer and wineserver all at 0. Wine applies the dev-mode IDLE
  class to the client's later threads (likely loaders), not to its main thread.
  FPS is already good; the lead now concerns loading. Only one sample was taken,
  because the zoning tick stops calling it after a failed trip.
- **Cleanup:** complete in both sessions (5 dead leaders with live tasks, all
  signalled). The fallback lineage sampler mostly fails on its own 1 s budget
  ("Wine ownership task inspection timed out", 854 and 561 times), but still
  authenticated 19 and 14 groups.

## Performance rounds (Claude, 2026-11-03)

PR #11 (`x86/perf-round1` → `x86-track`); `x86/perf-round3` is the working
branch and is merged into round 1 for each release. Evidence and numbers:
[PERFORMANCE-PATH.md](armport/PERFORMANCE-PATH.md) and issue #10.

- **Published (use 0.13.49):** pre-release
  [coh-atlas-gameplay-v0.13.49](https://github.com/Russianranger/coh-android/releases/tag/coh-atlas-gameplay-v0.13.49)
  (APK 41647713812, qualifying runtime 41642095387 at `0f13f5741`, sha256
  `9520fb31…`). It is 0.13.48 plus read-only device evidence, and reuses build
  41616229359 (no native patch changed). Earlier:
  [0.13.48](https://github.com/Russianranger/coh-android/releases/tag/coh-atlas-gameplay-v0.13.48)
  (APK 41636249551). Neither has run on a device.
- Fast mode (PRoot seccomp) is on by default from 0.13.48. In CI it cut MapServer
  startup by 26-32% (41588867344 off vs 41584980465 on).
- **Servers in the published APKs:** the shipping MapServer that ran on .44,
  where the prepared server caches installed. Trusted prepared bins
  (`patches/mapserver-trusted-bins/0001`) need the instrumented MapServer, so
  they have no effect there. CI A/B with the instrumented retained-progress
  variant (41610459604 off, 41605600310 on): reopen Atlas 130→94 s.
- **CI's fresh-character re-parse is CI-only.** CI executes the retained-progress
  metrics variant, which has no startup receipt, so `verify_mapserver_compatibility`
  falls through to the monorail check and refuses the prepared caches
  (`Monorail native identity differs`, 41630365042). The MapServer then rewrites
  106 bins, including the archive's `spawndefs`/`storyarc`/`contacts`. A metrics
  APK would embed `thor_certified_startup`, which the startup contract accepts,
  but that variant has never run.
- Background King's Row start, idle priority for a resident MapServer,
  stranded-cache recovery and the 60 FPS world-entry cap; see X86-THOR-TEST.md.
- Shared read-only tree, CI probes (PERFORMANCE-PATH.md): level 1 (`scripts.loc`,
  52,149 files) passed with no side effects, per-start mirror 106 → 74 s
  (41636702283). The wide level (17 folders, 136,019 files) passed with a 28 s
  mirror, but it rebuilt `sequencers.bin` and 21 power/salvage bins on every
  start (sequencer phase 36 → 240 s; 41648097743). Probe the folders one at a time.
- Leads from source reading, with evidence in 0.13.49: the dev-mode client asks
  for `IDLE_PRIORITY_CLASS`, which wineserver turns into about nice +11 when
  `RLIMIT_NICE` allows (the Thor reports 40) (`character_zoning.wine_priorities`);
  the client loads its data folders before choosing the on-demand folder-cache
  mode (full 141 s scan; fix needs a client rebuild); the cleanup defect's
  failing /proc read (`live_lineage_observation.unavailable_by_operation`).
- Next: the Thor test of 0.13.49; per-folder shared-tree probes; a
  client-priority fix if the samples show it; a cache-compatibility path for
  the retained-progress variant so CI creation matches the device; a native
  60 FPS launch cap and the folder-cache order with the next client rebuild; an
  x86 FPS baseline on the Thor.
