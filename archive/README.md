# Archive

Files of two earlier development tracks, kept for reference. Nothing in this folder runs.

## `workflows/`

The 180 GitHub Actions workflow files that stood in `.github/workflows` until 2026-12-25:

| Files | Track |
|---|---|
| 91 `native-*` | The native Android client experiment, frozen on 2026-10-21 |
| 71 `android-*` | The track that built the app one version at a time, up to 0.13.36 |
| 18 others | Reference runtime, schema, persistence and MapServer checks of September and October 2026 |

They were moved because the release chain uses none of them (it uses the `armport-*`
workflows that stayed), and 19 of them could start by themselves on a push to `main`.
GitHub only runs workflow files that are in `.github/workflows`, so here they are inactive.

The scripts and tests that name one of these files as the place a past run came from
were not changed: such a name is a record of that run, not a path to open.

## The tests that open these files

69 tests in the app's suite (`tools/android/interactive`, in 34 files) and two in
`tools/android/atlasgame` open one of these workflow files, to check its content or the
pinned bytes of an old builder's sources. They now read the archived copy, through
`tools/android/interactive/archived.py`.

Those 34 test files stay where they are. Together they hold 613 tests, and 14 of the files
also test modules that the current build uses.

The frozen `native-android` tree is unchanged: 4 of its tests and 42 of its scripts name
these workflows at the old path. Nothing runs them.

## Using one again

Move it back: `git mv archive/workflows/NAME.yml .github/workflows/NAME.yml`. Four of them
call another of these files by its path (`uses: ./.github/workflows/...`), so those go
back together. `armport/tests/test_workflows_on_main.py` then has to be told about it:
it fails while a file with the name of an archived workflow stands in `.github/workflows`.
Most of them need inputs that no longer exist. Workflow artifacts expire after 90 days,
and the releases of every version before 14.0.20 were deleted on 2026-12-25; of the old
versions only the 0.13.36 APK is kept, because every later APK is built on top of it.
