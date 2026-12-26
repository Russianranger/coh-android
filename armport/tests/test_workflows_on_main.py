"""Nothing starts by itself on a push to main.

Until 2026-12-25 `.github/workflows` held 192 files of three development
tracks; 19 of the 180 that belonged to the two earlier tracks could start on a
push to `main` whose commit message lacked "[skip ci]". Those 180 are kept,
inactive, in `archive/workflows` (archive/README.md). These tests keep it so:

- every workflow that can run is one of the `armport-*` files;
- none of them is scheduled, and none has a push or pull-request trigger
  that `main` matches;
- no file name is in both folders, and the archive holds what was moved.
"""
import fnmatch
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]
LIVE = ROOT / '.github' / 'workflows'
ARCHIVE = ROOT / 'archive' / 'workflows'


def triggers(text):
    """{trigger: [branch patterns]} of one workflow, read from its `on:` block as these files write it."""
    lines = text.split('\n')
    start = next(index for index, line in enumerate(lines) if re.fullmatch(r'on:\s*', line))
    found, current, listing = {}, None, False
    for line in lines[start + 1:]:
        if re.match(r'\S', line):
            break
        match = re.fullmatch(r'  ([a-z_]+):\s*', line)
        if match:
            current, listing = match.group(1), False
            found[current] = []
            continue
        inline = re.fullmatch(r'    branches:\s*\[(.*)\]\s*', line)
        if inline and current:
            found[current] += [item.strip().strip('\'"') for item in inline.group(1).split(',') if item.strip()]
            continue
        if current and re.fullmatch(r'    [a-z_-]+:.*', line):
            listing = bool(re.fullmatch(r'    branches:\s*', line))
            continue
        item = re.fullmatch(r'      - (.+?)\s*', line)
        if item and listing:
            found[current].append(item.group(1).strip('\'"'))
    return found


def matches_main(patterns):
    """Whether a list of GitHub branch filters lets `main` through. No list at all means every branch."""
    if not patterns:
        return True
    allowed = False
    for pattern in patterns:
        negative = pattern.startswith('!')
        if fnmatch.fnmatchcase('main', pattern.lstrip('!').replace('**', '*')):
            allowed = not negative
    return allowed


class NothingStartsOnAPushToMain(unittest.TestCase):
    def test_only_the_armport_workflows_can_run(self):
        names = sorted(path.name for path in LIVE.iterdir())
        self.assertTrue(names)
        self.assertEqual([name for name in names if not re.fullmatch(r'armport-[a-z0-9-]+\.yml', name)], [])
        for needed in ('armport-build.yml', 'armport-app-runtime.yml', 'armport-thor-apk.yml', 'armport-external-maps-dbserver.yml',
                       'armport-pinned-inputs.yml', 'armport-zone-beacons.yml', 'armport-reference.yml', 'armport-release-cleanup.yml'):
            self.assertIn(needed, names)

    def test_no_workflow_is_scheduled_or_starts_on_main(self):
        for path in sorted(LIVE.iterdir()):
            found = triggers(path.read_text(encoding='utf-8'))
            with self.subTest(workflow=path.name):
                self.assertIn('workflow_dispatch', found)
                self.assertLessEqual(set(found), {'workflow_dispatch', 'push', 'pull_request'})
                for event in ('push', 'pull_request'):
                    if event in found:
                        self.assertTrue(found[event], '%s without a branch list would start on every branch' % event)
                        self.assertFalse(matches_main(found[event]), found[event])

    def test_the_reader_and_the_matcher_tell_the_cases_apart(self):
        text = ('name: x\non:\n  workflow_dispatch:\n    inputs:\n      mode:\n        type: string\n  push:\n    branches:\n'
                "      - armport/**\n      - '!armport/replay-*'\n    paths:\n      - .github/workflows/x.yml\n"
                '  pull_request:\n    branches: [COH-ArmPort, main]\npermissions:\n  contents: read\n')
        self.assertEqual(triggers(text), {'workflow_dispatch': [], 'push': ['armport/**', '!armport/replay-*'],
                                          'pull_request': ['COH-ArmPort', 'main']})
        self.assertFalse(matches_main(['armport/**', 'COH-ArmPort', 'x86/perf-round3']))
        for patterns in ([], ['main'], ['**'], ['*'], ['m*'], ['x86/**', 'main'], ['!main', 'main']):
            self.assertTrue(matches_main(patterns), patterns)
        self.assertFalse(matches_main(['**', '!main']))
        self.assertEqual(triggers('on:\n  schedule:\n    - cron: "0 0 * * *"\njobs:\n'), {'schedule': []})

    @unittest.skipUnless(ARCHIVE.is_dir(), 'the archive is not in this partial checkout')
    def test_the_archive_holds_what_was_moved_and_nothing_twice(self):
        kept = {path.name for path in ARCHIVE.iterdir()}
        self.assertEqual(len(kept), 180)
        self.assertEqual(kept & {path.name for path in LIVE.iterdir()}, set())
        self.assertEqual([name for name in kept if name.startswith('armport-')], [])
        self.assertEqual(len([name for name in kept if name.startswith('native-')]), 91)
        self.assertEqual(len([name for name in kept if name.startswith('android-')]), 71)
        self.assertTrue((ROOT / 'archive' / 'README.md').is_file())


if __name__ == '__main__':
    unittest.main()
