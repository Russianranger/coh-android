"""The Odin 3 test APK as a pre-release (tools/android/odin3/test_release.py and its workflow).

Owner, 2026-12-26: yes to a permanent copy of the test APK as a file in a GitHub pre-release,
not marked "latest". What must hold: only the APK of the named run with the named checksum is
taken; it is stored under a name of its own; the notes stay within fifty lines; the release is
a pre-release and never the latest; nothing is replaced or deleted; and a run that was not
asked to publish has no step that could.
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'tools/android/odin3/test_release.py'
WORKFLOW = ROOT / '.github/workflows/armport-odin3-test-release.yml'
COMMIT = 'f7c6ffc3bbc6a39d3480902c331f81c312bb4520'
TAG = 'odin3-test-apk-2026-12-26'
STORED = 'COH-Atlas-Gameplay-14.0.21-odin3-test.apk'
DRIVER = b'PK stand-in for the driver archive' * 50


def load():
    spec = importlib.util.spec_from_file_location('coh_odin3_test_release', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha(data):
    return hashlib.sha256(data).hexdigest()


@unittest.skipUnless(SCRIPT.is_file(), 'the script is not in this partial checkout')
class Prepared(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tool = load()

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.artifact, self.output = self.root / 'artifact', self.root / 'out'
        self.artifact.mkdir()
        self.run = {'id': 51999893078, 'path': '.github/workflows/armport-thor-apk.yml', 'status': 'completed',
                    'conclusion': 'success', 'event': 'workflow_dispatch', 'head_branch': 'odin3', 'head_sha': COMMIT}
        self.write()

    def write(self, driver=DRIVER, recorded=DRIVER, change=None, members=()):
        """A stand-in artifact: an APK that is a ZIP with the driver archive, its report, its checksum file."""
        apk = self.artifact / 'COH-Atlas-Gameplay-14.0.21.apk'
        with zipfile.ZipFile(apk, 'w') as archive:
            archive.writestr('AndroidManifest.xml', b'binary manifest')
            archive.writestr('classes.dex', b'dex' * 100)
            if driver is not None:
                archive.writestr('assets/runtime/hardware-renderer-a8xx.zip', driver, compress_type=zipfile.ZIP_DEFLATED)
            for name, data in members:
                archive.writestr(name, data)
        data = apk.read_bytes()
        report = {
            'format': 1, 'apk': apk.name, 'bytes': len(data), 'sha256': sha(data), 'version_name': '14.0.21',
            'version_code': 136, 'repository_commit': COMMIT, 'signature_verified': True,
            'signer_certificate_sha256': '92955353965f118a748f1f2cadc00dfb39b3e8ade0a6cdd7d44058a3a776c282',
            'added_members': ['assets/runtime/armport-client.zip', 'assets/runtime/hardware-renderer-a8xx.zip'],
            'gpu_a8xx_package': {'format': 1, 'archive': 'hardware-renderer-a8xx.zip', 'bytes': len(recorded),
                                 'sha256': sha(recorded), 'mesa_version': '26.3.3', 'run_id': 51962072138,
                                 'physical_hardware_validated': False, 'device_validated': False},
            'device_validated': False}
        if change:
            change(report)
        (self.artifact / 'thor-apk-build-report.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
        (self.artifact / (apk.name + '.sha256')).write_text(sha(data) + '  ' + apk.name + '\n')
        self.sha256 = sha(data)
        return report

    def prepare(self, **changes):
        arguments = {'run': self.run, 'artifact': self.artifact, 'sha256': self.sha256, 'tag': TAG, 'output': self.output}
        arguments.update(changes)
        return self.tool.prepare(**arguments)

    def refused(self, pattern, **changes):
        with self.assertRaisesRegex(self.tool.Refused, pattern):
            self.prepare(**changes)
        # A refusal leaves nothing behind that could be uploaded.
        self.assertFalse(self.output.exists() and any(self.output.iterdir()))

    def test_the_runs_apk_is_stored_under_its_own_name_with_its_report_and_a_matching_checksum_file(self):
        plan = self.prepare()
        apk = (self.artifact / 'COH-Atlas-Gameplay-14.0.21.apk').read_bytes()
        self.assertEqual(sorted(path.name for path in self.output.iterdir()),
                         [STORED, STORED + '.sha256', 'notes.md', 'odin3-test-apk-build-report.json', 'plan.json'])
        self.assertEqual((self.output / STORED).read_bytes(), apk)
        self.assertEqual((self.output / (STORED + '.sha256')).read_text(), sha(apk) + '  ' + STORED + '\n')
        self.assertEqual((self.output / 'odin3-test-apk-build-report.json').read_bytes(),
                         (self.artifact / 'thor-apk-build-report.json').read_bytes())
        self.assertEqual(json.loads((self.output / 'plan.json').read_text()), plan)
        self.assertEqual((plan['tag'], plan['target'], plan['prerelease'], plan['latest']), (TAG, COMMIT, True, False))
        self.assertEqual([asset['name'] for asset in plan['assets']],
                         [STORED, STORED + '.sha256', 'odin3-test-apk-build-report.json'])
        self.assertEqual(plan['assets'][0], {'name': STORED, 'bytes': len(apk), 'sha256': sha(apk)})
        self.assertEqual(plan['title'], 'Odin 3 test APK, 2026-12-26: 14.0.21 from branch odin3, run on no device')
        self.assertEqual(plan['gpu_a8xx_package'], {'archive': 'hardware-renderer-a8xx.zip', 'bytes': len(DRIVER),
                                                    'sha256': sha(DRIVER), 'mesa_version': '26.3.3', 'run_id': 51962072138})
        # No stored name is the published APK's, and the artifact is left as it was.
        self.assertNotIn('COH-Atlas-Gameplay-14.0.21.apk', [asset['name'] for asset in plan['assets']])
        self.assertEqual(len(list(self.artifact.iterdir())), 3)

    def test_the_notes_say_what_it_is_and_stay_within_fifty_lines(self):
        plan = self.prepare()
        text = (self.output / 'notes.md').read_text()
        lines = text.split('\n')[:-1]
        self.assertEqual(len(lines), plan['notes_lines'])
        self.assertLessEqual(len(lines), 50)
        self.assertTrue(all(len(line) <= 120 for line in lines))
        self.assertTrue(lines[0].startswith('Test build for the AYN Odin 3. This is not a release of the app'))
        self.assertIn('the latest release stays the one for the Thor', lines[0])
        for needed in (COMMIT + '. It has run on no device.', 'APK run 51999893078', '`' + STORED + '`', self.sha256,
                       'hardware-renderer-a8xx.zip, Mesa 26.3.3, %s bytes' % format(len(DRIVER), ','),
                       'Experimental: it has never run on a GPU.', 'On a Thor:', 'nothing of it has been tried there.',
                       'docs/odin3_compatibility_handoff.md'):
            self.assertIn(needed, text)
        self.assertGreaterEqual(sum(line.startswith('- ') for line in lines), 4)
        self.assertNotRegex(text, r'\{[a-z_]+(:,)?\}')                 # every placeholder was filled

    def test_another_apk_than_the_expected_one_is_refused(self):
        self.refused('not the one expected', sha256='0' * 64)
        self.refused('64 lower-case hexadecimal', sha256=self.sha256.upper())
        self.refused('64 lower-case hexadecimal', sha256=None)
        # The file changed after its report and checksum file were written.
        with open(self.artifact / 'COH-Atlas-Gameplay-14.0.21.apk', 'ab') as stream:
            stream.write(b'x')
        changed = sha((self.artifact / 'COH-Atlas-Gameplay-14.0.21.apk').read_bytes())
        self.refused('build report describes another APK', sha256=changed)

    def test_the_artifact_must_be_the_builders_three_files_and_nothing_else(self):
        extra = self.artifact / 'run.sh'
        extra.write_text('echo')
        self.refused('nothing else')
        extra.unlink()
        (self.artifact / 'COH-Atlas-Gameplay-14.0.21.apk.sha256').write_text('0' * 64 + '  COH-Atlas-Gameplay-14.0.21.apk\n')
        self.refused('checksum file does not match')
        (self.artifact / 'COH-Atlas-Gameplay-14.0.21.apk.sha256').unlink()
        self.refused('nothing else')
        self.write()
        (self.artifact / 'thor-apk-build-report.json').unlink()
        self.refused('has no thor-apk-build-report.json')
        self.write()
        (self.artifact / 'thor-apk-build-report.json').write_text('not json')
        self.refused('cannot be read')
        self.write()
        (self.artifact / 'folder').mkdir()
        self.refused('plain files only')
        (self.artifact / 'folder').rmdir()
        if hasattr(os, 'symlink'):
            target = self.root / 'elsewhere.apk'
            target.write_bytes((self.artifact / 'COH-Atlas-Gameplay-14.0.21.apk').read_bytes())
            (self.artifact / 'COH-Atlas-Gameplay-14.0.21.apk').unlink()
            os.symlink(target, self.artifact / 'COH-Atlas-Gameplay-14.0.21.apk')
            self.refused('plain files only')

    def test_the_report_must_describe_this_app_built_from_the_runs_commit_and_signed(self):
        for change, pattern in (
                (lambda r: r.update(repository_commit='0' * 40), 'not built from the run\'s commit'),
                (lambda r: r.update(signature_verified=False), 'no verified signature'),
                (lambda r: r.pop('signer_certificate_sha256'), 'no verified signature'),
                (lambda r: r.update(version_name='14.0.20'), 'names no APK of this app'),
                (lambda r: r.update(version_code='136'), 'names no APK of this app'),
                (lambda r: r.update(apk='../COH-Atlas-Gameplay-14.0.21.apk'), 'names no APK of this app'),
                (lambda r: r.update(format=2), 'cannot be read'),
                (lambda r: r.update(bytes=r['bytes'] + 1), 'describes another APK')):
            with self.subTest(pattern=pattern):
                self.write(change=change)
                self.refused(pattern)

    def test_only_one_successful_dispatched_apk_run_on_the_branch_is_taken(self):
        for key, value in (('path', '.github/workflows/armport-build.yml'), ('conclusion', 'failure'),
                           ('status', 'in_progress'), ('event', 'push'), ('head_branch', 'main'),
                           ('head_sha', COMMIT[:12]), ('id', '51999893078')):
            with self.subTest(key=key):
                self.refused('Not one successful, dispatched run', run=dict(self.run, **{key: value}))
        self.refused('Not one successful, dispatched run', run=None)

    def test_the_driver_archive_inside_the_apk_must_be_the_recorded_one(self):
        self.write(driver=DRIVER + b'!', recorded=DRIVER)
        self.refused('does not hold the driver archive the report records')
        self.write(driver=DRIVER[:-1] + b'!', recorded=DRIVER)                    # the same size, other bytes
        self.refused('is not the one the report records')
        self.write(driver=None)
        self.refused('does not hold the driver archive')
        self.write(change=lambda r: r.pop('gpu_a8xx_package'))
        self.refused('not an Odin 3 test APK')
        self.write(change=lambda r: r['gpu_a8xx_package'].update(archive='../x.zip'))
        self.refused('not an Odin 3 test APK')
        self.write(change=lambda r: r['gpu_a8xx_package'].update(physical_hardware_validated=True))
        self.refused('claims a device run')
        self.write(change=lambda r: r.update(added_members=['assets/runtime/armport-client.zip']))
        self.refused('does not list the driver archive as added')
        # A file that only carries the APK's name.
        self.write()
        apk = self.artifact / 'COH-Atlas-Gameplay-14.0.21.apk'
        apk.write_bytes(b'not a zip file at all')
        report = json.loads((self.artifact / 'thor-apk-build-report.json').read_text())
        report.update(bytes=apk.stat().st_size, sha256=sha(apk.read_bytes()))
        (self.artifact / 'thor-apk-build-report.json').write_text(json.dumps(report))
        (self.artifact / (apk.name + '.sha256')).write_text(report['sha256'] + '  ' + apk.name + '\n')
        self.refused('cannot be read as a ZIP', sha256=report['sha256'])

    def test_the_tag_is_a_test_tag_and_never_an_app_releases(self):
        for tag in ('coh-atlas-gameplay-v14.0.21', 'coh-atlas-gameplay-v14.0.22', 'pipeline-inputs-v1', 'latest', '',
                    'odin3-test-apk-2026-12-26 --latest', 'odin3-test-apk-26-12-26', 'odin3-test-apk-2026-12-26\n', None):
            with self.subTest(tag=tag):
                self.refused('The tag must read', tag=tag)
        self.assertEqual(self.prepare(tag='odin3-test-apk-2027-01-03-2')['tag'], 'odin3-test-apk-2027-01-03-2')

    def test_nothing_is_written_over_what_is_there(self):
        self.output.mkdir()
        (self.output / 'kept.txt').write_text('kept')
        with self.assertRaisesRegex(self.tool.Refused, 'output folder must be empty'):
            self.prepare()
        self.assertEqual([path.name for path in self.output.iterdir()], ['kept.txt'])

    def test_the_files_are_checked_again_before_the_upload(self):
        plan = self.prepare()
        self.assertEqual(self.tool.files(plan, self.output),
                         {'status': 'files_as_prepared', 'tag': TAG, 'target': COMMIT, 'title': plan['title'],
                          'assets': [STORED, STORED + '.sha256', 'odin3-test-apk-build-report.json']})
        with open(self.output / STORED, 'ab') as stream:
            stream.write(b'x')
        with self.assertRaisesRegex(self.tool.Refused, 'Not the prepared file: ' + re.escape(STORED)):
            self.tool.files(plan, self.output)
        (self.output / STORED).write_bytes((self.artifact / 'COH-Atlas-Gameplay-14.0.21.apk').read_bytes())
        self.tool.files(plan, self.output)
        (self.output / 'notes.md').write_text((self.output / 'notes.md').read_text() + 'one more line\n')
        with self.assertRaisesRegex(self.tool.Refused, 'Not the prepared notes'):
            self.tool.files(plan, self.output)
        for change in ({'latest': True}, {'prerelease': False}, {'tag': 'coh-atlas-gameplay-v14.0.21'}, {'target': 'odin3'},
                       {'assets': plan['assets'][:2]}):
            with self.subTest(change=change), self.assertRaisesRegex(self.tool.Refused, 'Not a plan this script wrote'):
                self.tool.files(dict(plan, **change), self.output)

    def release(self, plan, **changes):
        shown = {'id': 1, 'tag_name': plan['tag'], 'prerelease': True, 'draft': False, 'target_commitish': plan['target'],
                 'html_url': 'https://github.com/owner/repository/releases/tag/' + plan['tag'],
                 'assets': [{'id': 10 + index, 'name': asset['name'], 'size': asset['bytes'], 'state': 'uploaded',
                             'digest': 'sha256:' + asset['sha256']} for index, asset in enumerate(plan['assets'])]}
        shown.update(changes)
        return shown

    def test_what_github_shows_afterwards_must_be_the_plan_with_the_latest_release_unmoved(self):
        plan = self.prepare()
        latest = 'coh-atlas-gameplay-v14.0.21'
        result = self.tool.confirm(plan, self.release(plan), COMMIT, latest, latest)
        self.assertEqual((result['status'], result['tag'], result['latest_release']), ('prerelease_published', TAG, latest))
        self.assertEqual([asset['name'] for asset in result['assets']], [asset['name'] for asset in plan['assets']])
        self.assertTrue(all(asset['digest_checked'] for asset in result['assets']))
        # A file GitHub gives no digest for rests on its name and size.
        bare = self.release(plan)
        for asset in bare['assets']:
            del asset['digest']
        self.assertFalse(any(asset['digest_checked'] for asset in self.tool.confirm(plan, bare, COMMIT, latest, latest)['assets']))

        def refused(pattern, release=None, commit=COMMIT, before=latest, after=latest):
            with self.assertRaisesRegex(self.tool.Refused, pattern):
                self.tool.confirm(plan, self.release(plan) if release is None else release, commit, before, after)

        refused('latest release moved', after=TAG)
        refused('latest release moved', before=TAG, after=TAG)
        refused('latest release moved', after='coh-atlas-gameplay-v14.0.20')
        refused('latest release moved', before='', after='')
        refused('not a published pre-release', release=self.release(plan, prerelease=False))
        refused('not a published pre-release', release=self.release(plan, draft=True))
        refused('another tag', release=self.release(plan, tag_name='coh-atlas-gameplay-v14.0.21'))
        refused('not at the commit', commit='0' * 40)
        shown = self.release(plan)
        refused('not the planned ones', release=dict(shown, assets=shown['assets'][:2]))
        refused('not the planned ones', release=dict(shown, assets=shown['assets'] + [dict(shown['assets'][0], name='more.apk')]))
        refused('not the planned ones', release=dict(shown, assets=[dict(shown['assets'][0], size=1)] + shown['assets'][1:]))
        refused('not the planned ones', release=dict(shown, assets=[dict(shown['assets'][0], state='starter')] + shown['assets'][1:]))
        refused('digest of ' + re.escape(STORED) + ' differs',
                release=dict(shown, assets=[dict(shown['assets'][0], digest='sha256:' + '0' * 64)] + shown['assets'][1:]))

    def test_the_commands_print_one_json_line_or_a_refusal(self):
        (self.root / 'run.json').write_text(json.dumps(self.run))
        arguments = ['prepare', '--run-json', str(self.root / 'run.json'), '--artifact', str(self.artifact),
                     '--sha256', self.sha256, '--tag', TAG, '--output', str(self.output)]
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.assertEqual(self.tool.main(arguments), 0)
        plan = json.loads(printed.getvalue())
        self.assertEqual(plan['tag'], TAG)
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.tool.main(['files', '--plan', str(self.output / 'plan.json'), '--dir', str(self.output)])
        self.assertEqual(json.loads(printed.getvalue())['status'], 'files_as_prepared')
        (self.root / 'release.json').write_text(json.dumps(self.release(plan)))
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.tool.main(['confirm', '--plan', str(self.output / 'plan.json'), '--release-json', str(self.root / 'release.json'),
                            '--tag-commit', COMMIT, '--latest-before', 'coh-atlas-gameplay-v14.0.21',
                            '--latest-after', 'coh-atlas-gameplay-v14.0.21'])
        self.assertEqual(json.loads(printed.getvalue())['status'], 'prerelease_published')
        with self.assertRaises(SystemExit) as stopped, contextlib.redirect_stdout(io.StringIO()):
            self.tool.main(arguments)                                          # the output folder is no longer empty
        self.assertEqual(stopped.exception.code, 'REFUSED: The output folder must be empty')


@unittest.skipUnless(WORKFLOW.is_file(), 'the workflow is not in this partial checkout')
class TheWorkflow(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text()
        self.check, self.publish = self.text[self.text.index('\n  check:\n'):].split('\n  publish:\n')

    def test_a_push_of_its_own_file_on_the_branch_or_a_request_starts_it_and_nothing_else(self):
        text = self.text
        self.assertIn("  push:\n    branches: ['odin3']\n    paths: ['.github/workflows/armport-odin3-test-release.yml']\n", text)
        head = text[text.index('\non:\n'):text.index('\npermissions:\n')]
        self.assertEqual(re.findall(r'^  ([a-z_]+):$', head, re.M), ['workflow_dispatch', 'push'])
        self.assertNotIn('schedule', head)
        self.assertIn('      publish:\n        description: Create the pre-release (owner-approved only); off is a dry run '
                      'that creates nothing\n        type: boolean\n        default: false\n', text)
        self.assertIn('concurrency:\n  group: armport-odin3-test-release\n  cancel-in-progress: false\n', text)

    def test_only_the_publishing_job_can_write_and_it_runs_only_when_asked(self):
        text = self.text
        self.assertIn('\npermissions:\n  contents: read\n', text)
        self.assertEqual(text.count('contents: write'), 1)
        self.assertNotIn('contents: write', self.check)
        self.assertIn("    permissions:\n      contents: read\n      actions: read\n", self.check)
        self.assertIn("    if: github.event_name == 'workflow_dispatch' && inputs.publish\n    needs: check\n", self.publish)
        self.assertIn('    permissions:\n      contents: write\n    steps:\n', self.publish)
        # The check job creates nothing: every command that changes a release is in the other job.
        for word in ('gh release create', 'gh release upload', 'gh release edit', '-X POST', '-X PATCH', '--method'):
            self.assertNotIn(word, self.check)
        self.assertEqual(text.count('persist-credentials: false'), 2)
        self.assertEqual(re.findall(r'uses: (\S+)', text),
                         ['actions/checkout@v4', 'actions/download-artifact@v4', 'actions/upload-artifact@v4',
                          'actions/checkout@v4', 'actions/download-artifact@v4'])

    def test_the_release_is_a_pre_release_that_is_never_the_latest_and_nothing_is_replaced_or_deleted(self):
        text = self.text
        self.assertEqual(text.count('gh release create'), 1)
        self.assertIn('          gh release create "$TAG" --repo "$GITHUB_REPOSITORY" --target "$target" --prerelease --latest=false \\\n'
                      '            --title "$title" --notes-file notes.md "${files[@]}"\n', self.publish)
        self.assertEqual(re.findall(r'--latest(?:=\w+)?', text.replace('--latest-before', '').replace('--latest-after', '')),
                         ['--latest=false', '--latest=false'])               # the header's sentence and the command
        for word in ('--clobber', 'gh release delete', 'gh release upload', 'gh release edit', '-X DELETE', 'git push',
                     'git tag', '--draft', 'keystore', 'COH_INTERACTIVE_KEYSTORE', 'apksigner'):
            self.assertNotIn(word, text)
        # Before: no release or draft and no tag of that name, and the latest release still the one the check saw.
        before = self.publish[:self.publish.index('gh release create')]
        self.assertIn("--jq '.[].tag_name' > \"$RUNNER_TEMP/release-tags.txt\"", before)
        self.assertIn('if grep -Fxq -- "$TAG" "$RUNNER_TEMP/release-tags.txt"; then', before)
        self.assertIn('if answer=$(gh api "repos/$GITHUB_REPOSITORY/git/ref/tags/$TAG" 2>&1 > /dev/null); then', before)
        self.assertIn('test "$(gh api "repos/$GITHUB_REPOSITORY/releases/latest" --jq .tag_name)" = '
                      '"$(cat "$RUNNER_TEMP/prerelease/latest-before.txt")"', before)
        self.assertIn('test_release.py files --plan "$RUNNER_TEMP/prerelease/plan.json" --dir "$RUNNER_TEMP/prerelease"', before)
        # After: the script's own reading of what GitHub shows.
        after = self.publish[self.publish.index('gh release create'):]
        self.assertIn('test_release.py confirm --plan "$RUNNER_TEMP/prerelease/plan.json"', after)
        self.assertIn('--latest-before "$(cat "$RUNNER_TEMP/prerelease/latest-before.txt")" --latest-after "$latest"', after)
        self.assertIn('commit=$(gh api "repos/$GITHUB_REPOSITORY/git/ref/tags/$TAG" --jq .object.sha)', after)

    def test_inputs_reach_the_shell_as_checked_values_and_the_defaults_are_the_recorded_test_apk(self):
        text = self.text
        self.assertNotRegex(text, r'run:[^\n]*\$\{\{ *inputs\.')
        blocks = re.findall(r'run: \|\n((?:          .*\n|\n)+)', text)
        self.assertTrue(blocks)
        self.assertTrue(all('${{' not in block for block in blocks))
        self.assertIn('          [[ "$APK_RUN_ID" =~ ^[0-9]{6,20}$ && "$APK_SHA256" =~ ^[0-9a-f]{64}$ ]]\n'
                      '          [[ "$TAG" =~ ^odin3-test-apk-[0-9]{4}-[0-9]{2}-[0-9]{2}(-[0-9]{1,2})?$ ]]\n'
                      '          [[ "$PUBLISH" == true || "$PUBLISH" == false ]]\n', self.check)
        sha256 = '14cfcdb9e1a566561af2e62284d4f5a0bfb570637eb8143a0546334f4355bf7a'
        self.assertIn("  APK_RUN_ID: ${{ inputs.apk_run_id || '51999893078' }}\n"
                      "  APK_SHA256: ${{ inputs.apk_sha256 || '" + sha256 + "' }}\n"
                      "  TAG: ${{ inputs.tag || 'odin3-test-apk-2026-12-26' }}\n"
                      "  PUBLISH: ${{ inputs.publish || false }}\n", text)
        self.assertIn("        default: '51999893078'\n", text)
        self.assertIn("        default: '" + sha256 + "'\n", text)
        self.assertIn('        default: odin3-test-apk-2026-12-26\n', text)
        self.assertIn('--artifact "$RUNNER_TEMP/apk" --sha256 "$APK_SHA256" --tag "$TAG" --output "$RUNNER_TEMP/prerelease"', self.check)
        # The artifact is the named run's, and its name is checked before it is used.
        self.assertIn('          [[ "$name" =~ ^coh-atlas-gameplay-[0-9]+\\.[0-9]+\\.[0-9]+-apk$ ]]\n'
                      '          echo "APK_ARTIFACT=$name" >> "$GITHUB_ENV"\n', self.check)
        self.assertIn('          name: ${{ env.APK_ARTIFACT }}\n          path: ${{ runner.temp }}/apk\n'
                      '          run-id: ${{ env.APK_RUN_ID }}\n          github-token: ${{ github.token }}\n', self.check)
        # A dry run reports a taken tag and goes on; a publishing run stops there.
        self.assertIn('if [ "$taken" = 1 ] && [ "$PUBLISH" = true ]; then echo "$TAG exists; nothing is replaced"; exit 1; fi',
                      self.check)

    def test_each_checkout_holds_what_its_job_runs(self):
        blocks = re.findall(r'sparse-checkout: \|\n((?:            /\S+\n)+)', self.text)
        self.assertEqual([block.split() for block in blocks],
                         [['/tools/android/odin3/test_release.py', '/armport/tests/test_odin3_test_release.py',
                           '/.github/workflows/armport-odin3-test-release.yml'],
                          ['/tools/android/odin3/test_release.py']])
        self.assertIn("python3 -m unittest discover -s armport/tests -p 'test_odin3_test_release.py' -v", self.check)

    @unittest.skipUnless(SCRIPT.is_file(), 'the script is not in this partial checkout')
    def test_the_workflow_and_the_script_agree_on_the_tag_and_the_names(self):
        tool = load()
        self.assertTrue(tool.TAG.fullmatch('odin3-test-apk-2026-12-26'))
        self.assertEqual(tool.APK_WORKFLOW, '.github/workflows/armport-thor-apk.yml')
        apk_workflow = WORKFLOW.with_name('armport-thor-apk.yml')
        if apk_workflow.is_file():
            # The APK workflow uploads the folder the builder writes its three files into, under the name looked for here.
            self.assertRegex(apk_workflow.read_text(), r'name: coh-atlas-gameplay-\d+\.\d+\.\d+-apk\n\s+path: out/thor/\n')
        self.assertEqual(tool.NOTES_LIMIT, 50)


if __name__ == '__main__':
    unittest.main()
