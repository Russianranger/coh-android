"""The server metrics build's animation inputs no longer need a release that is gone.

The release cleanup of 2026-12-25 removed coh-atlas-gameplay-v0.13.31. One build job still
downloaded that release's APK whenever its cache was cold, without ever reading it; warm caches
hid this until the first build on a new branch (odin3, run 51972055913: HTTP 404). The job now
stages only the two animation files it reads, from the public asset pack.
"""
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'tools/android/interactive/metrics_animation_inputs.py'
WORKFLOWS = ROOT / '.github/workflows'
# The releases of this repository that still exist and that a build may download from by address.
KEPT_RELEASES = {'coh-atlas-gameplay-v0.13.36', 'coh-assets-v1.0.0'}


def load():
    sys.path.insert(0, str(ROOT / 'android/guest'))
    spec = importlib.util.spec_from_file_location('coh_metrics_animation_inputs', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pin(data):
    return {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}


@unittest.skipUnless(SCRIPT.is_file() and (ROOT / 'android/guest/server_fx_catalog.py').is_file(),
                     'the script or the guest module it loads is not in this partial checkout')
class TheTwoFiles(unittest.TestCase):
    def setUp(self):
        self.inputs = load()
        self.work = Path(tempfile.mkdtemp(prefix='metrics-animation-'))
        self.addCleanup(shutil.rmtree, self.work, True)
        self.pigg, self.manifest = b'pigg bytes ' * 400, b'{"animations": 7}'
        self.volume = self.work / 'published-volume.zip'
        with zipfile.ZipFile(self.volume, 'w') as archive:
            archive.writestr('asset-pack-manifest.json', '{}')
            archive.writestr('payloads/runtime/server-animations.pigg', self.pigg)
            archive.writestr('payloads/runtime/server-animation-manifest.json', self.manifest)
            archive.writestr('payloads/runtime/client-caches.zip', b'not read here')
        self.pins = {'server-animations.pigg': pin(self.pigg), 'server-animation-manifest.json': pin(self.manifest),
                     'client-caches.zip': pin(b'not read here')}
        self.asked = []

    def staged(self, output='out', cache='cache'):
        published = self.inputs.published

        def download(url, target, expected):
            self.asked.append(url)
            if not Path(target).exists():
                shutil.copyfile(self.volume, target)
            published.checked(target, expected)

        with mock.patch.object(published, 'INPUTS', self.pins), mock.patch.object(published, 'BASE', published.pin(self.volume)), \
                mock.patch.object(published, 'download', download):
            return self.inputs.stage(self.work / output, self.work / cache)

    def test_a_cold_cache_takes_them_from_the_asset_pack_and_asks_for_nothing_else(self):
        receipt = self.staged()
        self.assertEqual(self.asked, ['https://github.com/Russianranger/coh-android/releases/download/coh-assets-v1.0.0/'
                                      'COH-Assets-1.0.0-Base.zip'])
        self.assertEqual((self.work / 'out/server-animations.pigg').read_bytes(), self.pigg)
        self.assertEqual((self.work / 'out/server-animation-manifest.json').read_bytes(), self.manifest)
        self.assertEqual(sorted(path.name for path in (self.work / 'out').iterdir()),
                         ['map-startup-inputs.json', 'server-animation-manifest.json', 'server-animations.pigg'])
        self.assertEqual(json.loads((self.work / 'out/map-startup-inputs.json').read_text()), receipt)
        self.assertEqual((receipt['status'], receipt['donor_apk_staged'], sorted(receipt['files'])),
                         ('animation_inputs_staged', False, ['server-animation-manifest.json', 'server-animations.pigg']))
        # The part stays in the cache folder for the next build, as before.
        self.assertTrue((self.work / 'cache/COH-Assets-1.0.0-Base.zip').is_file())

    def test_files_already_there_are_checked_and_nothing_is_downloaded(self):
        self.staged()
        self.asked.clear()
        self.staged()
        self.assertEqual(self.asked, [])
        kept = self.work / 'warm/payloads'
        kept.mkdir(parents=True)
        (kept / 'server-animations.pigg').write_bytes(self.pigg)
        (kept / 'server-animation-manifest.json').write_bytes(self.manifest)
        self.staged(output='second', cache='warm')
        self.assertEqual(self.asked, [])
        self.assertEqual((self.work / 'second/server-animations.pigg').read_bytes(), self.pigg)

    def test_other_bytes_are_refused_wherever_they_come_from(self):
        self.staged()
        (self.work / 'out/server-animations.pigg').write_bytes(b'other bytes')
        with self.assertRaisesRegex(ValueError, 'Exact native input differs: server-animations.pigg'):
            self.staged()
        self.pins['server-animation-manifest.json'] = pin(b'what the pin expects')
        with self.assertRaisesRegex(ValueError, 'Native asset volume member differs|Exact native input differs'):
            self.staged(output='third', cache='cold')

    def test_the_pins_are_the_published_ones_and_the_older_script_is_untouched(self):
        published = self.inputs.published
        self.assertEqual(published.INPUTS['server-animations.pigg'],
                         {'bytes': 97084456, 'sha256': '465d69a266f2b07afd800b8a7bd3f5e63fa16a24955391f826264d7f8d3a968b'})
        self.assertEqual(published.BASE['sha256'], '6d6e3304e48b89f8fdb218754a57380b3108140ef31bddb30f699ebcf28c2e3d')
        # Recorded evidence names the older script by its bytes; this change leaves them alone.
        older = (ROOT / 'tools/android/interactive/map_startup_inputs.py').read_bytes()
        self.assertEqual(hashlib.sha256(older).hexdigest()[:10], '4569c16039')
        source = SCRIPT.read_text()
        self.assertNotIn('published.stage(', source)
        self.assertNotIn('published.DONOR', source)


@unittest.skipUnless((WORKFLOWS / 'armport-build.yml').is_file(), 'the workflows are not in this partial checkout')
class TheBuild(unittest.TestCase):
    def test_the_metrics_job_stages_only_what_it_reads(self):
        text = (WORKFLOWS / 'armport-build.yml').read_text()
        self.assertIn('          python3 tools/android/interactive/metrics_animation_inputs.py \\\n'
                      '            --output out/map-startup-inputs --cache out/map-startup-cache\n', text)
        self.assertNotIn('python3 tools/android/interactive/map_startup_inputs.py', text)
        # What the next step reads is what was staged.
        self.assertIn('--animations-pigg out/map-startup-inputs/server-animations.pigg', text)
        self.assertIn('--animation-manifest out/map-startup-inputs/server-animation-manifest.json', text)

    def test_the_chain_downloads_from_no_release_of_this_repository_that_is_gone(self):
        for name in ('armport-build.yml', 'armport-app-runtime.yml', 'armport-thor-apk.yml'):
            text = (WORKFLOWS / name).read_text()
            named = set(re.findall(r'Russianranger/coh-android/releases/download/([A-Za-z0-9._-]+)/', text))
            self.assertLessEqual(named, KEPT_RELEASES, name)
        script = SCRIPT.read_text() if SCRIPT.is_file() else ''
        self.assertEqual(set(re.findall(r"ASSET_RELEASE = '([^']+)'", script)) - KEPT_RELEASES, set())


if __name__ == '__main__':
    unittest.main()
