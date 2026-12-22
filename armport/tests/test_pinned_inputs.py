"""Pipeline inputs kept as release files (tools/pinned_inputs.py).

The pinned workflow artifacts expire 90 days after upload (the first on 2026-12-27);
the workflows now take the same files from a release. These tests cover the round
trip without a network: pack -> pins -> fetch gives back the artifact's files, and
every way the release files could differ from the pins is refused.
"""
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
import pinned_inputs  # noqa: E402

WORKFLOWS = ROOT / '.github' / 'workflows'


def write_tree(root, files):
    for name, data in files.items():
        path = Path(root) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


class RoundTrip(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix='pinned-inputs-test-'))
        self.addCleanup(shutil.rmtree, self.work, True)
        self.files = {'COH-Retained.apk': os.urandom(70_000), 'sub/dir/manifest.json': b'{"a": 1}\n',
                      'sub/empty.bin': b'', 'name with space.txt': b'x' * 3000}
        write_tree(self.work / 'artifact', self.files)
        self.record = pinned_inputs.pack('coh-test-input', 4242, self.work / 'artifact', self.work / 'out', part_bytes=16384)
        self.assets = [{'id': 9000 + index, 'name': part['name'], 'size': part['bytes']}
                       for index, part in enumerate(self.record['parts'])]
        self.pins = self.work / 'pins.json'
        self.pins.write_text(json.dumps(pinned_inputs.build_pins([self.record], self.assets, 'pipeline-inputs-test', 'owner/repo')))
        self.downloads = []

    def download(self, repository, asset_id, target, size):
        self.downloads.append(asset_id)
        self.assertEqual(repository, 'owner/repo')
        name = next(asset['name'] for asset in self.assets if asset['id'] == asset_id)
        shutil.copyfile(self.work / 'out' / name, target)
        return Path(target).stat().st_size

    def test_an_artifact_larger_than_one_part_is_cut_and_recorded(self):
        self.assertGreater(len(self.record['parts']), 3)
        self.assertEqual(sum(part['bytes'] for part in self.record['parts']), self.record['tar_bytes'])
        self.assertTrue(all(part['bytes'] <= 16384 for part in self.record['parts']))
        self.assertEqual(self.record['files'], 4)
        self.assertEqual(self.record['bytes'], sum(len(data) for data in self.files.values()))
        self.assertEqual(json.loads((self.work / 'out' / 'coh-test-input-4242.json').read_text()), self.record)

    def test_fetch_gives_back_the_same_files_and_leaves_no_part_behind(self):
        target = self.work / 'fetched' / 'retained-app'
        receipt = pinned_inputs.fetch('coh-test-input', 4242, target, self.pins, self.download, verify_tree=True)
        self.assertTrue(receipt['tree_verified'])
        self.assertEqual(receipt['files'], 4)
        for name, data in self.files.items():
            self.assertEqual((target / name).read_bytes(), data)
        self.assertEqual(pinned_inputs.tree_digest(target), pinned_inputs.tree_digest(self.work / 'artifact'))
        self.assertEqual(self.downloads, [asset['id'] for asset in self.assets])
        self.assertEqual(sorted(path.name for path in (self.work / 'fetched').iterdir()), ['retained-app'])

    def test_fetch_into_a_folder_that_already_holds_files_keeps_them(self):
        target = self.work / 'fetched'
        write_tree(target, {'already-here.txt': b'kept'})
        pinned_inputs.fetch('coh-test-input', 4242, target, self.pins, self.download)
        self.assertEqual((target / 'already-here.txt').read_bytes(), b'kept')
        self.assertEqual((target / 'sub/dir/manifest.json').read_bytes(), b'{"a": 1}\n')

    def test_an_input_that_is_not_pinned_is_reported_not_guessed(self):
        self.assertIsNone(pinned_inputs.fetch('coh-test-input', 4243, self.work / 'x', self.pins, self.download))
        self.assertIsNone(pinned_inputs.fetch('another-input', 4242, self.work / 'y', self.pins, self.download))
        self.assertEqual(self.downloads, [])

    def test_a_release_file_that_differs_from_its_pin_is_refused_after_three_tries(self):
        name = self.record['parts'][1]['name']
        data = bytearray((self.work / 'out' / name).read_bytes())
        data[100] ^= 0xff
        (self.work / 'out' / name).write_bytes(data)
        original = pinned_inputs.time.sleep
        pinned_inputs.time.sleep = lambda seconds: None
        self.addCleanup(setattr, pinned_inputs.time, 'sleep', original)
        with self.assertRaises(pinned_inputs.PinError) as failure:
            pinned_inputs.fetch('coh-test-input', 4242, self.work / 'fetched', self.pins, self.download)
        self.assertIn(name, str(failure.exception))
        self.assertEqual(self.downloads.count(self.assets[1]['id']), 3)
        self.assertEqual([path.name for path in self.work.iterdir() if path.name.startswith('pinned-input-')], [])

    def test_a_short_release_file_is_refused(self):
        name = self.record['parts'][0]['name']
        (self.work / 'out' / name).write_bytes((self.work / 'out' / name).read_bytes()[:-1])
        pinned_inputs.time.sleep, original = (lambda seconds: None), pinned_inputs.time.sleep
        self.addCleanup(setattr, pinned_inputs.time, 'sleep', original)
        with self.assertRaises(pinned_inputs.PinError):
            pinned_inputs.fetch('coh-test-input', 4242, self.work / 'fetched', self.pins, self.download)

    def test_one_failed_transfer_is_tried_again(self):
        failed = []

        def flaky(repository, asset_id, target, size):
            if asset_id == self.assets[0]['id'] and not failed:
                failed.append(asset_id)
                raise pinned_inputs.PinError('HTTP status 502 for release file')
            return self.download(repository, asset_id, target, size)
        pinned_inputs.time.sleep, original = (lambda seconds: None), pinned_inputs.time.sleep
        self.addCleanup(setattr, pinned_inputs.time, 'sleep', original)
        receipt = pinned_inputs.fetch('coh-test-input', 4242, self.work / 'fetched', self.pins, flaky, verify_tree=True)
        self.assertTrue(receipt['tree_verified'])

    def test_pins_need_every_part_in_the_release_at_its_size(self):
        with self.assertRaises(pinned_inputs.PinError):
            pinned_inputs.build_pins([self.record], self.assets[:-1], 'pipeline-inputs-test', 'owner/repo')
        wrong = [dict(asset) for asset in self.assets]
        wrong[0]['size'] += 1
        with self.assertRaises(pinned_inputs.PinError):
            pinned_inputs.build_pins([self.record], wrong, 'pipeline-inputs-test', 'owner/repo')
        with self.assertRaises(pinned_inputs.PinError):
            pinned_inputs.build_pins([self.record, self.record], self.assets, 'pipeline-inputs-test', 'owner/repo')

    def test_a_changed_pins_file_is_not_loaded(self):
        document = json.loads(self.pins.read_text())
        for change in (lambda d: d['inputs'][0]['parts'][0].update(sha256='0' * 63),
                       lambda d: d['inputs'][0]['parts'][0].update(name='other.tar.000'),
                       lambda d: d['inputs'][0].update(tar_bytes=d['inputs'][0]['tar_bytes'] + 1),
                       lambda d: d['inputs'].append(dict(d['inputs'][0])),
                       lambda d: d.update(format=2)):
            changed = json.loads(json.dumps(document))
            change(changed)
            path = self.work / 'changed.json'
            path.write_text(json.dumps(changed))
            with self.assertRaises(pinned_inputs.PinError):
                pinned_inputs.load_pins(path)

    def test_an_archive_member_outside_the_target_is_refused(self):
        import io
        import tarfile
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode='w') as archive:
            info = tarfile.TarInfo('../escaped.txt')
            info.size = 1
            archive.addfile(info, io.BytesIO(b'x'))
        buffer.seek(0)
        with self.assertRaises(pinned_inputs.PinError):
            pinned_inputs.extract(buffer, self.work / 'target')
        self.assertFalse((self.work / 'escaped.txt').exists())

    def test_a_link_in_an_artifact_folder_is_not_packed(self):
        if not hasattr(os, 'symlink'):
            self.skipTest('no links here')
        os.symlink('COH-Retained.apk', self.work / 'artifact' / 'link.apk')
        with self.assertRaises(pinned_inputs.PinError):
            pinned_inputs.pack('coh-test-input', 4243, self.work / 'artifact', self.work / 'out2')


class Committed(unittest.TestCase):
    """What the repository holds: the request, and (once the release exists) the pins and their use."""

    def test_the_request_names_each_input_once(self):
        request = json.loads((ROOT / 'armport/ci-inputs/request.json').read_text())
        self.assertEqual(set(request), {'format', 'release_tag', 'inputs'})
        keys = [(row['artifact'], row['run_id']) for row in request['inputs']]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertTrue(all(pinned_inputs.NAME.fullmatch(row['artifact']) and type(row['run_id']) is int
                            and set(row) == {'artifact', 'run_id', 'expires', 'used_by'} for row in request['inputs']))

    def test_the_copy_workflow_downloads_exactly_the_requested_inputs(self):
        request = json.loads((ROOT / 'armport/ci-inputs/request.json').read_text())
        text = (WORKFLOWS / 'armport-pinned-inputs.yml').read_text()
        rows = set(re.findall(r"\{artifact: ([A-Za-z0-9._-]+), run: '(\d+)'\}", text))
        self.assertEqual(rows, {(row['artifact'], str(row['run_id'])) for row in request['inputs']})
        self.assertIn("RELEASE_TAG: " + request['release_tag'], text)

    def test_no_live_workflow_still_downloads_a_pinned_artifact_by_its_run(self):
        pins = ROOT / 'armport/ci-inputs/pins.json'
        if not pins.exists():
            self.skipTest('pins are committed after the first copy run')
        document = pinned_inputs.load_pins(pins)
        request = json.loads((ROOT / 'armport/ci-inputs/request.json').read_text())
        self.assertEqual({(row['artifact'], row['run_id']) for row in request['inputs']},
                         {(row['artifact'], row['run_id']) for row in document['inputs']})
        self.assertEqual(document['release_tag'], request['release_tag'])
        runs = {str(row['run_id']) for row in document['inputs']}
        for name in ('armport-build.yml', 'armport-app-runtime.yml', 'armport-thor-apk.yml',
                     'armport-external-maps-dbserver.yml', 'armport-zone-beacons.yml'):
            text = (WORKFLOWS / name).read_text()
            literal = set(re.findall(r'run-id: (\d+)', text)) & runs
            self.assertEqual(literal, set(), name + ' still downloads an expiring artifact by run id')


if __name__ == '__main__':
    unittest.main()
