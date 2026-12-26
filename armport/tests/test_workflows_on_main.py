"""The archived workflows stay archived, and the release chain does not start by itself.

Until 2026-12-25 `.github/workflows` held 192 files of three development
tracks; 19 of the 180 that belonged to the two earlier tracks could start on a
push to `main` whose commit message lacked "[skip ci]". Those 180 are kept,
inactive, in `archive/workflows` (archive/README.md). These tests keep it so:

- no file with the name of an archived workflow stands in `.github/workflows`;
- none of the `armport-*` workflows, which build the releases, is scheduled or
  has a push or pull-request trigger that `main` matches;
- the archive holds what was moved, and no name is in both folders.

A workflow of another line of work (the `steamos` branch has one) is neither
an archived name nor an `armport-*` file: these tests say nothing about it.
"""
import fnmatch
from pathlib import Path
import re
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
LIVE = ROOT / '.github' / 'workflows'
ARCHIVE = ROOT / 'archive' / 'workflows'

# The 18 archived workflows whose names do not start with native- or android-.
ARCHIVED_OTHERS = frozenset((
    'character-persistence.yml', 'character-session.yml', 'client-performance-report.yml', 'discover-i25.yml',
    'generated-schema-postgresql.yml', 'import-content.yml', 'import-source.yml', 'map-startup-prerequisites.yml',
    'mapserver-network-ack.yml', 'mapserver-rollback-ci.yml', 'mapserver-rollback-corrected-ci.yml',
    'mapserver-startup-ci.yml', 'network-ack-postgresql.yml', 'postgresql.yml', 'reference-runtime.yml',
    'reference-templates.yml', 'resume-client.yml', 'schema-generation.yml'))
CHAIN = ('armport-build.yml', 'armport-app-runtime.yml', 'armport-thor-apk.yml', 'armport-external-maps-dbserver.yml',
         'armport-pinned-inputs.yml', 'armport-zone-beacons.yml', 'armport-reference.yml', 'armport-release-cleanup.yml')


def archived_name(name):
    """Whether a file name is that of a workflow of the two earlier tracks."""
    return name.startswith(('native-', 'android-')) or name in ARCHIVED_OTHERS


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


def problems(folder):
    """What is wrong in one folder of live workflows, as a list of sentences; empty when nothing is."""
    found = []
    for path in sorted(Path(folder).iterdir()):
        if archived_name(path.name):
            found.append('%s is an archived workflow' % path.name)
            continue
        if not re.fullmatch(r'armport-[a-z0-9-]+\.yml', path.name):
            continue
        seen = triggers(path.read_text(encoding='utf-8'))
        if 'workflow_dispatch' not in seen:
            found.append('%s cannot be started by hand' % path.name)
        for event in sorted(set(seen) - {'workflow_dispatch', 'push', 'pull_request'}):
            found.append('%s starts on %s' % (path.name, event))
        for event in ('push', 'pull_request'):
            if event in seen and matches_main(seen[event]):
                found.append('%s starts on a %s to main' % (path.name, event))
    return found


class TheLiveWorkflows(unittest.TestCase):
    def test_no_archived_workflow_is_live_and_the_chain_does_not_start_on_main(self):
        names = sorted(path.name for path in LIVE.iterdir())
        for needed in CHAIN:
            self.assertIn(needed, names)
        self.assertEqual(problems(LIVE), [])

    def test_each_kind_of_problem_is_found_and_another_line_of_work_is_left_alone(self):
        hand = 'name: x\non:\n  workflow_dispatch:\njobs:\n'
        cases = {
            'armport-a.yml': (hand, []),
            'armport-b.yml': ('on:\n  workflow_dispatch:\n  push:\n    branches: [main]\njobs:\n', ['armport-b.yml starts on a push to main']),
            'armport-c.yml': ('on:\n  workflow_dispatch:\n  push:\n    paths:\n      - armport/**\njobs:\n', ['armport-c.yml starts on a push to main']),
            'armport-d.yml': ('on:\n  workflow_dispatch:\n  schedule:\n    - cron: "0 0 * * *"\njobs:\n', ['armport-d.yml starts on schedule']),
            'armport-e.yml': ('on:\n  workflow_dispatch:\n  pull_request:\n    branches:\n      - x86/**\n      - main\njobs:\n',
                              ['armport-e.yml starts on a pull_request to main']),
            'armport-f.yml': ('on:\n  push:\n    branches: [x86/perf-round3]\njobs:\n', ['armport-f.yml cannot be started by hand']),
            'armport-g.yml': ('on:\n  workflow_dispatch:\n  push:\n    branches: [x86/perf-round3, armport/**]\njobs:\n', []),
            'android-game.yml': (hand, ['android-game.yml is an archived workflow']),
            'native-qualification.yml': (hand, ['native-qualification.yml is an archived workflow']),
            'postgresql.yml': (hand, ['postgresql.yml is an archived workflow']),
            # Another line of work: its own name, its own triggers, even one that main matches.
            'steamos-client.yml': ('on:\n  push:\n    branches: [steamos]\n    paths:\n      - steamos/**\n  workflow_dispatch:\njobs:\n', []),
            'other-nightly.yml': ('on:\n  schedule:\n    - cron: "0 0 * * *"\n  push:\njobs:\n', []),
        }
        for name, (text, expected) in cases.items():
            with self.subTest(workflow=name), tempfile.TemporaryDirectory() as folder:
                Path(folder, name).write_text(text, encoding='utf-8')
                self.assertEqual(problems(folder), expected)
        with tempfile.TemporaryDirectory() as folder:
            for name, (text, expected) in cases.items():
                Path(folder, name).write_text(text, encoding='utf-8')
            self.assertEqual(sorted(problems(folder)), sorted(line for text, expected in cases.values() for line in expected))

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
        for name in ('native-a.yml', 'android-b.yml', 'schema-generation.yml'):
            self.assertTrue(archived_name(name))
        for name in ('armport-build.yml', 'steamos-client.yml', 'my-android-thing.yml', 'schema.yml'):
            self.assertFalse(archived_name(name))

    @unittest.skipUnless(ARCHIVE.is_dir(), 'the archive is not in this partial checkout')
    def test_the_archive_holds_what_was_moved_and_nothing_twice(self):
        kept = {path.name for path in ARCHIVE.iterdir()}
        self.assertEqual(len(kept), 180)
        self.assertEqual(kept & {path.name for path in LIVE.iterdir()}, set())
        self.assertEqual([name for name in sorted(kept) if not archived_name(name)], [])
        self.assertEqual(len([name for name in kept if name.startswith('native-')]), 91)
        self.assertEqual(len([name for name in kept if name.startswith('android-')]), 71)
        self.assertEqual({name for name in kept if not name.startswith(('native-', 'android-'))}, set(ARCHIVED_OTHERS))
        self.assertTrue((ROOT / 'archive' / 'README.md').is_file())


if __name__ == '__main__':
    unittest.main()
