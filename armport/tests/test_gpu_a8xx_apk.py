"""The second driver package on its way into an APK (the odin3 branch; owner, 2026-12-26).

The package itself, its recipe and the guest's choice between the two packages are tested in
test_gpu_a8xx_package.py. This is the next stretch: the package as a pinned input, staged beside
the donor's files, listed where the guest looks for it, and asked for by an input of the APK
workflow. A Thor build that does not ask for it is byte for byte what it was.
"""
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'armport/app'))
import stage_app_assets as stage                                   # noqa: E402

WORKFLOW = ROOT / '.github/workflows/armport-thor-apk.yml'
ARCHIVE = 'hardware-renderer-a8xx.zip'
RUN = {'id': 51962072138, 'path': '.github/workflows/armport-odin3-gpu.yml', 'status': 'completed', 'conclusion': 'success',
       'head_sha': '5' * 40}


class Recipe:
    """A stand-in for tools/android/gpu-runtime/a8xx/package.py, whose own tests are elsewhere."""
    class PackageError(Exception):
        pass

    def __init__(self, failure=None, run_id=RUN['id']):
        self.failure, self.run_id, self.seen = failure, run_id, []

    def load_lock(self):
        return {'archive': ARCHIVE, 'package': 'adreno8xx'}

    def verify(self, directory, lock, commit):
        self.seen.append((Path(directory), lock, commit))
        if self.failure:
            raise self.PackageError(self.failure)
        data = (Path(directory) / ARCHIVE).read_bytes()
        inner = {'package': 'adreno8xx', 'mesa_version': '26.3.3', 'driver_version': 109064195,
                 'kgsl_chip_ids': [0x44050000, 0x44050001], 'probe_protocol': 'COH_VULKAN_GPU_PROBE_V2'}
        return {'run_url': 'https://github.com/Russianranger/coh-android/actions/runs/%d' % self.run_id,
                'files': {ARCHIVE: {'bytes': len(data), 'sha256': stage.hashlib.sha256(data).hexdigest()}},
                'hardware_manifest': inner}


class ThePackageAsAnInput(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix='gpu-a8xx-apk-'))
        self.addCleanup(shutil.rmtree, self.work, True)
        self.folder = self.work / 'package'
        self.folder.mkdir()
        (self.folder / ARCHIVE).write_bytes(b'the archive as the run built it')
        (self.folder / 'client-gpu-runtime-a8xx-manifest.json').write_text('{}')
        self.run_json = self.work / 'run.json'
        self.run_json.write_text(json.dumps(RUN))

    def take(self, recipe=None, **changed):
        if changed:
            self.run_json.write_text(json.dumps(dict(RUN, **changed)))
        recipe = recipe or Recipe()
        with mock.patch.object(stage, 'gpu_a8xx_recipe', return_value=recipe):
            return stage.gpu_a8xx(self.folder, self.run_json), recipe

    def test_a_verified_package_gives_its_archive_and_a_record_that_claims_no_hardware(self):
        (payload, record), recipe = self.take()
        self.assertEqual(payload, {ARCHIVE: b'the archive as the run built it'})
        self.assertEqual(record, {
            'format': 1, 'archive': ARCHIVE, 'bytes': 31, 'sha256': stage.hashlib.sha256(payload[ARCHIVE]).hexdigest(),
            'package': 'adreno8xx', 'mesa_version': '26.3.3', 'driver_version': 109064195,
            'kgsl_chip_ids': [0x44050000, 0x44050001], 'probe_protocol': 'COH_VULKAN_GPU_PROBE_V2',
            'run_id': 51962072138, 'head_sha': '5' * 40, 'experimental': True,
            'physical_hardware_validated': False, 'device_validated': False})
        # The package's own verification is run on the folder, against the commit of the run that built it.
        self.assertEqual(recipe.seen, [(self.folder, {'archive': ARCHIVE, 'package': 'adreno8xx'}, '5' * 40)])

    def test_a_package_of_another_workflow_or_of_a_run_that_did_not_pass_is_refused_before_it_is_read(self):
        for changed in ({'path': '.github/workflows/armport-build.yml'}, {'conclusion': 'failure'}, {'status': 'in_progress'},
                        {'head_sha': 'abc'}, {'id': '51962072138'}):
            with self.subTest(changed):
                recipe = Recipe()
                with self.assertRaisesRegex(ValueError, 'not from one successful armport-odin3-gpu run'):
                    self.take(recipe, **changed)
                self.assertEqual(recipe.seen, [])

    def test_a_package_that_does_not_verify_or_names_another_run_is_refused_with_the_reason(self):
        with self.assertRaisesRegex(ValueError, 'does not verify: The package was built from other sources than this checkout'):
            self.take(Recipe(failure='The package was built from other sources than this checkout'))
        with self.assertRaisesRegex(ValueError, 'names another run than the one given'):
            self.take(Recipe(run_id=51963724532))

    def test_the_real_recipe_is_the_one_loaded_and_agrees_with_the_guest_on_the_archives_name(self):
        recipe = stage.gpu_a8xx_recipe()
        self.assertEqual(Path(recipe.__file__), ROOT / 'tools/android/gpu-runtime/a8xx/package.py')
        self.assertTrue(issubclass(recipe.PackageError, Exception))
        guest = (ROOT / 'android/guest/client_gpu_profile.py').read_text()
        self.assertIn("A8XX_ARCHIVE = '%s'\n" % recipe.load_lock()['archive'], guest)
        self.assertEqual(recipe.load_lock()['archive'], ARCHIVE)
        self.assertEqual(recipe.OUTER_MANIFEST, 'client-gpu-runtime-a8xx-manifest.json')
        # An empty folder is not a package: the real verification says so in its own words.
        empty = self.work / 'empty'
        empty.mkdir()
        with self.assertRaises(recipe.PackageError):
            recipe.verify(empty, recipe.load_lock(), '5' * 40)


class Staged(unittest.TestCase):
    def staged(self, with_package):
        """Stage a one-file donor the way the APK build does (as test_single_player_content.Wiring.staged)."""
        work = Path(tempfile.mkdtemp(prefix='stage-gpu-a8xx-'))
        self.addCleanup(shutil.rmtree, work, True)
        source = work / 'donor'
        source.mkdir()
        (source / 'game-package.tar.gz').write_bytes(b'donor archive')
        (source / 'hardware-renderer.zip').write_bytes(b'the first package, the donor\'s')
        client = {'format': 1, 'scope': 'actual_client_startup_guest',
                  'files': {name: stage.pin(source / name) for name in ('game-package.tar.gz', 'hardware-renderer.zip')}}
        (source / 'client-manifest.json').write_text(json.dumps(client))
        (source / 'runtime-manifest.json').write_text(json.dumps({'format': 1, 'repository_commit': '1' * 40, 'files': {
            **client['files'], 'client-manifest.json': stage.pin(source / 'client-manifest.json')}}))
        armport = work / 'client.zip'
        armport.write_bytes(b'client overlay')
        document = {'files': {'CityOfHeroes.exe': {'sha256': 'c' * 64}}, 'client_run_id': 1, 'data_run_id': 1}
        package = None
        if with_package:
            folder = work / 'package'
            folder.mkdir()
            (folder / ARCHIVE).write_bytes(b'second package')
            (work / 'run.json').write_text(json.dumps(RUN))
            package = (folder, work / 'run.json')
        with mock.patch.object(stage.package, 'unpack', return_value=document), \
                mock.patch.object(stage, 'gpu_a8xx_recipe', return_value=Recipe()):
            stage.stage(source, armport, work / 'staged', '2' * 40, gpu_a8xx_package=package)
        return (json.loads((work / 'staged/runtime-manifest.json').read_text()),
                json.loads((work / 'staged/client-manifest.json').read_text()), work / 'staged', source)

    def test_the_archive_is_staged_and_listed_where_the_guest_takes_its_pin_from(self):
        runtime, client, folder, source = self.staged(True)
        self.assertEqual((folder / ARCHIVE).read_bytes(), b'second package')
        expected = stage.pin(folder / ARCHIVE)
        self.assertEqual(runtime['files'][ARCHIVE], expected)
        # client_gpu_profile.choose_package looks in the session's asset_sha256, the client inventory.
        self.assertEqual(client['files'][ARCHIVE], expected)
        self.assertEqual(runtime[stage.GPU_A8XX_KEY]['sha256'], expected['sha256'])
        self.assertEqual((runtime[stage.GPU_A8XX_KEY]['run_id'], runtime[stage.GPU_A8XX_KEY]['physical_hardware_validated']),
                         (51962072138, False))
        # The first package is the donor's, untouched.
        self.assertEqual((folder / 'hardware-renderer.zip').read_bytes(), (source / 'hardware-renderer.zip').read_bytes())
        self.assertEqual(runtime['files']['hardware-renderer.zip'], stage.pin(source / 'hardware-renderer.zip'))

    def test_a_build_that_does_not_ask_for_it_carries_nothing_of_it(self):
        with_it, client_with, _, _ = self.staged(True)
        without, client_without, folder, _ = self.staged(False)
        self.assertNotIn(ARCHIVE, without['files'])
        self.assertNotIn(ARCHIVE, client_without['files'])
        self.assertNotIn(stage.GPU_A8XX_KEY, without)
        self.assertFalse((folder / ARCHIVE).exists())
        # The package is the only difference between the two stagings.
        self.assertEqual(set(with_it['files']) - set(without['files']), {ARCHIVE})
        self.assertEqual(set(client_with['files']) - set(client_without['files']), {ARCHIVE})
        self.assertEqual(set(with_it) - set(without), {stage.GPU_A8XX_KEY})
        same = [name for name in without['files'] if name != 'client-manifest.json']
        self.assertEqual([with_it['files'][name] for name in same], [without['files'][name] for name in same])

    def test_a_donor_that_already_had_such_a_file_stops_the_staging(self):
        source = (ROOT / 'armport/app/stage_app_assets.py').read_text()
        self.assertIn("'The donor already carries an Adreno 8xx driver package')", source)
        # The archive is not among the payloads kept out of the bounded client inventory.
        kept_out = source[source.index('zone_payloads = zone_payloads + tuple(content_payload)') - 2000:
                          source.index("for name, raw in generated.items():")]
        self.assertNotIn('zone_payloads + tuple(gpu_payload)', kept_out)


class TheBuilderAndItsWorkflow(unittest.TestCase):
    def test_the_builder_takes_the_folder_and_its_run_together_and_adds_exactly_the_archive(self):
        source = (ROOT / 'armport/app/build_thor_apk.py').read_text()
        self.assertIn("parser.add_argument('--gpu-a8xx', type=Path,", source)
        self.assertIn("parser.add_argument('--gpu-a8xx-run-json', type=Path,", source)
        self.assertIn("parser.error('--gpu-a8xx and --gpu-a8xx-run-json go together')", source)
        self.assertIn('added_runtime = added_runtime | frozenset(stage_app_assets.gpu_a8xx(*gpu_a8xx)[0])', source)
        self.assertIn('navigation=navigation, gpu_a8xx_package=gpu_a8xx)', source)
        self.assertIn("require((gpu_a8xx_record is not None) == (gpu_a8xx is not None), 'Adreno 8xx driver package record mismatch')", source)
        self.assertIn("report['gpu_a8xx_package'] = gpu_a8xx_record", source)
        # A build without the option reads the attribute as absent (older callers construct their own arguments).
        self.assertIn("gpu_a8xx = getattr(args, 'gpu_a8xx', None)", source)

    def test_the_workflow_asks_for_it_by_a_run_and_takes_it_from_the_pinned_files(self):
        text = WORKFLOW.read_text()
        self.assertIn("      gpu_a8xx_run_id:\n", text)
        self.assertIn("  GPU_A8XX_RUN_ID: ${{ inputs.gpu_a8xx_run_id }}\n", text)
        record = 'gh api "repos/$GITHUB_REPOSITORY/actions/runs/$GPU_A8XX_RUN_ID" > "$RUNNER_TEMP/gpu-a8xx-run.json"'
        fetch = ('python3 tools/pinned_inputs.py fetch --optional coh-gpu-a8xx-package "$GPU_A8XX_RUN_ID" '
                 '"${{ runner.temp }}/gpu-a8xx"')
        use = '--gpu-a8xx "$RUNNER_TEMP/gpu-a8xx" --gpu-a8xx-run-json "$RUNNER_TEMP/gpu-a8xx-run.json"'
        self.assertLess(text.index(record), text.index(fetch))
        self.assertLess(text.index(fetch), text.index(use))
        self.assertIn("if: env.GPU_A8XX_RUN_ID != '' && steps.pinned-coh-gpu-a8xx-package.outputs.fetched != 'true'", text)
        self.assertIn('if [ -n "$GPU_A8XX_RUN_ID" ]; then', text)
        self.assertEqual(len(re.findall(r"if: env\.GPU_A8XX_RUN_ID != ''", text)), 3)      # nothing of it runs for a Thor build
        self.assertIn("if 'gpu_a8xx_package' in r:", text)
        # The name of the artifact is the one the package's own workflow uploads.
        self.assertIn('          name: coh-gpu-a8xx-package\n', (WORKFLOW.with_name('armport-odin3-gpu.yml')).read_text())

    def test_the_package_is_requested_as_a_pinned_input_under_the_run_that_built_it(self):
        request = json.loads((ROOT / 'armport/ci-inputs/request.json').read_text())
        rows = [row for row in request['inputs'] if row['artifact'] == 'coh-gpu-a8xx-package']
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['run_id'], rows[0]['expires']), (51962072138, '2027-03-26'))
        pins = json.loads((ROOT / 'armport/ci-inputs/pins.json').read_text())
        held = [row for row in pins['inputs'] if row['artifact'] == 'coh-gpu-a8xx-package']
        if held:            # committed after the copy run
            self.assertEqual([(row['run_id'], row['files']) for row in held], [(51962072138, 2)])


if __name__ == '__main__':
    unittest.main()
