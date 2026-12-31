"""ARM64 evidence must be checked before sharing the existing save validators."""
import ast
import copy
import json
import zipfile
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'armport/app'))
import interactive_host as host
import stage_app_assets


class InteractiveEvidence(unittest.TestCase):
    def setUp(self):
        self.identity = dict(machine='ARM64', x86_bins_reused=False,
            archive_sha256='a' * 64, executable_sha256='b' * 64, client_run_id=123, data_run_id=122)
        files = {name: {'bytes': 1, 'sha256': 'c' * 64}
                 for name in host.character.host.assets_tool.PROBE_FILES | {'armport-client.zip'}}
        self.runtime = {'armport_client': self.identity, 'files': files}
        self.client = {'files': files}
        self.report = {'armport_client': dict(self.identity),
            'asset_sha256': {name: pin['sha256'] for name, pin in files.items()},
            'stages': [{'stage': 'existing', 'status': 'passed'} for _ in range(13)]}
        self.report['stages'][9] = dict(stage='armport_client_data', status='passed',
            machine='ARM64', x86_bins_reused=False, executable_sha256='b' * 64)

    def test_validated_projection_does_not_mutate_original_evidence(self):
        original = copy.deepcopy(self.report)
        projected = host.legacy_report(self.report, self.runtime, self.client)
        self.assertEqual(self.report, original)
        self.assertEqual(len(projected['stages']), 12)
        self.assertNotIn('armport-client.zip', projected['asset_sha256'])

    def test_avatar_projection_requires_exact_zero_counters(self):
        self.report['character_avatar_supplement'] = dict(
            legacy_repaired_files=0, legacy_backing_files_removed=0, archive_sha256='pinned')
        original = copy.deepcopy(self.report)
        projected = host.legacy_report(self.report, self.runtime, self.client)
        self.assertEqual(projected['character_avatar_supplement'], {'archive_sha256': 'pinned'})
        self.assertEqual(self.report, original)
        for key in ('legacy_repaired_files', 'legacy_backing_files_removed'):
            for value in (None, False, True, '0', -1, 1, 0.0):
                changed = copy.deepcopy(original)
                changed['character_avatar_supplement'][key] = value
                with self.subTest(key=key, value=value), self.assertRaisesRegex(ValueError, 'legacy repair'):
                    host.legacy_report(changed, self.runtime, self.client)
            changed = copy.deepcopy(original)
            del changed['character_avatar_supplement'][key]
            with self.assertRaisesRegex(ValueError, 'legacy repair'):
                host.legacy_report(changed, self.runtime, self.client)
        self.report['character_avatar_supplement']['unexpected'] = 1
        self.assertIn('unexpected', host.legacy_report(self.report, self.runtime, self.client)
                      ['character_avatar_supplement'])

    def test_worktree_identity_binds_data_and_verified_native_closure(self):
        import hashlib
        data = dict(format=1, source_data='/game-import/data', import_={'receipt': 'x'},
            cache_archive_sha256='c', prerequisites_archive_sha256='p',
            prerequisites_manifest_sha256='m', normalized_mtime_epoch=1767225600)
        data['import'] = data.pop('import_')
        native = dict(source_commit='s', data_commit='d', files={'exe': {'sha256': 'e'}})
        digest = hashlib.sha256(json.dumps(dict(data=data, native=native),
            sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        report = {'client_worktree': dict(data, package_sha256='z',
            content_identity_sha256=digest, worktree_key='client-work-'+digest[:24])}
        manifest = {'armport_server_native_closure': native, 'files': {
            name: {'sha256': value} for name, value in
            [('client-runtime.zip', 'z'), ('client-caches.zip', 'c'), ('client-prerequisites.zip', 'p')]}}
        self.assertEqual(host.validation_manifest(report, manifest)
            ['armport_expected_worktree_key'], 'client-work-'+digest[:24])
        for field in ('package_sha256', 'cache_archive_sha256', 'prerequisites_archive_sha256',
                      'prerequisites_manifest_sha256', 'source_data', 'content_identity_sha256', 'worktree_key'):
            bad = copy.deepcopy(report); bad['client_worktree'][field] = 'changed'
            with self.subTest(field=field), self.assertRaises(ValueError):
                host.validation_manifest(bad, manifest)
        altered = copy.deepcopy(manifest); altered['armport_server_native_closure']['data_commit'] = 'other'
        with self.assertRaises(ValueError): host.validation_manifest(report, altered)

    def test_world_metrics_validate_fresh_and_reused_staging(self):
        contract = dict(archive_pin={'bytes': 90}, file_count=3, payload_bytes=100)
        self.runtime['armport_world_contract'] = contract
        for fresh in (True, False):
            world = dict(reuse_validation='pinned_content_verification' if fresh else 'unchanged_filesystem_receipt',
                archive_read_bytes=90 if fresh else 0, decoded_files=3 if fresh else 0,
                decoded_payload_bytes=100 if fresh else 0, installed_files=3 if fresh else 0,
                reused_files=0 if fresh else 3, preparation_elapsed_seconds=0.5, archive_sha256='pinned')
            self.report['atlas_world_supplement'] = world
            projected = host.legacy_report(self.report, self.runtime, self.client)
            self.assertEqual(projected['atlas_world_supplement']['archive_sha256'], 'pinned')
            self.assertNotIn('reuse_validation', projected['atlas_world_supplement'])
            for field in ('archive_read_bytes', 'decoded_files', 'decoded_payload_bytes'):
                for value in (None, False, -1, 999):
                    bad = copy.deepcopy(self.report); bad['atlas_world_supplement'][field] = value
                    with self.assertRaises(ValueError): host.legacy_report(bad, self.runtime, self.client)
            for value in (None, False, -1, float('inf'), float('nan')):
                bad = copy.deepcopy(self.report); bad['atlas_world_supplement']['preparation_elapsed_seconds'] = value
                with self.assertRaises(ValueError): host.legacy_report(bad, self.runtime, self.client)

    def test_wrong_binary_or_incomplete_input_inventory_rejected(self):
        self.report['armport_client']['executable_sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'identity'):
            host.legacy_report(self.report, self.runtime, self.client)
        self.report['armport_client']['executable_sha256'] = 'b' * 64
        self.report['asset_sha256'].pop('armport-client.zip')
        with self.assertRaisesRegex(ValueError, 'input hashes'):
            host.legacy_report(self.report, self.runtime, self.client)

    def test_failed_or_misordered_preparation_cannot_be_removed(self):
        self.report['stages'][9]['status'] = 'failed'
        with self.assertRaisesRegex(ValueError, 'preparation'):
            host.legacy_report(self.report, self.runtime, self.client)
        self.report['stages'][9]['status'] = 'passed'
        self.report['stages'][8], self.report['stages'][9] = self.report['stages'][9], self.report['stages'][8]
        with self.assertRaisesRegex(ValueError, 'preparation'):
            host.legacy_report(self.report, self.runtime, self.client)

    def test_failure_notice_preserves_guest_cause_and_escapes_annotation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'latest-report.json').write_text(json.dumps(dict(
                failures=['client exited', 'cleanup incomplete'],
                stages=[dict(stage='client', status='failed')])))
            with zipfile.ZipFile(root / 'report.zip', 'w') as archive:
                archive.writestr('client-evidence/client-console.log',
                                 'wine: Unhandled page fault at 0x123\n')
            result = host.guest_failure_summary(root)
            self.assertEqual(result['failures'], ['client exited', 'cleanup incomplete'])
            self.assertEqual(result['failed_stages'], ['client'])
            self.assertIn('0x123', result['client_faults'][0])
            self.assertIn('%25', host.ci_notice({'error': '50% failed'}))
            self.assertNotIn('\n', host.ci_notice({'error': 'a\nb'}))

    def test_failure_detail_is_bounded_and_separate_from_the_qualified_summary(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            work, evidence = root / 'work', root / 'evidence'
            (work / 'state').mkdir(parents=True)
            evidence.mkdir()
            (work / 'state/character-logout.json').write_text(json.dumps({'action': 'quittologin', 'sent_utc_ms': 5}))
            fps = ['ARMPORT_FRAME_RATE_V1 fps=%d.00 frames=1 seconds=5.00 maxfps=30 menu=0' % n for n in range(9)]
            with zipfile.ZipFile(evidence / 'report.zip', 'w') as archive:
                archive.writestr('client-evidence/armport_stdio.txt', '\n'.join(fps + ['ArmPort dialog: Welcome! ' + 'w' * 200,
                                                                  'aborted by key: 28',
                                                                  'ArmPort login: stage 3', 'x' * 900]))
                archive.writestr('client-evidence/client-console.log',
                                 '\n'.join(['ALSA lib pcm.c:1 underrun'] * 7 + ['last line']))
                archive.writestr('client-evidence/character-atlas-console.txt', 'Player logout timer 30\nother\n')
            detail = host.failure_detail(evidence, work, {'steps': [{'action': n} for n in 'abcdef']})
            self.assertEqual(detail['logout_request']['sent_utc_ms'], 5)
            self.assertEqual(len(detail['client_fps_tail']), 3)
            self.assertTrue(detail['client_fps_tail'][-1].startswith('ARMPORT_FRAME_RATE_V1 fps=8.00'))
            self.assertEqual(len(detail['client_stdio_tail'][-1]), 160)
            self.assertEqual((detail['client_dialogs']['count'], len(detail['client_dialogs']['last'][0])), (1, 120))
            # The stock client cancelling its own logout (before patch 0127) is visible.
            self.assertEqual(detail['client_logout_keys'], {'kept': 0, 'aborted': 1, 'kept_last': [],
                                                            'aborted_last': ['aborted by key: 28']})
            self.assertEqual(detail['client_console_audio']['count'], 7)
            self.assertEqual(len(detail['client_console_audio']['first']), 4)
            self.assertEqual(detail['client_console_tail'][-1], 'last line')
            self.assertEqual(detail['atlas_logout_lines'], ['Player logout timer 30'])
            self.assertEqual(len(detail['observer_last_steps']), 4)
            self.assertNotIn('stock_travel_resends', detail)
            # 0.13.79: a trip's travel command typed again (run 44732475821 lost one) is in the detail and the log line.
            resends = [{'map_id': 1, 'keys': 'enter', 'seconds_after_submit': 300.4},
                       {'map_id': 1, 'keys': 'command_and_enter', 'seconds_after_submit': 450.2}]
            observer = {'interaction_script': {'steps': [], 'stock_travel_resends': resends, 'stock_travel_arrivals': [
                {'epoch': 1, 'current_map_id': 101, 'host_seconds': 16.2}]}}
            self.assertEqual(host.failure_detail(evidence, work, observer)['stock_travel_resends'],
                             [str(item) for item in resends])
            # 14.0.22 (runs 52705008836 and 52712463827: a client that stopped for minutes at its first frame in
            # the world): the frame-rate windows that were not ordinary ones, and its words before the lost link.
            none = [None, None, None, None]
            self.assertEqual(detail['client_slow_windows'], {'windows': 9, 'slow': 3, 'first': [[0, 0.0, 5.0] + none, [1, 1.0, 5.0] + none,
                                                                                                 [2, 2.0, 5.0] + none]})
            self.assertNotIn('client_stdio_before_lost', detail)
            self.assertNotIn('client_stdio_in_slow_windows', detail)
            self.assertEqual(detail['client_stuck'], {'asked': False, 'lines': 0, 'first': [], 'last': []})
            marks = 'engine_update/engine_update_net/commCheck/SERVER_UPDATE'
            stalled = (['ARMPORT_STUCK_V1 on=1'] + ['ARMPORT_FRAME_RATE_V1 fps=9.02 frames=46 seconds=5.10 maxfps=9 menu=10'] * 4
                       + ['GEO: Missing .geo file x.geo', 'ArmPort dialog: Welcome!', 'ArmPort zone: 7570 ready.sent  tid=376']
                       + ['ARMPORT_STUCK_V1 seconds=%d depth=4 skipped=0 phases=%s' % (seconds, marks) for seconds in range(10, 440, 10)]
                       + ['ARMPORT_STUCK_V1 ended seconds=427',
                          'ARMPORT_FRAME_RATE_V1 fps=0.01 frames=5 seconds=431.25 maxfps=9 menu=0',
                          'ARMPORT_WORKER_V1 seconds=431.25 worker_sleeps=46 worker_spin_hits=92 cpu_user_ms=429870 cpu_kernel_ms=310',
                          'quitToLogin: Lost connection to server',
                          'ARMPORT_FRAME_RATE_V1 fps=9.02 frames=46 seconds=5.10 maxfps=9 menu=10'])
            other = root / 'evidence-of-a-stall'
            other.mkdir()
            with zipfile.ZipFile(other / 'report.zip', 'w') as archive:
                archive.writestr('client-evidence/armport_stdio.txt', '\n'.join(stalled))
            stall = host.failure_detail(other, work, {'steps': []})
            # ... with the processor time of that window (this client computed through it) and the worker
            # threads' sleeps and spin hits in it.
            self.assertEqual(stall['client_slow_windows'], {'windows': 6, 'slow': 1, 'first': [[4, 0.01, 431.25, 429870, 310, 46, 92]]})
            self.assertEqual(stall['client_stdio_before_lost'], ['GEO: Missing .geo file x.geo', 'ArmPort zone: 7570 ready.sent  tid=376'])
            # 14.0.22 (client patch 0154): what the client wrote in the long window other than its periodic
            # lines, and where its main thread was: the first six lines of the watchdog and the last three.
            self.assertEqual(stall['client_stdio_in_slow_windows'], [{'window': 4, 'lines': 2, 'first': [
                'GEO: Missing .geo file x.geo', 'ArmPort zone: 7570 ready.sent  tid=376'], 'last': []}])
            self.assertEqual((stall['client_stuck']['asked'], stall['client_stuck']['lines']), (True, 44))
            self.assertEqual(stall['client_stuck']['first'][0], 'ARMPORT_STUCK_V1 seconds=10 depth=4 skipped=0 phases=' + marks)
            self.assertEqual(len(stall['client_stuck']['first']), 6)
            self.assertEqual(stall['client_stuck']['last'], ['ARMPORT_STUCK_V1 seconds=420 depth=4 skipped=0 phases=' + marks,
                                                             'ARMPORT_STUCK_V1 seconds=430 depth=4 skipped=0 phases=' + marks,
                                                             'ARMPORT_STUCK_V1 ended seconds=427'])
            # The same lines in a session's own notice: one episode, its length and its marks.
            self.assertEqual(host.client_stuck('\n'.join(stalled)), {'format': 1, 'asked': True, 'episodes': 1, 'longest_seconds': 430, 'first': [
                {'seconds': 430, 'lines': 43, 'depth': 4, 'phases': marks, 'ended': True}]})
            self.assertNotIn('drawing_in_longest', stall['client_stuck'])
            # The sixth build's client also says where the thread that draws is (run 52835468230: the main
            # thread waited 222 s for it). Those lines are in the details of the longest such time, and
            # none of them is taken for the client's own words in the window or before the lost link.
            waited, waiting = [], 'engine_update/gfxUpdateFrame/gfxDrawFinishFrame/windowUpdate/while_frames_buffered_'
            for seconds in range(10, 230, 10):
                waited += ['ARMPORT_STUCK_V1 seconds=%d depth=5 skipped=0 phases=%s' % (seconds, waiting),
                           'ARMPORT_STUCK_RT_V1 seconds=%d command=32 for_ms=%d done=4711 cpu_ms=%d main_ms=900 render_ms=%d '
                           'busy=32:9990:1,21:4:300,0:0:0 depth=1 skipped=0 phases=modelDrawDirect' % (seconds, seconds * 1000, seconds * 1010, seconds * 1000),
                           'ARMPORT_STUCK_PC_V1 seconds=%d thread=render places=3 stack=exe+0x231a94,exe+0x231b00,opengl32.dll+0x1234' % seconds]
                if seconds <= 30:
                    waited.append('ARMPORT_STUCK_REG_V1 seconds=%d thread=render sp=7ffe0010 x=%s' % (seconds, ','.join('%x' % i for i in range(31))))
                waited.append('ARMPORT_STUCK_PC_V1 seconds=%d thread=main places=2 stack=ntdll.dll+0x10,exe+0x500' % seconds)
            third = root / 'evidence-of-a-wait'
            third.mkdir()
            with zipfile.ZipFile(third / 'report.zip', 'w') as archive:
                archive.writestr('client-evidence/armport_stdio.txt', '\n'.join(stalled[:8] + waited + ['ARMPORT_STUCK_V1 ended seconds=222'] + stalled[-4:]))
            wait = host.failure_detail(third, work, {'steps': []})
            self.assertEqual(wait['client_stdio_in_slow_windows'], stall['client_stdio_in_slow_windows'])
            self.assertEqual(wait['client_stdio_before_lost'], stall['client_stdio_before_lost'])
            self.assertEqual((wait['client_stuck']['lines'], wait['client_stuck']['first'][0]),
                             (23, 'ARMPORT_STUCK_V1 seconds=10 depth=5 skipped=0 phases=' + waiting))
            drawing = wait['client_stuck']['drawing_in_longest']
            self.assertEqual(sorted(drawing), ['main_scan', 'main_stack', 'other_scan', 'other_stack', 'registers', 'render', 'render_scan',
                                               'render_stack', 'seconds', 'threads'])
            self.assertEqual([drawing[key] for key in ('render_scan', 'main_scan', 'threads', 'other_stack', 'other_scan')], [[]] * 5)   # that client wrote none
            self.assertEqual((drawing['seconds'], [row.split(' ')[0] for row in drawing['render']]),
                             (220, ['seconds=10', 'seconds=20', 'seconds=30', 'seconds=40', 'seconds=210', 'seconds=220']))
            self.assertEqual(drawing['render'][0], 'seconds=10 command=32 for_ms=10000 done=4711 cpu_ms=10100 main_ms=900 render_ms=10000 '
                                                   'busy=32:9990:1,21:4:300,0:0:0 depth=1 skipped=0 phases=modelDrawDirect')
            self.assertEqual((drawing['render_stack'][0], drawing['render_stack'][-1], len(drawing['render_stack'])),
                             ('seconds=10 exe+0x231a94,exe+0x231b00,opengl32.dll+0x1234', 'seconds=220 exe+0x231a94,exe+0x231b00,opengl32.dll+0x1234', 6))
            self.assertEqual((drawing['main_stack'][0], len(drawing['main_stack'])), ('seconds=10 ntdll.dll+0x10,exe+0x500', 6))
            self.assertEqual([row[:36] for row in drawing['registers']], ['seconds=%d thread=render sp=7ffe0010' % seconds for seconds in (10, 20, 30)])
            # A session's notice has the drawing thread at an episode's first line and at its latest.
            episode = host.client_stuck('\n'.join(waited))['first'][0]
            self.assertEqual((episode['seconds'], episode['phases'], episode['render'][:34], episode['render_last'][:36]),
                             (220, waiting, 'seconds=10 command=32 for_ms=10000', 'seconds=220 command=32 for_ms=220000'))
            self.assertEqual((episode['render_stack'], episode['main_stack_last']),
                             ('seconds=10 exe+0x231a94,exe+0x231b00,opengl32.dll+0x1234', 'seconds=220 ntdll.dll+0x10,exe+0x500'))
            two = host.client_stuck('\n'.join(['ARMPORT_STUCK_V1 seconds=10 depth=2 skipped=0 phases=a/b',
                                               'ARMPORT_STUCK_V1 seconds=20 depth=3 skipped=0 phases=a/b/c',
                                               'ARMPORT_STUCK_V1 ended seconds=25', 'ARMPORT_STUCK_V1 ended seconds=99',
                                               'ARMPORT_STUCK_V1 seconds=10 depth=0 skipped=0 phases=-',
                                               ' ARMPORT_STUCK_V1 seconds=20 depth=0 skipped=0 phases=-',
                                               'ARMPORT_STUCK_V1 seconds=20 depth=0 skipped=0 phases=two words']))
            self.assertEqual(two, {'format': 1, 'asked': False, 'episodes': 2, 'longest_seconds': 25, 'first': [
                {'seconds': 25, 'lines': 2, 'depth': 2, 'phases': 'a/b', 'ended': True, 'phases_last': 'a/b/c'},
                {'seconds': 10, 'lines': 1, 'depth': 0, 'phases': '-', 'ended': False}]})
            self.assertEqual(host.client_stuck('nothing'), {'format': 1, 'asked': False, 'episodes': 0, 'longest_seconds': 0, 'first': []})
            notices = host.timing_notices({'reopen': {'client_stuck': host.client_stuck('\n'.join(stalled))},
                                           'creation': {'client_stuck': host.client_stuck('nothing')}}, True, True)
            self.assertEqual([line.split('::', 2)[1].split('title=')[-1] for line in notices if 'client_stuck' in line],
                             ['ArmPort M4 client stuck reopen'])
            line = host.travel_input_line(observer, 'reopen')
            self.assertTrue(line.startswith('TRAVEL_INPUT_V1 {'))
            self.assertEqual(json.loads(line.split(' ', 1)[1]), {'format': 1, 'session': 'reopen', 'resends': resends,
                                                                 'arrival_seconds': [16.2]})
            self.assertEqual(json.loads(host.travel_input_line(None, 'reopen').split(' ', 1)[1]),
                             {'format': 1, 'session': 'reopen', 'resends': None, 'arrival_seconds': None})
            # The qualified per-session summary keeps exactly its three keys.
            (evidence / 'latest-report.json').write_text(json.dumps({'failures': [], 'stages': []}))
            self.assertEqual(set(host.guest_failure_summary(evidence)), {'failures', 'failed_stages', 'client_faults'})
            # 0.13.94: only beside a failure, the titles the client's window had.
            (evidence / 'latest-report.json').write_text(json.dumps({'failures': ['window gone'], 'stages': [],
                'observed_windows': [{'title': 'City of Heroes : x  PID: 7'}, 'not a row']}))
            failed = host.guest_failure_summary(evidence)
            self.assertEqual((failed['failures'], failed['window_titles']), (['window gone'], ['City of Heroes : x  PID: 7']))

    def test_current_helpers_import_from_retained_donor_closure(self):
        tree = ast.parse((ROOT / 'tools/android/interactive/prepare_assets.py').read_text())
        names = next(ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
                     and any(isinstance(target, ast.Name) and target.id == 'GUEST_SCRIPTS' for target in node.targets))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in set(names) | set(stage_app_assets.GUEST_DEPENDENCIES):
                shutil.copyfile(ROOT / 'android/guest' / name, root / name)
            for name in ('armport_interactive.py', 'armport_client_package.py', 'client_stdio.py'):
                shutil.copyfile(ROOT / 'armport/app' / name, root / name)
            subprocess.run([sys.executable, '-I', '-c',
                'import sys; sys.path.insert(0,sys.argv[1]); import character_creation_diagnostic, '
                'character_reopen_diagnostic, armport_interactive', temporary], check=True)



class ZoneDiagnostics(unittest.TestCase):
    """Failed stock-travel runs print what the DbServer, zone servers and logs said, in bounded parts."""
    def test_parts_carry_signal_lines_and_stay_under_the_annotation_limit(self):
        import io
        with tempfile.TemporaryDirectory() as temporary:
            evidence = Path(temporary)
            inner = io.BytesIO()
            with zipfile.ZipFile(inner, 'w') as archive:
                archive.writestr('logs/dbserver/error_2026-11-05.log',
                                 '261105 23:00:00 -1 COMMAND: ALTER\n261105 23:01:00 1 MapXfer(1/1 : 101) failed\n')
            with zipfile.ZipFile(evidence / 'report.zip', 'w') as archive:
                archive.writestr('client-evidence/local-dbserver-console.txt',
                                 "Can't connect to dbserver\nDbServer Ready.\n0x3000:1: Token\n"
                                 "Received connection from a MapServer with an invalid cookie (2, expected 3)\n")
                archive.writestr('client-evidence/character-atlas-console.txt',
                                 '[DEBUG] \tReading Car.txt\nError: dbAsyncMapMoveEx failed\n')
                archive.writestr('client-evidence/character-zoning-map-101-console.txt',
                                 ''.join('noise %s\n' % ('x' * 150) for _ in range(400)) + 'Connected to dbserver\n')
                archive.writestr('client-evidence/character-server-logs.zip', inner.getvalue())
            parts = host.zone_diagnostics(evidence)
        self.assertTrue(parts and all(len(json.dumps(part)) <= 3800 for part in parts))
        merged = {key: value for part in parts for key, value in part.items()}
        self.assertEqual(merged['dbserver_console'][-1][:40], 'Received connection from a MapServer wit')
        self.assertNotIn("Can't connect to dbserver", json.dumps(merged))
        self.assertEqual(merged['atlas_signal'], ['Error: dbAsyncMapMoveEx failed'])
        self.assertEqual(merged['character-zoning-map-101_signal'], ['Connected to dbserver'])
        self.assertEqual(merged['server_logs_signal'], ['error: 261105 23:01:00 1 MapXfer(1/1 : 101) failed'])
        self.assertEqual(host.zone_diagnostics(Path('/nonexistent')), [{'read_error': host.zone_diagnostics(
            Path('/nonexistent'))[0]['read_error']}])


if __name__ == '__main__':
    unittest.main()
