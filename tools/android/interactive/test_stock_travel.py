"""The game's own zone travel: requested zones started with their cookie, two servers, arrival."""
from pathlib import Path
import json
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'android/guest'))
import character_zoning as zoning
import external_map_supervisor as supervisor
import zone_travel

SESSION = 'a' * 32
COMMAND = '.\\mapserver.exe -db 127.0.0.1 -udp -1 -map_id {map_id} -launcher -cookie {cookie} -aggrocap 17 -locale 0'


def record(map_id, cookie, sequence):
    return {'format': 1, 'sequence': sequence, 'map_id': map_id, 'cookie': cookie, 'base_map_id': 0,
            'is_static': 1, 'transient': 0, 'dont_auto_start': 0, 'preload_transient': 0, 'db_process_id': 300,
            'map_name': 'maps/City_Zones/City_01_02/City_01_02.txt', 'mission_info': '',
            'command': COMMAND.format(map_id=map_id, cookie=cookie)}


def owned(alive=True, ready=True, lingers=False):
    """A zone server's row. Asked to stop, its process exits (14.0.12: a trip waits for that);
    `lingers` keeps it alive until the test says otherwise."""
    process = SimpleNamespace(process=Mock(), overflow=False)
    process.process.poll.return_value = None if alive else 1
    if not lingers:
        process.process.terminate.side_effect = lambda: setattr(process.process.poll, 'return_value', -15)
    return {'process': process, 'progress_path': Path('/nonexistent/progress.bin'), 'ready': ready}


class StockTravelTests(unittest.TestCase):
    def instance(self, *, requested=True, layer=True):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        value = zoning.LocalCharacterZoningServer.__new__(zoning.LocalCharacterZoningServer)
        with patch.dict('os.environ', {zone_travel.ENABLE_ENVIRONMENT: '1' if requested else '0'}):
            value.stock = {'requested': zone_travel.requested(), 'enabled': False, 'starts': [], 'evictions': [],
                           'arrivals': 0, 'transfer_wait_observed': 0, 'decisions': []}
        value.stock_starts = {}
        value.manual_atlas_startup = {'external_maps': {'build_input_sha256': 'b' * 64}} if layer else {}
        value.monorail_qualified = True
        value.owner = SimpleNamespace(args=SimpleNamespace(state=Path(temporary.name), session_id=SESSION))
        value.ctx = SimpleNamespace(event=Mock(), report={})
        value.active_map_id = 1
        value.epoch = 0
        value.pending = None
        value.maps = {1: owned()}
        value.creation_report = {'client_pid': 44}
        value.zoning_report = {'events': [], 'transfers': []}
        value.map_launch_history = Mock()
        value._map_progress = Mock(return_value={'available': True, 'tick_completed': 3, 'unchanged_seconds': 0})
        value.live_progress = Mock(return_value=True)
        value.root = Path(temporary.name)
        return value

    def supervisor(self, value):
        directory = value.owner.args.state / ('requests-%d' % len(value.stock['starts']))
        directory.mkdir()
        return supervisor.ExternalMapSupervisor(directory, **value.external_maps_options())

    def publish(self, sup, map_id, cookie, sequence):
        import json
        (sup.directory / ('map-%d-%d.json' % (map_id, cookie))).write_text(
            json.dumps(record(map_id, cookie, sequence), separators=(',', ':')) + '\n')
        return '%s map_id=%d cookie=%d static=1\n' % (supervisor.MARKER, map_id, cookie)

    def test_station_queue_off_and_policy_only_with_the_layer(self):
        value = self.instance()
        self.assertTrue(value.stock_travel_active())
        self.assertFalse(value.monorail_enabled())
        options = value.external_maps_options()
        self.assertTrue(value.stock['enabled'])
        self.assertTrue(options['session_maps'](1))
        self.assertFalse(options['session_maps'](5))
        for changes in ({'requested': False}, {'layer': False}):
            other = self.instance(**changes)
            self.assertFalse(other.stock_travel_active())
            self.assertTrue(other.monorail_enabled())
            self.assertEqual(other.external_maps_options(), {'session_maps': other.EXTERNAL_SESSION_MAPS})

    def test_request_is_started_with_its_cookie_then_ready(self):
        value = self.instance()
        sup = self.supervisor(value)
        spawned = []

        def spawn(map_id, **keywords):
            spawned.append((map_id, keywords))
            value.maps[map_id] = owned(ready=False)
        value._spawn_map = spawn
        value.live_progress = Mock(return_value=False)
        console = '\n' + supervisor.ACK + '\n' + self.publish(sup, 5, 77, 1)
        sup.poll(console)
        value.serve_external_maps(sup)
        self.assertEqual(spawned, [(5, {'cookie': 77, 'port': 7003, 'options': ('-aggrocap', '17')})])
        self.assertEqual(value.maps[5]['cookie'], 77)
        self.assertIn(5, value.stock_starts)
        value.live_progress = Mock(return_value=True)
        value.serve_external_maps(sup)
        self.assertTrue(value.maps[5]['ready'])
        self.assertEqual(value.stock_starts, {})
        self.assertEqual(sup.report()['counts']['start_ready'], 1)
        self.assertTrue(value.stock['starts'][0]['ready'])

    def test_a_request_is_taken_between_inspections(self):
        """0.13.81: the session looked for zone start requests every five seconds.

        Measured "request to map ready" was always a multiple of five seconds (10.1, 15.1 s
        in CI; 20.2, 20.3, 25.3 s on the Thor): the request waited for the next inspection.
        """
        value = self.instance()
        sup = self.supervisor(value)
        value.external_maps, value.process = sup, SimpleNamespace(text=lambda: console[0])
        value.external_maps_next, value.external_maps_query, value.query_count = 0, None, 0
        value.creation_report['external_maps'] = {}
        value.tick_spare = Mock()
        spawned = []
        value._spawn_map = lambda map_id, **keywords: (spawned.append(map_id),
                                                       value.maps.__setitem__(map_id, owned(ready=False)))
        value.live_progress = Mock(return_value=False)
        console = ['\n' + supervisor.ACK + '\n']
        clock = [100.0]
        with patch('time.monotonic', lambda: clock[0]):
            # Nothing asked for: one directory listing, no console read, no ordinary tick.
            value.tick_external_maps = Mock(side_effect=AssertionError('no tick without a request'))
            self.assertFalse(sup.unseen_request())
            self.assertFalse(value.tick_travel_requests())
            del value.tick_external_maps
            clock[0] += 0.1
            console[0] += self.publish(sup, 5, 77, 1)
            self.assertTrue(sup.unseen_request())
            self.assertFalse(value.tick_travel_requests())          # at most twice a second
            self.assertEqual(spawned, [])
            clock[0] += 0.5
            value.external_maps_next = clock[0] + 4.4               # the ordinary tick had just run
            self.assertTrue(value.tick_travel_requests())           # the request does not wait for it
            self.assertEqual(spawned, [5])
            self.assertFalse(sup.unseen_request())
            value.tick_spare.assert_not_called()                    # the spare's idle work keeps its cadence
            self.assertEqual(value.creation_report['travel_request_ticks'],
                             {'format': 1, 'for_new_request': 1, 'while_starting': 0})
            # While the zone starts its readiness is looked at between inspections too, once a second.
            clock[0] += 0.5
            self.assertTrue(value.tick_travel_requests())
            self.assertIn(5, value.stock_starts)                    # limited by the tick's own second
            clock[0] += 0.6
            value.live_progress = Mock(return_value=True)
            self.assertTrue(value.tick_travel_requests())
            self.assertEqual(value.stock_starts, {})
            self.assertTrue(value.maps[5]['ready'])
            self.assertEqual(value.creation_report['travel_request_ticks']['while_starting'], 2)
            clock[0] += 0.6
            self.assertFalse(value.tick_travel_requests())          # nothing waiting any more
            value.tick_spare.assert_not_called()
            # The five-second inspection still runs the spare's work.
            clock[0] += 5
            value.tick_external_maps()
            value.tick_spare.assert_called_once()
        # Without the game's own zone travel there is no supervisor and nothing happens.
        other = self.instance()
        self.assertFalse(other.tick_travel_requests())
        # A stopped supervisor or an unreadable directory is never an error.
        sup.stopped = 'test'
        self.assertFalse(sup.unseen_request())
        gone = self.supervisor(self.instance())
        gone.directory.rmdir()
        self.assertFalse(gone.unseen_request())

    def test_the_session_loop_calls_the_request_check_only_while_playing(self):
        import character_creation_diagnostic as creation
        import client_interactive_diagnostic as interactive
        source = Path(interactive.__file__).read_text()
        self.assertIn('                self.between_polls()\n                time.sleep(.1)\n', source)
        self.assertEqual(interactive.PROGRESS_POLL_SECONDS, 5)
        ticks = []
        session = creation.CharacterCreationDiagnostic.__new__(creation.CharacterCreationDiagnostic)
        session.local_server = SimpleNamespace(tick_travel_requests=lambda: ticks.append(1))
        session.ctx = SimpleNamespace(report={'startup_observed': True})
        session.saved_announced, session.login_announced, session.observer = False, True, object()
        session.between_polls()
        self.assertEqual(ticks, [1])
        for change in ({'saved_announced': True}, {'login_announced': False}, {'observer': None}):
            for name, changed in change.items():
                original = getattr(session, name)
                setattr(session, name, changed)
                session.between_polls()
                setattr(session, name, original)
        session.ctx.report['startup_observed'] = False
        session.between_polls()
        self.assertEqual(ticks, [1])
        session.ctx.report['startup_observed'] = True
        session.local_server = SimpleNamespace()                    # a server without the travel layer
        session.between_polls()

    def test_late_or_exited_start_is_stopped_and_delinked(self):
        value = self.instance()
        sup = self.supervisor(value)
        value._spawn_map = lambda map_id, **keywords: value.maps.__setitem__(map_id, owned(ready=False))
        value.live_progress = Mock(return_value=False)
        sup.poll('\n' + supervisor.ACK + '\n' + self.publish(sup, 5, 77, 1))
        value.serve_external_maps(sup)
        value.stock_starts[5]['deadline'] = time.monotonic() - 1
        process = value.maps[5]['process'].process
        value.serve_external_maps(sup)
        process.terminate.assert_called_once()
        self.assertNotIn(5, value.maps)
        entry = sup.next_delink()
        self.assertEqual((entry['map_id'], entry['reason']), (5, 'start_failed'))
        self.assertFalse(value.stock['starts'][0]['ready'])

    # ---- 0.13.69: the spare zone server -----------------------------------------------------

    OPTIONS = ('-aggrocap', '17')            # what this fixture's requests carry (record())

    def spare_instance(self, *, tree='zones', memory=8000):
        value = self.instance()
        value.owner.root = value.owner.args.state
        value.owner.wine_env = {}
        value.owner.args.wine = '/opt/wine/bin/wine'
        value.runtime = value.owner.args.state
        value.spare = None
        value.spare_next = value.spare_room_next = 0
        value.spare_report = {'format': 1, 'policy': zoning.SPARE_ZONE_POLICY, 'requested': True,
                              'layer_available': True, 'starts': [], 'waiting_reason': None}
        value.server_metrics_enabled = True
        value.stock['enabled'] = True
        value.creation_report['connected_on_atlas'] = True
        value.initial_zone = None
        value.active_since_monotonic = time.monotonic() - zoning.SPARE_SETTLE_SECONDS - 1
        value.zone_tree_prepared = {'runtime': Path('/zones')} if tree == 'zones' else None
        value.zone_tree_for = lambda map_id: {1: 'atlas', 101: 'atlas', 5: 'kings_row'}.get(map_id, tree if map_id == 7 else None)
        value.maps[1]['runtime'] = Path('/atlas')
        value.map_metrics_environment = lambda environment, runtime: dict(environment, ARMPORT_SERVER_METRICS='1')
        value.session_map_options = lambda: ['-notwostagemapxfer']
        value.install_zone_beacon_graph = Mock()
        value.mark_startup_timing = Mock()
        value.map_startup_timing = Mock(return_value=None)
        value.begin_startup_timing = Mock(return_value=None)
        value.stock_request_options = self.OPTIONS
        started = []

        def start(label, command, env):
            process = SimpleNamespace(process=Mock(), overflow=False, output=bytearray())
            process.process.poll.return_value = None
            process.process.terminate.side_effect = (lambda mock=process.process:
                                                     setattr(mock.poll, 'return_value', -15))
            started.append((label, command, env, process))
            return process
        value.ctx.start = start
        patches = [patch.object(zoning, 'available_memory_mib', return_value=memory),
                   patch.object(zoning.character.game, 'check_game_port'),
                   patch.object(zoning.character, 'mapserver_memory_arguments', return_value=['-nosharedmemory']),
                   patch.object(zoning.character, 'LOCAL_CLIENT_LINK_OPTIONS', return_value=[]),
                   patch.object(zoning.base, 'windows_path', side_effect=lambda path: 'Z:' + str(path))]
        for item in patches:
            item.start(); self.addCleanup(item.stop)
        return value, started

    def tick(self, value):
        value.spare_next = 0
        value.tick_spare()

    def test_a_spare_loads_beside_the_current_zone_and_takes_the_next_request(self):
        value, started = self.spare_instance()
        self.tick(value)
        self.assertEqual(len(started), 1)
        label, command, env, process = started[0]
        self.assertEqual(label, 'local-character-zoning-spare-1')
        # No zone and no cookie yet; the request's own options; the shared tree; its own files.
        self.assertEqual(command[command.index('-map_id') + 1], '0')
        self.assertNotIn('-cookie', command)
        self.assertEqual(tuple(command[-2:]), self.OPTIONS)
        self.assertIn('--chdir=/zones', command)
        assign = value.owner.args.state / 'character-zoning-spare-1-assign.txt'
        self.assertEqual(env[zoning.SPARE_FILE_ENVIRONMENT], 'Z:' + str(assign))
        self.assertEqual(env['ARMPORT_SERVER_METRICS'], '1')
        port = value.spare['port']
        self.assertEqual(port, zone_travel.LAST_PORT)          # the start policy hands out ports from the bottom
        row = value.spare_report['starts'][0]
        self.assertEqual((row['tree'], row['warm'], row['outcome'], row['beside_map_id']), ('zones', False, None, 1))
        self.tick(value)                                      # one spare only
        self.assertEqual(len(started), 1)
        process.output += b'loading sequencers...done\nARMPORT_SPARE_V1 status=waiting pid=9 placeholder_map_id=0\n'
        self.tick(value)
        self.assertTrue(value.spare['warm'] and row['warm'])
        # The game asks for a zone of that tree: the spare gets it, nothing new is started.
        sup = self.supervisor(value)
        value._spawn_map = Mock()
        value.live_progress = Mock(return_value=False)
        sup.poll('\n' + supervisor.ACK + '\n' + self.publish(sup, 7, 88, 1))
        with patch.dict(zoning.MAPS, {7: {'name': 'Zone 7', 'port': None, 'instance': 1, 'world': 'City_07',
                                          'shared_zone_tree': True}}):
            value.serve_external_maps(sup)
            value._spawn_map.assert_not_called()
            self.assertEqual(assign.read_text(), 'ARMPORT_SPARE_ASSIGN_V1 map_id=7 cookie=88\n')
            value.install_zone_beacon_graph.assert_called_once_with(7, Path('/zones'))
            self.assertIsNone(value.spare)
            owned7 = value.maps[7]
            self.assertIs(owned7['process'], process)
            self.assertEqual((owned7['cookie'], owned7['port'], owned7['stock'], owned7['ready']), (88, port, True, False))
            self.assertEqual(zoning.MAPS[7]['port'], port)
            self.assertEqual((row['outcome'], row['map_id']), ('assigned', 7))
            start = value.stock['starts'][0]
            self.assertEqual((start['port'], start['spare']['warm'], start['spare']['ordinal']), (port, True, 1))
            self.assertEqual(sup.requests[(7, 88)]['start']['port'], port)
            # Readiness, failure and the deadline are the ordinary start's from here.
            value.live_progress = Mock(return_value=True)
            value.serve_external_maps(sup)
            self.assertTrue(value.maps[7]['ready'])
            # Two zone servers now: no new spare until the zone the hero left has given way.
            self.assertEqual(len(started), 1)

    def ahead_instance(self, order, results, **kwargs):
        """A warm spare of the shared zone tree; `results` answers install_zone_beacon_graph by map id."""
        value, started = self.spare_instance(**kwargs)
        value.zone_tree_prepared = {'runtime': Path('/zones'), 'preparation': {'beacon_graph': {}}}
        # 14.0.20: which zones are done ahead is graphs_ahead_order's (the likely ones; its own tests
        # are in test_zone_neighbours). These tests are about how one is done: `order` stands for it.
        value.graphs_ahead_order = Mock(side_effect=lambda near: list(order))
        value._graphs_ahead_must_yield = Mock(return_value=False)
        value.ctx.check = lambda: None
        calls = []
        def install(map_id, runtime, context=None, rows=None):
            calls.append((map_id, runtime, context, rows))
            answer = results[map_id]
            if isinstance(answer, BaseException):
                raise answer
            if callable(answer):
                answer = answer(context)
            if answer is not None:
                value.zone_tree_prepared['preparation']['beacon_graph'][str(map_id)] = answer
            return answer
        value.install_zone_beacon_graph = install
        self.tick(value)
        self.tick(value)                                      # loading: nothing is done yet
        self.assertEqual(calls, [])
        started[0][3].output += b'ARMPORT_SPARE_V1 status=waiting pid=9 placeholder_map_id=0\n'
        self.tick(value)                                      # the tick that sees it warm
        self.assertEqual(calls, [])
        return value, calls

    REUSED = {'verified': True, 'status': 'reused_verified_graph', 'input_validation': 'unchanged_directory_receipt'}
    INSTALLED = {'verified': True, 'status': 'installed_verified_graph', 'input_validation': 'bounded_single_walk_inventory_and_fingerprints'}

    def test_a_warm_spare_makes_every_zones_graph_ready_ahead_one_a_tick(self):
        # Thor 0.13.79: the first visit to Cap au Diable waited 37.4 s for its graph before the hand-over.
        value, calls = self.ahead_instance([72, 71, 1, 73, 74], {72: dict(self.REUSED), 73: dict(self.REUSED), 74: dict(self.INSTALLED)})
        value.zone_tree_prepared['preparation']['beacon_graph']['71'] = {'verified': True}    # this session's own zone
        self.tick(value)
        self.assertEqual([call[0] for call in calls], [72])
        self.assertEqual(calls[0][1], Path('/zones'))
        self.assertIsInstance(calls[0][2], zoning.GraphsAheadContext)
        value.graphs_ahead_order.assert_called_once_with(1)                    # for the zone the hero is in
        self.tick(value)                                      # 71 is known this session, 1 is running: 73 next
        self.assertEqual([call[0] for call in calls], [72, 73])
        self.assertIs(calls[1][3], calls[0][3])               # one pass shares the directory rows it has read
        self.tick(value)
        self.assertEqual([call[0] for call in calls], [72, 73, 74])
        self.tick(value); self.tick(value)                    # nothing left
        self.assertEqual(len(calls), 3)
        report = value.spare_report['graphs_checked_ahead']
        self.assertEqual([(row['map_id'], row['status']) for row in report],
                         [(72, 'reused_verified_graph'), (73, 'reused_verified_graph'), (74, 'installed_verified_graph')])
        self.assertTrue(all(type(row['seconds']) is float for row in report))
        self.assertEqual(value.spare_report['graphs_ahead_done'], 3)

    def test_a_full_install_ahead_is_followed_by_a_pause_and_drops_the_rows_it_made_stale(self):
        value, calls = self.ahead_instance([73, 74, 75], {73: dict(self.INSTALLED), 74: dict(self.REUSED), 75: dict(self.REUSED)})
        clock = [1000.0]
        def install(map_id, runtime, context=None, rows=None, original=value.install_zone_beacon_graph):
            if map_id == 73:
                clock[0] += 9.0                               # a first install: 9 s
            return original(map_id, runtime, context=context, rows=rows)
        value.install_zone_beacon_graph = install
        with patch.object(zoning.time, 'monotonic', side_effect=lambda: clock[0]):
            self.tick(value)
            self.assertEqual([call[0] for call in calls], [73])
            for _ in range(3):                                # 15 s of ticks: still inside the 18 s pause
                clock[0] += 5.0; self.tick(value)
            self.assertEqual([call[0] for call in calls], [73])
            clock[0] += 5.0; self.tick(value)
            self.assertEqual([call[0] for call in calls], [73, 74])
            self.assertIsNot(calls[1][3], calls[0][3])        # the install wrote into the tree: rows read again
            clock[0] += 5.0; self.tick(value)                 # a receipt check is followed by no pause
            self.assertEqual([call[0] for call in calls], [73, 74, 75])
            self.assertIs(calls[2][3], calls[1][3])

    def test_the_work_ahead_gives_way_to_a_zone_request_and_a_save_and_tries_again_later(self):
        value, calls = self.ahead_instance([73], {73: lambda context: context.check() or dict(self.INSTALLED)})
        clock = [2000.0]
        with patch.object(zoning.time, 'monotonic', side_effect=lambda: clock[0]):
            value._graphs_ahead_must_yield = Mock(side_effect=[False, True])     # asked before starting, then inside
            self.tick(value)
            self.assertEqual(len(calls), 1)
            self.assertEqual(value.spare_report['graphs_checked_ahead'], [])
            self.assertEqual(value.spare_report['graphs_ahead_stopped'], 1)
            self.assertNotIn('73', value.zone_tree_prepared['preparation']['beacon_graph'])
            value._graphs_ahead_must_yield = Mock(return_value=False)
            clock[0] += 5.0; self.tick(value)                 # inside the retry delay
            self.assertEqual(len(calls), 1)
            clock[0] += zoning.SPARE_GRAPHS_AHEAD_RETRY_SECONDS; self.tick(value)
            self.assertEqual(len(calls), 2)
            self.assertEqual(value.spare_report['graphs_checked_ahead'][0]['status'], 'installed_verified_graph')
        # A request that is already waiting: nothing is started at all.
        value, calls = self.ahead_instance([73], {73: dict(self.REUSED)})
        value._graphs_ahead_must_yield = Mock(return_value=True)
        self.tick(value); self.tick(value)
        self.assertEqual(calls, [])
        # The context asks at most every quarter second, and the session's own cancellation still wins.
        asked = Mock(return_value=False)
        session = SimpleNamespace(check=Mock(), report={'x': 1})
        context = zoning.GraphsAheadContext(session, asked)
        with patch.object(zoning.time, 'monotonic', side_effect=lambda: clock[0]):
            context.check(); context.check(); context.check()
            self.assertEqual((session.check.call_count, asked.call_count), (3, 1))
            clock[0] += zoning.SPARE_GRAPHS_AHEAD_YIELD_SECONDS
            asked.return_value = True
            with self.assertRaises(zoning.GraphsAheadStopped):
                context.check()
        self.assertEqual(context.report, {'x': 1})            # everything else is the session's context
        self.assertTrue(issubclass(zoning.GraphsAheadStopped, zoning.base.Cancelled))
        session.check.side_effect = zoning.base.Cancelled('session')
        with self.assertRaises(zoning.base.Cancelled) as raised:
            context.check()
        self.assertNotIsInstance(raised.exception, zoning.GraphsAheadStopped)

    def test_the_work_ahead_forgets_an_unverified_result_waits_for_a_starting_zone_and_never_fails_the_session(self):
        failed = {'verified': False, 'status': 'not_installed', 'error': 'Zone collision input differs'}
        value, calls = self.ahead_instance([73, 74], {73: dict(failed), 74: dict(self.REUSED)})
        value.stock_starts[5] = {}
        self.tick(value)
        self.assertEqual(calls, [])
        value.stock_starts.clear()
        clock = [3000.0]
        with patch.object(zoning.time, 'monotonic', side_effect=lambda: clock[0]):
            self.tick(value)
            rows = value.spare_report['graphs_checked_ahead']
            self.assertEqual([{k: v for k, v in row.items() if k != 'cpu_seconds'} for row in rows],
                             [{'map_id': 73, 'status': 'not_installed', 'seconds': 0.0}])
            # 14.0.16, measurement only: this process's CPU seconds beside the elapsed ones, and a session total.
            self.assertGreaterEqual(rows[0]['cpu_seconds'], 0.0)
            cost = value.spare_report['graphs_ahead_cost']
            self.assertEqual((cost['checks'], cost['installs'], cost['stopped']), (1, 0, 0))
            self.assertNotIn('73', value.zone_tree_prepared['preparation']['beacon_graph'])   # the trip decides itself
            clock[0] += 5.0; self.tick(value); clock[0] += 5.0; self.tick(value)
            self.assertEqual([call[0] for call in calls], [73, 74])                          # 73 is not tried again ahead
        # A spare of another tree does nothing; an error is recorded once and ends the work.
        other, started = self.spare_instance(tree='atlas')
        other.zone_graph_order = Mock(return_value=[72]); other.install_zone_beacon_graph = Mock()
        self.tick(other)
        started[0][3].output += b'ARMPORT_SPARE_V1 status=waiting pid=9 placeholder_map_id=0\n'
        self.tick(other); self.tick(other)                    # no shared zone tree prepared
        other.zone_tree_prepared = {'runtime': Path('/zones'), 'preparation': {}}
        self.tick(other)                                      # prepared since, but this spare runs the Atlas tree
        other.install_zone_beacon_graph.assert_not_called(); other.zone_graph_order.assert_not_called()
        failing, calls = self.ahead_instance([73], {73: OSError('gone')})
        for _ in range(4):
            self.tick(failing)
        self.assertEqual(len(calls), 1)
        self.assertEqual(failing.spare_report['graphs_checked_ahead'], [{'map_id': None, 'status': 'error', 'error_type': 'OSError', 'error': 'gone'}])
        self.assertIsNotNone(failing.spare)
        listing, calls = self.ahead_instance([73], {73: dict(self.REUSED)})
        listing.graphs_ahead_order = Mock(side_effect=AttributeError('no assets'))
        for _ in range(3):
            self.tick(listing)
        self.assertEqual((calls, listing.graphs_ahead_order.call_count), ([], 1))

    def test_the_yield_probe_sees_an_untaken_zone_request_and_a_save_request(self):
        import tempfile
        with tempfile.TemporaryDirectory() as temporary:
            value, _ = self.spare_instance()
            state, requests = Path(temporary) / 'state', Path(temporary) / 'requests'
            state.mkdir(); requests.mkdir()
            value.owner = SimpleNamespace(args=SimpleNamespace(state=state))
            value.external_maps = SimpleNamespace(directory=requests, requests={(72, 5): {}})
            probe = lambda: zoning.LocalCharacterZoningServer._graphs_ahead_must_yield(value)
            self.assertFalse(probe())
            (requests / 'map-72-5.json').write_text('{}')     # taken by the session already
            (requests / 'map-73-6.json.tmp').write_text('{}') # still being written
            (requests / 'notes.txt').write_text('x')
            self.assertFalse(probe())
            (requests / 'map-73-6.json').write_text('{}')
            self.assertTrue(probe())
            value.external_maps.requests[(73, 6)] = {}
            self.assertFalse(probe())
            (state / 'character-logout.json').write_text('{}')
            self.assertTrue(probe())
            (state / 'character-logout.json').unlink()
            value.external_maps = None
            self.assertFalse(probe())
            value.owner = SimpleNamespace()                   # no state folder known: never a reason to fail
            self.assertFalse(probe())

    def test_no_spare_until_the_session_allows_it(self):
        cases = [(lambda v: v.spare_report.update(requested=False), None),
                 (lambda v: v.creation_report.update(connected_on_atlas=False), 'character_not_in_the_world'),
                 (lambda v: setattr(v, 'pending', {'to_map_id': 5}), 'a_zone_is_starting'),
                 (lambda v: v.stock_starts.update({5: {}}), 'a_zone_is_starting'),
                 (lambda v: (v.owner.args.state / 'character-logout.json').write_text('{}'), 'saving'),
                 (lambda v: setattr(v, 'active_since_monotonic', time.monotonic()), 'settling_in_the_zone'),
                 (lambda v: v.spare_report.update(layer_available=False), 'server_without_the_spare_layer'),
                 (lambda v: setattr(v, 'stock_request_options', None), 'request_options_unknown'),
                 (lambda v: v.spare_report.update(started=zoning.SPARE_START_LIMIT), 'start_limit'),
                 (lambda v: setattr(v, 'zone_tree_prepared', None) or setattr(v, 'active_map_id', 5)
                  or v.maps.update({5: v.maps.pop(1)}), 'no_prepared_tree')]
        for change, reason in cases:
            with self.subTest(reason=reason):
                value, started = self.spare_instance()
                change(value)
                self.tick(value)
                self.assertEqual((started, value.spare), ([], None))
                self.assertEqual(value.spare_report['waiting_reason'], reason)
        value, started = self.spare_instance(memory=zoning.SPARE_MIN_AVAILABLE_MIB - 1)
        self.tick(value)
        self.assertEqual((started, value.spare_report['waiting_reason']), ([], 'low_memory'))

    def test_a_request_the_spare_cannot_take_starts_the_ordinary_way_and_frees_the_spare(self):
        for name, change in (('another tree', lambda v: None),
                             ('other options', lambda v: v.spare.update(options=('-aggrocap', '20')))):
            with self.subTest(name):
                value, started = self.spare_instance()
                self.tick(value)
                process = started[0][3]
                change(value)
                sup = self.supervisor(value)
                spawned = []
                value._spawn_map = lambda map_id, **keywords: (spawned.append((map_id, keywords)),
                                                               value.maps.__setitem__(map_id, owned(ready=False)))
                target = 5 if name == 'another tree' else 7
                sup.poll('\n' + supervisor.ACK + '\n' + self.publish(sup, target, 3, 1))
                with patch.dict(zoning.MAPS, {7: {'name': 'Zone 7', 'port': None, 'instance': 1, 'world': 'City_07',
                                                  'shared_zone_tree': True}}):
                    value.serve_external_maps(sup)
                self.assertEqual([item[0] for item in spawned], [target])
                process.process.terminate.assert_called_once_with()
                self.assertIsNone(value.spare)
                row = value.spare_report['starts'][0]
                self.assertEqual((row['outcome'], row['reason']), ('dropped', 'request_for_another_tree'))
                self.assertFalse((value.owner.args.state / 'character-zoning-spare-1-assign.txt').exists())

    def test_a_spare_serves_a_request_that_differs_only_by_transient(self):
        # Thor 0.13.75: trips carry -transient, the zone at Enter Game has no request at all; CI
        # run 43394425425 dropped a warm spare for a request of its own tree. The server reads
        # -transient only with an idle exit timeout, which no zone server here has.
        value, started = self.spare_instance()
        self.tick(value)
        for options, expected in ((self.OPTIONS, True), (('-transient',) + self.OPTIONS, True),
                                  (self.OPTIONS + ('-transient',), True),
                                  (('-preloadtransient',) + self.OPTIONS, False),
                                  (('-aggrocap', '20'), False), ((), False)):
            with self.subTest(options=options):
                self.assertIs(value._spare_serves('zones', options), expected)
        value.spare['options'] = ('-transient',) + self.OPTIONS
        self.assertTrue(value._spare_serves('zones', self.OPTIONS))
        self.assertFalse(value._spare_serves('atlas', self.OPTIONS))
        value.spare['options'] = ('-preloadtransient',) + self.OPTIONS
        self.assertFalse(value._spare_serves('zones', ('-preloadtransient',) + self.OPTIONS))

    def test_a_spare_that_exits_is_dropped_and_another_may_start(self):
        value, started = self.spare_instance()
        self.tick(value)
        started[0][3].process.poll.return_value = 3           # the layer's own exit for a bad assignment
        self.tick(value)
        self.assertIsNone(value.spare)
        self.assertEqual(value.spare_report['starts'][0]['outcome'], 'dropped')
        self.assertIn('exited', value.spare_report['starts'][0]['reason'])
        self.tick(value)
        self.assertEqual([item[0] for item in started], ['local-character-zoning-spare-1', 'local-character-zoning-spare-2'])
        started[1][3].output += b'Program crash detected\n'
        self.tick(value)
        self.assertIn('crashed', value.spare_report['starts'][1]['reason'])

    def test_the_zone_the_hero_left_gives_way_to_the_spare_only_on_the_dbservers_word(self):
        value, started = self.spare_instance()
        value.maps[5] = owned(lingers=True)
        value.query_count = 0
        value.query = Mock(return_value='1 Name THORHERO Auth COHLOCAL Ip 127.0.0.1 MapId 5 SmapId 5\n')
        value._stock_arrival = Mock(side_effect=lambda target, sample: setattr(value, 'active_map_id', target))
        old = value.maps[5]['process'].process
        first = value.maps[1]['process'].process
        self.tick(value)                                      # the DbServer says the hero is in 5, not 1
        self.assertEqual((started, value.spare_report['waiting_reason']), ([], 'hero_zone_changed'))
        self.assertEqual(value.active_map_id, 5)              # the probe recorded that arrival
        old.terminate.assert_not_called(); first.terminate.assert_not_called()
        self.tick(value)                                      # asked at most every two minutes
        self.assertEqual(value.spare_report['waiting_reason'], 'resident_zone_still_running')
        self.assertEqual(value.query.call_count, 1)
        value.spare_room_next = 0
        value.query = Mock(return_value='garbage\n')          # no answer: nothing is stopped
        self.tick(value)
        self.assertEqual(value.spare_report['waiting_reason'], 'hero_zone_unconfirmed')
        old.terminate.assert_not_called(); first.terminate.assert_not_called()
        value.spare_room_next = 0
        value.active_map_id = 1
        value.query = Mock(return_value='1 Name THORHERO Auth COHLOCAL Ip 127.0.0.1 MapId 1 SmapId 1\n')
        self.tick(value)
        old.terminate.assert_called_once_with()
        self.assertEqual((set(value.maps), value.stock['evictions'][-1]['reason']), ({1}, 'room_for_the_spare'))
        self.assertEqual(value.spare_report['waiting_reason'], 'made_room')
        # 14.0.11 (review of 14.0.10, finding 2): a request is not an exit. While the stopped zone's
        # process is still there it counts, and no spare starts in its place.
        self.tick(value)
        self.assertEqual((len(started), value.spare_report['waiting_reason']), (0, 'a_zone_is_stopping'))
        self.assertEqual((value.loaded_zone_count(), [item['map_id'] for item in value.stopping_alive()]), (2, [5]))
        old.poll.return_value = 0
        self.tick(value)
        self.assertEqual((len(started), value.stopping, value.loaded_zone_count()), (1, [], 1))
        self.assertIn('zone_stopped', [call.args[0] for call in value.ctx.event.call_args_list])

    def test_the_zone_just_left_stays_with_the_owners_option_and_older_ones_give_way(self):
        # 0.13.82: current zone + the zone just left + the spare. Off by default; only with the spare.
        value, started = self.spare_instance()
        value.keep_previous_zone = True
        value.stock['keep_previous_zone'] = {'kept': 0}
        value.maps[5] = owned()
        value.query_count = 0
        value.query = Mock(return_value='1 Name THORHERO Auth COHLOCAL Ip 127.0.0.1 MapId 1 SmapId 1\n')
        self.tick(value)                                      # two zones run: nothing has to give way
        self.assertEqual(len(started), 1)
        value.query.assert_not_called()
        self.assertEqual((set(value.maps), value.stock['evictions']), ({1, 5}, []))
        # A third zone (the trip before last): only the one left longest ago is stopped.
        value.spare = None
        value.maps[7] = owned()
        value.maps[5]['last_occupied'], value.maps[7]['last_occupied'] = 10.0, 20.0
        older, newer = value.maps[5]['process'].process, value.maps[7]['process'].process
        self.tick(value)
        self.assertEqual(value.spare_report['waiting_reason'], 'made_room')
        older.terminate.assert_called_once_with(); newer.terminate.assert_not_called()
        self.assertEqual((set(value.maps), value.stock['keep_previous_zone']['kept']), ({1, 7}, 1))
        older.poll.return_value = 0                           # 14.0.11: the spare waits for the real exit
        self.tick(value)
        self.assertEqual(len(started), 2)
        # The request guards allow the third server only with the option.
        with patch.dict(zoning.MAPS, {9: dict(zoning.MAPS[5])}):
            value.spare = {'process': owned()['process'], 'progress_path': Path('/x'), 'assign_path': value.root / 'a',
                           'runtime': Path('/zones'), 'port': 7099, 'launch_monotonic': 0, 'tree': 'zones'}
            value.keep_previous_zone = False
            with self.assertRaisesRegex(zoning.character.base.DiagnosticError, 'Invalid spare zone assignment'):
                value._assign_spare(9, 3)
            with self.assertRaisesRegex(zoning.character.base.DiagnosticError, 'Duplicate or unreviewed'):
                value._spawn_map(9, cookie=3, port=7005)

    def test_the_option_needs_the_spare_and_raises_the_capacity_by_one(self):
        source = (ROOT / 'android/guest/character_zoning.py').read_text()
        self.assertIn("self.keep_previous_zone = (os.environ.get(KEEP_PREVIOUS_ZONE_ENV) == '1'\n"
                      "                                   and os.environ.get(SPARE_ZONE_ENV) == '1')", source)
        self.assertIn("capacity=zone_travel.MAX_ZONE_SERVERS + (1 if getattr(self, 'keep_previous_zone', False) else 0))",
                      source)
        value = self.instance()
        value.keep_previous_zone = True
        policy = value.external_maps_options()['policy']
        self.assertEqual(policy.capacity, zone_travel.MAX_ZONE_SERVERS + 1)
        value = self.instance()
        self.assertEqual(value.external_maps_options()['policy'].capacity, zone_travel.MAX_ZONE_SERVERS)

    def test_the_zone_servers_own_console_line_says_the_hero_arrived(self):
        # 0.13.82 (patches/mapserver-single-player). Thor 0.13.81: the entity log line for the same
        # event was read 73 and 74 s after it happened, an arrival 45 s after.
        line = (b'ARMPORT_CLIENT_READY_V1 utc_ms=%d map_id=%d port=27060 name="' + zoning.character.CHARACTER.encode()
                + b'" auth="COHLOCAL"\r\n')
        console = b'Server ready.\r\n' + line % (1795495756412, 5) + b'noise\n' + line % (1795495999001, 5)
        found = zoning.console_ready(console, 5, 1795495000000, 1795496000000)
        self.assertEqual((found['utc_ms'], found['map_id'], found['port'], found['line_ordinal']),
                         (1795495999001, 5, 27060, 1))
        self.assertEqual((found['log_route'], found['source'], found['loaded_world_assets'], found['account']),
                         ('owned_zone_server_console', 'current_target_stock_CLIENT_READY_resumeCharacter_success',
                          True, 'COHLOCAL'))
        self.assertRegex(found['line_sha256'], '^[0-9a-f]{64}$')
        self.assertEqual(found['log_timestamp'], time.strftime('%y%m%d %H:%M:%S', time.localtime(1795495999)))
        entity = dict(found, log_route='embedded_dbserver_logserver')
        self.assertEqual(set(found), set(entity))
        # Older than the floor, in the future, another zone, another character or account: not this arrival.
        self.assertEqual(zoning.console_ready(console, 5, 1795495756413, 1795496000000)['utc_ms'], 1795495999001)
        self.assertIsNone(zoning.console_ready(console, 5, 1795495999002, 1795496000000))
        self.assertEqual(zoning.console_ready(console, 5, 0, 1795495800000)['utc_ms'], 1795495756412)
        self.assertIsNone(zoning.console_ready(console, 1, 0, 1795496000000))
        for other in (console.replace(b'auth="COHLOCAL"', b'auth="OTHER"'),
                      console.replace(zoning.character.CHARACTER.encode() + b'"', b'Somebody Else"'),
                      console.replace(b'ARMPORT_CLIENT_READY_V1 ', b' ARMPORT_CLIENT_READY_V1 '),
                      console.replace(b'port=27060', b'port=70000'), b''):
            self.assertIsNone(zoning.console_ready(other, 5, 0, 1795496000000))
        # The session reads the console first and the entity log only without a line.
        value = self.instance()
        value.maps[5] = dict(owned(), launch_utc_ms=1795495000000)
        value.maps[5]['process'].output = bytearray(console)
        value.current_logs = Mock(return_value=[])
        with patch.object(zoning, 'stock_ready', return_value={'utc_ms': 1, 'line_ordinal': 0}) as slow:
            self.assertEqual(value.stock_ready_now(5, 0, 1795496000000)['log_route'], 'owned_zone_server_console')
            slow.assert_not_called()
            value.maps[5]['process'].output = bytearray(b'Server ready.\n')
            self.assertEqual(value.stock_ready_now(5, 0, 1795496000000), {'utc_ms': 1, 'line_ordinal': 0})
            self.assertEqual(value.stock_ready_now(7, 0, 1795496000000), {'utc_ms': 1, 'line_ordinal': 0})
        self.assertEqual(value.zoning_report['ready_records'], {'format': 1, 'from_console': 1, 'from_entity_log': 2})
        # 14.0.1 (Thor 0.13.100, Prima in Atlas Park: observed 67 s late): Atlas Park's own zone server
        # is read the same way. Its console line wins; the entity log (about a minute behind on the
        # device) is read only without one; a line older than this launch's floor is not this arrival.
        atlas = line % (1795495999001, 1)
        value.maps[1] = dict(owned(), launch_utc_ms=1795495000000)
        value.maps[1]['process'].output = bytearray(b'Server ready.\r\n' + atlas)
        value.active_map_id, value.ready_floor_ms = 1, 1795495999000
        value.initial_zone_pending = Mock(return_value=False)
        value.immediate_event_contract = Mock(return_value=None)
        with patch.object(zoning.LocalCharacterZoningServer, 'monorail_enabled', return_value=False), \
                patch.object(zoning, 'legacy_ready', return_value={'utc_ms': 2, 'line_ordinal': 0}) as slow, \
                patch.object(zoning.time, 'time', return_value=1795496000.0):
            found = value.native_ready_record()
            self.assertEqual((found['log_route'], found['map_id'], found['utc_ms'], found['name']),
                             ('owned_zone_server_console', 1, 1795495999001, zoning.character.CHARACTER))
            slow.assert_not_called()
            value.ready_floor_ms = 1795495999002
            self.assertEqual(value.native_ready_record(), {'utc_ms': 2, 'line_ordinal': 0})
            value.ready_floor_ms = 0
            del value.maps[1]
            self.assertEqual(value.native_ready_record(), {'utc_ms': 2, 'line_ordinal': 0})
            self.assertEqual(slow.call_count, 2)
        self.assertEqual(value.zoning_report['ready_records']['from_console'], 2)
        # The binding that lets a reopened character save accepts either route and nothing else.
        binding = (ROOT / 'android/guest/local_character_server.py').read_text()
        self.assertIn("and ready.get('log_route') in ('embedded_dbserver_logserver', 'owned_zone_server_console')", binding)

    def test_a_new_resume_line_makes_the_next_inspection_due_now(self):
        # 0.13.83. Thor 0.13.82: the line was read at once but only at the next 15 s slot; the FPS
        # buttons came alive 9.4 s and 11.3 s after the hero was in the world.
        self.assertEqual(zoning.character.POLL_SECONDS, 15)
        self.assertEqual((zoning.READY_PEEK_SECONDS, zoning.READY_PEEK_LIMIT), (0.5, 256))
        line = b'ARMPORT_CLIENT_READY_V1 utc_ms=1795543898322 map_id=5 port=27060 name="X" auth="COHLOCAL"\n'
        self.assertTrue(line.startswith(zoning.CONSOLE_READY_PREFIX))
        value = self.instance()
        value.creation_report.update(connected_on_atlas=True)
        value.maps[5] = dict(owned(), launch_utc_ms=1795543000000)
        value.maps[5]['process'].output = bytearray(b'Server ready.\n')
        value.character_next = value.stock_log_next = 10 ** 9

        def look():
            value.ready_peek_next = 0                        # past the half-second throttle
            return value.ready_line_peek()

        self.assertFalse(look())
        self.assertEqual((value.character_next, value.stock_log_next), (10 ** 9, 10 ** 9))
        value.maps[5]['process'].output += line
        self.assertTrue(look())
        self.assertEqual((value.character_next, value.stock_log_next), (0, 0))
        value.character_next = value.stock_log_next = 10 ** 9
        self.assertFalse(look())                             # the same line is acted on once
        self.assertEqual(value.character_next, 10 ** 9)
        value.maps[5]['process'].output += b'noise\n' + line
        self.assertTrue(look())                              # the next resume (a trip back)
        self.assertEqual(value.zoning_report['ready_peeks'], {'format': 1, 'count': 2})
        # Within the throttle nothing is searched.
        value.maps[5]['process'].output += line
        value.ready_peek_next = time.monotonic() + 60
        self.assertFalse(value.ready_line_peek())
        # Before the first connection is established the look is repeated twice, two seconds apart.
        first = self.instance()
        first.creation_report.update(connected_on_atlas=False)
        first.maps[5] = dict(owned(), launch_utc_ms=1795543000000)
        first.maps[5]['process'].output = bytearray(line)
        first.ready_peek_next = 0
        self.assertTrue(first.ready_line_peek())
        first.ready_peek_next = 0
        self.assertFalse(first.ready_line_peek())            # not two seconds later yet
        for expected in (True, True, False):
            first.ready_peek_next, first.ready_peek_retry_at = 0, 0
            self.assertEqual(first.ready_line_peek(), expected)
        # A zone that is no longer owned is forgotten; a console without the attribute is skipped.
        del value.maps[5]
        value.maps[7] = {'process': SimpleNamespace()}
        self.assertFalse(look())
        self.assertEqual(value.ready_peek_offsets, {})

    def test_the_session_loop_runs_the_inspection_when_a_resume_line_is_new(self):
        import character_creation_diagnostic as creation
        session = creation.CharacterCreationDiagnostic.__new__(creation.CharacterCreationDiagnostic)
        answers, inspections = [True, False], []
        session.local_server = SimpleNamespace(tick_travel_requests=lambda: None, ready_line_peek=lambda: answers.pop(0))
        session.ctx = SimpleNamespace(report={'startup_observed': True})
        session.saved_announced, session.login_announced, session.observer = False, True, object()
        session.observe_console = lambda: inspections.append(1)
        session.between_polls()
        session.between_polls()
        self.assertEqual(inspections, [1])
        session.login_announced = False                      # before the login nothing is looked at
        session.between_polls()
        self.assertEqual((inspections, answers), ([1], []))

    def test_an_arrival_read_from_the_console_moves_the_session_at_once(self):
        value = self.instance()
        value.stock['enabled'] = True
        value.stock.update(transfers_begun=[], arrival_source=None)
        value.stock_log_next = 0
        value.stock_last_arrival_ms = 1795495000000
        value.creation_report.update(verified=False, connected_on_atlas=True)
        value.maps[5] = dict(owned(), launch_utc_ms=1795495700000)
        now_ms = int(time.time() * 1000)
        value.maps[5]['process'].output = bytearray(
            b'ARMPORT_CLIENT_READY_V1 utc_ms=%d map_id=5 port=27060 name="' % (now_ms - 800)
            + zoning.character.CHARACTER.encode() + b'" auth="COHLOCAL"\n')
        value.current_logs = Mock(return_value=[])
        value._stock_arrival = Mock()
        record = value._poll_stock_logs()
        self.assertEqual((record['map_id'], record['log_route']), (5, 'owned_zone_server_console'))
        self.assertEqual(value.stock['arrival_source'], 'zone_console_resume_character')
        self.assertEqual(value._stock_arrival.call_args[0][0], 5)
        self.assertEqual(value._stock_arrival.call_args[0][1]['source'], 'zone_console')
        self.assertEqual(value.stock_last_arrival_ms, now_ms - 800)

    def test_the_atlas_tree_spare_takes_atlas_parks_other_instance_on_its_fixed_port(self):
        value, started = self.spare_instance(tree=None)
        self.tick(value)
        self.assertIn('--chdir=/atlas', started[0][1])
        self.assertEqual((value.spare['tree'], value.spare['port']), ('atlas', zone_travel.FIXED_PORTS[101]))
        sup = self.supervisor(value)
        value._spawn_map = Mock()
        value.live_progress = Mock(return_value=False)
        sup.poll('\n' + supervisor.ACK + '\n' + self.publish(sup, 101, 4, 1))
        value.serve_external_maps(sup)
        value._spawn_map.assert_not_called()
        value.install_zone_beacon_graph.assert_not_called()
        self.assertEqual(value.maps[101]['port'], zone_travel.FIXED_PORTS[101])

    def test_request_options_are_remembered_for_the_next_sessions_first_spare(self):
        value, _ = self.spare_instance()
        value.stock_request_options = None
        self.assertIsNone(value._request_options())
        value._remember_request_options(('-maxLevel', '50', '-aggrocap', '17'))
        path = value.owner.root / zoning.SPARE_OPTIONS_FILE
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        later, _ = self.spare_instance()
        later.owner.root = value.owner.root
        later.stock_request_options = None
        self.assertEqual(later._request_options(), ('-maxLevel', '50', '-aggrocap', '17'))
        for damage in ('not json', '{"format": 1, "kept": ["-ok", "; rm -rf /"]}', '{"format": 2, "kept": []}'):
            path.write_text(damage)
            fresh, _ = self.spare_instance()
            fresh.owner.root = value.owner.root
            fresh.stock_request_options = None
            self.assertIsNone(fresh._request_options(), damage)

    def test_third_zone_stops_the_idle_resident_one(self):
        value = self.instance()
        value.maps[5] = owned()
        value.maps[5]['last_occupied'] = 10
        value.zone_tree_for = lambda map_id: {1: 'atlas', 5: 'kings_row', 7: 'zones'}.get(map_id)
        value.query_count = 0
        value.query = Mock(return_value='1 Name THORHERO Auth COHLOCAL Ip 127.0.0.1 MapId 1 SmapId 1 InMapXfer\n')
        sup = self.supervisor(value)
        spawned = []
        value._spawn_map = lambda map_id, **keywords: (spawned.append(map_id),
                                                       value.maps.__setitem__(map_id, owned(ready=False)))
        old = value.maps[5]['process'].process
        sup.poll('\n' + supervisor.ACK + '\n' + self.publish(sup, 7, 5, 1))
        value.serve_external_maps(sup)
        old.terminate.assert_called_once()
        self.assertEqual(spawned, [7])
        self.assertEqual(set(value.maps), {1, 7})
        self.assertEqual(value.stock['evictions'][0]['map_id'], 5)
        value.query.assert_called_once_with(['-getstatus', '3', '1'], 'stock-occupied')

    def test_arrival_on_another_ready_zone_moves_the_session(self):
        value = self.instance()
        value.external_maps_options()
        value.maps[5] = owned()
        value._activate = Mock(side_effect=lambda map_id: setattr(value, 'active_map_id', map_id))
        sample = dict(loaded=True, connected=True, in_map_transfer=False, map_id=5, static_map_id=5,
                      address='127.0.0.1')
        value._observe_stock_move(dict(sample, in_map_transfer=True))
        self.assertEqual(value.stock['transfer_wait_observed'], 1)
        value._observe_stock_move(sample)
        self.assertEqual((value.active_map_id, value.epoch, value.stock['arrivals']), (5, 1, 1))
        leg = value.zoning_report['transfers'][-1]
        self.assertEqual((leg['from_map_id'], leg['to_map_id'], leg['travel_method']), (1, 5, 'stock_travel'))
        event = value.zoning_report['events'][-1]
        self.assertEqual((event['status'], event['travel_method'], event['current_map_id']),
                         ('arrived', 'stock_travel', 5))
        # A zone that is not ready yet, or not owned, never moves the session.
        value._observe_stock_move(dict(sample, map_id=7, static_map_id=7))
        self.assertEqual(value.active_map_id, 5)

    def test_a_third_zone_asks_where_the_hero_is_before_stopping_one(self):
        # Thor 0.13.56: the King's Row arrival was read 67 s after ResumeCharacter.
        # A third request in that window must not stop the zone the hero is on.
        value = self.instance()
        value.zone_tree_for = lambda map_id: {1: 'atlas', 5: 'kings_row', 6: 'zones'}.get(map_id)
        options = value.external_maps_options()
        value.maps[5] = owned()
        value.maps[1]['last_occupied'], value.maps[5]['last_occupied'] = 10, 0
        value._activate = Mock(side_effect=lambda map_id: setattr(value, 'active_map_id', map_id))
        value.query_count, value.stock_last_arrival_ms = 30, None
        answer = ['1 Name THORHERO Auth COHLOCAL Ip 127.0.0.1 MapId 5 SmapId 5 InMapXfer\n']
        def query(arguments, label):
            self.assertEqual((arguments, label), (['-getstatus', '3', '1'], 'stock-occupied'))
            value.query_count += 1
            if isinstance(answer[0], Exception):
                raise answer[0]
            return answer[0]
        value.query = query
        decision = options['policy'](record(6, 3, 1), {})
        self.assertEqual(decision[0], 'start', decision)
        self.assertEqual(decision[1]['evict'], [1])                  # Atlas, not King's Row where the hero is
        self.assertEqual((value.active_map_id, value.stock['arrivals'], value.stock['occupied_probes']), (5, 1, 1))
        self.assertEqual(value.zoning_report['transfers'][-1]['character_status']['source'], 'stock_occupied_probe')
        self.assertIsInstance(value.stock_last_arrival_ms, int)
        # The DbServer's answer already matches: nothing new is recorded.
        self.assertEqual(value.stock_occupied(), 5)
        self.assertEqual(value.stock['arrivals'], 1)
        # Unknown (failed probe, not an owned ready zone, budget kept for the save): delink.
        for reply, count in ((zoning.base.DiagnosticError('query failed'), 30),
                             ('1 Name THORHERO Auth COHLOCAL Ip 127.0.0.1 MapId 9 SmapId 9\n', 30),
                             ('1 Name THORHERO Auth COHLOCAL Ip 127.0.0.1 MapId 5 SmapId 5 NoConnect\n', 30),
                             ('invalid container request\n', 30),
                             (answer[0], zoning.STOCK_PROBE_QUERY_LIMIT)):
            answer[0], value.query_count = reply, count
            with self.subTest(reply=str(reply)[:40]):
                self.assertIsNone(value.stock_occupied())
                self.assertEqual(value.zone_policy.decide(record(6, 4, 2)), ('delink', 'player_zone_unknown'))
        self.assertEqual(value.active_map_id, 5)


    # ---- 14.0.11: the review of 14.0.10 (stop tracking, cleanup, memory warnings, the hero reader) ----
    def test_a_zone_that_refuses_to_stop_stays_visible_and_counted(self):
        value, started = self.spare_instance()
        value.maps[5] = owned()
        old = value.maps[5]['process'].process
        old.terminate.side_effect = PermissionError('refused')
        self.assertEqual(value.stop_zones_left_behind('test'), [])
        self.assertEqual((sorted(value.maps), value.stock['evictions'][-1]['refused'], value.stopping_alive()), ([1, 5], 'PermissionError', []))
        self.assertIn('zone_stop_refused', [call.args[0] for call in value.ctx.event.call_args_list])

    def test_a_lingering_zone_is_asked_again_and_killed_at_last(self):
        value, started = self.spare_instance()
        value.maps[5] = owned(lingers=True)
        old = value.maps[5]['process'].process
        self.assertTrue(value._evict_map(5, 'test'))
        base_time = value.stopping[0]['requested']
        for step, calls in ((1, 1), (zoning.STOP_RETRY_SECONDS + 1, 2), (2 * zoning.STOP_RETRY_SECONDS + 1, 3)):
            with patch.object(zoning.time, 'monotonic', return_value=base_time + step):
                value.tick_stopping()
            self.assertEqual(old.terminate.call_count, calls)
        with patch.object(zoning.time, 'monotonic', return_value=base_time + 3 * zoning.STOP_RETRY_SECONDS + 1):
            value.tick_stopping()
        old.kill.assert_called_once_with()
        old.poll.return_value = -9
        value.tick_stopping()
        self.assertEqual(value.stopping, [])

    def test_the_zone_left_gives_way_without_a_spare_and_without_a_prepared_tree(self):
        # Finding 3: this cleanup was a step of starting a spare.
        for requested, tree in ((False, 'zones'), (True, None)):
            with self.subTest(requested=requested, tree=tree):
                value, started = self.spare_instance(tree=tree)
                value.spare_report['requested'] = requested
                value.maps[5] = owned()
                old = value.maps[5]['process'].process
                value.query_count = 0
                value.query = Mock(return_value='1 Name THORHERO Auth COHLOCAL Ip 127.0.0.1 MapId 1 SmapId 1\n')
                self.tick(value)
                old.terminate.assert_called_once_with()
                self.assertEqual((sorted(value.maps), started, value.stock['last_cleanup']['result']), ([1], [], 'made_room'))

    def test_a_memory_warning_releases_a_warm_spare_and_holds_preloading_for_a_minute(self):
        # Finding 4.
        value, started = self.spare_instance(memory=6000)     # 14.0.14: acted on under 7,168 MiB
        self.tick(value)
        started[0][3].output += zoning.SPARE_WAITING
        self.tick(value)
        self.assertTrue(value.spare['warm'])
        value._check_graph_ahead = Mock()
        state = value.owner.args.state
        import json as _json
        (state / 'memory-pressure.json').write_text(_json.dumps({
            'format': 1, 'session_id': value.owner.args.session_id, 'level': 10, 'utc_ms': 1000}))
        self.tick(value)                                       # running low: optional work stops, the spare stays
        self.assertIsNotNone(value.spare); value._check_graph_ahead.assert_not_called()
        (state / 'memory-pressure.json').write_text(_json.dumps({
            'format': 1, 'session_id': value.owner.args.session_id, 'level': 15, 'utc_ms': 2000}))
        self.tick(value)                                       # running critical: the unassigned spare goes
        self.assertIsNone(value.spare)
        self.assertEqual(value.spare_report['memory_pressure'][-1]['spare_released'], True)
        started[0][3].process.poll.return_value = 0
        self.tick(value)
        self.assertEqual((len(started), value.spare_report['waiting_reason']), (1, 'memory_pressure'))
        value.pressure['until'] = 0                            # the quiet minute is over
        self.tick(value)
        self.assertEqual(len(started), 2)
        # Another session's warning, or one of another kind, is not this session's.
        (state / 'memory-pressure.json').write_text(_json.dumps({'format': 1, 'session_id': 'other', 'level': 15, 'utc_ms': 9000}))
        self.assertIsNone(value.read_memory_pressure())
        # Available memory under the floor is a critical warning by itself.
        with patch.object(zoning, 'available_memory_mib', return_value=zoning.PRESSURE_CRITICAL_MIB - 1):
            self.tick(value)
        self.assertIsNone(value.spare)

    # ---- 14.0.12: Thor 14.0.11, 2026-12-17 ("Map failed to start", then four minutes to King's Row) ----
    def test_a_trip_waits_for_the_zone_it_displaces_and_is_not_refused(self):
        # Two zones loaded, a third asked for: the idle one is stopped and takes a moment to go.
        value, started = self.spare_instance()
        value.spare_report['requested'] = False
        value.maps[5] = owned(lingers=True)
        old = value.maps[5]['process'].process
        polls = []
        def poll():
            polls.append(1)
            return None if len(polls) < 6 else -15             # gone after a few looks
        old.poll.side_effect = poll
        value.query_count = 0
        value.query = Mock(return_value='1 Name THORHERO Auth COHLOCAL Ip 127.0.0.1 MapId 1 SmapId 1 InMapXfer\n')
        sup = self.supervisor(value)
        counted = []
        value._spawn_map = lambda map_id, **keywords: (counted.append(value.loaded_zone_count()),
                                                       value.maps.__setitem__(map_id, owned(ready=False)))
        sup.poll('\n' + supervisor.ACK + '\n' + self.publish(sup, 7, 5, 1))
        with patch.object(zoning, 'STOP_WAIT_POLL_SECONDS', 0):
            value.serve_external_maps(sup)
        old.terminate.assert_called_once_with()
        self.assertEqual(counted, [1])                         # the old one had really gone at the launch
        row = value.stock['starts'][-1]
        self.assertEqual((row['map_id'], row['cookie'], 'failure' in row), (7, 5, False))
        self.assertGreaterEqual(row['waited_for_room_seconds'], 0)
        names = [call.args[0] for call in value.ctx.event.call_args_list]
        self.assertIn('zone_start_waited_for_room', names); self.assertIn('zone_stopped', names)

    def test_a_zone_that_will_not_go_is_killed_and_then_the_wait_ends_with_its_own_reason(self):
        value, started = self.spare_instance()
        value.maps[5] = owned(lingers=True)
        old = value.maps[5]['process'].process
        self.assertTrue(value._evict_map(5, 'room_for_7'))
        clock = [1000.0]
        def monotonic():
            clock[0] += 1.0
            return clock[0]
        with patch.object(zoning.time, 'monotonic', side_effect=monotonic), patch.object(zoning.time, 'sleep'):
            value.stopping[0]['requested'] = 1000.0
            with self.assertRaisesRegex(zoning.base.DiagnosticError, 'has not exited'):
                value._wait_for_room(7)
        old.kill.assert_called()
        self.assertIn('zone_start_waited_in_vain', [call.args[0] for call in value.ctx.event.call_args_list])
        self.assertEqual(value.loaded_zone_count(), 2)         # still visible, still counted

    def test_every_arrival_gets_its_own_question_about_where_the_hero_is(self):
        value, started = self.spare_instance()
        value.spare_report['requested'] = False
        value.spare_room_next = time.monotonic() + 1000        # a question was asked a moment ago
        value.spare_room_arrival = 'the arrival before'
        value.maps[5] = owned()
        old = value.maps[5]['process'].process
        value.query_count = 0
        value.query = Mock(return_value='1 Name THORHERO Auth COHLOCAL Ip 127.0.0.1 MapId 1 SmapId 1\n')
        self.tick(value)
        old.terminate.assert_called_once_with()                # 14.0.11 would have waited up to 120 s
        self.assertEqual(value.stock['last_cleanup']['result'], 'made_room')
        value.maps[7] = owned()
        self.tick(value)                                       # the same arrival: not asked again yet
        self.assertEqual((value.query.call_count, value.stock['last_cleanup']['result']), (1, 'resident_zone_still_running'))

    def test_kings_row_goes_to_the_shared_tree_only_with_its_graph_verified_there(self):
        def make(graph):
            value, started = self.spare_instance()
            value.kings_row_beacon_lock = {'manifest': {'sha256': 'a' * 64}}
            value.zone_asset_document = {}
            value.prepare_zone_runtime = Mock(return_value={'runtime': Path('/zones')})
            value.install_zone_beacon_graph = Mock(return_value=graph)
            value.monorail_qualified = True
            return value
        good = {'verified': True, 'map_id': 5, 'status': 'installed_verified_graph'}
        with patch.dict(zoning.MAPS[5]):
            value = make(good)
            self.assertEqual((zoning.LocalCharacterZoningServer.zone_tree_for(value, 5), value._route_kings_row()), ('zones', 'zones'))
            self.assertIs(zoning.MAPS[5].get('shared_zone_tree'), True)
            self.assertEqual(value.stock['kings_row_tree']['route'], 'zones')
        with patch.dict(zoning.MAPS[5]):
            value = make({'verified': False, 'map_id': 5, 'status': 'not_installed', 'error': 'no qualified native profile'})
            self.assertEqual((zoning.LocalCharacterZoningServer.zone_tree_for(value, 5), value._route_kings_row()), ('zones', 'kings_row'))
            self.assertEqual((zoning.MAPS[5].get('shared_zone_tree'), zoning.MAPS[5]['port']), (None, 7003))
            self.assertEqual((zoning.LocalCharacterZoningServer.zone_tree_for(value, 5), value.stock['kings_row_tree']['reason']), ('kings_row', 'graph_not_verified'))
        with patch.dict(zoning.MAPS[5]):
            value = make(good)
            with patch.dict('os.environ', {zoning.KINGS_SHARED_ENV: '0'}):
                self.assertEqual(zoning.LocalCharacterZoningServer.zone_tree_for(value, 5), 'kings_row')
            value = make(good); value.zone_asset_document = None
            self.assertEqual(zoning.LocalCharacterZoningServer.zone_tree_for(value, 5), 'kings_row')

    def test_a_zone_server_that_refuses_kings_rows_graph_switches_the_shared_route_off(self):
        with patch.dict(zoning.MAPS[5]):
            value, started = self.spare_instance()
            value.kings_row_beacon_lock = {'manifest': {'sha256': 'a' * 64}}
            value.zone_asset_document = {}
            value.prepare_zone_runtime = Mock(return_value={'runtime': Path('/zones')})
            value.install_zone_beacon_graph = Mock(return_value={'verified': True, 'map_id': 5, 'status': 'reused_verified_graph'})
            self.assertEqual(value._route_kings_row(), 'zones')
            value.maps[5] = owned()
            value.maps[5]['process'].output = bytearray(b'... Beacon file not loaded for map: maps/City_Zones/City_01_02 ...')
            value.note_kings_beacons()
            self.assertEqual(value.stock['kings_row_tree']['beacons'], 'not_loaded')
            self.assertIs(json.loads((value.owner.root / zoning.KINGS_SHARED_FILE).read_text())['refused'], True)
            again, _ = self.spare_instance()
            again.owner.root = value.owner.root
            again.zone_asset_document = {}
            again.kings_row_beacon_lock = {'manifest': {'sha256': 'a' * 64}}
            again.monorail_qualified = True
            self.assertEqual((zoning.LocalCharacterZoningServer.zone_tree_for(again, 5), again.stock['kings_row_tree']['reason']),
                             ('kings_row', 'refused_by_a_zone_server_earlier'))
            again2, _ = self.spare_instance()                  # another graph pack: tried again
            again2.owner.root = value.owner.root
            again2.zone_asset_document = {}
            again2.kings_row_beacon_lock = {'manifest': {'sha256': 'b' * 64}}
            self.assertEqual(zoning.LocalCharacterZoningServer.zone_tree_for(again2, 5), 'zones')
        with patch.dict(zoning.MAPS[5]):
            value, started = self.spare_instance()
            value.kings_row_beacon_lock = {'manifest': {'sha256': 'a' * 64}}
            value.zone_asset_document = {}
            value.prepare_zone_runtime = Mock(return_value={'runtime': Path('/zones')})
            value.install_zone_beacon_graph = Mock(return_value={'verified': True, 'map_id': 5, 'status': 'reused_verified_graph'})
            value._route_kings_row()
            value.maps[5] = owned()
            value.maps[5]['process'].output = bytearray(b'loading beacons.. done')
            value.note_kings_beacons()
            self.assertEqual((value.stock['kings_row_tree']['beacons'], (value.owner.root / zoning.KINGS_SHARED_FILE).exists()),
                             ('loaded', False))

    # ---- 14.0.13: the review of 14.0.12 ---------------------------------------------------------
    def test_an_unexpected_error_in_kings_rows_check_falls_back_and_never_ends_the_session(self):
        # 14.0.12's installer raised UnboundLocalError: at a trip, and from the idle check ahead.
        with patch.dict(zoning.MAPS[5]):
            value, started = self.spare_instance()
            value.kings_row_beacon_lock = {'manifest': {'sha256': 'a' * 64}}
            value.zone_asset_document = {}
            value.prepare_zone_runtime = Mock(return_value={'runtime': Path('/zones')})
            value.install_zone_beacon_graph = Mock(side_effect=UnboundLocalError('inventory'))
            self.assertEqual(value._route_kings_row(), 'kings_row')
            row = value.stock['kings_row_tree']
            self.assertEqual((row['route'], row['possible']), ('kings_row', False))
            self.assertIn('UnboundLocalError', row['reason'])
        with patch.dict(zoning.MAPS[5]):
            value, started = self.spare_instance()
            self.tick(value)
            started[0][3].output += zoning.SPARE_WAITING
            value.zone_tree_prepared = {'runtime': value.spare['runtime'], 'preparation': {}}
            value.zone_graph_order = Mock(return_value=[7])
            value._graphs_ahead_must_yield = Mock(return_value=False)
            value.install_zone_beacon_graph = Mock(side_effect=UnboundLocalError('inventory'))
            value.graphs_ahead = {'tried': set(), 'next': 0.0, 'order': None, 'rows': None, 'rows_until': 0.0, 'stopped': 0}
            value._check_graph_ahead(value.spare)                # no exception leaves this
            self.assertEqual(value.spare_report['graphs_checked_ahead'][-1]['error_type'], 'UnboundLocalError')
            self.assertEqual(value.graphs_ahead['order'], [])    # nothing more ahead in this session
            value.install_zone_beacon_graph = Mock(side_effect=zoning.base.Cancelled('stop'))
            value.graphs_ahead['order'] = [7]
            with self.assertRaises(zoning.base.Cancelled):
                value._check_graph_ahead(value.spare)

    def test_a_spare_that_refuses_to_stop_stays_owned_and_no_other_starts(self):
        value, started = self.spare_instance()
        self.tick(value)
        process = started[0][3].process
        process.terminate.side_effect = PermissionError('refused')
        value._drop_spare('request_for_another_tree')
        self.assertIsNone(value.spare)
        self.assertEqual([(item['role'], item['reason']) for item in value.stopping_alive()], [('spare', 'request_for_another_tree')])
        self.assertEqual(value.spare_report['starts'][0]['stop_refused'], 'PermissionError')
        self.assertIn('spare_stop_refused', [call.args[0] for call in value.ctx.event.call_args_list])
        self.tick(value); self.tick(value)
        self.assertEqual((len(started), value.spare_report['waiting_reason']), (1, 'a_zone_is_stopping'))
        process.poll.return_value = -9                          # gone at last
        self.tick(value)
        self.assertEqual((value.stopping, len(started)), ([], 2))

    def test_the_time_before_a_launch_is_in_the_row_and_the_idle_zone_goes_before_the_check(self):
        with patch.dict(zoning.MAPS[5]):
            value, started = self.spare_instance()
            value.spare_report['requested'] = False
            value.zone_tree_for = lambda map_id: {1: 'atlas', 5: 'zones', 7: 'zones'}.get(map_id)
            value.maps[7] = owned()
            idle = value.maps[7]['process'].process
            order = []
            idle.terminate.side_effect = lambda: (order.append('stop'), setattr(idle.poll, 'return_value', -15))
            value._route_shared = lambda map_id: (order.append('check'), 'zones')[1]
            value.query_count = 0
            value.query = Mock(return_value='1 Name THORHERO Auth COHLOCAL Ip 127.0.0.1 MapId 1 SmapId 1 InMapXfer\n')
            sup = self.supervisor(value)
            value._spawn_map = lambda map_id, **keywords: (order.append('launch'),
                                                           value.maps.__setitem__(map_id, owned(ready=False)))
            sup.poll('\n' + supervisor.ACK + '\n' + self.publish(sup, 5, 5, 1))
            value.serve_external_maps(sup)
            self.assertEqual(order, ['stop', 'check', 'launch'])
            row = value.stock['starts'][-1]
            self.assertGreaterEqual(row['before_launch_seconds'], row['kings_row_route_seconds'])
            self.assertIn("row['ready_since_request_seconds']", (ROOT / 'android/guest/character_zoning.py').read_text())

    def test_each_kings_row_server_gets_its_own_verdict_about_the_graph(self):
        with patch.dict(zoning.MAPS[5]):
            value, started = self.spare_instance()
            value.kings_row_beacon_lock = {'manifest': {'sha256': 'a' * 64}}
            value.zone_asset_document = {}
            value.prepare_zone_runtime = Mock(return_value={'runtime': Path('/zones')})
            value.install_zone_beacon_graph = Mock(return_value={'verified': True, 'map_id': 5, 'status': 'reused_verified_graph'})
            value._route_kings_row()
            value.maps[5] = dict(owned(), launch_utc_ms=1000)
            value.maps[5]['process'].output = bytearray(b'loading beacons.. done')
            value.note_kings_beacons(); value.note_kings_beacons()
            self.assertEqual((value.stock['kings_row_tree']['beacons'], value.stock['kings_row_tree']['beacons_verdicts']), ('loaded', 1))
            value.maps[5] = dict(owned(), launch_utc_ms=2000)     # stopped and started again
            value.maps[5]['process'].output = bytearray(b'Beacon file not loaded for map: maps/City_Zones/City_01_02')
            value.note_kings_beacons()
            self.assertEqual((value.stock['kings_row_tree']['beacons'], value.stock['kings_row_tree']['beacons_verdicts']), ('not_loaded', 2))
            self.assertTrue((value.owner.root / zoning.KINGS_SHARED_FILE).is_file())
            self.assertFalse(value.kings_row_shared_possible())

    # ---- 14.0.14: Thor 14.0.13 ---------------------------------------------------------------
    def test_a_warning_with_plenty_of_memory_keeps_the_spare_but_holds_new_work_and_stays_pending(self):
        # 14.0.13 on the Thor: "running critical" (15) with 7,983 MiB available. 14.0.14 ignored it
        # outright; the review of 14.0.14 showed what that forgot. 14.0.15:
        value, started = self.spare_instance(memory=7983)
        self.tick(value)
        started[0][3].output += zoning.SPARE_WAITING
        self.tick(value)
        value._check_graph_ahead = Mock()
        state = value.owner.args.state
        def warn(utc_ms, level=15):
            (state / 'memory-pressure.json').write_text(json.dumps({
                'format': 1, 'session_id': value.owner.args.session_id, 'level': level, 'utc_ms': utc_ms}))
        warn(2000)
        self.assertTrue(value._graphs_ahead_must_yield())        # a check ahead in progress stops for it
        self.tick(value)
        self.assertIsNotNone(value.spare)                       # the spare there is, is kept
        value._check_graph_ahead.assert_not_called()            # new optional work is held
        row = value.spare_report['memory_pressure'][-1]
        self.assertEqual((row['kind'], row['level'], row['available_mib']), ('watching', 15, 7983))
        self.assertFalse(value._graphs_ahead_must_yield())       # seen now
        # The same warning, no new one: memory falls under the bound on a later tick.
        with patch.object(zoning, 'available_memory_mib', return_value=7167):
            self.tick(value)
        self.assertIsNone(value.spare)
        self.assertEqual(value.spare_report['memory_pressure'][-1]['spare_released'], True)
        started[0][3].process.poll.return_value = 0
        with patch.object(zoning, 'available_memory_mib', return_value=5193):
            self.tick(value); self.tick(value)
        self.assertEqual((len(started), value.spare_report['waiting_reason']), (1, 'memory_pressure'))
        self.assertEqual(len([r for r in value.spare_report['memory_pressure'] if r['spare_released']]), 1)   # answered once

    def test_a_warning_with_plenty_of_memory_stops_a_spare_from_starting_on_that_tick(self):
        value, started = self.spare_instance(memory=7983)
        (value.owner.args.state / 'memory-pressure.json').write_text(json.dumps({
            'format': 1, 'session_id': value.owner.args.session_id, 'level': 15, 'utc_ms': 2000}))
        self.tick(value)
        self.assertEqual((len(started), value.spare_report['waiting_reason']), (0, 'memory_pressure'))
        value.pressure['until'] = 0; value.pressure['pending_critical_until'] = 0      # the minute is over
        self.tick(value)
        self.assertEqual(len(started), 1)

    def test_a_pending_warning_expires_and_unknown_memory_counts_as_low(self):
        value, started = self.spare_instance(memory=7983)
        self.tick(value)
        started[0][3].output += zoning.SPARE_WAITING
        self.tick(value)
        (value.owner.args.state / 'memory-pressure.json').write_text(json.dumps({
            'format': 1, 'session_id': value.owner.args.session_id, 'level': 15, 'utc_ms': 2000}))
        self.tick(value)
        value.pressure['pending_critical_until'] = 0             # a minute later, no new warning
        with patch.object(zoning, 'available_memory_mib', return_value=6000):
            self.tick(value)
        self.assertIsNotNone(value.spare)                       # 6,000 MiB alone is no reason
        (value.owner.args.state / 'memory-pressure.json').write_text(json.dumps({
            'format': 1, 'session_id': value.owner.args.session_id, 'level': 15, 'utc_ms': 9000}))
        with patch.object(zoning, 'available_memory_mib', return_value=None):
            self.tick(value)
        self.assertIsNone(value.spare)

    def test_a_zone_whose_start_failed_is_followed_to_its_exit(self):
        # Review of 14.0.14: the failed-start branch used a bare terminate().
        for refuses in (False, True):
            with self.subTest(refuses=refuses):
                value, started = self.spare_instance()
                value.spare_report['requested'] = False
                sup = self.supervisor(value)
                failing = owned(ready=False, lingers=True)
                process = failing['process'].process
                if refuses:
                    process.terminate.side_effect = PermissionError('refused')
                value.maps[7] = failing
                entry = {'map_id': 7, 'cookie': 5, 'plan': {'tree': 'zones'}}
                value.stock_starts[7] = {'entry': entry, 'started': time.monotonic() - 1000, 'deadline': time.monotonic() - 1}
                sup.start_failed = Mock(); sup.start_ready = Mock()
                value._map_progress = Mock(return_value=None); value.live_progress = Mock(return_value=False)
                value._tick_stock_starts(sup)
                sup.start_failed.assert_called_once()            # the game is told once, also when the stop raises
                self.assertEqual((sorted(value.maps), value.stock_starts), ([1], {}))
                self.assertEqual([(item['role'], item['map_id'], item['reason']) for item in value.stopping_alive()],
                                 [('zone', 7, 'start_failed')])
                self.assertEqual(value.loaded_zone_count(), 2)   # the hero's zone and the one still dying
                value.spare_report['requested'] = True
                self.tick(value); self.tick(value)
                self.assertEqual((len(started), value.spare_report['waiting_reason']), (0, 'a_zone_is_stopping'))
                process.poll.return_value = -9
                self.tick(value)
                self.assertEqual((value.stopping, value.loaded_zone_count()), ([], 1))
        value, started = self.spare_instance()                   # a child that had already exited: nothing to follow
        sup = self.supervisor(value); sup.start_failed = Mock()
        gone = owned(alive=False, ready=False)
        value.maps[7] = gone
        entry = {'map_id': 7, 'cookie': 5, 'plan': {'tree': 'zones'}}
        value.stock_starts[7] = {'entry': entry, 'started': 0, 'deadline': 0}
        value._map_progress = Mock(return_value=None); value.live_progress = Mock(return_value=False)
        value._tick_stock_starts(sup)
        self.assertEqual((value.stopping_alive(), sup.start_failed.call_count), ([], 1))

    def test_a_hero_saved_in_kings_row_gets_the_shared_tree_before_the_travel_layer_is_up(self):
        with patch.dict(zoning.MAPS[5]):
            value, started = self.spare_instance()
            value.kings_row_beacon_lock = {'manifest': {'sha256': 'a' * 64}}
            value.zone_asset_document = {}
            value.stock_travel_active = lambda: False            # as at the early start: asked for, layer not installed
            self.assertIs(value.stock['requested'], True)
            self.assertTrue(value.kings_row_shared_possible())
            self.assertEqual(zoning.LocalCharacterZoningServer.zone_tree_for(value, 5), 'zones')
            off, _ = self.spare_instance()
            off.kings_row_beacon_lock = {'manifest': {'sha256': 'a' * 64}}
            off.zone_asset_document = {}
            off.stock['requested'] = False
            self.assertFalse(off.kings_row_shared_possible())
            self.assertEqual(off.stock['kings_row_tree']['reason'], 'needs_the_games_own_zone_travel')

    def test_the_hero_reader_follows_a_restarted_zone(self):
        # Finding 1: a read position belongs to a launch, not to a map number.
        text = (ROOT / 'android/guest/character_zoning.py').read_text()
        body = text[text.index('    def _other_hero_resume(self, logs, now_ms):'):text.index('    def _poll_hero_switch(self, logs, now_ms):')]
        self.assertIn("key = (map_id, owned.get('launch_utc_ms'))", body)
        self.assertIn('start, end = max(0, scanned.get(key, 0) - 256), len(output)', body)
        self.assertIn('for key in [key for key in scanned if key not in owned_keys]:\n            del scanned[key]', body)
        self.assertIn('if not seen and not printed and now >= getattr(self, \'switch_names_next\', 0):', body)


MISSION_FILE = 'maps/Missions/Office/Office_30/Office_30_Layout_01.txt'
MISSION_NAME = MISSION_FILE.lower()


def mission_record(map_id, cookie, sequence, *, name=MISSION_FILE, info='1:2:3:L1_P_Clockwork_Mission1'):
    return dict(record(map_id, cookie, sequence), is_static=0, map_name=name, mission_info=info)


class MissionMapTests(unittest.TestCase):
    """0.13.84, test option: a mission door's map is started in the shared zone tree."""
    instance = StockTravelTests.instance
    supervisor = StockTravelTests.supervisor

    def mission_instance(self, *, enabled=True):
        value = self.instance()
        value.mission_maps = enabled
        value.missions = value.stock['mission_maps'] = {'requested': enabled, 'started': 0, 'starts': [],
                                                        'refused': [], 'ended': [], 'server_left_first': [],
                                                        'arrivals': 0, 'returns': 0}
        value.zone_asset_document = {'files': {}}
        value.initial_zone = None
        value.creation_report['connected_on_atlas'] = True
        value.maps = {7: owned()}
        value.active_map_id = 7
        value.zone_tree_for = lambda map_id: 'zones' if map_id in (7, 8) else None
        self.addCleanup(lambda: [zoning.MAPS.pop(key) for key in list(zoning.MAPS) if zoning.mission_map(key)])
        return value

    def publish_mission(self, sup, map_id, cookie, sequence, **fields):
        import json
        (sup.directory / ('map-%d-%d.json' % (map_id, cookie))).write_text(
            json.dumps(mission_record(map_id, cookie, sequence, **fields), separators=(',', ':')) + '\n')
        return '%s map_id=%d cookie=%d static=0\n' % (supervisor.MARKER, map_id, cookie)

    def test_a_mission_map_name_is_a_file_under_maps_missions(self):
        self.assertEqual(zoning.mission_map_name(MISSION_FILE), MISSION_NAME)
        self.assertEqual(zoning.mission_map_name(MISSION_FILE.replace('/', '\\')), MISSION_NAME)
        for name in ('maps/City_Zones/City_01_01/City_01_01.txt', 'maps/Missions/../City_Zones/a/b.txt',
                     'maps/Missions/office.txt', 'maps/Missions/Office/Office_30/a.bin', '', None, 7,
                     'maps/Missions/' + 'a/' * 9 + 'b.txt', 'maps/Missions/Of fice/a/b.txt', 'x' * 300):
            with self.subTest(name=str(name)[:40]):
                self.assertIsNone(zoning.mission_map_name(name))

    def test_without_the_option_a_mission_request_is_delinked_as_before(self):
        value = self.mission_instance(enabled=False)
        sup = self.supervisor(value)
        added = sup.poll('\n' + supervisor.ACK + '\n' + self.publish_mission(sup, 700, 9, 1))
        self.assertEqual([(e['decision'], e['reason']) for e in added], [('delink', 'not_static')])
        self.assertEqual(added[0]['mission_info'], '1:2:3:L1_P_Clockwork_Mission1')

    def test_why_a_mission_request_is_refused(self):
        value = self.mission_instance()
        value.external_maps_options()
        cases = (
            (lambda: None, mission_record(700, 9, 1, name='maps/Bases/base.txt'), 'not_a_mission_map'),
            (lambda: None, mission_record(700, 9, 1, info=''), 'no_mission_info'),
            (lambda: None, mission_record(8, 9, 1), 'map_id_is_a_zone'),
            (lambda: None, mission_record(100000, 9, 1), 'map_id_is_a_zone'),
            (lambda: value.creation_report.update(connected_on_atlas=False), mission_record(700, 9, 1),
             'character_not_in_the_world'),
            (lambda: (value.creation_report.update(connected_on_atlas=True),
                      setattr(value, 'zone_asset_document', None)), mission_record(700, 9, 1),
             'zone_assets_not_imported'),
            (lambda: (setattr(value, 'zone_asset_document', {'files': {}}),
                      value.missions.update(started=zoning.MISSION_START_LIMIT)), mission_record(700, 9, 1),
             'mission_start_limit'),
            (lambda: (value.missions.update(started=0),
                      (value.owner.args.state / 'character-logout.json').write_text('{}')), mission_record(700, 9, 1),
             'saving'),
        )
        for prepare, request, reason in cases:
            prepare()
            with self.subTest(reason=reason):
                self.assertEqual(value.zone_policy.decide(request), ('delink', reason))
        self.assertEqual([row['reason'] for row in value.missions['refused']], [case[2] for case in cases])
        (value.owner.args.state / 'character-logout.json').unlink()
        zoning.register_mission(700, MISSION_NAME)
        value.maps[700] = owned()
        value.active_map_id = 700
        self.assertEqual(value.zone_policy.decide(mission_record(701, 9, 1)), ('delink', 'already_in_a_mission'))

    def test_a_mission_request_starts_registers_and_the_hero_goes_in_and_out(self):
        value = self.mission_instance()
        sup = self.supervisor(value)
        spawned = []
        def spawn(map_id, **keywords):
            self.assertTrue(zoning.supported(map_id) and zoning.mission_map(map_id))
            spawned.append((map_id, keywords))
            value.maps[map_id] = owned(ready=False)
        value._spawn_map = spawn
        value.live_progress = Mock(return_value=False)
        sup.poll('\n' + supervisor.ACK + '\n' + self.publish_mission(sup, 700, 77, 1))
        value.serve_external_maps(sup)
        self.assertEqual(spawned, [(700, {'cookie': 77, 'port': 7004, 'options': ('-aggrocap', '17')})])
        self.assertEqual(zoning.MAPS[700], {'name': 'Mission', 'port': None, 'instance': 0,
                                            'world': 'office_30_layout_01', 'shared_zone_tree': True,
                                            'mission': True, 'map_name': MISSION_NAME})
        self.assertEqual(zoning.zone_name(700), 'Mission')
        # Its entity log route is "<file name>_0" (CI probe 45503799391: not "_1").
        prefix = zoning.character.entity_name_prefix().replace('\\', '')
        log = ('261124 23:12:10 Office_30_Layout_01_0:127.0.0.1:127.0.0.1 ' + prefix
               + ' 12 Connection:ResumeCharacter from 127.0.0.1:50123 AuthName "COHLOCAL"\n')
        stamp = int(time.mktime(time.strptime('261124 23:12:10', '%y%m%d %H:%M:%S')) * 1000)
        found = zoning.stock_ready([('logs/dbserver/entity_2026-11-24-23.log', log)], 700, stamp - 5000, stamp + 5000)
        self.assertEqual((found['map_id'], found['map_instance']), (700, 'office_30_layout_01_0'))
        self.assertIsNone(zoning.stock_ready([('logs/dbserver/entity_2026-11-24-23.log', log.replace('_0:', '_1:'))],
                                             700, stamp - 5000, stamp + 5000))
        start = value.missions['starts'][0]
        self.assertEqual((start['map_id'], start['cookie'], start['map_name'], start['from_map_id'],
                          start['mission_info']), (700, 77, MISSION_NAME, 7, '1:2:3:L1_P_Clockwork_Mission1'))
        self.assertEqual(value.missions['started'], 1)
        self.assertTrue(value.stock['starts'][0]['mission'])
        value.live_progress = Mock(return_value=True)
        value.serve_external_maps(sup)
        self.assertTrue(value.maps[700]['ready'])
        # In: the zone server's own line; the event tells the app this map is a mission.
        value._activate = Mock(side_effect=lambda map_id: setattr(value, 'active_map_id', map_id))
        value._stock_arrival(700, {'source': 'zone_console', 'map_id': 700})
        event = value.zoning_report['events'][-1]
        self.assertEqual((event['current_map_id'], event['current_map_name'], event['mission_map'],
                          event['from_map_id']), (700, 'Mission', True, 7))
        self.assertNotIn('from_mission_map', event)
        self.assertTrue(value.zoning_report['transfers'][-1]['mission'])
        self.assertEqual((value.missions['arrivals'], 'arrived_utc_ms' in start), (1, True))
        # While inside: no spare takes the place of the zone the hero came from.
        value.stock['enabled'] = True
        value.spare_report = {'started': 0}
        value._request_options = lambda: ()
        value.initial_zone_pending = lambda: False
        with patch.dict('os.environ', {zone_travel.ENABLE_ENVIRONMENT: '1'}):
            self.assertEqual(value._spare_wait_reason(time.monotonic()), 'in_a_mission')
        # Out: an ordinary arrival, marked as coming from a mission.
        value._stock_arrival(7, {'source': 'zone_console', 'map_id': 7})
        event = value.zoning_report['events'][-1]
        self.assertEqual((event['current_map_id'], event['from_map_id'], event['from_mission_map']), (7, 700, True))
        self.assertNotIn('mission_map', event)
        self.assertEqual(value.missions['returns'], 1)

    # ---- 0.13.95, test option: a supergroup's base, started like a mission map ------------------

    BASE_NAME, BASE_INFO = 'Base(supergroupid=12,userid=0)', 'B:12:0'

    def base_instance(self, *, bases=True, missions=False):
        value = self.mission_instance(enabled=missions)
        value.base_maps = bases
        value.missions['bases'] = {'requested': bases, 'started': 0, 'arrivals': 0}
        return value

    def test_a_base_request_is_named_by_its_supergroup(self):
        self.assertEqual(zoning.base_supergroup(self.BASE_NAME, self.BASE_INFO), 12)
        for name, info in ((self.BASE_NAME, 'B:13:0'), (self.BASE_NAME, ''), (self.BASE_NAME, '1:2:3:x'),
                           ('Base(supergroupid=0,userid=7)', 'B:0:7'), ('Base(supergroupid=12,userid=7)', 'B:12:7'),
                           ('Raid(3 vs 4)', 'R:3:4:1:2:0'), (MISSION_FILE, self.BASE_INFO), (None, self.BASE_INFO),
                           (self.BASE_NAME, None), ('Base(supergroupid=12,userid=0) ', self.BASE_INFO)):
            with self.subTest(name=str(name), info=str(info)):
                self.assertIsNone(zoning.base_supergroup(name, info))

    def test_a_base_needs_its_own_option_and_a_mission_door_its_own(self):
        base = mission_record(700, 9, 1, name=self.BASE_NAME, info=self.BASE_INFO)
        # Neither option: no hook, as before 0.13.84.
        value = self.base_instance(bases=False)
        value.external_maps_options()
        self.assertEqual(value.zone_policy.decide(base), ('delink', 'not_static'))
        # Mission maps only: a base is still refused, and says why.
        value = self.base_instance(bases=False, missions=True)
        value.external_maps_options()
        self.assertEqual(value.zone_policy.decide(base), ('delink', 'supergroup_bases_not_enabled'))
        self.assertEqual(value.zone_policy.decide(mission_record(701, 9, 2))[0], 'start')
        # Bases only: a mission door is still refused.
        value = self.base_instance()
        value.external_maps_options()
        self.assertEqual(value.zone_policy.decide(mission_record(701, 9, 2)), ('delink', 'mission_maps_not_enabled'))
        self.assertEqual(value.zone_policy.decide(base)[0], 'start')
        # The other reasons are a mission's: not in the world, no zone assets, already inside one.
        value.zone_asset_document = None
        self.assertEqual(value.zone_policy.decide(base), ('delink', 'zone_assets_not_imported'))
        value.zone_asset_document = {'files': {}}
        zoning.register_base(700, 12)
        value.maps[700] = owned()
        value.active_map_id = 700
        self.assertEqual(value.zone_policy.decide(dict(base, map_id=701)), ('delink', 'already_in_a_mission'))

    def test_a_base_request_starts_registers_and_the_hero_goes_in_and_out(self):
        value = self.base_instance()
        sup = self.supervisor(value)
        spawned = []
        def spawn(map_id, **keywords):
            self.assertTrue(zoning.supported(map_id) and zoning.mission_map(map_id) and zoning.base_map(map_id))
            spawned.append(map_id)
            value.maps[map_id] = owned(ready=False)
        value._spawn_map = spawn
        value.live_progress = Mock(return_value=False)
        sup.poll('\n' + supervisor.ACK + '\n'
                 + self.publish_mission(sup, 700, 77, 1, name=self.BASE_NAME, info=self.BASE_INFO))
        value.serve_external_maps(sup)
        self.assertEqual(spawned, [700])
        self.assertEqual(zoning.MAPS[700], {'name': 'Supergroup base', 'port': None, 'instance': 0,
            'world': 'supergroupid=12,userid=0', 'shared_zone_tree': True, 'mission': True, 'base': True,
            'supergroup_id': 12, 'map_name': self.BASE_NAME})
        # Its server logs under the name it gives itself (SGBaseSetInfoString), instance 0.
        prefix = zoning.character.entity_name_prefix().replace('\\', '')
        log = ('261129 23:12:10 supergroupid=12,userid=0_0:127.0.0.1:127.0.0.1 ' + prefix
               + ' 12 Connection:ResumeCharacter from 127.0.0.1:50123 AuthName "COHLOCAL"\n')
        stamp = int(time.mktime(time.strptime('261129 23:12:10', '%y%m%d %H:%M:%S')) * 1000)
        found = zoning.stock_ready([('logs/dbserver/entity_2026-11-29-23.log', log)], 700, stamp - 5000, stamp + 5000)
        self.assertEqual((found['map_id'], found['map_instance']), (700, 'supergroupid=12,userid=0_0'))
        # The DbServer's status row names the container, not a map file.
        status = zoning.parse_map_status('  700 Base(supergroupid=12,userid=0) NotReady 1 (Not started) Info B:12:0\n', 700)
        self.assertEqual((status['map_id'], status['ready']), (700, False))
        with self.assertRaisesRegex(zoning.base.DiagnosticError, 'unreviewed world assets'):
            zoning.parse_map_status('  700 Base(supergroupid=13,userid=0) NotReady 1 (Not started) Info B:13:0\n', 700)
        start = value.missions['starts'][0]
        self.assertEqual((start['map_id'], start['map_name'], start['mission_info'], start['base']),
                         (700, self.BASE_NAME, self.BASE_INFO, True))
        self.assertEqual((value.missions['started'], value.missions['bases']['started']), (1, 1))
        value.live_progress = Mock(return_value=True)
        value.serve_external_maps(sup)
        # In: marked as a mission map for the app and the session budget, and as a base for the report.
        value._activate = Mock(side_effect=lambda map_id: setattr(value, 'active_map_id', map_id))
        value._stock_arrival(700, {'source': 'zone_console', 'map_id': 700})
        event = value.zoning_report['events'][-1]
        self.assertEqual((event['current_map_id'], event['current_map_name'], event['mission_map']),
                         (700, 'Supergroup base', True))
        self.assertEqual((value.creation_report['mission_map'], value.creation_report['supergroup_base']), (True, True))
        self.assertEqual((value.missions['arrivals'], value.missions['bases']['arrivals']), (1, 1))
        # Out: the marks go with the base.
        value._stock_arrival(7, {'source': 'zone_console', 'map_id': 7})
        self.assertNotIn('supergroup_base', value.creation_report)
        self.assertNotIn('mission_map', value.creation_report)
        self.assertEqual(value.missions['returns'], 1)

    def test_the_window_title_in_a_base_is_the_owner_s_name_for_it(self):
        import client_startup_diagnostic as startup
        launch = {'pid': 412}
        self.assertTrue(startup.current_client_title('City of Heroes : supergroupid=12,userid=0  PID: 412', launch))
        # What CI's base showed (run 46350231354): no name at all between the prefix and the PID.
        self.assertTrue(startup.current_client_title('City of Heroes :   PID: 412', launch))
        self.assertTrue(startup.current_client_title('City of Heroes :   PID: 412*', launch))
        self.assertFalse(startup.current_client_title('City of Heroes :   PID: 413', launch))
        for other in ('City of Heroes : supergroupid=12,userid=3  PID: 412',
                      'City of Heroes : supergroupid=12,userid=0  PID: 413',
                      'City of Heroes : supergroupid=0,userid=0  PID: 412',
                      'City of Heroes : 3 vs 4  PID: 412', 'City of Heroes : supergroupid=12,userid=0 PID: 412'):
            self.assertFalse(startup.current_client_title(other, launch), other)

    def test_a_mission_map_that_ended_is_forgotten_and_its_id_can_be_asked_for_again(self):
        value = self.mission_instance()
        value.external_maps_options()
        zoning.register_mission(700, MISSION_NAME)
        value.maps[700] = owned(alive=False)
        value.maps[700]['process'].process.returncode = 0
        value.health = zoning.LocalCharacterZoningServer.health.__get__(value)
        with patch.object(zoning.character.LocalCharacterReopenServer, 'health', lambda self: None):
            value.health()                                   # a mission map may end by itself
            value.maps[8] = owned(alive=False)
            with self.assertRaisesRegex(zoning.base.DiagnosticError, 'Ready zoning destination exited'):
                value.health()                               # a zone may not
            del value.maps[8]
        self.assertFalse(value.owns_requested_map(700))
        self.assertEqual(set(value.maps), {7})
        self.assertEqual([(row['map_id'], row['exit_code']) for row in value.missions['ended']], [(700, 0)])
        self.assertEqual(value.zone_policy.decide(mission_record(700, 10, 2))[0], 'start')
        # The occupied mission map is never forgotten here, whatever its process says.
        value.maps[700] = owned(alive=False)
        value.active_map_id = 700
        value._tick_missions()
        self.assertIn(700, value.maps)

    # Thor 0.13.97, 2026-12-02 (export 20261202-211306): the owner finished a mission and left; its
    # server quit at once (exit code 0) and the session, which had not yet seen the arrival in the
    # zone, ended with "Atlas exited during character creation".
    def finished_mission(self, exit_code=0):
        value = self.mission_instance()
        value.external_maps_options()
        zoning.register_mission(700, MISSION_NAME)
        value.maps[700] = owned(alive=False)
        value.maps[700]['process'].process.returncode = exit_code
        value.active_map_id = 700
        value.map_process = value.maps[700]['process']
        return value

    def test_a_finished_missions_server_may_leave_before_the_heros_return_is_seen(self):
        value = self.finished_mission()
        with patch.object(zoning.time, 'monotonic', return_value=1000.0):
            value.map_process_exited()                       # no failure: the hero is on the way back
            value.map_process_exited()
        rows = value.missions['server_left_first']
        self.assertEqual([(row['map_id'], row['returned']) for row in rows], [(700, False)])
        event = [call for call in value.ctx.event.call_args_list if call.args[0] == 'mission_server_left']
        self.assertEqual((len(event), event[0].kwargs['map_id'], event[0].kwargs['exit_code']), (1, 700, 0))
        with patch.object(zoning.time, 'monotonic', return_value=1000.0 + zoning.MISSION_RETURN_SECONDS):
            value.map_process_exited()                       # still inside the wait
        # The arrival in the zone ends the wait, and the mission's map is then forgotten like any other.
        value._activate = Mock(side_effect=lambda map_id: setattr(value, 'active_map_id', map_id))
        with patch.object(zoning.time, 'monotonic', return_value=1003.5):
            value._stock_arrival(7, {'source': 'zone_console', 'map_id': 7})
        self.assertEqual((rows[0]['returned'], rows[0]['to_map_id'], rows[0]['seconds_until_arrival']), (True, 7, 3.5))
        self.assertIsNone(value.mission_server_left)
        self.assertEqual(value.missions['returns'], 1)
        value._tick_missions()
        self.assertEqual((set(value.maps), [(row['map_id'], row['exit_code']) for row in value.missions['ended']]),
                         ({7}, [(700, 0)]))

    # ---- 0.13.99: the hero goes to the game's character list and comes back -------------------

    def reentry_instance(self, console=True):
        value = self.instance()
        value.creation_report.update(connected_on_atlas=True, client_ready_observed_utc_ms=1795495700000)
        value.CHARACTER_ID = 1
        value.maps = {5: dict(owned(), launch_utc_ms=1795495000000), 101: dict(owned(), launch_utc_ms=1795495000000)}
        value.active_map_id = 5
        value.stock_last_arrival_ms = 1795495700000
        value.stock_log_next = 0
        value.stock.update(transfers_begun=[], enabled=True)
        line = (b'ARMPORT_CLIENT_READY_V1 utc_ms=%d map_id=%d port=27060 name="' + zoning.character.CHARACTER.encode()
                + b'" auth="COHLOCAL"\r\n')
        value.resume = lambda utc, map_id=5: value.maps[map_id]['process'].output.extend(line % (utc, map_id))
        for map_id in (5, 101):
            value.maps[map_id]['process'].output = bytearray(b'Server ready.\r\n')
        if console:
            value.resume(1795495690000)                    # the hero's first resume here, before the last arrival
        value.current_logs = Mock(return_value=[])
        return value

    def test_a_return_from_the_character_list_is_one_more_login(self):
        # Owner, 2026-12-03: "if i switch heroes mid session by using the in game log out to character
        # screen, will there be any issues?" The same hero may come back; the saved LoginCount then
        # rose by one more, and the save check expects that.
        value = self.reentry_instance()
        now = 1795496000000
        with patch.object(zoning, 'stock_disconnects', return_value=[]) as left, \
                patch.object(zoning, 'stock_transfers_begun', return_value=[]), \
                patch.object(zoning.time, 'time', return_value=now / 1000):
            self.assertIsNone(value._poll_stock_logs(now=1.0))
            self.assertNotIn('logins_in_session', value.creation_report)        # no new resume: nothing
            left.assert_not_called()
            value.resume(1795495900123)
            # The resume is there but the entity log (up to a minute late) has no logout yet: it waits.
            self.assertIsNone(value._poll_stock_logs(now=100.0))
            self.assertNotIn('logins_in_session', value.creation_report)
            self.assertEqual(value.stock_last_arrival_ms, 1795495900123)        # the line is not found twice
            self.assertEqual(len(value.resumes_pending), 1)
            self.assertEqual(left.call_args.args[1:], (5, 1795495700000, now))
            self.assertEqual(left.call_args.kwargs, {'logout_only': True})       # the game's own logout only
            # A logout line later than the resume is not this departure.
            left.return_value = [1795495902000]
            self.assertIsNone(value._poll_stock_logs(now=200.0))
            self.assertNotIn('logins_in_session', value.creation_report)
            left.return_value = [1795495860000]
            self.assertIsNone(value._poll_stock_logs(now=300.0))
        self.assertEqual(value.creation_report['logins_in_session'], 2)
        self.assertEqual(value.resumes_pending, [])
        self.assertEqual(value.zoning_report['reentries'], [{'map_id': 5, 'resume_utc_ms': 1795495900123,
            'log_route': 'owned_zone_server_console', 'observed_utc_ms': now, 'counted': True,
            'logins_in_session': 2, 'left_utc_ms': 1795495860000}])
        value.ctx.event.assert_called_with('hero_reentered', format=1, session_id=SESSION, character_id=1,
            name=zoning.character.CHARACTER, account='COHLOCAL', map_id=5, logins_in_session=2)
        self.assertEqual((value.stock['arrivals'], value.active_map_id, value.epoch), (0, 5, 0))     # no trip
        # The same line is not counted twice; the next return is the third login, and its window
        # starts at the last resume (the earlier logout is before it).
        with patch.object(zoning, 'stock_disconnects', return_value=[1795495950000]) as left, \
                patch.object(zoning, 'stock_transfers_begun', return_value=[]), \
                patch.object(zoning.time, 'time', return_value=now / 1000):
            value._poll_stock_logs(now=400.0)
            self.assertEqual(value.creation_report['logins_in_session'], 2)
            left.assert_not_called()
            value.resume(1795495990000)
            value._poll_stock_logs(now=500.0)
            self.assertEqual(left.call_args.args[1:], (5, 1795495900000, now))
        self.assertEqual(value.creation_report['logins_in_session'], 3)

    def test_a_trip_is_not_a_login_and_a_return_onto_another_map_is(self):
        value = self.reentry_instance()
        now = 1795496000000
        value._stock_arrival = Mock(side_effect=lambda target, sample: setattr(value, 'active_map_id', target))
        with patch.object(zoning, 'stock_disconnects', return_value=[]) as left, \
                patch.object(zoning, 'stock_transfers_begun', return_value=[]), \
                patch.object(zoning.time, 'time', return_value=now / 1000), \
                patch.object(zoning.time, 'monotonic', return_value=1000.0):
            # A trip away and back, both resumes unread: read as two arrivals, the zone left is asked
            # for a logout line each time, and there is none ("NetLink was closed" is not one).
            value.resume(1795495900000, 101)
            value.resume(1795495950000, 5)
            self.assertEqual(value._poll_stock_logs(now=1.0)['map_id'], 101)
            self.assertEqual(left.call_args.args[1:], (5, 1795495700000, now))
            value.stock_log_next = 0
            self.assertEqual(value._poll_stock_logs(now=2.0)['map_id'], 5)
            self.assertEqual(left.call_args.args[1:], (101, 1795495900000, now))
            self.assertEqual([item['arrival'] for item in value.resumes_pending], [True, True])
        with patch.object(zoning, 'stock_disconnects', return_value=[]), \
                patch.object(zoning, 'stock_transfers_begun', return_value=[]), \
                patch.object(zoning.time, 'time', return_value=now / 1000), \
                patch.object(zoning.time, 'monotonic', return_value=1000.0 + zoning.REENTRY_LOGOUT_SECONDS):
            value.stock_log_next = 0
            value._poll_stock_logs(now=3.0)
        self.assertEqual(value.resumes_pending, [])
        self.assertNotIn('reentries', value.zoning_report)                       # ordinary trips leave no record
        self.assertNotIn('logins_in_session', value.creation_report)
        self.assertEqual([call.args[0] for call in value._stock_arrival.call_args_list], [101, 5])
        # The hero logged out inside a mission that ended meanwhile: the game puts it on its zone, which
        # reads like an arrival; the logout line of the map it left makes it a login.
        value.resume(1795495980000, 101)
        with patch.object(zoning, 'stock_disconnects', return_value=[1795495970000]) as left, \
                patch.object(zoning, 'stock_transfers_begun', return_value=[]), \
                patch.object(zoning.time, 'time', return_value=now / 1000):
            value.stock_log_next = 0
            self.assertEqual(value._poll_stock_logs(now=4.0)['map_id'], 101)
        self.assertEqual(value.creation_report['logins_in_session'], 2)
        self.assertEqual(value.zoning_report['reentries'][0]['left_map_id'], 5)
        self.assertEqual(value.zoning_report['reentries'][0]['map_id'], 101)

    def test_a_resume_without_a_logout_is_recorded_and_not_counted(self):
        value = self.reentry_instance()
        now = 1795496000000
        value.resume(1795495900000)
        with patch.object(zoning, 'stock_disconnects', return_value=[]), \
                patch.object(zoning, 'stock_transfers_begun', return_value=[]), \
                patch.object(zoning.time, 'time', return_value=now / 1000), \
                patch.object(zoning.time, 'monotonic', return_value=1000.0):
            value._poll_stock_logs(now=1.0)
            self.assertEqual(value.resumes_pending[0]['seen'], 1000.0)
            with patch.object(zoning.time, 'monotonic', return_value=1000.0 + zoning.REENTRY_LOGOUT_SECONDS - 1):
                value.stock_log_next = 0
                value._poll_stock_logs(now=2.0)
            self.assertNotIn('reentries', value.zoning_report)
            with patch.object(zoning.time, 'monotonic', return_value=1000.0 + zoning.REENTRY_LOGOUT_SECONDS):
                value.stock_log_next = 0
                value._poll_stock_logs(now=3.0)
        self.assertEqual(value.zoning_report['reentries'], [{'map_id': 5, 'resume_utc_ms': 1795495900000,
            'log_route': 'owned_zone_server_console', 'observed_utc_ms': now, 'counted': False,
            'reason': 'no_logout_line_before_this_resume'}])
        self.assertNotIn('logins_in_session', value.creation_report)
        self.assertEqual(value.stock_last_arrival_ms, 1795495900000)
        value.ctx.event.assert_not_called()

    def test_the_save_check_settles_a_return_that_still_waits_and_expects_its_login(self):
        value = self.reentry_instance()
        now = 1795496000000
        value.resume(1795495900000)
        seen = {}
        base_check = Mock(side_effect=lambda rows, inventory: seen.update(logins=value.creation_report.get('logins_in_session', 1)))
        with patch.object(zoning, 'stock_disconnects', return_value=[1795495880000]), \
                patch.object(zoning.character.LocalCharacterReopenServer, 'validate_saved_rows', base_check, create=False), \
                patch.object(zoning.time, 'time', return_value=now / 1000):
            value.validate_saved_rows({'ents': []}, [])
        self.assertEqual(seen, {'logins': 2})
        # Without the line at the save check the resume is settled as no login.
        other = self.reentry_instance()
        other.resume(1795495900000)
        with patch.object(zoning, 'stock_disconnects', return_value=[]), \
                patch.object(zoning.character.LocalCharacterReopenServer, 'validate_saved_rows', Mock(), create=False), \
                patch.object(zoning.time, 'time', return_value=now / 1000):
            other.validate_saved_rows({'ents': []}, [])
        self.assertEqual((other.resumes_pending, other.zoning_report['reentries'][0]['counted']), ([], False))
        # The expected saved LoginCount: the count before the launch, one login, and one for each return.
        source = (ROOT / 'android/guest/local_character_server.py').read_text()
        self.assertIn("expected_login_count=before['login_count'] + self.creation_report.get('logins_in_session', 1))", source)
        self.assertIn("expected_login_count=self.creation_report.get('logins_in_session', 1))", source)
        self.assertIn("'logins_in_session': self.creation_report.get('logins_in_session', 1),", source)
        text = (ROOT / 'android/guest/character_zoning.py').read_text()
        self.assertIn("and type(after) is int and after == before + logins)", text)
        self.assertEqual(zoning.MAX_LOGINS, 64)
        value.creation_report['logins_in_session'] = zoning.MAX_LOGINS
        value.resume(1795495990000)
        with self.assertRaisesRegex(zoning.base.DiagnosticError, 'more often than a session follows'):
            with patch.object(zoning, 'stock_disconnects', return_value=[1795495980000]), \
                    patch.object(zoning.time, 'time', return_value=now / 1000):
                value.settle_reentry()

    def test_a_server_read_from_the_entity_log_is_followed_the_same_way(self):
        value = self.reentry_instance(console=False)
        now = 1795496000000
        record = {'utc_ms': 1795495900000, 'line_ordinal': 3, 'log_route': 'embedded_dbserver_logserver', 'map_id': 5}
        with patch.object(zoning, 'stock_ready', return_value=record) as ready, \
                patch.object(zoning, 'stock_disconnects', return_value=[1795495880000]) as left, \
                patch.object(zoning.time, 'time', return_value=now / 1000):
            self.assertEqual(value._poll_reentry([], now), record)
            value._settle_resumes([], now)
        self.assertEqual(ready.call_args.args[1:], (5, 1795495700001, now))
        self.assertEqual(left.call_args.kwargs, {'logout_only': True})
        self.assertEqual(value.creation_report['logins_in_session'], 2)

    def test_disconnect_lines_are_read_by_reason(self):
        # Thor 0.13.98, export 20261203-060353: a trip writes "NetLink was closed", the game's
        # logout "Logout timer expired" and then "NetLink was closed", on a zone's and a mission's route.
        name = '"' + zoning.character.CHARACTER + ':COHLOCAL"'
        records = [(name + ' 1 [Disconnect:NetLink was closed] ', {'utc_ms': 10}),
                   (name + ' 1 [Disconnect:Logout timer expired]', {'utc_ms': 20}),
                   (name + ' 1 [Disconnect:NetLink was closed]', {'utc_ms': 21}),
                   ('"Somebody Else:COHLOCAL" 1 [Disconnect:Logout timer expired]', {'utc_ms': 30}),
                   (name + ' 1 Connection:ResumeCharacter from 127.0.0.1:1 AuthName "COHLOCAL"', {'utc_ms': 40})]
        with patch.object(zoning, 'entity_records', return_value=records) as read:
            self.assertEqual(zoning.stock_disconnects([], 5, 1, 99), [10, 20, 21])
            self.assertEqual(zoning.stock_disconnects([], 5, 1, 99, logout_only=True), [20])
        self.assertEqual(read.call_args.kwargs, {'minimum_ms': 1, 'now_ms': 99})

    def test_an_arrival_moves_the_floor_for_returns(self):
        # An arrival read from the DbServer's answer has no line time: no resume line of the new
        # zone as old as the arrival may later count as a return from the character list.
        value = self.mission_instance()
        value.maps[8] = owned()
        value.zoning_report = {'transfers': [], 'events': []}
        value._emit = Mock()
        value.note_mission_beacons = Mock()
        value.mark_startup_timing = Mock()
        value._activate = lambda target: setattr(value, 'active_map_id', target)
        value.stock_last_arrival_ms = 5
        with patch.object(zoning.time, 'time', return_value=1795496000.0):
            value._stock_arrival(8, {'source': 'stock_occupied_probe', 'map_id': 8})
        self.assertEqual(value.stock_last_arrival_ms, 1795496000000)
        with patch.object(zoning.time, 'time', return_value=1795496100.0):
            value._stock_arrival(7, {'source': 'zone_console', 'map_id': 7, 'resume_utc_ms': 1795496050000})
        self.assertEqual(value.stock_last_arrival_ms, 1795496050000)

    def status_arrival(self, left_by_map):
        value = self.reentry_instance()
        value.zoning_report = {'transfers': [], 'events': []}
        value._emit = Mock()
        value.note_mission_beacons = Mock()
        value.mark_startup_timing = Mock()
        value._activate = lambda target: setattr(value, 'active_map_id', target)
        value.left = patch.object(zoning, 'stock_disconnects',
                                  side_effect=lambda logs, map_id, floor, now, logout_only=False: left_by_map.get(map_id, []))
        with patch.object(zoning.time, 'time', return_value=1795495800.0), \
                patch.object(zoning.time, 'monotonic', return_value=1000.0):
            value._stock_arrival(101, {'source': 'dbserver_status', 'map_id': 101})
        return value

    def poll_after(self, value, seconds):
        with value.left, patch.object(zoning, 'stock_transfers_begun', return_value=[]), \
                patch.object(zoning.time, 'time', return_value=1795496000.0), \
                patch.object(zoning.time, 'monotonic', return_value=1000.0 + seconds):
            value.stock_log_next = 0
            return value._poll_stock_logs(now=seconds)

    def test_the_zones_own_line_after_an_arrival_read_from_the_status_is_no_return(self):
        # CI 47081651651: the hero's arrival in a mission was read from the DbServer's status 0.9 s
        # before the mission server printed its resume line; the line was then taken for a return
        # from the character list and left an uncounted row.
        value = self.status_arrival({})
        self.assertEqual((value.stock_own_line_due, value.stock_last_arrival_ms), (101, 1795495800000))
        self.assertEqual([(i['left_map_id'], i['map_id'], i['arrival']) for i in value.resumes_pending], [(5, 101, True)])
        value.resume(1795495800930, 101)
        self.assertIsNone(self.poll_after(value, 1))
        self.assertEqual((value.stock_own_line_due, value.stock_last_arrival_ms), (None, 1795495800930))
        self.assertEqual([(i['left_map_id'], i['floor_ms'], i['arrival']) for i in value.resumes_pending],
                         [(5, 1795495700000, True), (101, 1795495800000, True)])
        self.poll_after(value, 1 + zoning.REENTRY_LOGOUT_SECONDS)
        self.assertEqual(value.resumes_pending, [])
        self.assertNotIn('reentries', value.zoning_report)
        self.assertNotIn('logins_in_session', value.creation_report)
        # The next resume line there is a return like any other.
        value.resume(1795495950000, 101)
        self.poll_after(value, 400)
        self.assertEqual([i['arrival'] for i in value.resumes_pending], [False])

    def test_a_logout_before_or_after_an_arrival_read_from_the_status_is_one_login_each(self):
        # The hero logged out of the map it left (a mission that ended meanwhile): one login, read
        # at the arrival; the zone's own line that follows is not a second one.
        value = self.status_arrival({5: [1795495790000]})
        value.resume(1795495800930, 101)
        self.poll_after(value, 1)
        self.assertEqual(value.creation_report['logins_in_session'], 2)
        self.assertEqual([(row['map_id'], row['left_map_id'], row['log_route'], row['counted'])
                          for row in value.zoning_report['reentries']], [(101, 5, 'dbserver_status', True)])
        self.poll_after(value, 1 + zoning.REENTRY_LOGOUT_SECONDS)
        self.assertEqual((value.resumes_pending, len(value.zoning_report['reentries'])), ([], 1))
        # The zone's line was older than the arrival and is never read; the hero then logs out
        # there and comes back: the first line after the arrival is that return.
        value = self.status_arrival({101: [1795495850000]})
        value.resume(1795495900000, 101)
        self.poll_after(value, 1)
        self.assertEqual(value.creation_report['logins_in_session'], 2)
        self.assertEqual([(row['map_id'], row['left_map_id'], row['left_utc_ms'])
                          for row in value.zoning_report['reentries']], [(101, 101, 1795495850000)])
        # An arrival read with its line expects no further line.
        value.stock_own_line_due = 101
        with patch.object(zoning.time, 'time', return_value=1795496100.0):
            value._stock_arrival(5, {'source': 'zone_console', 'map_id': 5, 'resume_utc_ms': 1795496050000})
        self.assertIsNone(value.stock_own_line_due)

    def test_a_hero_at_the_character_list_does_not_run_out_the_wait_for_a_missions_server(self):
        value = self.finished_mission()
        value.stock_last_arrival_ms = 1000
        value.ready_floor_ms = 0
        value.current_logs = Mock(return_value=[])
        with patch.object(zoning.time, 'monotonic', return_value=100.0):
            with patch.object(zoning, 'stock_logout', return_value=None):
                value.map_process_exited()
        pending = value.mission_server_left
        with patch.object(zoning.time, 'monotonic', return_value=100.0 + zoning.MISSION_RETURN_SECONDS + 50), \
                patch.object(zoning, 'stock_logout', return_value={'utc_ms': 2000}) as logout:
            value.map_process_exited()        # the hero logged out inside the mission: nothing to wait for yet
            self.assertEqual(logout.call_args.args[1:3], (700, 1000))
        self.assertTrue(pending['row']['hero_at_the_character_list'])
        self.assertEqual(pending['waiting_since'], 100.0 + zoning.MISSION_RETURN_SECONDS + 50)
        with patch.object(zoning.time, 'monotonic', return_value=100.0 + 2 * zoning.MISSION_RETURN_SECONDS + 60), \
                patch.object(zoning, 'stock_logout', return_value=None):
            with self.assertRaisesRegex(zoning.base.DiagnosticError, "arrival back in a zone was not seen"):
                value.map_process_exited()

    def test_the_wait_for_the_return_ends_and_other_exits_fail_as_before(self):
        value = self.finished_mission()
        with patch.object(zoning.time, 'monotonic', return_value=1000.0):
            value.map_process_exited()
        with patch.object(zoning.time, 'monotonic', return_value=1000.5 + zoning.MISSION_RETURN_SECONDS):
            with self.assertRaisesRegex(zoning.base.DiagnosticError, 'arrival back in a zone was not seen within 300 s'):
                value.map_process_exited()
        # While a zone the game asked for is starting, the clock does not run; it runs again afterwards.
        value = self.finished_mission()
        with patch.object(zoning.time, 'monotonic', return_value=1000.0):
            value.map_process_exited()
        value.stock_starts = {7: {'started': 1001.0}}
        with patch.object(zoning.time, 'monotonic', return_value=1000.0 + 3 * zoning.MISSION_RETURN_SECONDS):
            value.map_process_exited()
        self.assertTrue(value.missions['server_left_first'][0]['zone_was_starting'])
        value.stock_starts = {}
        with patch.object(zoning.time, 'monotonic', return_value=1000.0 + 4 * zoning.MISSION_RETURN_SECONDS):
            value.map_process_exited()                       # the limit, counted from the zone's start ending
        with patch.object(zoning.time, 'monotonic', return_value=1001.0 + 4 * zoning.MISSION_RETURN_SECONDS):
            with self.assertRaisesRegex(zoning.base.DiagnosticError, 'arrival back in a zone was not seen'):
                value.map_process_exited()
        # A mission's server that did not end cleanly.
        value = self.finished_mission(exit_code=3)
        with self.assertRaisesRegex(zoning.base.DiagnosticError, "mission's server ended with exit code 3"):
            value.map_process_exited()
        self.assertEqual(value.missions['server_left_first'], [])
        # A zone's server never may.
        value = self.finished_mission()
        value.active_map_id = 7
        value.map_process = value.maps[7]['process']
        value.map_process.process.returncode = 0
        with self.assertRaisesRegex(zoning.base.DiagnosticError, 'Atlas exited during character creation'):
            value.map_process_exited()
        # A second mission's wait is its own.
        value = self.finished_mission()
        with patch.object(zoning.time, 'monotonic', return_value=1000.0):
            value.map_process_exited()
        value._activate = Mock(side_effect=lambda map_id: setattr(value, 'active_map_id', map_id))
        value._stock_arrival(7, {'source': 'zone_console', 'map_id': 7})
        zoning.register_mission(701, MISSION_NAME)
        value.maps[701] = owned(alive=False)
        value.maps[701]['process'].process.returncode = 0
        value.active_map_id, value.map_process = 701, value.maps[701]['process']
        with patch.object(zoning.time, 'monotonic', return_value=5000.0):
            value.map_process_exited()
        self.assertEqual([(row['map_id'], row['returned']) for row in value.missions['server_left_first']],
                         [(700, True), (701, False)])

    def test_the_dbservers_answer_names_a_mission_map_the_hero_is_in(self):
        value = self.mission_instance()
        value.external_maps_options()
        zoning.register_mission(700, MISSION_NAME)
        value.maps[700] = owned()
        value.active_map_id = 700
        value.query_count = 0
        value.query = Mock(return_value='1 Name THORHERO Auth COHLOCAL Ip 127.0.0.1 MapId 700 SmapId 7\n')
        self.assertEqual(value.stock_occupied(), 700)
        # Room for a zone asked for from inside (a hospital in another zone): the zone left gives way.
        decision, plan = value.zone_policy.decide(record(8, 3, 1))
        self.assertEqual((decision, plan['evict']), ('start', [7]))


class SharedZoneTreeTests(unittest.TestCase):
    def tearDown(self):
        for map_id in [m for m in zoning.MAPS if m not in (1, 5, 101)]:
            del zoning.MAPS[map_id]

    def test_other_static_zones_register_with_their_world_and_a_free_port(self):
        entry = zoning.register_zone(6)
        self.assertEqual((entry['name'], entry['world'], entry['instance'], entry['port']),
                         ('Steel Canyon', 'city_02_01', 1, None))
        # A zone without a reviewed display name keeps its zone_index key.
        self.assertEqual(zoning.register_zone(78)['name'], 'pvp')
        self.assertEqual((zoning.zone_name(71), zoning.zone_name(2)), ('Mercy Island', 'Zone 2'))
        self.assertTrue(zoning.same_zone(1, 101) and zoning.same_zone(101, 1) and zoning.same_zone(71, 71))
        self.assertFalse(zoning.same_zone(1, 5) or zoning.same_zone(1, 71) or zoning.same_zone(1, None))
        self.assertTrue(zoning.supported(6))
        self.assertIs(zoning.register_zone(6), entry)
        self.assertIs(zoning.register_zone(5), zoning.MAPS[5])
        with self.assertRaises(zoning.base.DiagnosticError):
            zoning.register_zone(2)
        self.assertEqual(zoning.free_zone_port({7004, 7005}), 7006)
        status = '6 maps/City_Zones/City_02_01/City_02_01.txt S: 1 / 2 Ip: 127.0.0.1:7004 Mem: 100\n'
        entry['port'] = 7004
        self.assertTrue(zoning.ready(zoning.parse_map_status(status, 6), 6))

    def test_tree_choice(self):
        helper = StockTravelTests('test_station_queue_off_and_policy_only_with_the_layer')
        value = helper.instance()
        self.addCleanup(helper.doCleanups)
        value.zone_asset_document = None
        self.assertEqual([value.zone_tree_for(m) for m in (1, 101, 5, 6)], ['atlas', 'atlas', 'kings_row', None])
        value.zone_asset_document = {'files': {}}
        self.assertEqual(value.zone_tree_for(6), 'zones')
        self.assertIsNone(value.zone_tree_for(2))
        value.monorail_qualified = False
        self.assertIsNone(value.zone_tree_for(5))




if __name__ == '__main__':
    unittest.main()
