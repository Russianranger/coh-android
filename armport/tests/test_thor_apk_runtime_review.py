"""The APK builder's reviewed runtime lists cover every helper staging adds or changes.

0.13.54's first APK run failed after a full CI chain because a new guest helper
(external_map_supervisor.py) and a changed one (native_training_save.py) were
missing from build_thor_apk's lists. This repeats that check against pinned
donor contents so the gap shows up before CI.
"""
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'armport/app'))

import build_thor_apk  # noqa: E402
import stage_app_assets  # noqa: E402

FIXTURE = ROOT / 'armport/tests/fixtures/donor-0.13.36-runtime-pins.json'
# stage() binds this helper to the donor's own world inventory.
BOUND = frozenset({'atlas_world_assets.py'})
APP_HELPERS = ('armport_client_package.py', 'armport_interactive.py', 'client_stdio.py', 'server_metrics.py')


def staged_helpers(donor):
    """(added, changed) helper names, mirroring stage_app_assets.stage replacements."""
    sources = {name: ROOT / 'armport/app' / name for name in APP_HELPERS}
    sources['character_creation_diagnostic.py'] = ROOT / 'android/guest/character_creation_diagnostic.py'
    for name in set(donor['client_files']) | set(stage_app_assets.GUEST_DEPENDENCIES):
        path = ROOT / 'android/guest' / name
        if name.endswith('.py') and path.is_file():
            sources[name] = path
    added, changed = set(), set()
    packaged = donor['packaged_runtime_sha256']
    for name, path in sources.items():
        if name in BOUND:
            continue
        if name not in packaged:
            added.add(name)
        elif hashlib.sha256(path.read_bytes()).hexdigest() != packaged[name]:
            changed.add(name)
    return added, changed


class ThorApkRuntimeReview(unittest.TestCase):
    def setUp(self):
        self.donor = json.loads(FIXTURE.read_text())
        self.assertEqual(self.donor['donor_apk_sha256'], build_thor_apk.DONOR_APK['sha256'])

    def test_added_helpers_are_reviewed(self):
        added, _ = staged_helpers(self.donor)
        self.assertEqual(sorted(added - build_thor_apk.ADDED_RUNTIME), [])

    def test_changed_helpers_are_reviewed(self):
        _, changed = staged_helpers(self.donor)
        self.assertEqual(sorted(changed - build_thor_apk.CHANGED_RUNTIME), [])

    def test_reviewed_additions_are_not_donor_payloads(self):
        packaged = set(self.donor['packaged_runtime_sha256'])
        self.assertEqual(sorted(build_thor_apk.ADDED_RUNTIME & packaged), [])
        self.assertEqual(sorted(build_thor_apk.SERVER_OPTION_ADDED_RUNTIME & packaged), [])


class ThorApkJavaSources(unittest.TestCase):
    """14.0.18's first APK run (50991005109) failed after a full CI chain: a new Java file
    (ClientFrameRate.java) was not in build_thor_apk.ADDED_JAVA_SOURCES. The builder's own
    admission of the app's Java sources is repeated here on the real tree."""

    MAIN = ROOT / 'android/interactive/src/main'

    def outside(self):
        """The builder's sources that are not in the app's own folder (absent from CI's partial checkouts)."""
        diagnostic = ROOT / 'android/app/src/main/java/io/github/russianranger/cohdiagnostic'
        return ([ROOT / 'android/atlas/src/main/java/io/github/russianranger/cohatlas/AtlasAssetImporter.java']
                + [diagnostic / (name + '.java') for name in build_thor_apk.HELPERS]
                + [ROOT / name for name in build_thor_apk.EXTRA_SOURCES])

    def test_the_apps_own_folder_holds_exactly_the_admitted_number_of_files(self):
        """The builder's count, for the one folder every checkout has: a new file there must be listed."""
        present = sorted((self.MAIN / 'java').rglob('*.java'))
        self.assertEqual(len(present), 25 + len(build_thor_apk.ADDED_JAVA_SOURCES) - len(self.outside()),
                         'a Java file was added to or removed from the app without build_thor_apk.ADDED_JAVA_SOURCES')
        self.assertTrue(any(path.name == 'ClientAudio.java' for path in present))

    def test_every_java_file_of_the_app_is_admitted_by_the_builder(self):
        import tempfile
        if not all(path.is_file() for path in self.outside()):
            self.skipTest('partial checkout: the helper sources outside the app folder are not here')
        with tempfile.TemporaryDirectory() as generated:
            sources = build_thor_apk.java_sources(self.MAIN, Path(generated))
        present = {path.relative_to(ROOT).as_posix() for path in (self.MAIN / 'java').rglob('*.java')}
        admitted = {path.relative_to(ROOT).as_posix() for path in sources}
        self.assertEqual(sorted(present - admitted), [])
        self.assertEqual(len(sources), 25 + len(build_thor_apk.ADDED_JAVA_SOURCES))

    def test_a_file_that_is_not_listed_is_refused(self):
        """What the failed run met: the tree as it is, the list without the newest file."""
        import tempfile
        from unittest import mock
        newest = 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive/ClientFrameRate.java'
        self.assertIn(newest, build_thor_apk.ADDED_JAVA_SOURCES)
        with tempfile.TemporaryDirectory() as generated, mock.patch.object(
                build_thor_apk, 'ADDED_JAVA_SOURCES', build_thor_apk.ADDED_JAVA_SOURCES - {newest}):
            with self.assertRaisesRegex(ValueError, 'sources differs'):
                build_thor_apk.java_sources(self.MAIN, Path(generated))

    def test_every_listed_source_exists(self):
        for name in sorted(build_thor_apk.ADDED_JAVA_SOURCES):
            self.assertTrue((ROOT / name).is_file(), name)


if __name__ == '__main__':
    unittest.main()
