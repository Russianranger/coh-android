"""The two scripts that put the app's Java on an Android emulator (the odin3 branch).

tools/android/odin3/emulator_apk.py makes a test APK from a published APK and a checkout's
Java; emulator_check.py drives it and writes down what Android does. Neither can be run for
real here (no SDK, no emulator), so their own logic is tested: what goes into the test APK,
how log lines and system dumps are read, and the whole sequence against a scripted stand-in.
The stand-in is not a model of Android. What Android does is what the workflow's run shows.
"""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import platform
import re
import shutil
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / 'tools/android/odin3'
WORKFLOW = ROOT / '.github/workflows/armport-odin3-android.yml'
PUBLISHED_APK_SHA256 = 'cab2ae851aaf6774e4645ff6f0346f35ce0dc23b24f6f2649106b4d34f9d9e9d'    # 14.0.21, 94,560,934 bytes


def load(name):
    spec = importlib.util.spec_from_file_location('coh_odin3_' + name, SCRIPTS / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless((SCRIPTS / 'emulator_apk.py').is_file(), 'the odin3 scripts are not in this partial checkout')
class TheTestApk(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.apk = load('emulator_apk')

    def base(self, folder, extra=()):
        path = Path(folder) / 'base.apk'
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('AndroidManifest.xml', b'binary manifest', compress_type=zipfile.ZIP_DEFLATED)
            archive.writestr('classes.dex', b'published dex', compress_type=zipfile.ZIP_DEFLATED)
            archive.writestr('resources.arsc', b'table' * 40, compress_type=zipfile.ZIP_STORED)
            archive.writestr('lib/arm64-v8a/libproot.so', b'\x7fELF arm64' * 30, compress_type=zipfile.ZIP_DEFLATED)
            archive.writestr('assets/runtime/runtime-manifest.json', b'{}', compress_type=zipfile.ZIP_DEFLATED)
            archive.writestr('META-INF/CERT.RSA', b'the release signature')
            archive.writestr('META-INF/MANIFEST.MF', b'digests')
            for name, data in extra:
                archive.writestr(name, data)
        return path

    def test_only_the_dex_the_signature_and_one_library_differ_from_the_published_apk(self):
        with tempfile.TemporaryDirectory() as folder:
            base = self.base(folder)
            dex, stub, out = Path(folder) / 'new.dex', Path(folder) / 'stub.so', Path(folder) / 'out.apk'
            dex.write_bytes(b'dex from the checkout')
            stub.write_bytes(b'\x7fELF stub')
            self.assertEqual(self.apk.assemble(base, dex, stub, out), 4)
            with zipfile.ZipFile(base) as before, zipfile.ZipFile(out) as after:
                self.assertEqual(sorted(after.namelist()), sorted(
                    ['AndroidManifest.xml', 'resources.arsc', 'lib/arm64-v8a/libproot.so', 'assets/runtime/runtime-manifest.json',
                     'classes.dex', 'lib/x86_64/libcohemulatorstub.so']))
                for name in ('AndroidManifest.xml', 'resources.arsc', 'lib/arm64-v8a/libproot.so', 'assets/runtime/runtime-manifest.json'):
                    self.assertEqual(after.read(name), before.read(name))
                    self.assertEqual(after.getinfo(name).compress_type, before.getinfo(name).compress_type)
                self.assertEqual(after.read('classes.dex'), b'dex from the checkout')
                self.assertEqual(after.read('lib/x86_64/libcohemulatorstub.so'), b'\x7fELF stub')
                self.assertFalse([name for name in after.namelist() if name.startswith('META-INF/')])   # unsigned until signed anew

    def test_a_base_that_is_not_the_one_arm64_app_is_refused(self):
        for extra, words in (((('lib/x86_64/libother.so', b'x'),), 'already has x86 libraries'),
                             ((('classes2.dex', b'x'),), 'more than one DEX'),
                             ((('classes.dex', b'again'),), 'no single classes.dex')):
            with self.subTest(words), tempfile.TemporaryDirectory() as folder:
                with contextlib.redirect_stderr(io.StringIO()):
                    import warnings
                    with warnings.catch_warnings():
                        warnings.simplefilter('ignore')       # the duplicate member is the point of the third case
                        base = self.base(folder, extra)
                dex = Path(folder) / 'new.dex'
                dex.write_bytes(b'd')
                with self.assertRaises(SystemExit) as refused:
                    self.apk.assemble(base, dex, dex, Path(folder) / 'out.apk')
                self.assertIn(words, str(refused.exception))

    def test_the_script_checks_its_inputs_before_it_builds_anything(self):
        with tempfile.TemporaryDirectory() as folder:
            base = self.base(folder)
            arguments = ['--base-apk', str(base), '--android-jar', str(base), '--build-tools', folder, '--output', str(Path(folder) / 'out.apk')]
            with self.assertRaises(SystemExit) as refused:
                self.apk.main(arguments + ['--base-sha256', '0' * 64])
            self.assertIn('differs from its checksum', str(refused.exception))
            import hashlib
            digest = hashlib.sha256(base.read_bytes()).hexdigest()
            with self.assertRaises(SystemExit) as refused:
                self.apk.main(arguments + ['--base-sha256', digest])
            self.assertIn('missing SDK tool', str(refused.exception))
            (Path(folder) / 'out.apk').write_bytes(b'x')
            with self.assertRaises(SystemExit) as refused:
                self.apk.main(arguments + ['--base-sha256', digest])
            self.assertIn('fresh output path', str(refused.exception))
            with self.assertRaises(SystemExit) as refused:
                self.apk.release_builder(Path(folder))
            self.assertIn('no release builder', str(refused.exception))

    @unittest.skipUnless(platform.machine() == 'x86_64' and shutil.which('cc'), 'needs an x86_64 host with a C compiler')
    def test_the_added_library_is_a_real_x86_64_library(self):
        with tempfile.TemporaryDirectory() as folder:
            data = self.apk.stub_library(Path(folder)).read_bytes()
        self.assertEqual(data[:6], b'\x7fELF\x02\x01')                       # 64-bit, little-endian
        self.assertEqual(int.from_bytes(data[16:18], 'little'), 3)           # a shared object
        self.assertEqual(int.from_bytes(data[18:20], 'little'), 62)          # x86-64
        self.assertIn(b'coh_emulator_test_stub', data)

    @unittest.skipUnless(all((ROOT / part).exists() for part in ('armport/app/build_thor_apk.py', 'android/atlas', 'android/app',
                                                                  'android/zoning', 'android/recovery', 'tools/package_reference_runtime.py')),
                         'the release builder and all its sources are not in this partial checkout')
    def test_the_java_compiled_is_the_set_a_release_compiles(self):
        builder = self.apk.release_builder(ROOT)
        with tempfile.TemporaryDirectory() as folder:
            sources = builder.java_sources(ROOT / 'android/interactive/src/main', Path(folder))
        names = {path.name for path in sources}
        self.assertLessEqual({'ClientService.java', 'ClientRuntime.java', 'ClientDevice.java', 'DiagnosticRuntime.java', 'TarExtractor.java'}, names)
        self.assertEqual(len(sources), 25 + len(builder.ADDED_JAVA_SOURCES))


THREADTIME = '12-26 07:01:02.123  1234  1300 '


class Clock:
    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


@unittest.skipUnless((SCRIPTS / 'emulator_check.py').is_file(), 'the odin3 scripts are not in this partial checkout')
class TheCheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.check = load('emulator_check')

    def world(self, handles, top_counts, durations):
        check = self.check

        class World(check.Device):
            """Assumptions written down, to run the sequence end to end. Not a model of Android."""
            def __init__(self, clock):
                self.base, self.log_path, self.log_process, self.log_offset = ['adb'], None, None, 0
                self.clock, self.limit = clock, 20.0
                self.top = self.foreground = self.started = self.exhausted = False
                self.process, self.pending, self.calls, self.serial = '', [], [], 4000
                self.deadline = self.ends_at = self.crash_at = self.promise_at = None

            def log(self, text):
                self.pending.append(THREADTIME + text)

            def crash(self, reason):
                self.log('E AndroidRuntime: FATAL EXCEPTION: main')
                self.log('E AndroidRuntime: Process: %s, PID: %s' % (check.PACKAGE, self.process))
                self.log('E AndroidRuntime: android.app.RemoteServiceException: ' + reason)
                self.log('I ActivityManager: Process %s (pid %s) has died: fg  SVC' % (check.PACKAGE, self.process))
                self.process, self.top, self.foreground, self.started = '', False, False, False
                self.deadline = self.ends_at = None

            def advance(self):
                now = self.clock.now
                if self.deadline is not None and now >= self.deadline and self.foreground:
                    self.deadline, self.exhausted = None, True
                    self.log('E ActivityManager: FGS (dataSync) timed out: ServiceRecord{1 u0 %s}' % check.SERVICE)
                    if handles:
                        self.log('W CohClient: foreground_service_timeout type=1 start_id=1 busy=true ui_visible=%s' % str(self.top).lower())
                        self.foreground, self.ends_at = False, now + 3
                    else:
                        self.crash_at = now + 10
                if self.ends_at is not None and now >= self.ends_at:
                    self.foreground, self.started, self.ends_at, self.deadline = False, False, None, None
                if self.crash_at is not None and now >= self.crash_at:
                    self.crash_at = None
                    if self.foreground:
                        self.crash('A foreground service of type dataSync did not stop within its timeout: ' + check.SERVICE)
                if self.promise_at is not None and now >= self.promise_at:
                    self.promise_at = None
                    self.crash('Context.startForegroundService() did not then call Service.startForeground(): ServiceRecord{2}')

            def enter_foreground(self, seconds):
                if self.exhausted:
                    self.log('W ActivityManager: Time limit already exhausted for foreground service type dataSync')
                elif self.process and not self.started:
                    self.foreground = self.started = True
                    self.log('I ActivityManager: Background started FGS: Allowed [callingPackage: %s; callingUid: 10210; uidState: TOP]' % check.PACKAGE)
                    self.ends_at = self.clock.now + seconds
                    self.deadline = self.clock.now + self.limit if top_counts or not self.top else None

            def adb(self, *arguments, timeout=120):
                self.clock.now += 0.2
                self.advance()
                self.calls.append(' '.join(arguments))
                if arguments[0] == 'install':
                    return 'Performing Streamed Install\nSuccess'
                if arguments[0] == 'uninstall':
                    self.__init__(self.clock)
                    return 'Success'
                if arguments[0] == 'push':
                    return '%s: 1 file pushed, 0 skipped. 95.1 MB/s' % arguments[1]
                if arguments[0] != 'shell':
                    return ''
                text = arguments[1]
                if text.startswith('am start -W'):
                    self.top = True
                    if not self.process:
                        self.serial += 1
                        self.process = str(self.serial)
                        if handles:
                            self.log('I CohDevice: {"android_sdk":35,"page_bytes":4096,"model":"sdk_gphone64_x86_64"}')
                    return 'Starting: Intent { cmp=%s }\nStatus: ok' % check.ACTIVITY
                if 'KEYCODE_HOME' in text:
                    self.top, self.exhausted = False, False              # leaving the top is what renews the allowance here
                    if self.foreground:
                        self.deadline = self.clock.now + self.limit
                    return ''
                if text.startswith('am startservice') and ' -a coh.client.IMPORT -d file://' in text:
                    self.enter_foreground(durations[text.rsplit('/', 1)[1][:-len('.zip')]])
                    return 'Starting service: Intent { act=coh.client.IMPORT dat=file:///... cmp=%s }' % check.SERVICE
                if text.startswith('am startservice') and text.endswith('SETUP'):
                    self.enter_foreground(1.5)                          # refused by the app at once: parts are missing
                    return 'Starting service: Intent { act=coh.client.SETUP cmp=%s }' % check.SERVICE
                if text.startswith('am start-foreground-service') and text.endswith('CREATE'):
                    if not handles:                                   # the published Java has no such refusal: it starts
                        self.foreground = self.started = True
                        self.ends_at = self.clock.now + 4
                    return 'Starting service: Intent { act=coh.client.CREATE }'
                if text.startswith('am start-foreground-service'):
                    self.promise_at = self.clock.now + 30
                    return 'Starting service: Intent { act=coh.client.RUN }'
                if text.startswith('dumpsys activity services'):
                    if not self.process:
                        return 'ACTIVITY MANAGER SERVICES (dumpsys activity services)\n  (nothing)'
                    return ('  * ServiceRecord{1a2b u0 %s}\n    isForeground=%s foregroundId=1 types=0x00000001 foregroundNoti=Notification()\n'
                            '    startRequested=%s delayedStop=false' % (check.SERVICE, str(self.foreground).lower(), str(self.started).lower()))
                if text.startswith('pidof'):
                    return self.process
                if text.startswith('stat -c %u:%g'):
                    return '10210:10210'
                if text.startswith('ls -Zd'):
                    return 'u:object_r:app_data_file:s0:c210,c256,c512,c768 ' + check.APP_DATA
                if text.startswith('cat ' + check.UI_FILE):
                    return ('<?xml version="1.0"?><hierarchy rotation="1"><node text="" class="android.widget.FrameLayout" enabled="true" bounds="[0,0][2400,1080]">'
                            '<node text="Set up runtime" class="android.widget.Button" enabled="true" bounds="[10,10][300,90]"/></node></hierarchy>')
                if 'ResumedActivity' in text:
                    return '  topResumedActivity=ActivityRecord{9 u0 %s t12}' % check.ACTIVITY
                return ''

            def picture(self):
                return b'\x89PNG\r\n\x1a\n' + bytes(range(256)) * 40

            def start_log(self):
                self.pending = []

            def stop_log(self):
                pass

            def new_log_lines(self):
                lines, self.pending = self.pending, []
                return lines

        return World

    def run_check(self, handles, top_counts, pictures=False, page_bytes=4096, durations=None, parts=('base', 'zones')):
        clock, real = Clock(), self.check.time
        self.check.time = clock
        try:
            self.device = world = self.world(handles, top_counts, durations or {'base': 22.0, 'zones': 60.0})(clock)
            run = self.check.Check(world, 'odin3' if handles else 'control', 20000, pictures=pictures, page_bytes=page_bytes, parts=parts)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                summary = run.run('test.apk')
                run.print_log()
        finally:
            self.check.time = real
        return summary, run, output.getvalue(), clock.now - 1000.0

    def test_log_lines_are_told_apart(self):
        package, classify = self.check.PACKAGE, self.check.classify
        cases = {
            'W CohClient: foreground_service_timeout type=1 start_id=1 busy=true ui_visible=false': 'app_timeout',
            'I CohDevice: {"manufacturer":"Google","page_bytes":4096}': 'device_readings',
            'E ActivityManager: FGS (dataSync) timed out: ServiceRecord{c0ffee u0 %s/.ClientService c:%s}' % (package, package): 'system_timeout',
            'E AndroidRuntime: android.app.RemoteServiceException$ForegroundServiceDidNotStopInTimeException: A foreground service of type '
            'dataSync did not stop within its timeout: ComponentInfo{%s/%s.ClientService}' % (package, package): 'did_not_stop',
            'E AndroidRuntime: android.app.RemoteServiceException$ForegroundServiceDidNotStartInTimeException: Context.startForegroundService() '
            'did not then call Service.startForeground(): ServiceRecord{1 u0 %s/.ClientService}' % package: 'did_not_start',
            'E AndroidRuntime: Caused by: android.app.ForegroundServiceStartNotAllowedException: Time limit already exhausted for foreground '
            'service type dataSync': 'exhausted',
            'W ActivityManager: Background started FGS: Disallowed [callingPackage: x; ForegroundServiceStartNotAllowedException]': 'start_not_allowed',
            'E ActivityManager: ANR in %s' % package: 'anr',
            'E AndroidRuntime: FATAL EXCEPTION: main': 'fatal',
            'E AndroidRuntime: Process: %s, PID: 4242' % package: 'fatal',
            'E AndroidRuntime: \tat android.app.ActivityThread.main(ActivityThread.java:8177)': 'crash_detail',
            'I ActivityManager: Process %s (pid 4242) has died: fg  TOP' % package: 'died',
            'I ActivityManager: Killing 4242:%s/u0a190 (adj 0): crash' % package: 'died',
            'D ActivityManager: Stop FGS timeout: ServiceRecord{c0ffee u0 other/.Service}': 'fgs',
            # As the first run printed them: the service's own entry into the foreground state, allowed ...
            'I ActivityManager: Background started FGS: Allowed [callingPackage: %s; callingUid: 10210; uidState: TOP ; uidBFSL: [BFSL]; '
            'intent: Intent { cmp=%s/.ClientService }; code:PROC_STATE_TOP; tempAllowListReason:<null>; targetSdkVersion:35' % (package, package): 'fgs_allowed',
            'W ActivityManager: Background started FGS: Disallowed [callingPackage: %s; callingUid: 10210; uidState: SVC ; code:DENIED' % package: 'fgs_denied',
            # ... and a start made by the test's own shell, which is not the app's.
            'I ActivityManager: Background started FGS: Allowed [callingPackage: com.android.shell; callingUid: 0; uidState: NONE; '
            'intent: Intent { act=coh.client.RUN cmp=%s/.ClientService }; code:SYSTEM_UID' % package: 'fgs',
            'I ActivityTaskManager: START u0 {cmp=%s/.ClientActivity} with LAUNCH_SINGLE_TOP' % package: 'app',
            'D WifiService: scan results available': None,
        }
        for line, kind in cases.items():
            self.assertEqual(classify(THREADTIME + line), kind, line)

    def test_the_services_state_is_read_from_the_systems_dump(self):
        state = self.check.service_state
        dump = '''ACTIVITY MANAGER SERVICES (dumpsys activity services)
  User 0 active services:
  * ServiceRecord{8a6f3f1 u0 io.github.russianranger.cohclientinteractive/.ClientService c:io.github.russianranger.cohclientinteractive}
    intent={act=coh.client.SETUP cmp=io.github.russianranger.cohclientinteractive/.ClientService}
    isForeground=true foregroundId=1 types=0x00000001 foregroundNoti=Notification(channel=client)
    startRequested=true delayedStop=false stopIfKilled=true callStart=true lastStartId=1
'''
        self.assertEqual(state(dump), {'record': True, 'foreground': True, 'started': True, 'types': '0x00000001'})
        self.assertEqual(state(dump.replace('isForeground=true', 'isForeground=false').replace('startRequested=true', 'startRequested=false')),
                         {'record': True, 'foreground': False, 'started': False, 'types': '0x00000001'})
        self.assertEqual(state('ACTIVITY MANAGER SERVICES (dumpsys activity services)\n  (nothing)\n'),
                         {'record': False, 'foreground': False, 'started': False, 'types': None})
        self.assertEqual(state(''), {'record': False, 'foreground': False, 'started': False, 'types': None})

    def test_the_screen_and_the_apps_readings_are_read_or_reported_unreadable(self):
        texts = self.check.ui_texts('<hierarchy><node text="" class="a.B"><node text=" Stopped by Android " class="android.widget.TextView" '
                                    'enabled="true" bounds="[0,0][5,5]"/><node text="Play" class="android.widget.Button" enabled="false" bounds="[1,1][2,2]"/></node></hierarchy>')
        self.assertEqual(texts, [{'text': 'Stopped by Android', 'class': 'TextView', 'enabled': True, 'bounds': '[0,0][5,5]'},
                                 {'text': 'Play', 'class': 'Button', 'enabled': False, 'bounds': '[1,1][2,2]'}])
        self.assertIsNone(self.check.ui_texts('ERROR: could not get idle state.'))
        self.assertEqual(len(self.check.ui_texts('<h>' + '<node text="x"/>' * 200 + '</h>')), 80)
        readings = self.check.device_readings
        self.assertEqual(readings([THREADTIME + 'I CohDevice: {"page_bytes":4096,"cpu_parts":[{"part":"0x001"}]}']),
                         {'page_bytes': 4096, 'cpu_parts': [{'part': '0x001'}]})
        self.assertEqual(readings([THREADTIME + 'I CohDevice: {"page_bytes":40']), {'unparsed': '{"page_bytes":40'})
        self.assertIsNone(readings([THREADTIME + 'I Other: {}']))

    def test_the_sequence_where_the_app_answers_the_limit(self):
        summary, run, output, seconds = self.run_check(handles=True, top_counts=False)
        self.assertEqual(summary, {
            'label': 'odin3', 'limit_ms': 20000, 'parts': ['base', 'zones'], 'device_readings_logged': True,
            'on_top_entered_foreground': True, 'on_top_seconds': summary['on_top_seconds'],
            'on_top_timeout': False, 'on_top_crash': [], 'on_top_restart_accepted': None,
            'background_entered_foreground': True, 'background_timeout': True, 'background_crash': [],
            'return_accepted': False, 'leave_return_accepted': True, 'first_hero_crash': None,
            'refused_crash': ['did_not_start', 'died', 'fatal'], 'log_counts': summary['log_counts']})
        self.assertTrue(22 + 14 <= summary['on_top_seconds'] <= 22 + 14 + 6, summary['on_top_seconds'])   # the import, then the watch for a late end
        self.assertEqual(summary['log_counts']['app_timeout'], 1)
        self.assertEqual(summary['log_counts']['exhausted'], 1)
        fired = [event for event in run.phases['background']['events'] if event[1] == 'system_timeout'][0][0]
        self.assertTrue(18 <= fired <= 24, fired)                       # the shortened limit, counted from leaving the app
        self.assertLess(seconds, 600)                                   # the whole sequence, in the stand-in's time
        self.assertIn('PHASE odin3 device_readings {"android_sdk": 35', output)
        self.assertRegex(output, r'LOG odin3 background +\d+\.\d app_timeout +12-26 .*foreground_service_timeout')
        # The parts are copied into the app's own data with its owner and its label, and imported from there.
        calls = self.device.calls
        given = next(call for call in calls if 'cp /data/local/tmp/coh-odin3-base.zip' in call)
        self.assertIn("chown -R 10210:10210 /data/user/0/%s/odin3-check" % self.check.PACKAGE, given)
        self.assertIn("chcon -R 'u:object_r:app_data_file:s0:c210,c256,c512,c768' /data/user/0/%s/odin3-check" % self.check.PACKAGE, given)
        imports = [call for call in calls if 'coh.client.IMPORT' in call]
        self.assertEqual([call.rsplit('/', 1)[1] for call in imports], ['base.zip', 'zones.zip'])
        self.assertTrue(all(' -d file:///data/user/0/%s/odin3-check/' % self.check.PACKAGE in call for call in imports))
        self.assertTrue(json.dumps(summary))

    def test_the_sequence_where_nothing_answers_it_and_where_the_time_on_screen_counts(self):
        summary, run, output, _ = self.run_check(handles=False, top_counts=False)
        self.assertEqual((summary['on_top_timeout'], summary['background_timeout'], summary['device_readings_logged']), (False, True, False))
        self.assertEqual(summary['background_crash'], ['did_not_stop', 'died', 'fatal'])
        self.assertEqual((summary['return_accepted'], summary['leave_return_accepted']), (False, True))
        died = [event for event in run.phases['background']['events'] if event[1] == 'died'][0][0]
        fired = [event for event in run.phases['background']['events'] if event[1] == 'system_timeout'][0][0]
        self.assertTrue(9 <= died - fired <= 13, (fired, died))          # the stand-in's ten seconds of grace
        self.assertIn('did not stop within its timeout', output)

        summary, run, _, _ = self.run_check(handles=True, top_counts=True, durations={'base': 50.0, 'zones': 60.0})
        self.assertEqual((summary['on_top_timeout'], summary['on_top_crash'], summary['on_top_restart_accepted']), (True, [], False))
        self.assertIn('on_top_again', run.phases)
        self.assertEqual((summary['background_entered_foreground'], summary['background_timeout']), (False, False))   # nothing could start any more

    def test_an_operation_that_ends_before_the_limit_is_reported_as_such(self):
        # A part that is imported faster than the limit plus Android's wait proves nothing about the limit.
        summary, run, _, _ = self.run_check(handles=False, top_counts=False, durations={'base': 8.0, 'zones': 9.0})
        self.assertEqual((summary['background_entered_foreground'], summary['background_timeout'], summary['background_crash']), (True, False, []))
        self.assertTrue(summary['return_accepted'])
        self.assertIsNone(summary['leave_return_accepted'])

    def test_without_parts_the_short_start_is_used_throughout(self):
        summary, run, output, _ = self.run_check(handles=True, top_counts=False, parts=())
        self.assertNotIn('coh.client.IMPORT', ' '.join(self.device.calls))
        self.assertNotIn('PHASE odin3 parts', output)
        self.assertEqual((summary['parts'], summary['on_top_entered_foreground'], summary['on_top_timeout']), ([], True, False))

    def test_the_first_start_is_tried_only_where_memory_pages_are_not_4_kb(self):
        summary, run, output, _ = self.run_check(handles=True, top_counts=False, page_bytes=16384)
        self.assertEqual(summary['first_hero_crash'], [])
        self.assertIn('PHASE odin3 first_hero_start {"answer": "Starting service: Intent { act=coh.client.CREATE }"}', output)
        self.assertLess(output.index('PHASE odin3 first_hero '), output.index('PHASE odin3 refused_start'))
        summary, run, output, _ = self.run_check(handles=True, top_counts=False)
        self.assertNotIn('first_hero', run.phases)
        self.assertNotIn('coh.client.CREATE', output)

    def test_a_screenshot_can_be_rebuilt_from_the_output_alone(self):
        import base64
        import hashlib
        _, _, output, _ = self.run_check(handles=True, top_counts=False, pictures=True)
        expected = b'\x89PNG\r\n\x1a\n' + bytes(range(256)) * 40
        for name in ('first', 'after_limit'):
            parts = re.findall(r'^PICTURE odin3 %s (\d+)/(\d+) (\S+)$' % name, output, re.M)
            self.assertEqual([int(part[0]) for part in parts], list(range(1, int(parts[0][1]) + 1)))
            self.assertGreater(len(parts), 1)
            self.assertEqual(base64.b64decode(''.join(part[2] for part in parts)), expected)
            self.assertIn('PHASE odin3 picture_%s {"bytes": %d, "parts": %d, "printed": true, "sha256": "%s"}' % (
                name, len(expected), len(parts), hashlib.sha256(expected).hexdigest()), output)
        _, _, output, _ = self.run_check(handles=True, top_counts=False)
        self.assertNotIn('PICTURE', output)

    def test_the_arguments_are_checked(self):
        for arguments in (['--apk', 'odin3=x.apk', '--limit-ms', '1000'], ['--apk', 'x.apk'], ['--apk', 'UPPER=x.apk'],
                          ['--apk', 'odin3=x.apk', '--part', 'base=b.zip'], ['--apk', 'odin3=x.apk', '--part', 'b.zip', '--part', 'zones=z.zip'],
                          ['--apk', 'odin3=x.apk', '--crash-wait-ms', '500']):
            with self.assertRaises(SystemExit):
                with contextlib.redirect_stderr(io.StringIO()):
                    self.check.main(arguments)


@unittest.skipUnless(WORKFLOW.is_file(), 'the workflow is not in this partial checkout')
class TheWorkflow(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text()

    def test_it_runs_on_request_or_when_its_own_file_changes_on_the_branch_and_publishes_nothing(self):
        text = self.text
        self.assertIn("  push:\n    branches: ['odin3']\n    paths: ['.github/workflows/armport-odin3-android.yml']\n", text)
        self.assertIn('permissions:\n  contents: read\n', text)
        self.assertNotIn('contents: write', text)
        for word in ('gh release', 'releases/assets" -X', 'upload-release', 'git push', 'keystore.jks', 'COH_INTERACTIVE_KEYSTORE'):
            self.assertNotIn(word, text)
        self.assertEqual(text.count('persist-credentials: false'), 2)
        self.assertEqual(re.findall(r'uses: (\S+)', text),
                         ['actions/checkout@v4', 'actions/checkout@v4', 'actions/setup-java@v4', 'android-actions/setup-android@v3',
                          'actions/upload-artifact@v4'])
        # sdkmanager and avdmanager come from the same action, with the same options, as in the APK workflow.
        apk_workflow = WORKFLOW.with_name('armport-thor-apk.yml')
        setup = '      - uses: android-actions/setup-android@v3\n        with: {packages: platform-tools, log-accepted-android-sdk-licenses: false}\n'
        self.assertIn(setup, text)
        if apk_workflow.is_file():
            self.assertIn(setup, apk_workflow.read_text())

    def test_what_it_compares_is_pinned(self):
        text = self.text
        self.assertIn("BASE_APK_SHA256: " + PUBLISHED_APK_SHA256 + '\n', text)
        self.assertIn("BASE_APK_ASSET_ID: '939434122'\n", text)
        commit = re.search(r'^  CONTROL_COMMIT: ([0-9a-f]{40})$', text, re.M)
        self.assertTrue(commit)
        self.assertIn('ref: ${{ env.CONTROL_COMMIT }}', text)
        self.assertIn('echo "$2  $3" | sha256sum -c -', text)
        self.assertIn('fetch "$BASE_APK_ASSET_ID" "$BASE_APK_SHA256" "$RUNNER_TEMP/base/base.apk"', text)
        # The two asset parts are the public release's, by asset number and by the checksum its .sha256 files give.
        self.assertIn("  PART_BASE_ASSET_ID: '631177430'\n  PART_BASE_SHA256: 6d6e3304e48b89f8fdb218754a57380b3108140ef31bddb30f699ebcf28c2e3d\n", text)
        self.assertIn("  PART_ZONES_ASSET_ID: '631180689'\n  PART_ZONES_SHA256: f3a3f78caceeccbe00dc97723244e12910161e2c952347e70e83b56a29558087\n", text)
        self.assertIn('--part "base=$RUNNER_TEMP/parts/base.zip" --part "zones=$RUNNER_TEMP/parts/zones.zip"', text)
        # Inputs reach the shell as environment values and are checked before use.
        self.assertNotRegex(text, r'run:[^\n]*\$\{\{ *inputs\.')
        self.assertIn('[[ "$API" =~ ^[0-9]{2}$ && "$LIMIT_MS" =~ ^[0-9]{4,6}$ ]]', text)
        self.assertIn('[[ -z "$CRASH_WAIT_MS" || "$CRASH_WAIT_MS" =~ ^[0-9]{4,5}$ ]]', text)

    def test_both_checkouts_hold_what_the_scripts_read(self):
        blocks = re.findall(r'sparse-checkout: \|\n((?:            /\S+\n)+)', self.text)
        self.assertEqual(len(blocks), 2)
        for block in blocks:
            listed = block.split()
            for needed in ('/android/', '/armport/app/', '/tools/package_reference_runtime.py'):
                self.assertIn(needed, listed)
        self.assertIn('/tools/android/odin3/', blocks[0].split())
        self.assertIn('/armport/tests/test_odin3_emulator.py', blocks[0].split())


if __name__ == '__main__':
    unittest.main()
