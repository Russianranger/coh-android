# Odin 3 compatibility handoff

Research of 2026-12-25 and 26, asked for by the owner: "do research in getting this app setup for
compatibility on the Odin 3 which has a snapdragon elite SOC and put that research into a separately
named handoff". Every statement below is marked by where it comes from: *checked here* (read in this
repository or in the published 14.0.21 APK), *source* (a linked page; the copies read are dated
October to December 2026), *observed* (a CI run on the `odin3` branch, named by its number), or
*unknown*.

**Nothing has run on an Odin 3.** On `main` nothing in the app was changed. Since 2026-12-26 the
`odin3` branch carries the first development, asked for by the owner ("Make an Odin 3 branch and start
work into figuring out the graphics and Android 15 hurdles"): the next section says what it holds and
what its runs showed. No release of the app was made from it. A test APK built from it is kept as a
pre-release, which is not the latest release ("The test APK" below).

## The odin3 branch: what was built, and what it showed

### Android 15 (*observed* on an emulator, runs 51960167180 and 51970072918)

The workflow "ArmPort Odin 3 Android 15 check" takes the published 14.0.21 APK, replaces only its
Java (and adds one empty library so that an x86 emulator accepts the package), and runs it on an
Android 15 emulator (API 35, kernel 6.6.50, 4 KB pages) twice: with the published Java as the control
and with the branch's. Android's six-hour limit was set to five seconds by Android's own test switch.
The app's ARM64 programs cannot run there, so the game itself was not started; the long operation was
a real import of two asset pack parts.

| Question | Published 14.0.21 Java | Branch Java |
|---|---|---|
| Installs and opens on Android 15 | yes | yes; its screenshots show the menu full screen, nothing under a system bar |
| Imports the 1.63 GB Base part and verifies it | yes, 68 s | yes, 64 s |
| Does the limit apply while the app is on screen? | no: 68 s against a 5 s limit | no |
| The limit runs out with the app left | Android ended the app 10 s later ("did not stop within its timeout") | the app logged it within a millisecond, left the foreground state, stopped the import in order; no crash |
| What the player then sees | "Previous test interrupted" | "Stopped by Android", with the reason |
| Is a new start accepted once the app is open again? | yes | yes |
| A start the app refuses (Play with no saved profile) | Android ends the app 41 s later ("did not then call Service.startForeground()") | the reason stays on screen, nothing ends (second run) |

So the six-hour rule is real, it did not count time with the app on screen (more than a minute
passed against a limit of five seconds), and the branch's `ClientService.onTimeout` turns Android's
kill into an orderly stop. What was not tried: the screen switched off with the game running.

The last row is a fault that is not new: the app's buttons start its service with a promise to
Android that the service will show its notification, and a start the service refused never did.
The buttons are built to keep such a start from being made (on the emulator's fresh install Play was
greyed out), and the Thor's Android has the same rule. On 2026-12-26 the owner decided these starts
must not end the app. Since commit `4e51214b6` the service settles every start right after handling
it: if none of its own work is running then, it shows the notification for a moment and ends the
start. That covers the refused game starts and the same gap in report export, report recovery and
storage work. An older test that pinned the old behaviour was changed with it.

What else the branch adds to the app (commit `6f074d515`): `onTimeout`; a second request for audio focus
when the app comes to the front (Android 15 refuses it to an app that is not on top); the device's
kernel, page size, cores, GPU model and child-process setting in every report (`device_readings`) and
in the log (`CohDevice`); the 4 KB page refusal; the option below. An audit of the manifest and the
Java against Android 14 and 15 found the rest in order: service type and permission, receivers,
pending intents, the window.

### Graphics (*observed* in CI, runs 51907329037 and 51962072138; nothing on a real GPU)

- **A second driver package**, `tools/android/gpu-runtime/a8xx/`: stock Mesa 26.3.3 Turnip over KGSL,
  built from the pinned source archive (91,813,132 bytes, SHA-256 `36d5dd6f…df025`) in the first
  package's pinned build image, by the workflow "ArmPort Odin 3 GPU package". The package is
  3,169,392 bytes and passes the checks the first one passes (the guest's base libraries are enough
  for it). Mesa 26.3.3's device table covers both chip numbers an Adreno 830 can report over KGSL,
  `0x44050001` and `0x44050000`, and the built driver contains those entries.
- **A second probe** (`coh-vulkan-gpu-probe-v2.c`): it reads the chip from KGSL first, and on failure
  says at which step it stopped and what the driver answered, so one report from the device is enough
  to know where to look.
- **The guest** reads the KGSL chip number at every launch and writes it into the report even when the
  renderer is Software. It picks the package by that number: the Thor's chips keep the first package
  and the same code path as before; a chip of the 830 gets the second one; any other chip gets a
  plain message and Software.
- **Without a GPU** (Mesa's own no-op stand-in for the kernel driver, which executes no drawing): the
  new Turnip came up as "Adreno (TM) 830v1" with the Vulkan identity the probe expects, went through
  device creation and a submission, and the guest's own OpenGL layer (Zink of Mesa 22.3.6) on top of
  it gave an OpenGL 4.6 compatibility context with all nine extensions the game requires. The same
  check with the Thor's Adreno 740 identity gave the same. This says the pieces fit; it says nothing
  about pictures or speed.
- **An option**, "Adreno 8xx only (experimental): render without tile memory", off by default, for
  the picture faults other people report on this chip. It has no effect on the Thor.

**In an APK:** the package is stored for good as a file of the `pipeline-inputs-v1` release
(`coh-gpu-a8xx-package-51962072138.tar.000`, 3,184,640 bytes, run 51969391078), and the APK build
carries it when asked (`gpu_a8xx_run_id`): the archive is staged beside the donor's files and listed
where the game's start-up looks for it; a build that does not ask for it is unchanged. Until a real
Adreno 830 has run it, whether stock Mesa is enough stays *unknown*.

One rule to know: the APK build accepts the stored package only while the recipe files it was built
from are the ones in the checkout (`tools/android/gpu-runtime/a8xx/`, `base-abi.json`,
`android/runtime-lock.json`). Changing any of them means building the package again and storing the
new one.

### The test APK (*observed* in CI, runs 51984926737, 51995801756 and 51999893078; run on no device)

On 2026-12-26 the owner agreed to one build chain on this branch without publishing, so that a test
APK is ready for the device, and then to a permanent copy of that APK as a file in a GitHub
pre-release that is not marked "latest".

- **What it is.** The whole app built from this branch at commit `f7c6ffc3b`: everything of the
  published 14.0.21, plus the Android 15 changes, the readings in every report, the second driver
  package with its probe, and the option. It carries the published name and version,
  `COH-Atlas-Gameplay-14.0.21.apk`, 14.0.21 (136), and the same signing certificate; the stored
  copy has a file name of its own, `COH-Atlas-Gameplay-14.0.21-odin3-test.apk`. It is
  97,739,517 bytes, SHA-256 `14cfcdb9e1a566561af2e62284d4f5a0bfb570637eb8143a0546334f4355bf7a`:
  3,178,583 bytes more than the published APK, of which the driver archive is 3,169,392.
- **Where it is.** On the repository's Releases page, the entry "Odin 3 test APK, 2026-12-26",
  marked "Pre-release":
  [`odin3-test-apk-2026-12-26`](https://github.com/Russianranger/coh-android/releases/tag/odin3-test-apk-2026-12-26).
  Its files are `COH-Atlas-Gameplay-14.0.21-odin3-test.apk`, that file's checksum and the APK's
  build report. It does not expire and needs no sign-in. The app's release for the Thor stays the
  one marked "Latest", and the "latest release" link still leads to it. (The same APK is also
  among the files of CI run 51999893078, under the published name and until 2027-01-25.)
- **How it was stored.** The workflow "ArmPort Odin 3 test APK pre-release"
  (`armport-odin3-test-release.yml`) took the APK from run 51999893078, checked it against the
  recorded SHA-256, its build report and the run's commit, and made the pre-release at the commit
  the APK was built from: a dry run first (52046115311), then run 52046184528. Its last step
  requires that GitHub shows a pre-release with exactly the planned files and that the latest
  release has not moved; it is still `coh-atlas-gameplay-v14.0.21`. A later test APK is stored
  the same way, under a tag with its own date.
- **How to tell it from the published one.** By its file name, by the size and checksum above, and
  by its reports: a report exported from it has `device_readings`, which no published build writes.
- **What CI checked.** The chain's three stages passed at that one commit: the build (89 minutes,
  every job), the runtime stage (the guest boots and runs its interactive checks, 34 minutes) and
  the APK stage. The APK stage's log shows the stored driver package fetched with the pinned
  checksum, the builder's verification of it passing, `assets/runtime/hardware-renderer-a8xx.zip`
  among the files added, and the release job skipped.
- **What was checked in the stored file** (*checked here*, 2026-12-27, on the copy downloaded from
  the pre-release). It has the size and SHA-256 of the APK CI built. Its build report records the
  driver package (Mesa 26.3.3, both chip numbers of the Adreno 830, built by run 51962072138, marked
  as never run on hardware), and the archive inside the APK is that package byte for byte
  (SHA-256 `f075cd8a…fbf4f`). The app's own manifest names commit `f7c6ffc3b`, and all 54 Python
  files of the guest equal that commit's. Against the published 14.0.21 APK, by size and CRC: one
  file added (the new driver archive), none removed, twelve changed. The twelve are the three
  signature files, the app's Java, the guest's file that chooses the GPU package, two manifests,
  and five files every build chain makes anew (the client package, the server package and its
  binding, PRoot's build receipt and source archive). The Thor's driver package and the PRoot
  programs are unchanged.
- **On the Odin 3.** One install covers the first readings below: run Setup and Play once with
  "Software" and export a report (kernel, page size, chip and GPU model are in it). Then choose the
  "GPU test" renderer: on an Adreno 830 the guest takes the second package, and if the check fails
  the report says at which step and what the driver answered.
- **On the Thor.** It would install over the published 14.0.21 and keep its data (same certificate,
  same version code). The Thor's chips keep the first package and the code path they had, but
  nothing of this build has run on any device: the published APK stays the one for the Thor until
  this one is tried there on purpose.

## The short version

1. **One thing blocks the Odin 3: graphics.** The app's hardware renderer accepts exactly one GPU, the
   Thor's Adreno 740. On any other chip the "GPU test" renderer fails its first check and the game
   starts with the software renderer, which the app holds to 10 frames a second: a fallback for
   diagnosis, not a way to play.
2. **The driver the app ships is too old for the Odin 3's Adreno 830.** It is Mesa 26.0.0, and the
   author of the community's Adreno 8xx patches says upstream 26.0 does not support the 830. The
   830's base support over Android's KGSL interface was in Mesa's main branch by the end of April
   2026 (the 26.2 line). The builds people run on such devices in December 2026 still add a patch
   stack and are marked experimental; at least one is tested on an Odin 3, and new ones appear
   several times a week.
3. **Nothing else in the app is tied to the Thor.** No model check, generic controller input, sensors
   read by type, memory measured live, the second screen optional. The app already targets Android 15.
4. **Unproven but expected to work:** PRoot, PostgreSQL, Wine and FEX on the Odin 3's Android 15,
   kernel 6.6 and Oryon cores. Installing 14.0.21 as it is would prove or disprove all of that in one
   session, with the game in the software renderer.
5. **Memory:** the Odin 3 is sold with 8, 12, 16 or 24 GB. The Thor this was built on has 16 GB, and
   with the game running its memory use has peaked at 9.7 GB (owner, 2026-12-20). The 8 GB model is
   too small; 16 GB or more is the safe choice.

## The two devices

| | AYN Thor (the device so far) | AYN Odin 3 |
|---|---|---|
| Chip | Snapdragon 8 Gen 2 | Snapdragon 8 Elite, sold as "Dragonwing Q8" (the same chip without a modem) |
| Processor cores | 1 + 4 + 3 Arm Cortex cores | 2 Oryon at 4.32 GHz + 6 Oryon at 3.53 GHz, no small cores |
| GPU | Adreno 740 | Adreno 830, the first of the Adreno 8xx family |
| Screens | 6" 1920×1080 120 Hz and a second 3.92" screen | one 6" 1920×1080 120 Hz AMOLED |
| Memory | 8, 12 or 16 GB (the owner's: 16 GB) | 8, 12, 16 or 24 GB |
| Android | 13 (the app's reports say SDK 33) | 15 from AYN; LineageOS 24 (Android 17) is listed for it |
| Kernel | not recorded by the app | 6.6 |
| Memory page size | not recorded by the app | 4 KB on the Odin 3 Portal's kernel (`6.6.87-android15-8-…-4k`); the Odin 3 itself *unknown* |
| Cooling | fan | fan; reviewers switch on AYN's "High Performance" mode for sustained load |

Sources: [AYN's product page](https://www.ayntec.com/products/ayn-odin-3),
[LineageOS wiki, odin3](https://wiki.lineageos.org/devices/odin3/),
[Android Authority on the full specs](https://www.androidauthority.com/ayn-odin-3-specs-3594117/),
[Odin 3 Portal tools, tested firmware](https://github.com/The412Banner/Odin3Portal-Tools),
[Thor specs](https://retrododo.com/ayn-thor-pricing-specs-release-date-colours-officially-announced/).
The Thor's memory and Android level are *checked here* in its report of 2026-12-25
(`system_memory.total_bytes` 15,996,096,512; `android_sdk` 33).

## How the game reaches the screen today (*checked here*)

The client is an ARM64 Windows program run by Wine. Its OpenGL calls go to Zink (OpenGL on Vulkan) from
the guest's Debian Mesa 22.3.6, and Zink talks to a private Turnip Vulkan driver that the app carries
itself and that drives the GPU through the kernel's KGSL interface (`/dev/kgsl-3d0`).

- The driver package is `assets/runtime/hardware-renderer.zip` in the APK: `libvulkan_freedreno.so`
  built from stock Mesa 26.0.0 (`tools/android/gpu-runtime/lock.json`, `build.py`), a native Vulkan
  probe and a Windows probe. It is taken unchanged from the 0.13.36 donor APK (published 2026-10-13); the
  workflow that built it is now `archive/workflows/android-client-gpu-profile.yml`.
- The Options tab offers "Software (current)" and "GPU test" (`ClientActivity.java`). "GPU test" runs
  the native Vulkan probe before every launch. The Windows probe runs too, unless the option
  "Remember a passed GPU check" (14.0.18) finds a pass from the launch before with nothing it depends
  on changed (`take_remembered_pass()`). When a check fails the game starts with Software and the
  reason is recorded. In the world, Software is held to 10 frames a second and the GPU renderer to
  30, 40 or 60 by option (`armport_interactive.py`, `COH_FRAME_CAP`).
- **The gate.** Three places accept the Adreno 740 only:
  - `android/native/coh-vulkan-gpu-probe.c`, `a740_chip()`: chip ids `0x43050a01`, `0x43050b00` or
    `0x070400xx`. Any other chip fails at stage `kgsl`, **before its id is written down**, so a report
    from an Odin 3 would not even say which chip it saw.
  - `android/guest/client_gpu_profile.py`, `validate_vulkan_probe()`: the same ids, and the driver
    version must be exactly Mesa 26.0.0.
  - `validate_manifest()` in the same file: the package must say `gpu: Adreno740`, `mesa_version: 26.0.0`
    and carry the pinned source hash.
- The Windows probe asks only for what the game needs from OpenGL (a Zink renderer that is not a
  software one, compressed textures, ARB programs, framebuffers, a presented picture). Nothing in it
  names a chip.
- Finished frames leave the GPU through Mesa's software window path (`MESA_VK_WSI_DEBUG=sw`) into the
  guest's own X server (Xtigervnc), and the app draws that display with its built-in RFB client
  (`InteractiveRfbClient.java`, `ClientSurface.java`). The game renders at 1280×720. None of this
  depends on the device.

## The Adreno 830 and Turnip: what is known

- **The shipped driver** (*checked here*, by reading the binary inside the 14.0.21 APK): it contains
  the device name `FD830` and, once, the 64-bit value `0x44050000`; the value `0x44050001` is nowhere
  in it. So this Mesa knows an Adreno 830 by one of its two ids. That says nothing yet about whether
  it can drive one.
- **Chip ids** (*source*): the Linux kernel's own support for the Adreno 830, posted in August 2026,
  identifies it as `0x44050001`; Mesa's current table lists `0xffff44050000` and, for KGSL,
  `0x44050001`; a community driver notes that some devices report the revision 0 id `0x44050000`
  over KGSL. Which one the Odin 3 reports is *unknown* until it is read on the device.
  ([kernel series](https://ratatoskr.run/dri-devel/2026/08/17387303/t),
  [Mesa's table as quoted in a bug report](https://github.com/yzddmr6/xiaomipad-8pro-mainline/issues/5),
  [Turnip Lemon-Ade](https://github.com/Ghael-V/Turnip-Lemon-Ade))
- **Mesa 26.0, the version the app ships** (*source*): the first Adreno 8xx code landed there in
  December 2025 for the OpenGL driver, and the Vulkan driver followed on 20 January 2026, in time for
  the release. Both were written for the Adreno 840 (Snapdragon 8 Elite Gen 5) and the X2-85 (X2
  Elite laptops), not for the 830
  ([Phoronix, December](https://www.phoronix.com/news/Freedreno-Lands-Adreno-Gen-8),
  [Phoronix, January](https://www.phoronix.com/news/Mesa-26.0-Adreno-Gen-8-Graphics)). The developer
  whose patches the Android community uses built upstream Mesa 26.0 for tests on the 840 and wrote
  that the 830, 829, 825 and 810 are not supported by it
  ([his release note](https://newreleases.io/project/github/whitebelyash/AdrenoToolsDrivers/release/mesa26_v1)).
  Turnip for the 830 over KGSL came from his own patch tree, which carried a configuration for the
  830 on a Mesa 26.1 development base in March 2026
  ([whitebelyash/mesa-tu8](https://github.com/whitebelyash/mesa-tu8/releases)). So the shipped 26.0.0
  driver should be taken as unable to drive the Odin 3.
- **Later Mesa** (*source*): by the end of April 2026 Mesa's main branch (the 26.2 line) held the
  830's base entries, its register tables and the KGSL support for the newer compressed-buffer
  formats (UBWC 5 and 6), with no patch needed
  ([Banners-Turnip notes of 2026-04-30](https://newreleases.io/project/github/The412Banner/Banners-Turnip/release/v26.2.0-20260430-r3)).
  On a mainline Linux kernel, stock Mesa 26.2.4 runs an Adreno 830 with Zink on top
  (`zink Vulkan 1.4(Adreno (TM) 830 (MESA_TURNIP))`,
  [a bug report from ROCKNIX](https://github.com/absol89/DramaticShapeVoxelMod/issues/64)); that is
  the kernel's DRM interface, not Android's KGSL.
- **On Android (KGSL), December 2026** (*source*): the builds people use are Mesa main (27.0 in
  development) plus a patch stack, published as a separate driver for the Adreno 8xx that is marked
  experimental, next to the standard one for older chips
  ([Banners-Turnip](https://github.com/The412Banner/Banners-Turnip),
  [releases](https://github.com/The412Banner/Banners-Turnip/releases)). The stack is the patch
  author's `turnip/gen8` branch reduced to what Mesa does not have yet: 13 commits in September, most
  of them for the 810, 825 and 829, plus a property that forces rendering without tile memory. Every
  driver there is built for KGSL, and each also comes as a "Linux" file for a Linux runtime on
  Android, which is close to what this app builds for itself. Known rough edges: the notes advise
  `TU_DEBUG=sysmem` when an 830 shows picture faults
  ([notes of 2026-12-22](https://newreleases.io/project/github/The412Banner/Banners-Turnip/release/v27.0.0-20261222-r2),
  [the patch author's notes](https://github.com/whitebelyash/AdrenoToolsDrivers/releases)); a fix for
  the 8xx cache sizes (Mesa merge request 46551) entered Mesa's main branch only on 2026-11-20, so
  whether a 26.3 point release has it must be checked when a version is pinned; and the automated
  builds say of themselves that they are checked by CI, not tested on a device.
- **Zink over Turnip on an 830 inside Termux** (*source*): reported working for a desktop on a Galaxy
  S25 ([linux-android](https://github.com/azaj01/linux-android)); another S25 report shows corrupted
  or frozen pictures in the Vulkan window path with a Mesa 26.3 development build
  ([termux-packages fork, issue 24](https://github.com/lfdevs/termux-packages/issues/24), open and
  unanswered in early October). This app does not use that window path (it presents in software), so
  the report may not apply, but it shows the state of things.
- **What reviewers say** (*source*): in mid-2026 emulators that depend on Turnip worked unreliably
  on the 8 Elite, and 8 Gen 2 and 8 Gen 3 devices were preferred for that work
  ([XDA](https://www.xda-developers.com/tried-playing-pc-games-only-thing-worked-was-community-rebuild-controversial-app/));
  by December, community Turnip builds for the Adreno 8xx exist and at least one is tested on an
  Odin 3 ([heldgames guide](https://heldgames.com/guides/turnip-drivers-guide)).

## Ways to get the GPU working, compared

| Route | What it is | For | Against |
|---|---|---|---|
| A1. Stock Mesa, newer release | Build Turnip from an upstream release that knows the 830 (26.2 or later; 26.3.1 is the current stable) with the app's own recipe | Same design as today; sources pinned as before | Whether stock Mesa is enough over KGSL on an 830 is *unknown*; the community still patches it |
| A2. Mesa main plus the community Adreno 8xx patches | The driver people actually run on the Odin 3 | Most tested on this very device | A moving, "experimental" patch stack; each pin needs a device test |
| B. Qualcomm's own driver through a wrapper | Zink on the system Vulkan driver; in Termux this works on an 830 ([wrapper package](https://github.com/lfdevs/termux-packages/pull/1)) | No dependence on Turnip | The guest is glibc under PRoot and the system driver is an Android library, so it needs a process bridge like Winlator's Vortek ([how Vortek works](https://dev.to/possiblyquestionable/vortek-internals-part-1-command-buffers-3n7h)): a new component of real size |
| C. Software renderer | What an Odin 3 gets today | Works with no change | Not playable |

Recommended: A, starting with A1 and falling back to A2, and **keep the Thor's proven 26.0.0 driver for
the Thor**. Add a second driver package for the Adreno 8xx and choose by the chip id the kernel reports.
That costs about 3 MB in the APK and cannot make the Thor worse.

What route A touches (*checked here*):

- `tools/android/gpu-runtime/lock.json` and `build.py`: a second Mesa pin (and, for A2, the patches);
  a workflow to run the build (the old one is in the archive; an `armport-` one is the cleaner way).
- `android/native/coh-vulkan-gpu-probe.c`: accept the 830's ids for the new driver, check the new
  driver version, and **record the chip id and the Vulkan device even when the chip is refused**.
- `android/guest/client_gpu_profile.py`: `validate_manifest()` and `validate_vulkan_probe()` for a
  second package; the environment it builds (room for `TU_DEBUG=sysmem`).
- `ClientRuntime.java` (the package's pin), `armport/app/build_thor_apk.py` (a new APK member), tests.
- Device-neutral wording where the app says "Thor" to the player. The builder's file names are cosmetic.

## Processor and emulation: Oryon instead of Cortex

- **Servers** (*checked here*): the x86 DbServer and MapServer run in Wine's WoW64 mode with FEX at a
  commit of October 2025 (`android/runtime-lock.json`, "fex2510"). Nothing needs 32-bit Arm support.
- **FEX and Oryon** (*source*): FEX's release notes name one Oryon defect, a hardware random-number
  source that does not return real values. FEX 2605 turned that feature off on the Snapdragon X2
  Elite as it already had on the X1 Elite, 2610 added a software fallback that is off by default, and
  2612 switches to it by itself on X2 Elite hardware for one of the two x86 instructions concerned;
  2612 also adds to FEX's WoW64 support ([FEX releases](https://github.com/FEX-Emu/FEX/releases)).
  The notes name the laptop chips, not the 8 Elite, and the app's FEX is older than all three. The game's servers are unlikely to use that instruction;
  still, a newer FEX is the safe base for an Oryon device, and it would be a runtime change that the
  Thor has to pass as well.
- **Page size** (*source*, *checked here*): FEX runs only on a kernel with 4 KB pages
  ([Fedora's FEX page](https://www.fedoraproject.org/wiki/Changes/FEX)), and Wine has crashed on 16 KB
  kernels. The Odin 3 Portal's kernel is a 4 KB build; expect the same on the Odin 3 and confirm it.
  The four programs inside the APK are already aligned for 16 KB (read from the 14.0.21 APK), so
  Android 16's alignment warning does not apply to the APK itself.
- **A trap worth knowing** (*source*): a project of the same kind (an offline World of Warcraft realm
  on Android) found that Oryon cores honour floating-point trap bits that most Arm cores ignore; its
  x86 emulator left such a bit set and the Turnip driver then died inside ordinary arithmetic
  ([pocket-realm, pull request 11](https://github.com/puzzled-pancake/pocket-realm/pull/11), on the
  newer 8 Elite Gen 5). Here the client is native ARM64 with no emulator in its process, and the
  game's own calls keep floating-point exceptions masked (`fpmacros.h`, *checked here*), so the same
  failure is not expected. If the client ever dies with a floating-point exception only on the Odin 3,
  this is the first thing to look at.
- **Speed**: the Oryon cores are far faster than the Thor's, which helps exactly where the Thor is
  slow (the emulated servers' start, zoning). No number exists until it is measured.
- FEX's authors do not support Android as a platform ([FAQ](https://wiki.fex-emu.com/index.php/FAQ));
  the app's arrangement (FEX inside Wine inside a glibc guest) is its own, on the Thor as on any device.

## Android 15 instead of Android 13

- **Target level** (*checked here*): the app already declares `targetSdkVersion 35`. On the Thor's
  Android 13 the Android 15 rules do not apply; on the Odin 3 they do for the first time.
- **Six-hour limit** (*source*): on Android 15 a `dataSync` foreground service of an app that targets
  35 may run six hours in 24 while the app is in the background; then the system calls
  `Service.onTimeout()` and ends the app if the service does not stop within seconds. Bringing the app
  to the front resets the clock ([Android documentation](https://developer.android.com/develop/background-work/services/fgs/timeout)).
  `ClientService` is a `dataSync` service and on `main` has no `onTimeout` (*checked here*). Normal
  play is in the foreground; a game left running behind another app for six hours would be killed
  without a save. *Observed* on the `odin3` branch (run 51960167180): all of this is so, and the
  branch's `onTimeout` stops in order instead.
- **Child processes** (*source*): since Android 12 the system may kill an app's child processes beyond
  32 system-wide or under heavy processor use; Android 14 and later have a switch for it, Developer
  options > "Disable child process restrictions"
  ([explanation](https://github.com/agnostic-apollo/Android-Docs/blob/master/en/docs/apps/processes/phantom-cached-and-empty-processes.md),
  [the switch](https://ivonblog.com/en-us/posts/fix-termux-signal9-error/)). The repository has never
  met this on the Thor (no mention anywhere, *checked here*). If programs die with signal 9 on the
  Odin 3, this switch is the first thing to try.
- **PRoot on Android 15** (*source*): it works on most Android 15 devices; one maker's Android 15
  broke Termux and PRoot apps in 2024 until a firmware fix
  ([report](https://techissuestoday.com/android-15-update-kills-termux-on-oneplus-and-oppo-phones)).
  The Odin 3 is sold for emulation, and apps that run Windows programs the same general way are in
  common use on it, but this app's own PRoot build has not run there: *unknown* until the first
  install.

## What changes for the player

- **No second screen.** The companion panel needs another display and reports itself unavailable on a
  single-screen device (`CpCompanion.secondDisplay()`, *checked here*). With a monitor on the USB-C
  port it would appear there.
- **Same picture and controls.** Same size, resolution and refresh rate as the Thor's main screen; the
  controller is read as a standard Android gamepad.
- **Reports** (*checked here*, in the Thor's export of 2026-12-25). They record the maker and model,
  the Android level, total memory, and the GPU's id and renderer when the GPU is accepted
  (`kgsl_chip_id` 1124403713, `zink (Turnip Adreno (TM) 740)`, OpenGL 4.3 on Mesa 22.3.6). They do not
  record the kernel, the page size or the chip's name, and a refused GPU leaves no id. The `odin3`
  branch adds all of these.

## First readings on an Odin 3

Each of these settles one unknown above. The first five need only the current APK and one exported
report plus a terminal app or `adb shell`.

1. Does Setup finish and does Play reach the game with "Software"? (PRoot, PostgreSQL, Wine, FEX.)
2. `uname -r` and `getconf PAGESIZE` (kernel, 4096 expected).
3. `cat /sys/class/kgsl/kgsl-3d0/gpu_model`. The chip id itself (which of `0x44050000` and
   `0x44050001`) needs step 1's build or a Vulkan information tool.
4. Total memory, and Android's exit records in the export after a session (low-memory or child kills).
5. Start-up and zoning times against the Thor's, and the temperature list in the report (is it
   readable on this firmware?).
6. With a diagnostic build: what the stock 26.0.0 driver answers when the gate is opened, then the
   same with a newer Mesa.

With the branch's test APK, readings 2 and 3 are in every exported report (`device_readings`, and the
chip id the guest read), and reading 6 is its "GPU test" renderer: stock Mesa 26.3.3 for an Adreno
830, with the probe's own account of where a failure happened.

## Proposed order of work

| Step | What | Needs | Proves |
|---|---|---|---|
| 0 | Install 14.0.21 as it is; export one report | The device | Everything except graphics, at no cost |
| 1 | A small release: the report records kernel, page size, chip and GPU id; the probe writes down a refused chip; `onTimeout` saves and stops | One build chain | Readings from now on; the six-hour case closed |
| 2 | A second driver package for the Adreno 8xx, built in CI from pinned sources, chosen by chip id; the gate opened for the 830 | A new build job, one chain, the device | Whether the native Vulkan probe and the Zink probe pass on the 830 |
| 3 | The game on the GPU: picture faults, hangs, frame rate at 40 and 60 FPS, heat in "High Performance" mode, memory | Device sessions | Whether it is playable; `TU_DEBUG=sysmem` and a newer Mesa pin are the first two knobs |
| 4 | If step 2 or 3 fails on stock Mesa: the community patch stack (A2), then the wrapper (B) | More chains | A fallback |
| 5 | FEX update for Oryon, if step 0 or 3 shows an emulation fault | A runtime build, both devices | No regression on the Thor |

Steps 0 and 1 are small and safe. Step 2 is the real work, and its outcome depends on a driver that
other people are still fixing every week.

**Where this stands on the `odin3` branch:** step 1 is written and checked on an emulator, not
released. Step 2 is built, checked as far as CI can without the GPU, and is in the test APK ("The
test APK" above); only the device can finish the step. Steps 0 and 3 to 5 wait for the device, and
the test APK can take the place of step 0's install.

## What this research could not settle

- The Odin 3's own chip id, page size and behaviour toward child processes: no reading from a device
  has been taken.
- Whether stock Mesa is enough for an 830 over KGSL, and from which release.
- Whether the guest's old Zink (22.3.6) draws correctly with the newer driver on this GPU. It starts
  and finds every feature the game requires (*observed* without a GPU, run 51962072138).
- Whether the Oryon random-number defect and the floating-point trap behaviour apply to the 8 Elite.
- Any performance figure for this game on this chip.

The Odin 3 Portal (7 inch, the same Dragonwing Q8 chip and Adreno 830, Android 15, sold with 12 or
16 GB) should need exactly the same work
([its specifications](https://www.pcguide.com/news/ayn-odin-3-portal-specs-colors-price-and-launch-date-revealed-alongside-gameplay-demo/)).
