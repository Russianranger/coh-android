"""The package's own rules, without Wine, a server or the game: python3 -m unittest discover -s steamos/tests"""
import hashlib
import http.server
import io
import json
import lzma
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
SCRATCH = tempfile.TemporaryDirectory(prefix='coh-tests-')
os.environ['COH_HOME'] = SCRATCH.name
sys.path.insert(0, str(HERE))

from coh import client, common, fetch, options, paths, primalist, report, servers, setup, steam, unpack, wine, zones  # noqa: E402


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


class InAFolder(Quiet):
    def setUp(self):
        super().setUp()
        self.folder = Path(tempfile.mkdtemp(dir=SCRATCH.name))


class Unpacking(InAFolder):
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
        self.assertNotIn('OverrideAuthBit', text)

    def test_unlocking_gives_the_account_its_rights_once(self):
        text = servers.config_text(self.CONFIG + 'OverrideAuthBit Kheldian\n', 'coh', self.LOGIN, options.RIGHTS)
        rights = re.findall(r'(?m)^OverrideAuthBit (\w+)$', text)
        self.assertEqual(rights, list(options.RIGHTS))
        self.assertEqual(len(rights), len(set(rights)))

    def test_a_configuration_with_an_outside_service_is_refused(self):
        with self.assertRaises(common.Problem):
            servers.config_text(self.CONFIG + 'AuthServer 10.0.0.1\n', 'coh', self.LOGIN)


    def test_where_a_hero_is(self):
        line = '    7 Name Ann Bee          Auth COHLOCAL   Ip 127.0.0.1    MapId 5 SmapId 5  '
        self.assertEqual(servers.hero_place(ANSWER + line + '\n', 7), (5, False))
        self.assertEqual(servers.hero_place(ANSWER + line + 'InMapXfer \n', 7), (5, True))
        self.assertEqual(servers.hero_place(ANSWER + 'invalid container request\n', 7), 'gone')
        self.assertIsNone(servers.hero_place('', 7))


COMMAND = ('.\\mapserver.exe -db vm -udp -1 -map_id 5 -launcher -cookie 2 -transient -assertmode 593 -nostats '
           '-productionmode -idleExitTimeout 30 -idleUpkeep 30 -MARTY_enabled -maxLevel 50 -aggrocap 17 '
           '-targetcapmode 1 -locale 0')
KINGS_ROW = 'maps/City_Zones/City_01_02/City_01_02.txt'
OFFICE = 'maps/missions/Office/Office_30/Office_30_Layout_02_01.txt'


def request(number, name=KINGS_ROW, cookie=2, fixed=True, info='', **more):
    return {'format': 1, 'sequence': cookie, 'map_id': number, 'cookie': cookie, 'base_map_id': number,
            'is_static': int(fixed), 'transient': 0, 'dont_auto_start': 0, 'preload_transient': 0, 'db_process_id': 9,
            'map_name': name, 'mission_info': info, 'command': COMMAND, **more}


class FakeChild:
    def __init__(self, label, log, arguments, extra):
        self.label, self.log, self.arguments, self.extra = label, Path(log), arguments, extra
        self.lines, self.started, self.process = [], 0.0, mock.Mock(returncode=None)

    def alive(self):
        return self.process.returncode is None

    def fresh_lines(self):
        lines, self.lines = self.lines, []
        return lines

    def text(self, limit=0):
        return 'its last words'

    def rename(self, name):
        self.log = Path(name)

    def stop(self):
        if self.alive():
            self.process.returncode = -15


class FakeServers:
    def __init__(self):
        self.started, self.asked, self.place = [], [], (1, False)

    def start_map(self, label, log, port, arguments, **extra):
        self.started.append(FakeChild(label, log, arguments, extra))
        return self.started[-1]

    def port_is_free(self, port):
        return True

    def query(self, *words):
        self.asked.append(words)
        return ''

    def hero_place(self, number):
        return self.place


class TheZones(Quiet):
    """What the launcher does when DbServer asks for maps, without a single real server."""

    def setUp(self):
        super().setUp()
        for name in (KINGS_ROW, OFFICE, setup.ATLAS_PARK, 'maps/City_Zones/City_02_01/City_02_01.txt'):
            path = unpack.spelled(common.SERVER, 'data/' + name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('')
        self.now = 1000.0
        self.free = 9e9
        for patch in (mock.patch('time.monotonic', side_effect=lambda: self.now),
                      mock.patch.object(zones, 'available_memory', side_effect=lambda: self.free)):
            patch.start()
            self.addCleanup(patch.stop)
        self.servers = FakeServers()
        self.zones = zones.Zones(self.servers, mock.Mock(heroes=lambda: [(7, 'Ann', 3)]))
        self.zones.prepare()
        self.zones.load_ahead()
        self.spare = self.zones.spare.child

    def ask(self, *arguments, **more):
        value = request(*arguments, **more)
        (zones.REQUESTS / f'map-{value["map_id"]}-{value["cookie"]}.json').write_text(json.dumps(value) + '\n')

    def pass_time(self, seconds):
        for _ in range(int(seconds)):
            self.now += 1
            self.zones.tick()

    def opens(self, number):
        child = self.zones.maps[number].child
        child.lines.append('ARMPORT_SERVER_STARTUP_V1 status=ok map_id=%d phase=ready_published elapsed_ms=1' % number)
        self.zones.tick()
        return child

    def enters(self, number, **kinds):
        """The whole way of a hero into a map."""
        self.ask(number, cookie=number + 1, **kinds)
        self.zones.tick()
        child = self.opens(number)
        self.arrives(number)
        return child

    def arrives(self, number):
        self.stamp = getattr(self, 'stamp', 1) + 1
        self.zones.maps[number].child.lines.append(
            f'ARMPORT_CLIENT_READY_V1 utc_ms={self.stamp} map_id={number} port=5507 name="Ann" auth="COHLOCAL"')
        self.servers.place = (number, False)
        self.zones.tick()

    def test_a_request_is_read_once_and_goes_to_the_server_loaded_ahead(self):
        self.assertEqual(self.spare.arguments[:2], ['-map_id', '0'])
        self.assertIn('ARMPORT_SPARE_FILE', self.spare.extra)
        self.spare.lines.append('ARMPORT_SPARE_V1 status=waiting pid=1 placeholder_map_id=0')
        self.ask(5)
        self.zones.tick()
        self.assertEqual((common.RUN / 'next-map.txt').read_bytes(), b'ARMPORT_SPARE_ASSIGN_V1 map_id=5 cookie=2\n')
        self.assertEqual(list(zones.REQUESTS.iterdir()), [])
        self.assertIs(self.zones.maps[5].child, self.spare)
        self.assertTrue(self.zones.maps[5].was_spare)
        self.assertEqual(len(self.servers.started), 1)

    def test_only_the_games_own_options_are_passed_on(self):
        self.assertEqual(zones.options_of(COMMAND), zones.USUAL)
        self.assertEqual(zones.options_of('x -maxLevel 1;2 -aggrocap'), ())

    def test_other_options_get_a_server_of_their_own(self):
        self.ask(5, command=COMMAND.replace('-maxLevel 50', '-maxLevel 20'))
        self.zones.tick()
        self.assertFalse(self.spare.alive())
        self.assertEqual(self.servers.started[-1].arguments[:6], ['-map_id', '5', '-cookie', '2', '-maxLevel', '20'])

    def test_what_is_not_a_request_is_ignored(self):
        for name, text in (('map-5-2.json', '{'), ('map-5-3.json', json.dumps(request(5, cookie=2))),
                           ('map-6-1.json', json.dumps({'format': 1}))):
            (zones.REQUESTS / name).write_text(text)
        self.zones.tick()
        self.assertEqual((self.zones.maps, self.servers.asked), ({}, []))

    def test_a_map_that_is_not_served_is_given_back(self):
        self.ask(900, 'maps/Arena/Arena_01.txt', fixed=False, info='A:1')
        self.ask(901, 'maps/missions/Office/Office_30/gone.txt', cookie=3, fixed=False, info='1:0')
        self.zones.tick()
        self.assertEqual(self.servers.asked, [('-delink', '900'), ('-delink', '901')])
        self.assertEqual(self.zones.maps, {})

    def test_the_kinds_of_maps(self):
        kind = lambda **more: zones.kind_of({'name': KINGS_ROW, 'fixed': True, 'ahead': False, 'info': '', **more})
        self.assertEqual(kind(), 'zone')
        self.assertEqual(kind(name=OFFICE.replace('/', '\\'), fixed=False, info='7:1'), 'mission')
        self.assertIsNone(kind(name=OFFICE, fixed=False))
        self.assertEqual(kind(name='Base(supergroupid=3,userid=0)', fixed=False, info='B:3:0'), 'base')
        self.assertIsNone(kind(name='Base(supergroupid=0,userid=9)', fixed=False, info='B:0:9'))
        self.assertIsNone(kind(ahead=True))

    def test_the_zone_left_behind_closes_and_the_next_server_is_loaded(self):
        atlas = self.enters(1, name=setup.ATLAS_PARK)
        self.pass_time(zones.SETTLED + 6)
        self.assertIsNotNone(self.zones.spare)
        self.enters(5)
        self.assertTrue(atlas.alive())
        self.pass_time(zones.AHEAD + 5)
        self.assertTrue(atlas.alive() and self.zones.spare is not None)  # the next one does not wait for that
        self.pass_time(zones.SETTLED - zones.AHEAD - 7)
        self.assertTrue(atlas.alive())
        self.servers.place = (5, True)  # the hero is just leaving again
        self.pass_time(8)
        self.assertTrue(atlas.alive())
        self.servers.place = (5, False)
        self.pass_time(6)
        self.assertFalse(atlas.alive())
        self.pass_time(6)
        self.assertEqual((list(self.zones.maps), self.zones.spare is not None), ([5], True))

    def test_the_way_out_of_a_mission_stays_open_and_an_unfinished_mission_waits(self):
        zone = self.enters(5)
        self.pass_time(zones.SETTLED + 6)
        mission = self.enters(915, name=OFFICE, fixed=False, info='7:1')
        self.pass_time(200)
        self.assertTrue(zone.alive())
        self.assertIsNone(self.zones.spare)  # in a mission nothing is loaded ahead
        self.arrives(5)                      # defeated, and awake in the hospital
        self.pass_time(200)
        self.assertTrue(mission.alive())
        self.arrives(915)
        self.arrives(5)
        self.pass_time(zones.UNFINISHED + 20)
        self.assertFalse(mission.alive())
        self.assertEqual(self.zones.trouble, [])

    def test_a_finished_mission_ends_by_itself(self):
        self.enters(5)
        mission = self.enters(915, name=OFFICE, fixed=False, info='7:1')
        mission.process.returncode = 0
        self.zones.tick()
        self.assertEqual((list(self.zones.maps), self.zones.trouble), ([5], []))

    def test_a_crash_is_reported_and_the_zone_can_be_asked_for_again(self):
        zone = self.enters(5)
        zone.process.returncode = 3
        self.zones.tick()
        self.assertEqual(len(self.zones.trouble), 1)
        self.assertIn('exit code 3', self.zones.trouble[0])
        self.ask(5, cookie=44)
        self.zones.tick()
        self.assertTrue(self.zones.maps[5].child.alive())

    def test_the_game_can_see_that_its_server_has_ended(self):
        zone = self.enters(5)
        port = self.zones.maps[5].port
        told = common.RUN / 'ended' / str(port)
        self.assertFalse(told.exists())
        zone.process.returncode = 3
        self.zones.tick()
        self.assertTrue(told.exists())
        self.enters(5)  # the next server is not on the same port: the game may still be looking
        self.assertNotEqual(self.zones.maps[5].port, port)
        self.assertTrue(told.exists())
        self.zones.last_port = port - 1
        self.pass_time(zones.SETTLED + 6)  # one is loaded ahead, and now it is that port's turn
        self.assertEqual(self.zones.spare.port, port)
        self.assertFalse(told.exists())

    def heads_for_a_base_that_ends(self):
        zone = self.enters(5)
        self.ask(915, 'Base(supergroupid=3,userid=0)', fixed=False, info='B:3:0', cookie=8)
        self.zones.tick()
        self.opens(915).process.returncode = 0
        self.zones.tick()
        return zone

    def test_a_hero_on_the_way_into_a_map_that_ends_is_not_left_waiting(self):
        zone = self.heads_for_a_base_that_ends()
        port = self.zones.maps[5].port
        self.servers.place = 'gone'
        self.assertTrue(zone.alive())
        self.pass_time(zones.STRANDED + 1)
        self.assertFalse(zone.alive())
        self.assertTrue((common.RUN / 'ended' / str(port)).exists())
        self.assertEqual(self.zones.trouble, ['The supergroup base closed before the hero was inside.'])

    def test_a_hero_who_is_back_in_the_zone_stays_there(self):
        zone = self.heads_for_a_base_that_ends()
        self.servers.place = (5, False)
        self.pass_time(zones.STRANDED + 2)
        self.assertTrue(zone.alive())
        self.assertEqual(self.zones.trouble, [])

    def test_a_map_that_does_not_open_is_given_back(self):
        self.ask(5)
        self.zones.tick()
        self.pass_time(zones.OPENING + 2)
        self.assertEqual(self.servers.asked, [('-delink', '5')])
        self.assertFalse(self.spare.alive())
        self.assertIn('did not open', self.zones.trouble[0])

    def test_with_little_memory_only_the_heros_maps_stay(self):
        self.enters(5)
        self.pass_time(zones.SETTLED + 6)
        spare = self.zones.spare.child
        self.free = 1e9
        self.pass_time(6)
        self.assertFalse(spare.alive())
        old = self.zones.maps[5].child
        self.ask(6, 'maps/City_Zones/City_02_01/City_02_01.txt', cookie=9)
        self.zones.tick()
        self.assertTrue(old.alive())  # the hero still stands there
        self.opens(6)
        self.arrives(6)
        self.ask(1, setup.ATLAS_PARK, cookie=10)
        self.zones.tick()
        self.assertFalse(old.alive())

    def test_an_older_line_does_not_move_the_hero_back(self):
        self.enters(5)
        self.enters(6, name='maps/City_Zones/City_02_01/City_02_01.txt')
        self.stamp = 0
        self.arrives(5)
        self.assertEqual(self.zones.here, 6)


class PathMaps(InAFolder):
    GRAPH = bytes(range(256)) * 40

    def pack(self, name, inside, files):
        path = common.DOWNLOADS / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(packed([('payloads/runtime/' + inside, packed(files))], zipfile.ZIP_STORED))
        return path

    def setUp(self):
        super().setUp()
        common.remove_tree(common.SERVER)
        paths._known = None
        self.addCleanup(setattr, paths, '_known', None)
        name = 'data/server/maps/city_zones/city_01_02/city_01_02.txt.v8.bcn'
        one = self.pack('one.zip', 'zone-beacons-5.zip', [(name, b'older'), (name + '.date', b'x' * 12), ('manifest.json', b'{}')])
        two = self.pack('two.zip', 'mission-beacons-b-03.zip', [(name, self.GRAPH), (name + '.date', b'y' * 12)])
        self.assertEqual(paths.build([one, two], expected=1), 1)

    def test_a_map_gets_its_own_in_the_folder_that_is_there(self):
        folder = common.SERVER / 'data/server/maps/City_Zones'
        folder.mkdir(parents=True)
        self.assertTrue(paths.install(KINGS_ROW))
        self.assertTrue(paths.install(KINGS_ROW.replace('/', '\\')))
        found = {path.name: path.read_bytes() for path in folder.rglob('*') if path.is_file()}
        self.assertEqual(found, {'city_01_02.txt.v8.bcn': self.GRAPH, 'city_01_02.txt.v8.bcn.date': b'y' * 12})
        self.assertEqual([path.name for path in folder.parent.iterdir()], ['City_Zones'])

    def test_a_map_without_one_opens_without(self):
        self.assertFalse(paths.install(OFFICE))

    def test_a_pack_that_was_deleted_or_damaged_is_no_reason_to_stop(self):
        raw = bytearray((common.DOWNLOADS / 'two.zip').read_bytes())
        raw[paths.index()[paths.map_key(KINGS_ROW) + paths.ENDING][1] + 100] ^= 0xff
        (common.DOWNLOADS / 'two.zip').write_bytes(raw)
        self.assertFalse(paths.install(KINGS_ROW))
        (common.DOWNLOADS / 'two.zip').unlink()
        self.assertFalse(paths.install(KINGS_ROW))
        self.assertEqual([p for p in common.SERVER.rglob('*') if p.is_file()], [])

    def test_packs_with_too_few_are_refused(self):
        with self.assertRaisesRegex(common.Problem, 'only 1'):
            paths.build([common.DOWNLOADS / 'one.zip'])


class Options(unittest.TestCase):
    """What the player can switch (coh/options.py), and what becomes of it."""

    def setUp(self):
        self.addCleanup(lambda: options.FILE.unlink(missing_ok=True))
        patch = mock.patch('sys.stdout', new_callable=io.StringIO)
        self.said = patch.start()
        self.addCleanup(patch.stop)

    def test_without_a_file_or_with_a_broken_one_it_is_as_it_was_made(self):
        made = {name: value for name, value, _ in options.KNOWN}
        self.assertEqual(options.load(), made)
        for text in ('{', '[]', '{"unlock": "no", "something": true}'):
            common.write_private(options.FILE, text)
            self.assertEqual(options.load(), made, text)

    def test_by_words(self):
        options.change(['teammates=off', 'effects=on'])
        self.assertEqual({name for name, on in options.load().items() if on},
                         {'unlock', 'primalist', 'market', 'taskforces', 'effects'})
        with self.assertRaises(common.Problem):
            options.change(['teammates'])
        with self.assertRaises(common.Problem):
            options.change(['party=on'])

    def test_in_a_window(self):
        folder = Path(tempfile.mkdtemp(dir=SCRATCH.name))
        program = folder / 'kdialog'
        for text, expected in (('printf "unlock\\naccolades\\n"', {'unlock', 'accolades'}), ('exit 1', {'unlock', 'accolades'}),
                               ('true', set())):
            program.write_text(f'#!/bin/sh\n{text}\n')
            program.chmod(0o755)
            with mock.patch.dict(os.environ, {'PATH': f'{folder}:/usr/bin:/bin', 'DISPLAY': ':0'}):
                options.change([])
            self.assertEqual({name for name, on in options.load().items() if on}, expected, text)

    def test_the_servers_get_what_is_on_and_nothing_else(self):
        off = {name: False for name, _, _ in options.KNOWN}
        self.assertEqual((options.for_zone_servers(off), options.for_client(off)), ({}, {}))
        self.assertEqual(options.for_zone_servers(dict(off, taskforces=True, unlock=True)),
                         {'ARMPORT_UNLOCK_ALL': 1, 'ARMPORT_SOLO_TASK_FORCES': 1})
        self.assertEqual(options.for_client(dict(off, unlock=True)), {'ARMPORT_UNLOCK_ALL': 1})
        for values in (options.for_client, options.for_zone_servers):       # who may be one is asked on both sides
            self.assertEqual(values(dict(off, primalist=True)), {'ARMPORT_PRIMALIST': 1})

    def test_a_saved_primalist_stays_playable(self):
        self.addCleanup(lambda: options.PRIMALIST.unlink(missing_ok=True))
        options.change(['primalist=off'])
        self.assertFalse(options.load()['primalist'])
        self.assertNotIn('stays', self.said.getvalue())
        options.remember(True)
        self.assertTrue(options.load()['primalist'])
        options.change(['primalist=off'])
        self.assertIn('stays as long as one of your heroes is one', self.said.getvalue())
        self.assertTrue(options.load()['primalist'])
        options.remember(False)         # deleted: the answer from before counts again
        self.assertFalse(options.load()['primalist'])

    def test_the_auction_house_needs_its_prices(self):
        there = servers.Servers(None, None, None)
        self.assertEqual(there.market(), {})
        servers.PRICES.parent.mkdir(parents=True, exist_ok=True)
        servers.PRICES.write_text('COH_LOCAL_MARKET_PRICES_V1\n')
        self.addCleanup(servers.PRICES.unlink)
        switches = there.market()
        self.assertEqual(switches['COH_WINE_DB_LOCAL_MARKET'], 1)
        self.assertTrue(switches['COH_WINE_DB_LOCAL_MARKET_STATE'].endswith('saves\\local-market.txt'))
        there.options['market'] = False
        self.assertEqual(there.market(), {})


class Primalist(unittest.TestCase):
    """The archetype the Thor app finished, put into the servers' data (coh/primalist.py)."""

    NAMES = b'1 "TRUE"\r\n2 "Class_Blaster"\r\n'

    def setUp(self):
        self.addCleanup(common.remove_tree, common.SERVER)
        for name, raw in (('data/Defs/classes.def', b'old'), (primalist.NAMES, self.NAMES),
                          *((f'{primalist.LISTS}/{name}', b'old list') for name in (*primalist.COMPILED, 'badges.bin'))):
            path = common.SERVER / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        self.shared = common.SERVER / 'client-has-it-too'
        os.link(common.SERVER / 'data/Defs/classes.def', self.shared)

    def app(self, **texts):
        texts = texts or {'defs/classes.def': (b'new', True), 'defs/classes/pc_primalist.def': (b'the class', False)}
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, 'w') as archive:
            files = {}
            for name, (raw, replaces) in texts.items():
                files[name] = dict({'sha256': hashlib.sha256(raw).hexdigest()}, **({'replaces': 'x'} if replaces else {}))
                archive.writestr('data/' + name, raw)
            archive.writestr('manifest.json', json.dumps({'files': files}))
        app = common.HOME / 'app.zip'
        with zipfile.ZipFile(app, 'w') as archive:
            archive.writestr(primalist.ARCHIVE, packed.getvalue())
        self.addCleanup(app.unlink)
        return app

    def test_the_servers_get_their_own_copies(self):
        self.assertEqual(primalist.install(self.app()), 2)
        data = common.SERVER / 'data'
        self.assertEqual((data / 'Defs/classes.def').read_bytes(), b'new')      # in the spelling that was there
        self.assertEqual(self.shared.read_bytes(), b'old')                      # the game's own is another file now
        self.assertEqual((data / 'Defs/classes/pc_primalist.def').read_bytes(), b'the class')
        self.assertEqual(sorted(path.name for path in (common.SERVER / primalist.LISTS).iterdir()), ['badges.bin'])
        self.assertFalse(primalist.compiled())

    def test_the_database_knows_the_class_by_the_next_number(self):
        app = self.app()
        primalist.install(app)
        names = (common.SERVER / primalist.NAMES).read_bytes()
        self.assertEqual(names, self.NAMES + b'3 "Class_Primalist"\r\n')
        primalist.install(app)          # again: nothing new
        self.assertEqual((common.SERVER / primalist.NAMES).read_bytes(), names)
        with self.assertRaises(common.Problem):
            primalist.with_class(b'1 "TRUE"\n')

    def test_a_text_it_changes_must_be_there(self):
        with self.assertRaises(common.Problem):
            primalist.install(self.app(**{'defs/other.def': (b'new', True)}))

    def test_compiled_means_both_lists_and_the_class_in_them(self):
        primalist.install(self.app())
        folder = common.SERVER / primalist.LISTS
        (folder / 'classes.bin').write_bytes(b'Parse6 Class_Primalist')
        self.assertFalse(primalist.compiled())
        (folder / 'powers.bin').write_bytes(b'Parse6')
        self.assertTrue(primalist.compiled())
        (folder / 'classes.bin').write_bytes(b'Parse6 Class_Blaster')
        self.assertFalse(primalist.compiled())


class FromSteam(unittest.TestCase):
    """The entry in Steam's library, and messages where there is no terminal (coh/steam.py)."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(dir=SCRATCH.name))
        for patch in (mock.patch('sys.stdout', new_callable=io.StringIO),
                      mock.patch.dict(os.environ, {'PATH': f'{self.folder}:/usr/bin:/bin', 'HOME': str(self.folder)})):
            patch.start()
            self.addCleanup(patch.stop)

    def program(self, name, text):
        path = self.folder / name
        path.write_text(f'#!/bin/sh\n{text}\n')
        path.chmod(0o755)

    def test_the_entry_is_handed_to_steam(self):
        with self.assertRaisesRegex(common.Problem, 'not set up'):
            steam.add()
        entry = Path(steam.entry())
        entry.parent.mkdir(parents=True)
        entry.write_text('[Desktop Entry]\n')
        with self.assertRaisesRegex(common.Problem, 'by hand'):
            steam.add()
        self.program('steamos-add-to-steam', f'echo "$1" > {self.folder}/taken')
        steam.add()
        self.assertEqual((self.folder / 'taken').read_text().strip(), str(entry))
        self.program('steamos-add-to-steam', 'echo "no Steam" >&2; exit 1')
        with self.assertRaisesRegex(common.Problem, 'no Steam'):
            steam.add()

    def test_a_message_goes_to_the_first_window_there_is(self):
        steam.show('nothing here shows windows', programs=('missing',))
        self.program('zenity', f'for word; do last=$word; done; echo "$last" > {self.folder}/said')
        steam.show('Something is wrong.', programs=('kdialog-missing', 'zenity'))
        self.assertEqual((self.folder / 'said').read_text(), 'Something is wrong.\n')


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
    for window in windows:
        if isinstance(window, int):
            text += f'COH_SLEEP_V1 seconds={window}\r\n'
            continue
        if isinstance(window, str):
            text += f'ArmPort zone: 1689695 map.start {window} tid=36\r\n'
            continue
        world, fps, times = window
        frames = sum(times.values())
        text += (f'ARMPORT_FRAME_RATE_V1 fps={fps:.2f} frames={frames} seconds=5.00 maxfps=0 menu=120\r\n'
                 'ARMPORT_WORKER_V1 seconds=5.00 worker_sleeps=0\r\n'
                 f'COH_FRAME_TIMES_V1 world={world} frames={frames} longest_ms={max(times) + 0.5:.1f} pos=1,2,-3 ms='
                 + ''.join(f'{ms}:{count},' for ms, count in sorted(times.items())) + '\r\n')
    return text


class TheStartOfTheGame(unittest.TestCase):
    def surroundings(self, **around):
        with mock.patch.dict(os.environ, around, clear=True):
            game = client.Game(mock.Mock(environment=lambda **given: dict(given)), Path('.'))
            return game.environment(1280, 800, True, ready=Path('/x/ready'), chosen=options.load(), vsync=True)

    def test_only_in_gaming_mode_the_game_is_the_only_window(self):
        self.assertEqual(self.surroundings(XDG_CURRENT_DESKTOP='gamescope').get('COH_PAD_ALONE'), '1')
        self.assertEqual(self.surroundings(GAMESCOPE_WAYLAND_DISPLAY='gamescope-0').get('COH_PAD_ALONE'), '1')
        self.assertNotIn('COH_PAD_ALONE', self.surroundings(XDG_CURRENT_DESKTOP='KDE'))
        self.assertNotIn('COH_PAD_ALONE', self.surroundings())

    def test_what_the_registry_gets_at_the_start(self):
        """regedit's format: an old one that needs no UTF-16, lines that end as Windows wants them, a value to delete."""
        text = client.AT_START.decode('ascii')
        self.assertNotIn('\n', text.replace('\r\n', ''))
        head, game, controllers = text.split('\r\n\r\n')
        self.assertEqual(head, 'REGEDIT4')
        self.assertEqual(game.split('\r\n'), ['[HKEY_CURRENT_USER\\Software\\Cryptic\\CoH]', '"GameProgress"=-',
                                              '"ShowLoginDialog"="1"'])
        self.assertEqual(controllers.split('\r\n'), ['[HKEY_LOCAL_MACHINE\\System\\CurrentControlSet\\Services\\winebus]',
                                                     '"DisableHidraw"=dword:00000001', ''])

    def test_the_game_gets_steams_controller_and_the_servers_none(self):
        """SDL hides 28de:11ff without the first; on the desktop it would take the Deck's own controls without the second."""
        with mock.patch.dict(os.environ, {'SDL_GAMECONTROLLER_IGNORE_DEVICES': '0x28de/0x1205', 'DISPLAY': ':1'}, clear=True):
            game, servers_ = wine.client_prefix().environment(), wine.server_prefix().environment()
        self.assertEqual((game['SDL_GAMECONTROLLER_ALLOW_STEAM_VIRTUAL_GAMEPAD'], game['SDL_JOYSTICK_HIDAPI_STEAMDECK']), ('1', '0'))
        self.assertEqual(game['SDL_GAMECONTROLLER_IGNORE_DEVICES'], '0x28de/0x1205')
        self.assertNotIn('winebus', game['WINEDLLOVERRIDES'])
        self.assertIn('winebus.sys=', servers_['WINEDLLOVERRIDES'].split(';'))
        self.assertNotIn('DISPLAY', servers_)


class TheDoorList(unittest.TestCase):
    def test_it_has_what_other_zones_ask_for_and_no_more(self):
        """DbServer sends the list packed to every zone and base; what a busy one cannot take at once breaks."""
        text = lzma.decompress((HERE / 'server' / 'doors.db.xz').read_bytes()).decode('latin-1')
        kinds = set(re.findall(r'(?m)^DoorType (\w+)$', text))
        self.assertEqual(kinds, {'MissionLocation', 'PersistentNPC'})
        self.assertGreater(text.count('ContainerEnd'), 6000)
        self.assertGreater(len(set(re.findall(r'(?m)^MapId (\d+)$', text))), 60)
        self.assertLess(len(zlib.compress(text.encode('latin-1'))), 180_000)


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

    def test_a_night_asleep_is_not_a_night_at_0_fps(self):
        good, waking = (1, 100, {10: 500}), (1, 0.01, {200: 1})
        text = log(good, good, good, 28800, waking, good, good, good, good, 9, waking, good)
        summary = report.frame_summary(report.windows(text))
        self.assertEqual((summary['average_fps'], summary['seconds'], summary['longest_frame_ms']), (100, 15, 10.5))
        self.assertEqual(report.naps(text), [28800])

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

    def test_each_place_has_its_own_numbers(self):
        found = report.windows(log(KINGS_ROW, *[(1, 40, {25: 200})] * 4, (0, 9, {110: 45}), OFFICE, *[(1, 90, {11: 450})] * 4,
                                   (0, 9, {110: 45}), KINGS_ROW, *[(1, 60, {16: 300})] * 4))
        there = report.places(found)
        self.assertEqual([(p['map'], p['seconds'], p['average_fps'], p['windows_at_60_percent']) for p in there],
                         [(KINGS_ROW, 20, 50, 50), (OFFICE, 10, 90, 100)])
        self.assertEqual(report.frame_summary(found)['slowest_5s_map'], KINGS_ROW)
        self.assertEqual(report.place_name(OFFICE), 'mission Office_30_Layout_02_01')
        found = report.windows(log(KINGS_ROW, *[(1, 40, {25: 200})] * 3, (0, 9, {110: 45}), '', *[(1, 90, {11: 450})] * 3))
        self.assertEqual([report.place_name(p['map']) for p in report.places(found)][1:], ['supergroup base'])

    def test_waiting_for_a_60_hz_screen_is_not_being_late(self):
        """With vsync every frame takes 16 to 18 ms; one that missed a picture takes 33."""
        steady, rough = (1, 60, {16: 180, 17: 100, 18: 20}), (1, 55, {16: 200, 17: 60, 33: 15})
        text = log(steady, steady, steady, steady)
        self.assertLess(report.frame_summary(report.windows(text))['frames_in_time_percent'], 90)
        summary = report.frame_summary(report.windows(text), report.SYNCED)
        self.assertEqual(summary['frames_in_time_percent'], 100)
        self.assertEqual(report.verdict(summary, True), '60 fps: yes, the whole time.')
        summary = report.frame_summary(report.windows(log(steady, steady, steady, rough)), report.SYNCED)
        self.assertEqual(summary['frames_in_time_percent'], 97.39)

    def test_what_became_of_the_controller(self):
        lines = ['no controller yet', 'controller connected', 'first input', 'controller gone']
        told = [report.pad(''.join(f'COH_PAD_V1 {line}\r\n' for line in lines[:count])) for count in range(5)]
        self.assertEqual(told, [None, 'none', 'connected', 'used', 'used'])

    def test_what_the_game_would_have_shown_in_a_window(self):
        text = 'winMsgAlert: No full screen.\r\nx winMsgAlert: not this\r\nwinMsgAlert: No full screen.\nwinMsgAlert: Second\n'
        self.assertEqual(report.alerts(text), ['No full screen.', 'Second'])

    def test_old_reports_and_logs_go_and_nothing_else(self):
        logs, desktop = (Path(tempfile.mkdtemp(dir=SCRATCH.name)) for _ in range(2))
        for number in range(30):
            (logs / f'20261201-1200{number:02}').mkdir()
            (logs / f'20261201-1200{number:02}' / 'game.txt').write_text('x')
            (desktop / f'coh-report-20261201-1200{number:02}.zip').write_text('x')
        for path in (logs / 'setup', desktop / 'coh-report-mine.zip', desktop / 'photo.png'):
            path.write_text('x')
        report.tidy(logs, desktop)
        self.assertEqual(sorted(p.name for p in logs.iterdir()), [f'20261201-1200{n}' for n in range(10, 30)] + ['setup'])
        self.assertEqual(sorted(p.name for p in desktop.iterdir()),
                         [f'coh-report-20261201-1200{n}.zip' for n in range(25, 30)] + ['coh-report-mine.zip', 'photo.png'])

    def test_the_text_and_the_file_to_send(self):
        folder = Path(tempfile.mkdtemp(dir=SCRATCH.name)) / '20261225-120000'
        folder.mkdir()
        common.write_private(common.SAVES / 'secret.json', json.dumps({'database': 'ab' * 24}))
        (folder / 'dbserver.txt').write_text('SqlLogin Password=' + 'ab' * 24)
        warm = (1, 100, {10: 500})
        result = {'time': 'now', 'frames': self.summary(warm, warm, warm), 'use': None, 'start': {'database': 1.0},
                  'places': [], 'zones': [{'title': 'Kings Row', 'seconds': 3.6}, {'title': 'a mission', 'seconds': 2}],
                  'trouble': ['The server of Kings Row ended by itself (exit code 3).'],
                  'options': {'effects': False, 'fps_cap': 0, 'screen': '1280x800', 'full_screen': True,
                              'extras': ['unlock', 'market']}, 'market': ['ready heroes=1 slots=0'], 'pad': 'connected',
                  'controllers': [['Microsoft X-Box 360 pad 0', '28de:11ff']],
                  'saved': True, 'heroes': ['Ann, level 2'], 'problem': None, 'machine': report.machine(), 'renderer': None}
        target = report.bundle(folder, result, folder.parent)
        with zipfile.ZipFile(target) as archive:
            text = archive.read('20261225-120000/report.txt').decode()
            self.assertIn('average             100 fps', text)
            self.assertIn('saved: yes (Ann, level 2)', text)
            self.assertIn('places opened: Kings Row 3.6 s, a mission 2 s', text)
            self.assertIn('went wrong: The server of Kings Row ended', text)
            self.assertIn('extras: unlock, market', text)
            self.assertIn('controller: connected, but nothing was pressed', text)
            self.assertIn('this system has Microsoft X-Box 360 pad 0 28de:11ff', text)
            self.assertNotIn('ab' * 24, archive.read('20261225-120000/dbserver.txt').decode())


class TheBranch(unittest.TestCase):
    def test_the_manifest_is_current(self):
        done = subprocess.run([sys.executable, str(HERE / 'make_manifest.py'), '--check'], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_every_download_is_pinned(self):
        pins = json.loads((HERE / 'pins.json').read_text())['downloads']
        self.assertEqual(set(pins), {'app', 'client', 'wine', 'postgres', *setup.GAME_PACKS, *setup.PATH_PACKS})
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
