"""Pipeline inputs kept as release files (tools/pinned_inputs.py).

The pinned workflow artifacts expire 90 days after upload (the first on 2026-12-27);
the workflows now take the same files from a release. These tests cover the round
trip without a network: pack -> pins -> fetch gives back the artifact's files, and
every way the release files could differ from the pins is refused.

14.0.18: a copy run copies only what is not pinned yet (after 2026-12-27 the first
artifacts are gone, and a run that had to copy them again could add nothing). The
signing keystore, an artifact too, is a pinned input since the owner's word of
2026-12-22, and is copied and used only as the bootstrap run's three files.
"""
import contextlib
import io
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


class LaterRuns(unittest.TestCase):
    """A run after the first one: only the new input is copied; what is pinned stays pinned."""

    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix='pinned-inputs-test-'))
        self.addCleanup(shutil.rmtree, self.work, True)
        self.records, self.assets = {}, []
        for index, (artifact, run_id) in enumerate((('coh-first-input', 11), ('coh-second-input', 22), ('coh-first-input', 33))):
            write_tree(self.work / f'artifact{index}', {'data.bin': os.urandom(5000 + index), 'note.txt': b'n%d' % index})
            record = pinned_inputs.pack(artifact, run_id, self.work / f'artifact{index}', self.work / f'out{index}', part_bytes=4096)
            self.records[(artifact, run_id)] = record
            self.assets += [{'id': 100 * (index + 1) + number, 'name': part['name'], 'size': part['bytes']}
                            for number, part in enumerate(record['parts'])]
        first = [self.records[('coh-first-input', 11)], self.records[('coh-second-input', 22)]]
        first_assets = [asset for asset in self.assets if '-33.tar.' not in asset['name']]
        self.kept = pinned_inputs.build_pins(first, first_assets, 'pipeline-inputs-test', 'owner/repo')
        self.pins = self.work / 'pins.json'
        self.pins.write_text(json.dumps(self.kept))

    def request(self, *keys, tag='pipeline-inputs-test'):
        path = self.work / 'request.json'
        path.write_text(json.dumps({'format': 1, 'release_tag': tag, 'inputs': [
            {'artifact': artifact, 'run_id': run_id, 'expires': '2027-01-01', 'used_by': 'a test'} for artifact, run_id in keys]}))
        return path

    def test_only_an_input_that_is_not_pinned_is_copied(self):
        request = self.request(('coh-first-input', 11), ('coh-second-input', 22), ('coh-first-input', 33))
        self.assertEqual(pinned_inputs.plan(request, self.pins),
                         {'copy': [{'artifact': 'coh-first-input', 'run': '33'}], 'kept': 2, 'requested': 3})
        self.assertEqual(len(pinned_inputs.plan(request, self.pins, everything=True)['copy']), 3)
        nothing = pinned_inputs.plan(self.request(('coh-first-input', 11), ('coh-second-input', 22)), self.pins)
        self.assertEqual(nothing, {'copy': [], 'kept': 2, 'requested': 2})

    def test_the_plan_reaches_the_workflow_as_a_matrix(self):
        request = self.request(('coh-first-input', 11), ('coh-second-input', 22), ('coh-first-input', 33))
        output = self.work / 'github-output.txt'
        os.environ['GITHUB_OUTPUT'], before = str(output), os.environ.get('GITHUB_OUTPUT')
        self.addCleanup(lambda: os.environ.pop('GITHUB_OUTPUT', None) if before is None
                        else os.environ.__setitem__('GITHUB_OUTPUT', before))
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.assertEqual(pinned_inputs.main(['plan', '--request', str(request), '--pins', str(self.pins)]), 0)
        self.assertEqual(json.loads(printed.getvalue())['kept'], 2)
        lines = dict(line.split('=', 1) for line in output.read_text().splitlines())
        self.assertEqual(json.loads(lines['inputs']), [{'artifact': 'coh-first-input', 'run': '33'}])
        self.assertEqual(lines['count'], '1')

    def test_a_pin_the_request_does_not_name_stops_the_plan(self):
        with self.assertRaises(pinned_inputs.PinError):
            pinned_inputs.plan(self.request(('coh-first-input', 11)), self.pins)
        with self.assertRaises(pinned_inputs.PinError):
            pinned_inputs.plan(self.request(('coh-first-input', 11), ('coh-second-input', 22), tag='another-release'), self.pins)
        with self.assertRaises(pinned_inputs.PinError):
            pinned_inputs.plan(self.request(('coh-first-input', 11), ('coh-first-input', 11), ('coh-second-input', 22)), self.pins)

    def test_the_new_pins_hold_the_kept_inputs_unchanged_and_the_new_one(self):
        document = pinned_inputs.build_pins([self.records[('coh-first-input', 33)]], self.assets,
                                            'pipeline-inputs-test', 'owner/repo', kept=self.kept)
        self.assertEqual([(row['artifact'], row['run_id']) for row in document['inputs']],
                         [('coh-first-input', 11), ('coh-first-input', 33), ('coh-second-input', 22)])
        self.assertEqual([row for row in document['inputs'] if row['run_id'] != 33], self.kept['inputs'])
        path = self.work / 'new.json'
        path.write_text(json.dumps(document))
        self.assertEqual(pinned_inputs.load_pins(path), document)
        nothing_new = pinned_inputs.build_pins([], self.assets, 'pipeline-inputs-test', 'owner/repo', kept=self.kept)
        self.assertEqual(nothing_new, self.kept)

    def test_a_kept_pin_needs_its_release_file_under_the_same_id_and_size(self):
        new = [self.records[('coh-first-input', 33)]]
        name = self.kept['inputs'][0]['parts'][0]['name']
        for change in (lambda rows: [row for row in rows if row['name'] != name],
                       lambda rows: [dict(row, id=row['id'] + 5000) if row['name'] == name else row for row in rows],
                       lambda rows: [dict(row, size=row['size'] + 1) if row['name'] == name else row for row in rows]):
            with self.assertRaises(pinned_inputs.PinError) as failure:
                pinned_inputs.build_pins(new, change(self.assets), 'pipeline-inputs-test', 'owner/repo', kept=self.kept)
            self.assertIn(name, str(failure.exception))
        with self.assertRaises(pinned_inputs.PinError):
            pinned_inputs.build_pins(new, self.assets, 'another-release', 'owner/repo', kept=self.kept)
        with self.assertRaises(pinned_inputs.PinError):
            pinned_inputs.build_pins(new, self.assets, 'pipeline-inputs-test', 'owner/other', kept=self.kept)

    def test_an_input_copied_again_takes_its_new_release_files(self):
        again = [dict(asset, id=asset['id'] + 7000) if '-11.tar.' in asset['name'] else asset for asset in self.assets]
        document = pinned_inputs.build_pins([self.records[('coh-first-input', 11)]], again,
                                            'pipeline-inputs-test', 'owner/repo', kept=self.kept)
        first = pinned_inputs.find_pin(document, 'coh-first-input', 11)
        self.assertTrue(all(part['asset_id'] > 7000 for part in first['parts']))
        self.assertEqual(pinned_inputs.find_pin(document, 'coh-second-input', 22),
                         pinned_inputs.find_pin(self.kept, 'coh-second-input', 22))


class SigningCopy(unittest.TestCase):
    """The keystore folder passes only as the bootstrap run's three files, and nothing of them is told but digests."""

    FILES = {'certificate.der': b'certificate' * 90, 'coh-client-interactive.jks': b'\x30\x82keystore' * 300,
             'signing-identity.json': b'{"format": 1}\n'}

    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix='pinned-inputs-test-'))
        self.addCleanup(shutil.rmtree, self.work, True)
        self.folder = self.work / 'signing'
        write_tree(self.folder, self.FILES)
        files, total, tree = pinned_inputs.tree_digest(self.folder)
        self.certificate = pinned_inputs.file_sha256(self.folder / 'certificate.der')
        self.entry = {'artifact': 'coh-client-interactive-signing', 'bootstrap_run_id': 77, 'files': files, 'bytes': total,
                      'tree_sha256': tree, 'certificate_sha256': self.certificate, 'kept_as': 'a release file'}
        self.builder = self.work / 'build_thor_apk.py'
        self.builder.write_text(f"APP = 'x'\nSIGNER = '{self.certificate}'\nALIAS = 'y'\n")

    def request(self, **changes):
        path = self.work / 'request.json'
        path.write_text(json.dumps({'format': 1, 'release_tag': 'pipeline-inputs-test', 'signing': dict(self.entry, **changes),
                                    'inputs': [{'artifact': 'coh-first-input', 'run_id': 11}]}))
        return path

    def test_the_bootstrap_files_pass_and_only_digests_are_told(self):
        result = pinned_inputs.signing_check(self.folder, self.request(), self.builder)
        self.assertEqual(result, {'artifact': 'coh-client-interactive-signing', 'bootstrap_run_id': 77, 'files': 3,
                                  'bytes': sum(len(data) for data in self.FILES.values()),
                                  'tree_sha256': self.entry['tree_sha256'], 'certificate_sha256': self.certificate,
                                  'builder_requires_this_certificate': True})
        missing = pinned_inputs.signing_check(self.folder, self.request(), self.work / 'no-builder.py')
        self.assertFalse(missing['builder_requires_this_certificate'])

    def test_any_other_folder_is_refused(self):
        request = self.request()
        (self.folder / 'coh-client-interactive.jks').write_bytes(self.FILES['coh-client-interactive.jks'][:-1] + b'X')
        with self.assertRaises(pinned_inputs.PinError) as failure:
            pinned_inputs.signing_check(self.folder, request, self.builder)
        self.assertNotIn('keystore', str(failure.exception).replace('coh-client-interactive.jks', ''))
        self.assertIn(pinned_inputs.file_sha256(self.folder / 'coh-client-interactive.jks'), str(failure.exception))
        write_tree(self.folder, self.FILES)
        write_tree(self.folder, {'extra.txt': b'x'})
        with self.assertRaises(pinned_inputs.PinError):
            pinned_inputs.signing_check(self.folder, request, self.builder)
        (self.folder / 'extra.txt').unlink()
        (self.folder / 'signing-identity.json').unlink()
        with self.assertRaises(pinned_inputs.PinError):
            pinned_inputs.signing_check(self.folder, request, self.builder)
        with self.assertRaises(pinned_inputs.PinError):
            pinned_inputs.signing_check(self.work / 'absent', request, self.builder)

    def test_a_certificate_the_builder_does_not_require_is_refused(self):
        self.builder.write_text("SIGNER = '" + 'a' * 64 + "'\n")
        with self.assertRaises(pinned_inputs.PinError) as failure:
            pinned_inputs.signing_check(self.folder, self.request(), self.builder)
        self.assertIn('APK builder', str(failure.exception))
        self.builder.write_text('NOTHING = 1\n')
        with self.assertRaises(pinned_inputs.PinError):
            pinned_inputs.signing_check(self.folder, self.request(), self.builder)

    def test_a_signing_entry_of_another_shape_is_refused(self):
        for changes in ({'artifact': 'another-artifact'}, {'files': 4}, {'tree_sha256': 'f' * 63}, {'kept_as': None},
                        {'bootstrap_run_id': '77'}, {'certificate_sha256': None}, {'expires': '2027-03-22'}):
            with self.assertRaises(pinned_inputs.PinError, msg=str(changes)):
                pinned_inputs.signing_check(self.folder, self.request(**changes), self.builder)
        path = self.work / 'request.json'
        document = json.loads(self.request().read_text())
        document['signing']['password'] = 'never here'
        path.write_text(json.dumps(document))
        with self.assertRaises(pinned_inputs.PinError):
            pinned_inputs.signing_check(self.folder, path, self.builder)


class Committed(unittest.TestCase):
    """What the repository holds: the request, and (once the release exists) the pins and their use."""

    def test_the_request_names_each_input_once(self):
        request = json.loads((ROOT / 'armport/ci-inputs/request.json').read_text())
        self.assertEqual(set(request), {'format', 'release_tag', 'signing', 'inputs'})
        self.assertEqual(pinned_inputs.load_request()[0], request)
        keys = [(row['artifact'], row['run_id']) for row in request['inputs']]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertTrue(all(pinned_inputs.NAME.fullmatch(row['artifact']) and type(row['run_id']) is int
                            and set(row) == {'artifact', 'run_id', 'expires', 'used_by'} for row in request['inputs']))

    def test_the_copy_workflow_copies_what_the_plan_names(self):
        request = json.loads((ROOT / 'armport/ci-inputs/request.json').read_text())
        text = (WORKFLOWS / 'armport-pinned-inputs.yml').read_text()
        self.assertEqual(re.findall(r"\{artifact: [A-Za-z0-9._-]+, run: '\d+'\}", text), [],
                         'a fixed list would have to copy artifacts that are deleted')
        self.assertIn('python3 tools/pinned_inputs.py plan\n', text)
        self.assertIn('input: ${{ fromJSON(needs.release.outputs.inputs) }}', text)
        self.assertIn("if: needs.release.outputs.count != '0'", text)
        self.assertIn('--keep armport/ci-inputs/pins.json', text)
        self.assertIn("RELEASE_TAG: " + request['release_tag'], text)

    def test_no_live_workflow_still_downloads_a_pinned_artifact_by_its_run(self):
        pins = ROOT / 'armport/ci-inputs/pins.json'
        if not pins.exists():
            self.skipTest('pins are committed after the first copy run')
        document = pinned_inputs.load_pins(pins)
        request = json.loads((ROOT / 'armport/ci-inputs/request.json').read_text())
        held = {(row['artifact'], row['run_id']) for row in document['inputs']}
        # An input may be requested before its copy run; a pin without a request is a leftover.
        self.assertLessEqual(held, {(row['artifact'], row['run_id']) for row in request['inputs']})
        self.assertEqual(document['release_tag'], request['release_tag'])
        runs = {str(row['run_id']) for row in document['inputs']}
        fetched = 0
        for name in ('armport-build.yml', 'armport-app-runtime.yml', 'armport-thor-apk.yml',
                     'armport-external-maps-dbserver.yml', 'armport-zone-beacons.yml'):
            text = (WORKFLOWS / name).read_text()
            literal = set(re.findall(r'run-id: (\d+)', text)) & runs
            self.assertEqual(literal, set(), name + ' still downloads an expiring artifact by run id')
            for artifact, run in re.findall(r'pinned_inputs\.py fetch ([A-Za-z0-9._-]+) (\d+) ', text):
                self.assertIn((artifact, int(run)), held, f'{name} fetches {artifact} of run {run}, which is not pinned')
                fetched += 1
        self.assertGreaterEqual(fetched, 14)

    def test_the_signing_identity_is_the_bootstrap_runs(self):
        """Sizes and digests as run 36731428735 printed them on 2026-09-30; the receipt file is that print."""
        entry = pinned_inputs.signing_identity()
        receipt = {'format': 1, 'purpose': 'retained_development_apk_signer',
                   'application_id': 'io.github.russianranger.cohclientinteractive', 'alias': 'coh-client-interactive',
                   'donor_run_id': 36731428735, 'repository_commit': 'ec9021d5191c15724c0d9299f53764c8117f2497',
                   'keystore': {'bytes': 3560, 'sha256': '91b7e0105bd533a51a85edb265c1c86f5fb0413790136d38a34e116ebae08508'},
                   'certificate': {'bytes': 1074, 'sha256': '92955353965f118a748f1f2cadc00dfb39b3e8ade0a6cdd7d44058a3a776c282'},
                   'production_signer': False,
                   'policy': 'Future builds require this exact certificate; no regeneration fallback.'}
        text = (json.dumps(receipt, indent=2) + '\n').encode()
        rows = {'certificate.der': (1074, receipt['certificate']['sha256']),
                'coh-client-interactive.jks': (3560, receipt['keystore']['sha256']),
                'signing-identity.json': (len(text), pinned_inputs.hashlib.sha256(text).hexdigest())}
        digest = pinned_inputs.hashlib.sha256()
        for name in sorted(rows):
            digest.update(f'{name}\t{rows[name][0]}\t{rows[name][1]}\n'.encode())
        self.assertEqual((entry['files'], entry['bytes'], entry['tree_sha256']),
                         (3, sum(size for size, _ in rows.values()), digest.hexdigest()))
        self.assertEqual(entry['certificate_sha256'], receipt['certificate']['sha256'])
        self.assertEqual(entry['bootstrap_run_id'], receipt['donor_run_id'])
        self.assertEqual(tuple(sorted(rows)), pinned_inputs.SIGNING_FILES)
        if pinned_inputs.APK_BUILDER.is_file():
            self.assertEqual(pinned_inputs.builder_signer(), entry['certificate_sha256'])

    def test_the_keystore_is_requested_as_an_input_under_its_bootstrap_run(self):
        entry = pinned_inputs.signing_identity()
        _, wanted = pinned_inputs.load_request()
        self.assertIn((pinned_inputs.SIGNING_ARTIFACT, entry['bootstrap_run_id']), wanted)
        self.assertEqual([key for key in wanted if key[0] == pinned_inputs.SIGNING_ARTIFACT],
                         [(pinned_inputs.SIGNING_ARTIFACT, entry['bootstrap_run_id'])])

    def test_the_apk_takes_the_keystore_from_the_release_and_checks_it(self):
        entry = pinned_inputs.signing_identity()
        apk = (WORKFLOWS / 'armport-thor-apk.yml').read_text()
        take = ('python3 tools/pinned_inputs.py fetch coh-client-interactive-signing %d '
                '"$RUNNER_TEMP/coh-retained-signing"\n' % entry['bootstrap_run_id'])
        check = 'python3 tools/pinned_inputs.py signing-check "$RUNNER_TEMP/coh-retained-signing"\n'
        self.assertEqual((apk.count(take), apk.count(check)), (1, 1))
        self.assertLess(apk.index(take), apk.index(check))
        self.assertLess(apk.index(check), apk.index('--keystore "$RUNNER_TEMP/coh-retained-signing/coh-client-interactive.jks"'))
        self.assertIn('        if: always()\n        run: rm -rf "$RUNNER_TEMP/coh-retained-signing"\n', apk)
        # No artifact of a run is asked for it any more: nothing here can lapse after 90 days.
        self.assertNotIn('SIGNER_RUN_ID', apk)
        self.assertNotIn('name: coh-client-interactive-signing', apk)
        # What the release holds under that name is the bootstrap identity, by its recorded files.
        pin = pinned_inputs.find_pin(pinned_inputs.load_pins(), pinned_inputs.SIGNING_ARTIFACT, entry['bootstrap_run_id'])
        self.assertIsNotNone(pin)
        self.assertEqual((pin['files'], pin['bytes'], pin['tree_sha256']),
                         (entry['files'], entry['bytes'], entry['tree_sha256']))

    def test_the_copy_run_publishes_the_keystore_only_after_its_check(self):
        text = (WORKFLOWS / 'armport-pinned-inputs.yml').read_text()
        copy = text[text.index('\n  copy:\n'):text.index('\n  pins:\n')]
        check = ("        if: matrix.input.artifact == 'coh-client-interactive-signing'\n"
                 '        run: python3 tools/pinned_inputs.py signing-check "$RUNNER_TEMP/artifact"\n')
        self.assertEqual(copy.count(check), 1)
        # The check stands between the download and the first step that packs or uploads.
        self.assertLess(copy.index('uses: actions/download-artifact@v4'), copy.index(check))
        self.assertLess(copy.index(check), copy.index('tools/pinned_inputs.py pack'))
        self.assertLess(copy.index(check), copy.index('gh release upload'))
        for needed in ('/armport/ci-inputs/', '/armport/app/build_thor_apk.py'):
            self.assertIn(needed, copy[:copy.index('uses: actions/download-artifact@v4')])
        verify = text[text.index('\n  verify:\n'):]
        self.assertIn("if row['artifact'] == 'coh-client-interactive-signing':", verify)
        self.assertIn("'tools/pinned_inputs.py', 'signing-check', target]", verify)
        self.assertLess(verify.index("'signing-check', target]"), verify.index('shutil.rmtree(target)'))
        for needed in ('/armport/ci-inputs/', '/armport/app/build_thor_apk.py'):
            self.assertIn(needed, verify)
        # The 90-day renewal of 77cd519cf is gone with its reason: no job uploads the keystore as an artifact.
        self.assertNotIn('\n  signing:\n', text)
        self.assertNotIn('name: coh-client-interactive-signing', text)


if __name__ == '__main__':
    unittest.main()
