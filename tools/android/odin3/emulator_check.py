#!/usr/bin/env python3
"""What a real Android 15 does with the app's foreground service: observed on an emulator.

The app targets SDK 35 and has only run on Android 13, which applies none of that target's
rules. This drives a test APK (emulator_apk.py) on an emulator and writes down what Android
does. It asserts nothing about Android: it reports, and the reader decides.

One operation of the app needs no ARM64 program and runs for minutes: runtime setup, which
downloads two archives and unpacks them in Java, as a foreground service of type dataSync.
Android 15 allows such a service six hours a day; here that limit is set to seconds
(device_config activity_manager data_sync_fgs_timeout_duration, Android's own test switch).

  on_top      setup starts with the app on screen and stays there: does the limit apply?
  background  the app is left (HOME): the limit runs out; what does Android do next?
  return      the app is opened again and setup is started: is that allowed?
  leave_return  the same after leaving and opening once more
  stop        the app's own stop
  refused     a game start the service refuses (no saved profile here), promised to Android
              the way the activity promises it: does Android end the app?
  first_hero  only where memory pages are not 4 KB: a first character creation, which the
              app refuses there with its reason; is that refusal survived?

Needs adb on PATH, one emulator, and root (a google_apis image).
"""
import argparse
import base64
import hashlib
import json
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

PACKAGE = 'io.github.russianranger.cohclientinteractive'
ACTIVITY = PACKAGE + '/.ClientActivity'
SERVICE = PACKAGE + '/.ClientService'
UI_FILE = '/data/local/tmp/coh-ui.xml'

# What a log line can mean. The first match names the line.
KINDS = (
    ('app_timeout', re.compile(r'CohClient.*foreground_service_timeout')),
    ('device_readings', re.compile(r'CohDevice')),
    ('did_not_stop', re.compile(r'did not stop within its timeout|ForegroundServiceDidNotStopInTime')),
    ('did_not_start', re.compile(r'did not then call Service\.startForeground|ForegroundServiceDidNotStartInTime')),
    ('exhausted', re.compile(r'Time limit already exhausted')),
    ('start_not_allowed', re.compile(r'ForegroundServiceStartNotAllowed|startForegroundService\(\) not allowed')),
    ('system_timeout', re.compile(r'FGS \([A-Za-z]+\) timed out|FGS timed out')),
    ('anr', re.compile(r'ANR in ' + re.escape(PACKAGE))),
    ('fatal', re.compile(r'FATAL EXCEPTION|AndroidRuntime: Process: ' + re.escape(PACKAGE))),
    ('crash_detail', re.compile(r' E AndroidRuntime: ')),
    ('died', re.compile(r'Process ' + re.escape(PACKAGE) + r' \(pid \d+\) has died|Killing \d+:' + re.escape(PACKAGE))),
    ('fgs', re.compile(r'\bFGS\b|[Ff]oreground [Ss]ervice|ForegroundService')),
    ('app', re.compile(r'CohClient|' + re.escape(PACKAGE))),
)
CRASH_KINDS = ('did_not_stop', 'did_not_start', 'anr', 'fatal', 'died')


def classify(line):
    for kind, pattern in KINDS:
        if pattern.search(line):
            return kind
    return None


def service_state(dump):
    """The app's service as `dumpsys activity services <package>` prints it."""
    if 'ServiceRecord{' not in dump:
        return {'record': False, 'foreground': False, 'started': False, 'types': None}
    foreground = re.search(r'\bisForeground=(true|false)', dump)
    started = re.search(r'\bstartRequested=(true|false)', dump)
    types = re.search(r'\btypes=(0x[0-9a-fA-F]+)', dump)
    return {'record': True, 'foreground': bool(foreground and foreground.group(1) == 'true'),
            'started': bool(started and started.group(1) == 'true'), 'types': types.group(1) if types else None}


def ui_texts(xml_text, limit=80):
    """The words on screen, in reading order, from a uiautomator dump."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    found = []
    for node in root.iter('node'):
        text = (node.get('text') or '').strip()
        if text:
            found.append({'text': text[:240], 'class': (node.get('class') or '').rsplit('.', 1)[-1],
                          'enabled': node.get('enabled') == 'true', 'bounds': node.get('bounds')})
        if len(found) >= limit:
            break
    return found


def device_readings(lines):
    """The JSON the app logs once per service start under the tag CohDevice."""
    for line in lines:
        start = line.find('{')
        if 'CohDevice' in line and start >= 0:
            try:
                return json.loads(line[start:])
            except ValueError:
                return {'unparsed': line[start:start + 400]}
    return None


class Device:
    def __init__(self, serial=None, log_path='logcat.txt'):
        self.base = ['adb'] + (['-s', serial] if serial else [])
        self.log_path, self.log_process, self.log_offset = log_path, None, 0

    def adb(self, *arguments, timeout=120):
        try:
            done = subprocess.run(self.base + list(arguments), capture_output=True, text=True, timeout=timeout, errors='replace')
        except subprocess.TimeoutExpired:
            return 'TIMEOUT after %ds: %s' % (timeout, ' '.join(arguments)[:120])
        return (done.stdout + done.stderr).strip()

    def shell(self, command, timeout=60):
        return self.adb('shell', command, timeout=timeout)

    def start_log(self):
        self.stop_log()
        self.shell('logcat -c')
        handle = open(self.log_path, 'w')
        self.log_process = subprocess.Popen(self.base + ['logcat', '-v', 'threadtime'], stdout=handle, stderr=subprocess.STDOUT)
        self.log_offset = 0

    def stop_log(self):
        if self.log_process is not None:
            self.log_process.terminate()
            try:
                self.log_process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.log_process.kill()
            self.log_process = None

    def new_log_lines(self):
        with open(self.log_path, 'rb') as handle:
            handle.seek(self.log_offset)
            data = handle.read()
        cut = data.rfind(b'\n') + 1              # a line still being written waits for the next read
        self.log_offset += cut
        return data[:cut].decode('utf-8', errors='replace').splitlines()

    def service(self):
        return service_state(self.shell('dumpsys activity services ' + PACKAGE))

    def pid(self):
        return self.shell('pidof ' + PACKAGE).split('\n')[0].strip()

    def screen(self):
        for _ in range(2):
            self.shell('rm -f %s; uiautomator dump %s' % (UI_FILE, UI_FILE), timeout=40)
            texts = ui_texts(self.shell('cat ' + UI_FILE, timeout=20))
            if texts is not None:
                return texts
            time.sleep(1)
        return None

    def picture(self):
        """The screen as PNG bytes, or None."""
        try:
            done = subprocess.run(self.base + ['exec-out', 'screencap', '-p'], capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            return None
        return done.stdout if done.stdout[:8] == b'\x89PNG\r\n\x1a\n' else None

    def resumed(self):
        text = self.shell("dumpsys activity activities | grep -E 'ResumedActivity' | head -4")
        return ' | '.join(line.strip() for line in text.splitlines())[:300]


class Check:
    def __init__(self, device, label, limit_ms, pictures=False, page_bytes=4096):
        self.device, self.label, self.limit_ms, self.pictures, self.page_bytes = device, label, limit_ms, pictures, page_bytes
        self.kept, self.phases, self.counts = [], {}, {}

    def say(self, name, value):
        print('PHASE %s %s %s' % (self.label, name, json.dumps(value, sort_keys=True)), flush=True)

    def picture(self, name):
        """The screen into the output, in parts, for a reader who has the job's log and not its files."""
        if not self.pictures:
            return
        data = self.device.picture()
        if data is None or len(data) > 1500000:
            self.say('picture_' + name, {'bytes': None if data is None else len(data), 'printed': False})
            return
        text = base64.b64encode(data).decode('ascii')
        parts = [text[start:start + 3000] for start in range(0, len(text), 3000)]
        for index, part in enumerate(parts):
            print('PICTURE %s %s %d/%d %s' % (self.label, name, index + 1, len(parts), part), flush=True)
        self.say('picture_' + name, {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(), 'parts': len(parts), 'printed': True})

    def read_log(self, phase, started):
        seen = []
        for line in self.device.new_log_lines():
            kind = classify(line)
            if kind is None:
                continue
            self.counts[kind] = self.counts.get(kind, 0) + 1
            moment = round(time.monotonic() - started, 1)
            self.kept.append((phase, moment, kind, line))
            seen.append((moment, kind))
        return seen

    def watch(self, phase, seconds, until=None, settle=0):
        """Poll the log, the service and the process; `until` may end it early (then `settle` more seconds)."""
        started, events, last, ended_at = time.monotonic(), [], None, None
        while True:
            now = time.monotonic() - started
            for moment, kind in self.read_log(phase, started):
                if kind in CRASH_KINDS or kind in ('app_timeout', 'system_timeout', 'exhausted', 'start_not_allowed'):
                    events.append([moment, kind])
            state = dict(self.device.service(), pid=self.device.pid())
            if state != last:
                events.append([round(now, 1), 'state', state])
                last = state
            if ended_at is None and until is not None and until(events, state):
                ended_at = now
            if now >= seconds or (ended_at is not None and now >= ended_at + settle):
                break
            time.sleep(1.5)
        kinds = [event[1] for event in events]
        result = {'events': events[:60], 'last': last, 'seconds': round(time.monotonic() - started, 1),
                  'timeout': 'app_timeout' in kinds or 'system_timeout' in kinds,
                  'crash': sorted(set(kinds) & set(CRASH_KINDS))}
        self.phases[phase] = result
        self.say(phase, result)
        return result

    def start_service(self, action, promise=False):
        verb = 'start-foreground-service' if promise else 'startservice'
        return self.device.shell('am %s -n %s -a %s' % (verb, SERVICE, action))[:300]

    def open_app(self):
        answer = self.device.shell('am start -W -n ' + ACTIVITY, timeout=60)
        time.sleep(5)
        return ' '.join(answer.split())[:300]

    def wait_idle(self, phase, seconds):
        """Until the last operation has ended: its end stops the started service."""
        return self.watch(phase, seconds, until=lambda events, state: not state['started'] and not state['foreground'], settle=2)

    def run(self, apk):
        device = self.device
        device.adb('uninstall', PACKAGE)
        self.say('install', {'answer': device.adb('install', '-g', apk, timeout=600)[-300:]})
        package = device.shell('dumpsys package %s | grep -E "versionName|targetSdk|primaryCpuAbi|userId=" | head -8' % PACKAGE)
        self.say('package', {'facts': ' | '.join(line.strip() for line in package.splitlines())[:500]})
        device.start_log()
        self.say('open', {'answer': self.open_app(), 'resumed': device.resumed(), 'pid': device.pid(), 'screen': device.screen()})
        self.picture('first')
        self.read_log('open', time.monotonic())
        readings = device_readings([line for _, _, kind, line in self.kept if kind == 'device_readings'])
        self.say('device_readings', readings)

        # 1. On screen the whole time.
        self.say('on_top_start', {'answer': self.start_service('coh.client.SETUP')})
        on_top = self.watch('on_top', max(45, self.limit_ms / 1000 * 2.25))
        self.say('on_top_screen', {'screen': device.screen(), 'resumed': device.resumed()})
        if not on_top['last']['foreground']:
            self.wait_idle('on_top_end', 60)
            self.say('on_top_again', {'answer': self.start_service('coh.client.SETUP')})
            self.watch('on_top_again', 12)

        # 2. Left with HOME: the limit runs out in the background.
        device.shell('input keyevent KEYCODE_HOME')
        fired = lambda events, state: any(event[1] in ('app_timeout', 'system_timeout') for event in events)
        self.watch('background', max(70, self.limit_ms / 1000 * 3.5), until=fired, settle=30)
        self.wait_idle('background_end', 45)

        # 3. Opened again; setup started again.
        self.say('return', {'answer': self.open_app(), 'pid': device.pid(), 'screen': device.screen()})
        self.picture('after_limit')
        self.say('return_start', {'answer': self.start_service('coh.client.SETUP')})
        back = self.watch('return', 12)
        if not back['last']['foreground']:
            device.shell('input keyevent KEYCODE_HOME')
            time.sleep(3)
            self.say('leave_return', {'answer': self.open_app(), 'pid': device.pid()})
            self.say('leave_return_start', {'answer': self.start_service('coh.client.SETUP')})
            self.watch('leave_return', 12)

        # 4. The app's own stop, and the end of the operation.
        self.say('stop_request', {'answer': self.start_service('coh.client.STOP')})
        self.wait_idle('stop', 90)
        self.say('stop_screen', {'screen': device.screen()})

        # 5. Where memory pages are not 4 KB: the first start a new player makes, which the app refuses.
        if self.page_bytes != 4096:
            self.say('first_hero_open', {'answer': self.open_app(), 'pid': device.pid()})
            self.say('first_hero_start', {'answer': self.start_service('coh.client.CREATE', promise=True)})
            self.watch('first_hero', 55, until=lambda events, state: any(event[1] in CRASH_KINDS for event in events), settle=8)
            self.say('first_hero_screen', {'screen': device.screen(), 'pid': device.pid()})

        # 6. A game start the service refuses, promised to Android as the activity promises it.
        self.say('refused_open', {'answer': self.open_app(), 'pid': device.pid()})
        self.say('refused_start', {'answer': self.start_service('coh.client.RUN', promise=True)})
        self.watch('refused', 55, until=lambda events, state: any(event[1] in CRASH_KINDS for event in events), settle=8)
        self.say('refused_screen', {'screen': device.screen(), 'pid': device.pid()})
        self.read_log('end', time.monotonic())
        device.stop_log()
        return self.summary(readings)

    def summary(self, readings):
        phases = self.phases
        pick = lambda name, key, default=None: phases.get(name, {}).get(key, default)
        accepted = lambda name: bool(pick(name, 'last', {}).get('foreground'))
        return {
            'label': self.label, 'limit_ms': self.limit_ms, 'device_readings_logged': readings is not None,
            'on_top_timeout': pick('on_top', 'timeout'), 'on_top_crash': pick('on_top', 'crash'),
            'on_top_restart_accepted': accepted('on_top_again') if 'on_top_again' in phases else None,
            'background_timeout': pick('background', 'timeout'), 'background_crash': pick('background', 'crash'),
            'return_accepted': accepted('return'),
            'leave_return_accepted': accepted('leave_return') if 'leave_return' in phases else None,
            'stop_ended': not pick('stop', 'last', {}).get('started', True),
            'first_hero_crash': pick('first_hero', 'crash') if 'first_hero' in phases else None,
            'refused_crash': pick('refused', 'crash'), 'log_counts': dict(sorted(self.counts.items())),
        }

    def print_log(self, limit=260):
        shown = 0
        for phase, moment, kind, line in self.kept:
            if shown >= limit and kind not in CRASH_KINDS:
                continue
            width = 6000 if kind == 'device_readings' else 420
            print('LOG %s %-14s %6.1f %-16s %s' % (self.label, phase, moment, kind, line[:width]), flush=True)
            shown += 1


def prepare(device, limit_ms):
    """Root, a large log, no error dialogs over the app, and the shortened limit."""
    facts = {'root': device.adb('root')[:120]}
    device.adb('wait-for-device')
    time.sleep(3)
    for name, command in (('fingerprint', 'getprop ro.build.fingerprint'), ('release', 'getprop ro.build.version.release'),
                          ('sdk', 'getprop ro.build.version.sdk'), ('abis', 'getprop ro.product.cpu.abilist'),
                          ('page_bytes', 'getconf PAGE_SIZE'), ('kernel', 'uname -r'), ('whoami', 'id -u')):
        facts[name] = device.shell(command)[:200]
    device.shell('logcat -G 16M')
    device.shell('settings put global hide_error_dialogs 1')
    device.shell('device_config set_sync_disabled_for_tests persistent')
    facts['limit_set'] = device.shell('device_config put activity_manager data_sync_fgs_timeout_duration %d' % limit_ms)[:120]
    time.sleep(2)
    facts['limit_read'] = device.shell('device_config get activity_manager data_sync_fgs_timeout_duration')[:60]
    settings = device.shell("dumpsys activity settings | grep -i -E 'fgs|foreground' | head -30")
    facts['activity_manager_constants'] = [line.strip()[:160] for line in settings.splitlines()]
    return facts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--apk', action='append', required=True, metavar='LABEL=PATH',
                        help='a test APK and the name its results are printed under; repeat for a comparison')
    parser.add_argument('--limit-ms', type=int, default=20000)
    parser.add_argument('--pictures', action='append', default=[], metavar='LABEL',
                        help='print two screenshots of this run into the output (base64, in parts)')
    parser.add_argument('--serial')
    parser.add_argument('--output', default='android15-check.json')
    args = parser.parse_args(argv)
    if not 5000 <= args.limit_ms <= 120000:
        raise SystemExit('emulator_check: the shortened limit must be 5 to 120 seconds')
    pairs = [item.split('=', 1) for item in args.apk]
    if any(len(pair) != 2 or not re.fullmatch(r'[a-z0-9]{1,16}', pair[0]) for pair in pairs):
        raise SystemExit('emulator_check: --apk takes LABEL=PATH with a short lower-case label')
    device = Device(args.serial)
    result = {'format': 1, 'device': prepare(device, args.limit_ms), 'runs': []}
    print('DEVICE ' + json.dumps(result['device'], sort_keys=True), flush=True)
    for label, apk in pairs:
        device.log_path = 'logcat-%s.txt' % label
        page = result['device'].get('page_bytes', '')
        check = Check(device, label, args.limit_ms, pictures=label in args.pictures,
                      page_bytes=int(page) if page.isdigit() else 4096)
        try:
            result['runs'].append(check.run(apk))
        finally:
            device.stop_log()
            check.print_log()
    device.adb('uninstall', PACKAGE)
    with open(args.output, 'w') as handle:
        json.dump(result, handle, indent=1, sort_keys=True)
    print('COH_ANDROID15_CHECK ' + json.dumps(result, sort_keys=True), flush=True)


if __name__ == '__main__':
    main()
