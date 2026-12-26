"""The package's own rules, without Wine, a server or the game: python3 -m unittest discover -s steamos/tests"""
import hashlib
import http.server
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
SCRATCH = tempfile.TemporaryDirectory(prefix='coh-tests-')
os.environ['COH_HOME'] = SCRATCH.name
sys.path.insert(0, str(HERE))

from coh import client, common, fetch, report, servers, setup, unpack  # noqa: E402


def pin(raw, name='pack.bin', port=0):
    return {'label': 'A pack', 'file': name, 'url': f'http://127.0.0.1:{port}/{name}', 'bytes': len(raw),
            'sha256': hashlib.sha256(raw).hexdigest()}


class Server:
    """Serves one body; can cut the line, ignore Range or answer 404."""

    def __init__(self, body, cut=None, ranges=True, status=None):
        outer = self
        self.body, self.cut, self.asked = body, cut, []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                outer.asked.append(self.headers.get('Range'))
                if status:
                    self.send_error(status)
                    return
                start = int(self.headers['Range'][6:-1]) if ranges and self.headers.get('Range') else 0
                data = outer.body[start:]
                self.send_response(206 if start else 200)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                if outer.cut:
                    data, outer.cut = data[:outer.cut], None
                self.wfile.write(data)

            def log_message(self, *_):
                pass

        self.http = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.http.server_address[1]
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.http.shutdown()
        self.http.server_close()


class Quiet(unittest.TestCase):
    def setUp(self):
        for patch in (mock.patch('time.sleep'), mock.patch('sys.stdout', new_callable=io.StringIO)):
            patch.start()
            self.addCleanup(patch.stop)
        common.remove_tree(common.DOWNLOADS)


class Downloads(Quiet):
    BODY = bytes(range(256)) * 9000

    def test_a_broken_line_goes_on_where_it_stopped(self):
        with Server(self.BODY, cut=700_000) as server:
            path = fetch.get(pin(self.BODY, port=server.port), 'A pack')
        self.assertEqual(path.read_bytes(), self.BODY)
        self.assertIsNone(server.asked[0])
        self.assertRegex(server.asked[1], r'^bytes=\d+-$')

    def test_a_server_without_ranges_sends_it_all_again(self):
        with Server(self.BODY, cut=700_000, ranges=False) as server:
            path = fetch.get(pin(self.BODY, port=server.port), 'A pack')
        self.assertEqual(path.read_bytes(), self.BODY)

    def test_a_changed_file_is_refused_and_not_kept(self):
        wrong = self.BODY[:-1] + b'!'
        with Server(wrong) as server, self.assertRaisesRegex(common.Problem, 'damaged'):
            fetch.get(pin(self.BODY, port=server.port), 'A pack')
        self.assertEqual([p.name for p in common.DOWNLOADS.iterdir()], [])

    def test_a_file_that_is_here_is_checked_once_and_not_fetched(self):
        common.DOWNLOADS.mkdir(parents=True)
        (common.DOWNLOADS / 'pack.bin').write_bytes(self.BODY)
        self.assertEqual(fetch.get(pin(self.BODY), 'A pack').read_bytes(), self.BODY)
        with mock.patch.object(fetch, 'sha256', side_effect=AssertionError):
            fetch.get(pin(self.BODY), 'A pack')

    def test_a_missing_address_is_said_at_once(self):
        with Server(b'', status=404) as server, self.assertRaisesRegex(common.Problem, 'no longer at its address'):
            fetch.get(pin(self.BODY, port=server.port), 'A pack')
        self.assertEqual(len(server.asked), 1)


def packed(files, method=zipfile.ZIP_DEFLATED):
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, 'w', method) as archive:
        for name, data in files:
            archive.writestr(name, data)
    return raw.getvalue()


class Unpacking(Quiet):
    def setUp(self):
        super().setUp()
        self.folder = Path(tempfile.mkdtemp(dir=SCRATCH.name))

    def nested(self, files):
        path = self.folder / 'outer.zip'
        path.write_bytes(packed([('note.txt', b'x' * 99), ('inner/pack.zip', packed(files))], zipfile.ZIP_STORED))
        return unpack.inner_zip(path, 'inner/pack.zip')

    def test_two_trees_share_one_file_and_the_first_layer_wins(self):
        one, two = unpack.Tree(self.folder / 'one'), unpack.Tree(self.folder / 'two')
        for tree in (one, two):
            tree.root.mkdir()
        everything = lambda name: True
        unpack.layer(self.nested([('data/Maps/a.txt', b'first'), ('data/server/b.txt', b'server')]),
                     [(one, everything), (two, lambda name: 'server' not in name)], 'one')
        unpack.layer(self.nested([('DATA/maps/A.TXT', b'second'), ('data/maps/c.txt', b'third')]),
                     [(one, everything), (two, everything)], 'two')
        first, other = one.root / 'data/Maps/a.txt', two.root / 'data/Maps/a.txt'
        self.assertEqual(first.read_bytes(), b'first')
        self.assertEqual(first.stat().st_ino, other.stat().st_ino)
        self.assertEqual(first.stat().st_mode & 0o777, 0o444)
        # Another spelling of the folder joins the first one.
        self.assertEqual((one.root / 'data/Maps/c.txt').read_bytes(), b'third')
        self.assertEqual([p.name for p in (one.root / 'data').iterdir()].count('Maps'), 1)
        self.assertFalse((two.root / 'data/server').exists())

    def test_a_damaged_pack_stops_the_setup(self):
        window = self.nested([('data/a.txt', b'abc' * 500)])
        raw = bytearray(window.path.read_bytes())
        at = unpack.data_offset(window.file.fileno(), window.start) + 5
        raw[at] ^= 0xff
        window.path.write_bytes(raw)
        tree = unpack.Tree(self.folder / 'tree')
        tree.root.mkdir()
        with self.assertRaises(common.Problem):
            unpack.layer(unpack.inner_zip(window.path, 'inner/pack.zip'), [(tree, lambda name: True)], 'a pack')

    def test_names_that_leave_the_folder_are_refused(self):
        for name in ('../a', '/a', 'data/../../a', 'c:/a', 'data\\a', 'data/\x01'):
            with self.subTest(name=name), self.assertRaises(common.Problem):
                unpack.safe_name(name)

    def test_a_pack_without_the_expected_files_is_refused(self):
        tree = unpack.Tree(self.folder)
        with self.assertRaisesRegex(common.Problem, 'does not hold'):
            unpack.layer(self.nested([('other/a.txt', b'a')]), [(tree, lambda name: True)], 'maps',
                         only=lambda name: name.startswith('data/'))

    def test_this_disk_can_hold_the_game(self):
        self.assertTrue(unpack.hard_links_work(self.folder))


ANSWER = """COH_GAME_LOOPBACK_ONLY=1 active: IPv4 loopback binding policy
started 2026-12-25 23:25:23
[2026-12-25 23:25:23.455] [INFO] Initialized error log Z:/x/errorLogLastRun.log
"""


class ServerAnswers(unittest.TestCase):
    def test_the_state_of_atlas_park(self):
        name = 'maps/City_Zones/City_01_01/City_01_01.txt'
        for line, state in ((f'    1 {name} NotReady 1 (Not started) Info x', 'stopped'),
                            (f'    1 {name} S: 0 / 0 Ip: 127.0.0.1:7001 Mem: 1 NotReady 1', 'starting'),
                            (f'    1 {name} S: 0 / 0 Ip: 127.0.0.1:7001 Mem: 1', 'ready'),
                            ('invalid container request', None)):
            self.assertEqual(servers.map_status(ANSWER + line + '\n'), state)

    def test_a_hero_is_saved_when_the_servers_forgot_it(self):
        loaded = ANSWER + '    1 Name TEST38459        Auth COHLOCAL   Ip 127.0.0.1    MapId 1 SmapId 1  \n'
        self.assertEqual(servers.hero_status(loaded, 1), 'loaded')
        self.assertEqual(servers.hero_status(ANSWER + 'invalid container request\n', 1), 'gone')
        self.assertIsNone(servers.hero_status('', 1))

    CONFIG = 'ShardName X\nSqlAllowDDL 1\nSqlDbProvider mssql\nSqlLogin "a b"\nSqlInit "create"\nUseFakeAuth 0\n// AuthServer x\n'
    LOGIN = 'Driver={PostgreSQL Unicode};Servername=127.0.0.1;Port=5;Database=coh;Username=u;Password=p;'

    def test_the_server_configuration(self):
        text = servers.config_text(self.CONFIG, 'coh', self.LOGIN)
        self.assertIn('\nSqlDbProvider postgresql\nSqlDbName coh\n', text)
        self.assertNotIn('mssql', text)
        self.assertNotIn('Database=', text)
        self.assertIn('\nUseFakeAuth 1\n', text)
        self.assertNotIn('UseFakeAuth 0', text)

    def test_a_configuration_with_an_outside_service_is_refused(self):
        with self.assertRaises(common.Problem):
            servers.config_text(self.CONFIG + 'AuthServer 10.0.0.1\n', 'coh', self.LOGIN)


class Screens(unittest.TestCase):
    def test_full_screen_only_at_the_desktop_size(self):
        choose = client.choose_screen
        self.assertEqual(choose(desktop=(1280, 800)), (1280, 800, True))
        self.assertEqual(choose(desktop=(1920, 1080)), (1920, 1080, True))
        self.assertEqual(choose(desktop=(3840, 2160)), (1280, 800, False))
        self.assertEqual(choose(desktop=(1366, 768)), (1280, 720, False))
        self.assertEqual(choose(desktop=None), (1280, 800, True))
        self.assertEqual(choose(windowed=True, desktop=(1280, 800)), (1280, 800, False))
        self.assertEqual(choose(asked=(1024, 768), desktop=(1280, 800)), (1024, 768, False))


def log(*windows):
    text = 'noise\r\n'
    for world, fps, times in windows:
        frames = sum(times.values())
        text += (f'ARMPORT_FRAME_RATE_V1 fps={fps:.2f} frames={frames} seconds=5.00 maxfps=0 menu=120\r\n'
                 'ARMPORT_WORKER_V1 seconds=5.00 worker_sleeps=0\r\n'
                 f'COH_FRAME_TIMES_V1 world={world} frames={frames} longest_ms={max(times) + 0.5:.1f} pos=1,2,-3 ms='
                 + ''.join(f'{ms}:{count},' for ms, count in sorted(times.items())) + '\r\n')
    return text


class Reports(unittest.TestCase):
    def summary(self, *windows):
        return report.frame_summary(report.windows(log(*windows)))

    def test_only_settled_time_in_the_zone_counts(self):
        good = (1, 100, {10: 500})
        summary = self.summary((0, 120, {8: 600}), (1, 3, {200: 15}), (1, 40, {25: 200}), good, good)
        self.assertEqual((summary['average_fps'], summary['slowest_5s_fps'], summary['seconds']), (100, 100, 10))
        self.assertEqual(report.verdict(summary, 0), '60 fps: yes, the whole time. There is room above it.')
        self.assertIsNone(self.summary(good, good))
        self.assertIsNone(self.summary((0, 100, {10: 500}), (0, 100, {10: 500}), (0, 100, {10: 500})))

    def test_stutter_shows_although_the_average_is_fine(self):
        warm, rough = (1, 100, {10: 500}), (1, 90, {9: 441, 130: 9})
        summary = self.summary(warm, warm, rough, rough)
        self.assertEqual(summary['average_fps'], 90)
        self.assertLess(summary['one_percent_low_fps'], 10)
        self.assertNotIn('yes', report.verdict(summary, 0))

    def test_a_slow_game_is_called_slow(self):
        slow, warm = (1, 31, {32: 155}), (1, 100, {10: 500})
        self.assertIn('60 fps: no', report.verdict(self.summary(warm, warm, slow, slow, slow), 0))
        self.assertIn('only part', report.verdict(self.summary(warm, warm, slow, warm), 0))
        self.assertIn('No frame rate', report.verdict(None, 0))

    def test_the_text_and_the_file_to_send(self):
        folder = Path(tempfile.mkdtemp(dir=SCRATCH.name)) / '20261225-120000'
        folder.mkdir()
        common.write_private(common.SAVES / 'secret.json', json.dumps({'database': 'ab' * 24}))
        (folder / 'dbserver.txt').write_text('SqlLogin Password=' + 'ab' * 24)
        warm = (1, 100, {10: 500})
        result = {'time': 'now', 'frames': self.summary(warm, warm, warm), 'use': None, 'start': {'database': 1.0},
                  'options': {'effects': False, 'fps_cap': 0, 'screen': '1280x800', 'full_screen': True},
                  'saved': True, 'heroes': ['Ann, level 2'], 'problem': None, 'machine': report.machine(), 'renderer': None}
        target = report.bundle(folder, result, folder.parent)
        with zipfile.ZipFile(target) as archive:
            text = archive.read('20261225-120000/report.txt').decode()
            self.assertIn('average             100 fps', text)
            self.assertIn('saved: yes (Ann, level 2)', text)
            self.assertNotIn('ab' * 24, archive.read('20261225-120000/dbserver.txt').decode())


class TheBranch(unittest.TestCase):
    def test_the_manifest_is_current(self):
        done = subprocess.run([sys.executable, str(HERE / 'make_manifest.py'), '--check'], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_every_download_is_pinned(self):
        pins = json.loads((HERE / 'pins.json').read_text())['downloads']
        self.assertEqual(set(pins), {'app', 'client', 'wine', 'postgres', *setup.GAME_PACKS})
        for name, value in pins.items():
            self.assertRegex(value['sha256'], r'^[0-9a-f]{64}$', name)
            self.assertGreater(value['bytes'], 1_000_000, name)
            if 'url' in value:
                self.assertTrue(value['url'].startswith('https://') and value['url'].endswith('/' + value['file'])
                                or name == 'postgres', name)

    def test_the_client_is_three_64_bit_x86_files(self):
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run(['tar', '-xJf', str(HERE / 'client/coh-client-x86_64.tar.xz'), '-C', folder], check=True)
            done = subprocess.run([sys.executable, str(HERE / 'check_client.py'), folder], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_patch_series_is_complete(self):
        names = [line for line in (HERE / 'patches/series').read_text().split() if line]
        self.assertEqual(names, sorted(path.name for path in (HERE / 'patches').glob('*.patch')))


if __name__ == '__main__':
    unittest.main()
