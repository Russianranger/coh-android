"""The app on Android 14 and 15 (the odin3 branch): what its Java does where the Thor's Android 13 never asked.

The app targets SDK 35 and has only ever run on Android 13, where the rules for that target do
not apply. The AYN Odin 3 ships Android 15. An audit of the manifest and the Java against those
rules (docs/odin3_compatibility_handoff.md) found the service types, the receivers, the pending
intents and the window handling already in order, and three things to add:

- the six-hour limit on a dataSync foreground service in the background (Service.onTimeout);
- audio focus, which Android 15 grants only while the app is on top;
- a clear refusal on a system whose memory pages are not 4 KB.

It also adds what a report must say about a device nobody here has: kernel, page size, cores,
GPU model, the child-process setting. The parts that need no Android class are compiled and
run here; the rest is held in place as source.
"""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / 'android/interactive/src/main'
JAVA = MAIN / 'java/io/github/russianranger/cohclientinteractive'
ANDROID = '{http://schemas.android.com/apk/res/android}'
HAVE_JAVA = (JAVA / 'ClientDevice.java').is_file()


def method(text, signature):
    """One method of a Java source, from its signature to its closing brace."""
    start = text.index(signature)
    cursor = text.index('{', start)
    depth, end = 1, cursor + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


def run_java(name, body, arguments=()):
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / (name + '.java')).write_text(body, encoding='utf-8')
        done = subprocess.run(['javac', '-nowarn', '-d', folder, str(Path(folder) / (name + '.java'))],
                              capture_output=True, text=True)
        if done.returncode:
            raise AssertionError('the extracted Java does not compile:\n' + done.stderr[-3000:])
        done = subprocess.run(['java', '-cp', folder, name, *arguments], capture_output=True, text=True, timeout=120)
        if done.returncode:
            raise AssertionError('the extracted Java failed:\n' + done.stderr[-3000:])
        return done.stdout


def core(index, implementer, part, variant, revision, features='fp asimd aes rng bti'):
    return ('processor\t: %d\nBogoMIPS\t: 38.40\nFeatures\t: %s\nCPU implementer\t: %s\nCPU architecture: 8\n'
            'CPU variant\t: %s\nCPU part\t: %s\nCPU revision\t: %s\n' % (index, features, implementer, variant, part, revision))


@unittest.skipUnless(HAVE_JAVA, 'the app sources are not in this partial checkout')
class TheManifest(unittest.TestCase):
    def test_the_service_type_and_its_permission_are_the_ones_android_14_requires(self):
        root = ET.parse(MAIN / 'AndroidManifest.xml').getroot()
        self.assertEqual(root.find('uses-sdk').get(ANDROID + 'targetSdkVersion'), '35')
        permissions = {node.get(ANDROID + 'name') for node in root.findall('uses-permission')}
        # Android 14: a foreground service must declare a type and hold that type's permission.
        self.assertLessEqual({'android.permission.FOREGROUND_SERVICE', 'android.permission.FOREGROUND_SERVICE_DATA_SYNC',
                              'android.permission.POST_NOTIFICATIONS'}, permissions)
        services = root.find('application').findall('service')
        self.assertEqual(len(services), 1)
        self.assertEqual(services[0].get(ANDROID + 'foregroundServiceType'), 'dataSync')
        self.assertEqual(services[0].get(ANDROID + 'exported'), 'false')
        # The programs the app runs are in its native library folder, which must be unpacked.
        self.assertEqual(root.find('application').get(ANDROID + 'extractNativeLibs'), 'true')

    def test_every_start_in_the_foreground_takes_its_type_from_the_manifest(self):
        service = (JAVA / 'ClientService.java').read_text()
        calls = re.findall(r'startForeground\(([^;]*?)\);', service)
        self.assertGreaterEqual(len(calls), 5)
        for call in calls:
            self.assertEqual(call, 'NOTICE,notification()')   # two arguments: Android uses the manifest's dataSync

    def test_receivers_and_pending_intents_are_as_android_14_wants_them(self):
        for path in sorted(JAVA.glob('*.java')):
            text = path.read_text()
            for match in re.finditer(r'(?<!un)registerReceiver\(([^;]*?)\);', text):
                call = match.group(1)
                if call.startswith('null,'):
                    continue                              # a sticky broadcast read, no receiver
                line = text[text.rfind('\n', 0, match.start()) + 1:text.find('\n', match.end())]
                self.assertIn('Build.VERSION.SDK_INT>=33', line, path.name)
                self.assertIn('Context.RECEIVER_NOT_EXPORTED', line, path.name)
            for match in re.finditer(r'PendingIntent\.get(?:Activity|Service|Broadcast)\(([^;]*?)\)\)?', text):
                self.assertIn('PendingIntent.FLAG_IMMUTABLE', text[match.start():text.find(';', match.start())], path.name)
        self.assertEqual((JAVA / 'ClientService.java').read_text().count('PendingIntent.FLAG_IMMUTABLE'), 3)


@unittest.skipUnless(HAVE_JAVA, 'the app sources are not in this partial checkout')
class TheSixHourLimit(unittest.TestCase):
    def setUp(self):
        self.service = (JAVA / 'ClientService.java').read_text()
        self.body = method(self.service, 'public void onTimeout(int startId,int fgsType)')

    def test_the_callback_has_android_15s_signature_and_compiles_against_older_levels(self):
        before = self.service[:self.service.index('public void onTimeout(int startId,int fgsType)')].rstrip()
        self.assertFalse(before.endswith('@Override'))     # Service.onTimeout(int,int) exists from API 35 on
        self.assertNotIn('super.onTimeout', self.body)

    def test_it_asks_for_an_orderly_stop_and_leaves_the_foreground_state_whatever_else_fails(self):
        body = self.body
        stop, leave = body.index('r.requestStop()'), body.index('stopForeground(STOP_FOREGROUND_REMOVE)')
        self.assertLess(stop, leave)
        # The stop request is inside a try; leaving the foreground state is after it, in its own.
        self.assertLess(body.index('try{'), stop)
        self.assertLess(body.index('}catch(RuntimeException ignored){ /* Leaving the foreground state must still happen. */ }'), leave)
        self.assertIn('try{stopForeground(STOP_FOREGROUND_REMOVE);}catch(RuntimeException ignored){}', body)
        self.assertIn('if(busy&&!stopping&&r!=null&&r.requestStop())stopping=true;', body)
        self.assertIn('if(storageBusy)storageStopRequested.set(true);', body)
        # The service is stopped here only when nothing is running; a running stop ends it itself.
        self.assertIn('if(!busy&&!storageBusy&&!reportExporting)stopSelf();', body)
        self.assertEqual(body.count('stopSelf()'), 1)
        self.assertIn('android.util.Log.w("CohClient","foreground_service_timeout type="', body)

    def test_the_reason_stays_on_screen_after_the_stop_has_run(self):
        # "The game was asked to stop" is said of a game session only: setup and import have no session name.
        self.assertIn('timedOut=true;stage="Stopped by Android";detail=timeoutDetail(busy&&!session.isEmpty(),storageBusy);', self.body)
        self.assertIn('session=(RUN.equals(action)||creating)?UUID.randomUUID().toString().replace("-",""):"";', self.service)
        self.assertIn('busy=true;stopping=false;timedOut=false;blocked=false;', self.service)
        ended = self.service.index('else if(stopping&&timedOut){stage="Stopped by Android";detail=timeoutDetail(!selectedSession.isEmpty(),false);}')
        self.assertLess(ended, self.service.index('else if(stopping){stage="Stopped";detail="The operation stopped.'))

    @unittest.skipUnless(shutil.which('javac'), 'needs a Java compiler')
    def test_what_it_tells_the_player(self):
        out = run_java('TimeoutHost', 'public class TimeoutHost {\n' + method(self.service, 'static String timeoutDetail(boolean session,boolean storage)') + '''
 public static void main(String[] a) { System.out.println(timeoutDetail(true,false)); System.out.println(timeoutDetail(false,true)); System.out.println(timeoutDetail(false,false)); }
}''').splitlines()
        self.assertEqual(out[0], 'Android ended the session after six hours of running in the background, its daily limit for '
                         'this kind of app. The game was asked to stop the orderly way. Open the app to start again.')
        self.assertTrue(out[1].startswith('Android ended the storage work after six hours'))
        self.assertTrue(out[2].startswith('Android ended the operation after six hours'))
        self.assertNotIn('orderly', out[1] + out[2])


@unittest.skipUnless(HAVE_JAVA, 'the app sources are not in this partial checkout')
class AudioFocus(unittest.TestCase):
    def test_a_refused_request_is_made_again_when_the_app_comes_to_the_front(self):
        runtime, audio = (JAVA / 'ClientRuntime.java').read_text(), (JAVA / 'ClientAudio.java').read_text()
        service = (JAVA / 'ClientService.java').read_text()
        seen = method(service, 'public void setUiVisible(boolean visible)')
        self.assertIn('if(visible&&active!=null)active.appSeen();', seen)
        self.assertIn('public void appSeen(){ClientAudio bridge=audio;if(bridge!=null)bridge.appVisible();}', runtime)
        # The runtime's own visibility setter is as it was (older tests compile it without the audio bridge).
        self.assertNotIn('appVisible', method(runtime, 'public synchronized void setUiVisible(boolean visible)'))
        again = method(audio, 'private void requestFocusAgain(boolean onceMore)')
        self.assertIn('if (closed || focusResult == AudioManager.AUDIOFOCUS_REQUEST_GRANTED) return;', again)
        self.assertIn('result = manager.requestAudioFocus(focus);', again)
        self.assertIn('if (onceMore) new Handler(Looper.getMainLooper()).postDelayed(() -> requestFocusAgain(false), 2000);', again)
        granted = again[again.rindex('volume = 1;'):]
        self.assertIn('for (Connection c : connections) c.volume(volume);', granted)
        self.assertIn('void appVisible() { requestFocusAgain(true); }', audio)
        # The first request and its result are as they were: the Thor's Android 13 grants it.
        self.assertIn('focusResult = manager.requestAudioFocus(focus);\n        volume = focusResult == AudioManager.AUDIOFOCUS_REQUEST_GRANTED ? 1 : 0;', audio)


@unittest.skipUnless(HAVE_JAVA, 'the app sources are not in this partial checkout')
class TheDeviceInAReport(unittest.TestCase):
    def setUp(self):
        self.source = (JAVA / 'ClientDevice.java').read_text()

    def host(self):
        parts = [method(self.source, signature) for signature in (
            'static String unsupportedReason(long pageBytes)', 'static List<String[]> cpuParts(String cpuinfo)',
            'static String cpuFeatures(String cpuinfo)', 'private static String text(String value)',
            'private static String bounded(String value, int limit)')]
        return '''
import java.util.*;
public class DeviceHost {
 static final long SUPPORTED_PAGE_BYTES = 4096;
''' + '\n'.join(parts) + r'''
 public static void main(String[] a) throws Exception {
  String text = new String(java.nio.file.Files.readAllBytes(java.nio.file.Paths.get(a[0])), "UTF-8");
  for (String[] row : cpuParts(text)) System.out.println("PART " + String.join("|", row));
  System.out.println("FEATURES " + cpuFeatures(text));
  for (long page : new long[]{4096, 16384, 65536, 0, -1}) System.out.println("PAGE " + page + " " + unsupportedReason(page));
 }
}'''

    @unittest.skipUnless(shutil.which('javac'), 'needs a Java compiler')
    def test_the_cores_are_counted_by_kind_and_odd_input_breaks_nothing(self):
        thor = ''.join(core(i, '0x41', '0xd46', '0x1', '1') + '\n' for i in range(3)) + ''.join(
            core(i, '0x41', '0xd4d', '0x1', '0') + '\n' for i in (3, 4)) + ''.join(
            core(i, '0x41', '0xd47', '0x2', '0') + '\n' for i in (5, 6)) + core(7, '0x41', '0xd4e', '0x1', '0')
        same = ''.join(core(i, '0x51', '0x001', '0x3', '4', 'fp asimd rng afp rpres') + '\n' for i in range(8))
        long_features = 'Features\t: ' + ' '.join('f%d' % i for i in range(400)) + '\n'
        cases = {
            'thor': (thor + '\nHardware\t: Qualcomm Technologies, Inc SM8550\n',
                     ['PART 0x41|0xd46|0x1|1|3', 'PART 0x41|0xd4d|0x1|0|2', 'PART 0x41|0xd47|0x2|0|2', 'PART 0x41|0xd4e|0x1|0|1'],
                     'FEATURES fp asimd aes rng bti'),
            'eight cores of one kind': (same, ['PART 0x51|0x001|0x3|4|8'], 'FEATURES fp asimd rng afp rpres'),
            'no final newline, windows line ends are part of the value': ('processor : 0\nCPU part : 0xabc', ['PART |0xabc|||1'], 'FEATURES '),
            'nothing': ('', [], 'FEATURES '),
            'no colons': ('some text\nwithout structure\n\n\n', [], 'FEATURES '),
            'control characters and a long value': ('processor : 0\nCPU part : 0x\x07' + 'q' * 100 + '\n',
                                                    ['PART |0x?' + 'q' * 21 + '|||1'], 'FEATURES '),
            'a blank line without a core block': ('\n\nmodel name : x\n\n' + core(0, '0x41', '0xd05', '0x0', '0'),
                                                  ['PART 0x41|0xd05|0x0|0|1'], 'FEATURES fp asimd aes rng bti'),
            'a long feature list': (long_features + core(0, '0x41', '0xd05', '0x0', '0'), None, None),
        }
        body = self.host()
        with tempfile.TemporaryDirectory() as folder:
            for index, (name, (text, parts, features)) in enumerate(cases.items()):
                with self.subTest(name):
                    path = Path(folder) / ('cpuinfo-%d' % index)
                    path.write_text(text)
                    out = run_java('DeviceHost', body, [str(path)]).splitlines()
                    if parts is not None:
                        self.assertEqual([line for line in out if line.startswith('PART ')], parts)
                        self.assertIn(features, out)
                    else:
                        line = next(line for line in out if line.startswith('FEATURES '))
                        self.assertEqual(len(line), len('FEATURES ') + 900)      # bounded, never the whole line
            many = ''.join(core(i, '0x41', '0x%03x' % i, '0x0', '0') + '\n' for i in range(40))
            path = Path(folder) / 'many'
            path.write_text(many)
            self.assertEqual(len([line for line in run_java('DeviceHost', body, [str(path)]).splitlines() if line.startswith('PART ')]), 16)
            pages = [line for line in out if line.startswith('PAGE ')]
        self.assertEqual(pages[0], 'PAGE 4096 null')
        self.assertEqual(pages[1], "PAGE 16384 This device's system uses 16 KB memory pages. The game's servers run through an x86 "
                         'emulator that needs 4 KB pages, so the game cannot start on this system.')
        self.assertIn('64 KB memory pages', pages[2])
        self.assertEqual(pages[3:], ['PAGE 0 null', 'PAGE -1 null'])    # unreadable is not a reason to refuse

    def test_every_reading_is_taken_on_its_own_and_none_can_stop_a_report(self):
        readings = method(self.source, 'static JSONObject readings(Context context)')
        for key in ('manufacturer', 'model', 'soc_manufacturer', 'soc_model', 'android_release', 'security_patch',
                    'build_fingerprint', 'kernel_release', 'kernel_version', 'page_bytes', 'page_size_supported',
                    'cpu_parts', 'cpu_features', 'kgsl_gpu_model', 'child_process_monitor_setting', 'low_ram_device',
                    'background_restricted', 'battery_optimization_exempt', 'displays'):
            self.assertIn('"%s"' % key, readings)
        self.assertNotIn('throws', self.source[self.source.index('static JSONObject readings'):self.source.index('{', self.source.index('static JSONObject readings'))])
        # Each group of readings that can fail has its own catch that records the error's name.
        self.assertEqual(len(re.findall(r'\bcatch \(', readings)), 6)
        self.assertEqual(readings.count('failure.getClass().getSimpleName()'), 6)
        self.assertIn('if (Build.VERSION.SDK_INT >= 31) {', readings)     # the chip's name exists from Android 12 on
        self.assertIn('"settings_enable_monitor_phantom_procs"', readings)
        self.assertIn('static long pageBytes() {\n        try { return Os.sysconf(OsConstants._SC_PAGESIZE); } catch (RuntimeException failure) { return -1; }',
                      self.source)

    def test_the_readings_are_in_every_report_and_in_the_log_once_per_service_start(self):
        runtime, service = (JAVA / 'ClientRuntime.java').read_text(), (JAVA / 'ClientService.java').read_text()
        self.assertEqual(runtime.count('.put("device_readings", ClientDevice.readings(context))'), 1)
        created = method(service, '@Override public void onCreate()')
        self.assertIn('try{android.util.Log.i("CohDevice",ClientDevice.readings(this).toString());}catch(RuntimeException ignored){}', created)

    def test_a_system_with_other_memory_pages_is_refused_before_anything_starts(self):
        service = (JAVA / 'ClientService.java').read_text()
        start = method(service, '@Override public int onStartCommand(Intent intent,int flags,int startId)')
        guard = start.index('String unsupported=ClientDevice.unsupportedReason(ClientDevice.pageBytes());')
        self.assertLess(guard, start.index('busy=true;'))
        self.assertLess(guard, start.index('wake.acquire();'))
        # Only a game start is refused: setup, import, export and storage work stay possible there.
        opened = start.rindex('if(RUN.equals(action)||CREATE.equals(action)||RESUME_FIRST_CREATION.equals(action)){', 0, guard)
        self.assertIn('if(unsupported!=null){stage="This device cannot run the game";detail=unsupported;publish();return START_NOT_STICKY;}',
                      start[opened:guard + 300])
        self.assertLess(start.index('if(EXPORT_REPORT.equals(action)){startReportExport(intent);return START_NOT_STICKY;}'), guard)
        self.assertLess(start.index('if(busy||storageBusy||reportExporting||ClientRuntime.operationInProgress()'), guard)
        self.assertLess(start.index('if(IMPORT.equals(action)&&importUri==null)return START_NOT_STICKY;'), guard)


@unittest.skipUnless(HAVE_JAVA, 'the app sources are not in this partial checkout')
class AStartThatBeginsNothing(unittest.TestCase):
    """Owner, 2026-12-26: the refused starts no longer end the app.

    The activity starts the service with startForegroundService, a promise that the service enters
    the foreground state. On an Android 15 emulator (run 51960167180) a start the service refused
    without entering it ended in "did not then call Service.startForeground()", an ANR and the end
    of the process 41 seconds later. Every such start is now settled right after it was handled.
    """
    def setUp(self):
        self.service = (JAVA / 'ClientService.java').read_text()
        self.activity = (JAVA / 'ClientActivity.java').read_text()
        self.start = method(self.service, '@Override public int onStartCommand(Intent intent,int flags,int startId)')

    def test_every_promised_start_is_settled_and_the_two_plain_ones_are_not(self):
        # The promise is made for game starts, setup, import, report and storage work ...
        self.assertIn('startForegroundService(intent);}catch(RuntimeException e){Toast.makeText(this,"Could not start.', self.activity)
        self.assertEqual(self.activity.count('startForegroundService('), 4)
        # ... and not for Stop (the activity's button and the notification's two actions are plain starts).
        self.assertEqual(re.findall(r'startService\(new Intent\(this,ClientService\.class\)\.setAction\(ClientService\.([A-Z_]+)\)', self.activity), ['STOP'])
        self.assertEqual(re.findall(r'PendingIntent\.getService\(this,\d,new Intent\(this,ClientService\.class\)\.setAction\(([A-Z]+)\)', self.service),
                         ['FINISH', 'STOP'])
        self.assertNotIn('getForegroundService', self.service + self.activity)
        post = 'if(!STOP.equals(action)&&!FINISH.equals(action))main.post(this::settleStart);'
        self.assertEqual(self.service.count(post), 1)
        # It is asked for before the first way out of the method, so no return can skip it, and after
        # the receipt time, which stays the method's first statement.
        self.assertLess(self.start.index('final long serviceReceiptElapsedRealtime = SystemClock.elapsedRealtime();'), self.start.index(post))
        self.assertLess(self.start.index(post), self.start.index('return '))
        self.assertNotIn('declineStart', self.service)

    @unittest.skipUnless(shutil.which('javac'), 'needs a Java compiler')
    def test_it_enters_the_state_leaves_it_and_ends_the_service_only_when_nothing_of_its_own_runs(self):
        host = r"""
import java.util.*;
public class SettleHost {
 static final int NOTICE=61,STOP_FOREGROUND_REMOVE=1;
 boolean destroyed,busy,storageBusy,reportExporting,refuse;final List<String> calls=new ArrayList<>();
 Object notification(){calls.add("notification");return new Object();}
 void startForeground(int id,Object notice){if(refuse)throw new IllegalStateException("not allowed");calls.add("enter");}
 void stopForeground(int kind){calls.add("leave"+kind);}
 void stopSelf(){calls.add("end");}
 SETTLE
 public static void main(String[] a){
  for(int flags=0;flags<16;flags++){
   SettleHost s=new SettleHost();s.destroyed=(flags&1)!=0;s.busy=(flags&2)!=0;s.storageBusy=(flags&4)!=0;s.reportExporting=(flags&8)!=0;
   s.settleStart();System.out.println(flags+" "+String.join(",",s.calls));
  }
  SettleHost refused=new SettleHost();refused.refuse=true;refused.settleStart();System.out.println("refused "+String.join(",",refused.calls));
 }
}""".replace('SETTLE', method(self.service, 'private void settleStart()'))
        out = run_java('SettleHost', host).splitlines()
        self.assertEqual(out[0], '0 notification,enter,leave1,end')
        self.assertEqual(out[1:16], ['%d ' % flags for flags in range(1, 16)])        # its own work, or a destroyed service: nothing
        self.assertEqual(out[16], 'refused notification,leave1,end')                   # Android's refusal to enter does not stop the rest

    def test_work_that_begins_is_marked_before_the_start_returns(self):
        # settleStart runs after the start was handled; it must then find the work's mark.
        begun = self.start.index('busy=true;stopping=false;timedOut=false;blocked=false;')
        self.assertLess(begun, self.start.index('worker.execute('))
        export = method(self.service, 'public Object beginReportExport(File selected) throws IOException')
        self.assertIn('Object owner=ClientRuntime.acquireReportExport(this);exportOwner=owner;reportExporting=true;', export)
        self.assertIn('exportOwner=owner;reportExporting=true;', method(self.service, 'private void recoverReports()'))
        for signature in ('private void startStorage(Intent intent,boolean cleaning)', 'private void startSweep(Intent intent,final boolean removing)'):
            body = method(self.service, signature)
            self.assertLess(body.index('storageBusy=true;'), body.index('worker.execute('), signature)
        # Entering the foreground state happens in five places, each for one kind of work, and in settleStart.
        self.assertEqual(self.service.count('startForeground(NOTICE,notification())'), 6)


@unittest.skipUnless(HAVE_JAVA, 'the app sources are not in this partial checkout')
class TheDeviceInAReportBuilder(unittest.TestCase):
    def test_the_release_builder_knows_the_new_source(self):
        builder = ROOT / 'armport/app/build_thor_apk.py'
        if builder.is_file():
            self.assertIn("'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive/ClientDevice.java',",
                          builder.read_text())


@unittest.skipUnless(HAVE_JAVA, 'the app sources are not in this partial checkout')
class TheSecondPackageInTheApp(unittest.TestCase):
    def setUp(self):
        self.runtime = (JAVA / 'ClientRuntime.java').read_text()
        self.activity = (JAVA / 'ClientActivity.java').read_text()

    def test_the_option_reaches_the_guest_under_the_name_the_guest_reads(self):
        guest = ROOT / 'android/guest/client_gpu_profile.py'
        if guest.is_file():
            name = re.search(r"^A8XX_SYSMEM_ENV = '([A-Z0-9_]+)'$", guest.read_text(), re.M).group(1)
            self.assertEqual(self.runtime.count('"%s="+(gpuA8xxSysmemRequested?"1":"0"),' % name), 1)
        self.assertIn('.getBoolean("gpu-a8xx-sysmem", false);', self.runtime)                  # off unless the player asks
        self.assertIn('{"gpu-a8xx-sysmem",gpuA8xxSysmemEnabled(context),false},', self.runtime)   # and off is the recommended state
        self.assertIn('gpuA8xxSysmemRequested=gpuA8xxSysmemEnabled(context);', self.runtime)
        self.assertIn('.put("gpu_a8xx_sysmem_requested", gpuA8xxSysmemRequested)', self.runtime)
        setter = method(self.runtime, 'public static synchronized void setGpuA8xxSysmemEnabled(Context context, boolean enabled)')
        self.assertIn('if(operationInProgress())return;', setter)

    def test_its_checkbox_says_what_it_is_for_and_is_locked_during_a_session(self):
        self.assertIn('gpuA8xxSysmem.setText("Adreno 8xx only (experimental): render without tile memory. '
                      'Try this if the picture is broken with GPU test.");', self.activity)
        self.assertIn('gpuA8xxSysmem.setChecked(ClientRuntime.gpuA8xxSysmemEnabled(this));', self.activity)
        self.assertIn('ClientRuntime.setGpuA8xxSysmemEnabled(this,checked);', self.activity)
        self.assertEqual(self.activity.count('gpuProfile.setEnabled(idle);gpuA8xxSysmem.setEnabled(idle);'), 1)
        self.assertEqual(self.activity.count('controls.addView(gpuA8xxSysmem);'), 1)
        # "Recommended settings" unticks it, like every other experimental option.
        ticked = self.activity[self.activity.index('private CheckBox[] recommendedTicked()'):]
        self.assertNotIn('gpuA8xxSysmem', ticked[:ticked.index('};}')])
        unticked = self.activity[self.activity.index('private CheckBox[] recommendedUnticked()'):]
        self.assertIn(',gpuA8xxSysmem};}', unticked[:unticked.index('};}') + 3])

    @unittest.skipUnless(shutil.which('javac'), 'needs a Java compiler')
    def test_a_report_may_name_one_of_the_two_packages_and_nothing_else(self):
        gate = method(self.runtime, 'private boolean gpuProfileReportMatches(JSONObject report) throws Exception')
        host = r"""
import java.util.*;
public class ArchiveHost {
 static final class JSONObject extends HashMap<String,Object> {
  JSONObject with(String k,Object v){put(k,v);return this;}
  Object opt(String k){return get(k);} boolean isNull(String k){return !containsKey(k)||get(k)==null;}
  String optString(String k){Object v=get(k);return v instanceof String?(String)v:"";}
  String getString(String k){return (String)get(k);}
  JSONObject optJSONObject(String k){Object v=get(k);return v instanceof JSONObject?(JSONObject)v:null;}
  JSONObject getJSONObject(String k){return (JSONObject)get(k);}
 }
 String session="owned",gpuProfileRequested="turnip"; JSONObject manifest=new JSONObject(); boolean gpuCheckMemoryRequested=true;
 GATE
 static JSONObject report(String archive,String sha){
  JSONObject r=new JSONObject().with("format",1).with("session_id","owned").with("requested","turnip").with("selected","turnip")
   .with("state","selected_after_probes").with("launch_label","actual-coh-client").with("probe_cleanup_safe",true)
   .with("archive_sha256",sha).with("vulkan_probe",new JSONObject().with("status","passed"))
   .with("wine_gl_probe",new JSONObject().with("status","passed").with("passed",true));
  for(String f:new String[]{"shared_wine_environment_modified","game_prefix_modified_by_probe","game_rendering_validated",
   "hardware_acceleration_validated","physical_fps_improvement_validated","automatic_mid_game_fallback"})r.with(f,false);
  if(archive!=null)r.with("archive_name",archive);
  return new JSONObject().with("client_gpu_profile",r);
 }
 public static void main(String[] a) throws Exception {
  ArchiveHost owner=new ArchiveHost();
  JSONObject first=new JSONObject().with("sha256","first"),second=new JSONObject().with("sha256","second");
  owner.manifest.with("files",new JSONObject().with("hardware-renderer.zip",first).with("hardware-renderer-a8xx.zip",second).with("runtime-manifest.json",first));
  String[][] cases={{null,"first"},{"hardware-renderer.zip","first"},{"hardware-renderer-a8xx.zip","second"},
   {"hardware-renderer-a8xx.zip","first"},{null,"second"},{"hardware-renderer.zip","second"},{"runtime-manifest.json","first"},
   {"../hardware-renderer.zip","first"},{"HARDWARE-RENDERER.ZIP","first"},{"hardware-renderer-a8xx.zip ","second"}};
  for(String[] c:cases)System.out.println(owner.gpuProfileReportMatches(report(c[0],c[1])));
  owner.manifest.with("files",new JSONObject().with("hardware-renderer.zip",first));       // an APK without the second package
  System.out.println(owner.gpuProfileReportMatches(report("hardware-renderer-a8xx.zip","second")));
  System.out.println(owner.gpuProfileReportMatches(report(null,"first")));
 }
}""".replace('GATE', gate)
        out = run_java('ArchiveHost', host).split()
        # No name (a report from before the second package) and the first name use the first pin; the
        # second name uses the second pin; a name and a checksum that do not belong together fail;
        # so does any other name, and the second name in an APK that does not carry that package.
        self.assertEqual(out, ['true', 'true', 'true', 'false', 'false', 'false', 'false', 'false', 'false', 'false', 'false', 'true'])
        self.assertNotIn('gpuArchiveName', self.runtime)
        self.assertNotIn('getJSONObject("hardware-renderer.zip")', gate)

if __name__ == '__main__':
    unittest.main()
