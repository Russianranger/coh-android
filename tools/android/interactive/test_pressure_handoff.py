"""14.0.17: under critical memory pressure the zone left for a supergroup base gives way; memory is
sampled at the moments that matter; the kept zone data is not rebuilt for passing a sanity bound.

Thor 14.0.16, 2026-12-19: Android said "memory critical" 20 s after Ralakar connected in Mercy Island
(map 71). 67 s later he arrived in his base (915); Mercy Island's server stayed, and 5 s after the
arrival Android closed the app. The times below are that session's.
"""
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'android/guest'))
import character_zoning as zoning
import character_zoning_scheduler as scheduler
import character_server_data_cache as cache
import zone_travel

SESSION = 'a' * 32
BASE, MERCY = 915, 71


def owned(ready=True):
    process = SimpleNamespace(process=Mock(), overflow=False, output=bytearray())
    process.process.poll.return_value = None
    process.process.pid = 2641
    process.process.terminate.side_effect = lambda: setattr(process.process.poll, 'return_value', -15)
    return {'process': process, 'progress_path': Path('/nonexistent/progress.bin'), 'ready': ready}


class Handoff(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        value = zoning.LocalCharacterZoningServer.__new__(zoning.LocalCharacterZoningServer)
        with patch.dict('os.environ', {zone_travel.ENABLE_ENVIRONMENT: '1'}):
            value.stock = {'requested': zone_travel.requested(), 'enabled': True, 'starts': [], 'evictions': [],
                           'arrivals': 0, 'transfer_wait_observed': 0, 'decisions': []}
        value.stock_starts = {}
        value.manual_atlas_startup = {'external_maps': {'build_input_sha256': 'b' * 64}}
        value.monorail_qualified = True
        value.owner = SimpleNamespace(args=SimpleNamespace(state=Path(temporary.name), session_id=SESSION))
        self.events = []
        value.ctx = SimpleNamespace(event=lambda kind, **fields: self.events.append((kind, fields)), report={})
        value.CHARACTER_ID = 1
        value.active_map_id = BASE
        value.epoch = 1
        value.pending = None
        value.initial_zone = None
        value.maps = {MERCY: owned(), BASE: owned()}
        value.creation_report = {'client_pid': 608, 'connected_on_atlas': True}
        value.zoning_report = {'events': [], 'transfers': []}
        value.query_count = 0
        value.active_since_monotonic = time.monotonic()
        value.stock_travel_active = lambda: True
        value.initial_zone_pending = lambda: False
        self.status = {'loaded': True, 'connected': True, 'in_map_transfer': False, 'map_id': BASE, 'static_map_id': MERCY}
        self.queries = []
        value.query = lambda arguments, label: self.queries.append((arguments, label)) or 'status'
        self.value = value
        patches = [patch.dict(zoning.MAPS, {BASE: {'mission': True, 'base': True}, 930: {'mission': True},
                                            MERCY: {'port': 7003}, 36: {'port': 7004}}),
                   patch.object(zoning.character.evidence, 'parse_character_status', side_effect=lambda *a, **k: dict(self.status)),
                   patch.object(zoning.scheduler, 'resident_mib', return_value=1842),
                   patch.object(zoning.LocalCharacterZoningServer, 'memory_mark', lambda self, reason: None)]
        for item in patches:
            item.start(); self.addCleanup(item.stop)

    def rows(self):
        return [row['result'] for row in self.value.stock.get('pressure_handoff', {}).get('rows', [])]

    def test_the_thor_sequence_retires_mercy_island_once_ralakar_is_verified_in_the_base(self):
        value = self.value
        value.arm_pressure_handoff(1797647796665, 5780)            # 02:36:36, in Mercy Island
        value.pressure_handoff['armed_monotonic'] -= 67           # ... 67 s before the arrival; the 60 s hold is over
        self.assertEqual(value.tick_pressure_handoff(), 'previous_zone_asked_to_stop')
        self.assertEqual(sorted(value.maps), [BASE])
        self.assertEqual([(item['map_id'], item['reason']) for item in value.stopping], [(MERCY, 'memory_pressure_handoff')])
        self.assertEqual(self.queries, [(['-getstatus', '3', '1'], 'pressure-handoff')])
        row = value.stock['pressure_handoff']['rows'][-1]
        self.assertEqual((row['source_map_id'], row['active_map_id'], row['source_resident_mib'], row['probes'],
                          row['warning_available_mib']), (MERCY, BASE, 1842, 1, 5780))
        self.assertLess(row['seconds_after_arrival'], 1)
        self.assertGreaterEqual(row['seconds_after_warning'], 67)
        self.assertEqual(value.stock['pressure_handoff']['policy'], zoning.PRESSURE_HANDOFF_POLICY)
        self.assertEqual([kind for kind, _ in self.events if kind == 'pressure_handoff'], ['pressure_handoff'])
        self.assertNotIn('kind', self.events[-1][1])
        # Done: disarmed. No second question, nothing else stopped.
        self.assertIsNone(value.pressure_handoff)
        self.assertIsNone(value.tick_pressure_handoff())
        self.assertEqual(len(self.queries), 1)
        self.assertEqual(value.stock['evictions'][-1]['reason'], 'memory_pressure_handoff')

    def test_without_a_critical_warning_the_zone_left_stays_as_before(self):
        self.assertIsNone(self.value.tick_pressure_handoff())
        self.assertEqual((sorted(self.value.maps), self.queries), ([MERCY, BASE], []))
        self.assertIsNone(self.value.tick_zone_cleanup())            # the ordinary cleanup still spares a base's way out
        self.assertEqual(sorted(self.value.maps), [MERCY, BASE])

    def test_nothing_is_stopped_while_the_dbserver_does_not_show_the_hero_settled_in_the_base(self):
        value = self.value
        for change in (dict(in_map_transfer=True), dict(connected=False), dict(map_id=MERCY), dict(static_map_id=36),
                       dict(loaded=False)):
            with self.subTest(change=change):
                value.arm_pressure_handoff(1, 5000)
                self.status = {'loaded': True, 'connected': True, 'in_map_transfer': False, 'map_id': BASE,
                               'static_map_id': MERCY, **change}
                self.assertEqual(value.tick_pressure_handoff(), 'dbserver_does_not_show_the_hero_settled_in_the_base')
                self.assertEqual(sorted(value.maps), [MERCY, BASE])
        # Asked again five seconds apart, a few times, then it gives up and stays loaded.
        value.arm_pressure_handoff(1, 5000)
        self.status['in_map_transfer'] = True
        before = len(self.queries)
        self.assertEqual(value.tick_pressure_handoff(), 'dbserver_does_not_show_the_hero_settled_in_the_base')
        self.assertEqual(value.tick_pressure_handoff(), 'waiting_for_the_next_question')
        for _ in range(zoning.PRESSURE_HANDOFF_PROBES):
            value.pressure_handoff and value.pressure_handoff.update(next_probe=0.0)
            value.tick_pressure_handoff()
        self.assertEqual(len(self.queries) - before, zoning.PRESSURE_HANDOFF_PROBES)
        self.assertEqual(self.rows()[-1], 'hero_not_verified_inside_the_base')
        self.assertIsNone(value.pressure_handoff)
        self.assertEqual(sorted(value.maps), [MERCY, BASE])
        # ... and it is taken the moment the transfer flag has gone, with the same warning.
        value.arm_pressure_handoff(1, 5000)
        self.status = {'loaded': True, 'connected': True, 'in_map_transfer': True, 'map_id': BASE, 'static_map_id': MERCY}
        value.tick_pressure_handoff()
        self.status['in_map_transfer'] = False
        value.pressure_handoff['next_probe'] = 0.0
        self.assertEqual(value.tick_pressure_handoff(), 'previous_zone_asked_to_stop')

    def test_what_protects_the_zone_left_behind(self):
        value = self.value
        def armed():
            value.arm_pressure_handoff(1, 5000)
            return value
        # A transfer or a zone start under way, a save or logout asked for, a base still loading: wait.
        armed().pending = {'target': MERCY}
        self.assertEqual(value.tick_pressure_handoff(), 'waiting_for_a_settled_base'); value.pending = None
        armed().stock_starts = {36: {}}
        self.assertEqual(value.tick_pressure_handoff(), 'waiting_for_a_settled_base'); value.stock_starts = {}
        (value.owner.args.state / 'character-logout.json').write_text('{}')
        self.assertEqual(armed().tick_pressure_handoff(), 'waiting_for_a_settled_base')
        (value.owner.args.state / 'character-logout.json').unlink()
        armed().maps[BASE]['ready'] = False
        self.assertEqual(value.tick_pressure_handoff(), 'waiting_for_a_settled_base'); value.maps[BASE]['ready'] = True
        armed().creation_report['connected_on_atlas'] = False
        self.assertEqual(value.tick_pressure_handoff(), 'waiting_for_a_settled_base'); value.creation_report['connected_on_atlas'] = True
        self.assertEqual(self.queries, [])
        # Not a base: an ordinary mission keeps its way out for now; a static zone is the ordinary cleanup's.
        for active in (930, 36):
            value.maps = {MERCY: owned(), active: owned()}; value.active_map_id = active
            self.assertIsNone(armed().tick_pressure_handoff())
            self.assertIsNotNone(value.pressure_handoff)             # still armed: the base may come
            self.assertEqual(sorted(value.maps), sorted([MERCY, active]))
        value.maps = {MERCY: owned(), BASE: owned()}; value.active_map_id = BASE
        # The player's own "keep the previous zone", more than one zone behind, a mission behind, one still starting.
        value.keep_previous_zone = True
        self.assertEqual(armed().tick_pressure_handoff(), 'keep_previous_zone_is_on'); value.keep_previous_zone = False
        value.maps[36] = owned()
        self.assertEqual(armed().tick_pressure_handoff(), 'not_exactly_one_ready_static_zone_behind'); del value.maps[36]
        value.maps = {930: owned(), BASE: owned()}
        self.assertEqual(armed().tick_pressure_handoff(), 'not_exactly_one_ready_static_zone_behind')
        value.maps = {MERCY: owned(ready=False), BASE: owned()}
        self.assertEqual(armed().tick_pressure_handoff(), 'not_exactly_one_ready_static_zone_behind')
        value.maps = {BASE: owned()}
        self.assertEqual(armed().tick_pressure_handoff(), 'nothing_left_behind')
        self.assertEqual(self.queries, [])
        self.assertFalse(getattr(value, 'stopping', []))

    def test_a_return_that_begins_during_the_question_is_protected(self):
        value = self.value
        value.arm_pressure_handoff(1, 5000)
        def answer(*args, **kwargs):
            value.pending = {'target': MERCY}                        # the player stepped out while the DbServer answered
            return dict(self.status)
        with patch.object(zoning.character.evidence, 'parse_character_status', side_effect=answer):
            self.assertEqual(value.tick_pressure_handoff(), 'state_changed_during_the_question')
        self.assertEqual(sorted(value.maps), [MERCY, BASE])

    def test_it_expires_is_bound_to_the_hero_and_can_be_turned_off(self):
        value = self.value
        value.arm_pressure_handoff(1, 5000)
        value.pressure_handoff['armed_monotonic'] -= zoning.PRESSURE_HANDOFF_SECONDS + 1
        self.assertEqual(value.tick_pressure_handoff(), 'expired_without_a_base_visit')
        value.arm_pressure_handoff(1, 5000)
        value.CHARACTER_ID = 4                                       # a hero switch
        self.assertEqual(value.tick_pressure_handoff(), 'disarmed_another_hero_plays')
        self.assertEqual((sorted(value.maps), self.queries), ([MERCY, BASE], []))
        with patch.dict('os.environ', {zoning.PRESSURE_HANDOFF_ENV: '0'}):
            value.arm_pressure_handoff(1, 5000)
        self.assertIsNone(value.pressure_handoff)
        # The question budget of the session is respected.
        value.CHARACTER_ID = 1
        value.arm_pressure_handoff(1, 5000); value.query_count = zoning.STOCK_PROBE_QUERY_LIMIT
        self.assertEqual(value.tick_pressure_handoff(), 'hero_not_verified_inside_the_base')
        self.assertEqual(self.queries, [])

    def test_a_failure_inside_is_never_the_sessions_failure_but_a_cancel_is(self):
        value = self.value
        value.arm_pressure_handoff(1, 5000)
        with patch.object(zoning.LocalCharacterZoningServer, '_evict_map', side_effect=RuntimeError('x')):
            self.assertEqual(value.tick_pressure_handoff(), 'failed_RuntimeError')
        self.assertIsNone(value.pressure_handoff)
        value.arm_pressure_handoff(1, 5000)
        value.query = Mock(side_effect=zoning.base.Cancelled('stop'))
        with self.assertRaises(zoning.base.Cancelled):
            value.tick_pressure_handoff()

    def test_where_it_is_armed_and_where_it_is_looked_at(self):
        source = (ROOT / 'android/guest/character_zoning.py').read_text()
        state = source[source.index('    def memory_pressure_state(self):'):source.index('    def _start_stock_map(self, supervisor, entry):')]
        self.assertIn("            if critical:\n                # 14.0.17: remembered through a transfer the player asks for (tick_pressure_handoff).\n"
                      "                self.arm_pressure_handoff(state.get('seen_utc_ms'), available)", state)
        tick = source[source.index('    def tick_spare(self):'):]
        self.assertLess(tick.index('pressure = self.memory_pressure_state()'), tick.index('self.tick_pressure_handoff(now)'))
        self.assertLess(tick.index('self.tick_pressure_handoff(now)'), tick.index('cleanup = self.tick_zone_cleanup()'))
        arrival = source[source.index('    def _stock_arrival(self, target, sample):'):source.index('    def character_evidence(self):')]
        self.assertLess(arrival.index("self._emit('arrived'"), arrival.index("self.memory_mark('arrival_%d' % target)"))
        self.assertLess(arrival.index("self.memory_mark('arrival_%d' % target)"), arrival.index('self.tick_pressure_handoff()'))


class Sampling(unittest.TestCase):
    def instance(self, directory):
        value = zoning.LocalCharacterZoningServer.__new__(zoning.LocalCharacterZoningServer)
        self.events = []
        value.ctx = SimpleNamespace(event=lambda kind, **fields: self.events.append((kind, fields)))
        value.owner = SimpleNamespace(args=SimpleNamespace(state=Path(directory), session_id=SESSION), armport_work=Path(directory))
        value.zoning_report = {'memory_trace': {'samples': []}}
        value.maps = {}
        value.creation_report = {'connected_on_atlas': True}
        return value

    def test_a_mark_samples_at_once_and_opens_a_one_second_window_of_short_lines(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(zoning.scheduler, 'memory_snapshot', side_effect=lambda: {'MemAvailable': 5000, 'MemTotal': 15255}), \
                patch.object(zoning.scheduler, 'memory_detail', side_effect=lambda: {
                    'MemFree': 200, 'pressure': 'some avg10=0.14', 'io_pressure': 'x', 'reclaim': {'pgscan_direct': 1},
                    'largest': [['CityOfHeroes.exe', 3134, 2124]], 'largest_detail': [[3134, 1500, 600, 20, 300, 9000, 24]]}), \
                patch.object(zoning.scheduler, 'cpu_temperatures', return_value=[['cpu-0-0', 671]]):
            value = self.instance(directory)
            now = time.monotonic()
            value.tick_memory_trace(now)                              # the ordinary ten-second sample
            full = self.events[-1][1]
            self.assertEqual((full['temperatures'], full['pressure'], full['largest_detail']),
                             ([['cpu-0-0', 671]], 'some avg10=0.14', [[3134, 1500, 600, 20, 300, 9000, 24]]))
            self.assertIn('sample_ms', full)
            self.assertEqual(len(value.zoning_report['memory_trace']['samples']), 1)
            value.tick_memory_trace(now + 1)                          # too soon, outside a window
            self.assertEqual(len(self.events), 1)
            value.memory_mark('arrival_915')
            mark = self.events[-1][1]
            self.assertEqual((mark['busy'], mark['largest'], mark['MemAvailable']), ('mark:arrival_915', [['CityOfHeroes.exe', 3134, 2124]], 5000))
            self.assertNotIn('pressure', mark)                        # a window's lines are short
            self.assertNotIn('temperatures', mark)
            self.assertEqual(value.zoning_report['memory_trace']['marks'][-1]['reason'], 'arrival_915')
            self.assertEqual(len(value.zoning_report['memory_trace']['samples']), 1)     # marks are log lines only
            base = time.monotonic()
            count = len(self.events)
            for step in range(1, 9):                                  # the half-second hook, four seconds
                value.ready_peek_next = 0
                with patch.object(zoning.time, 'monotonic', return_value=base + step * 0.5):
                    value.ready_line_peek()
            window = [fields for kind, fields in self.events[count:] if kind == 'guest_memory_sample']
            self.assertIn(len(window), (3, 4))                        # about one a second
            self.assertTrue(all(row['busy'] == 'window' for row in window))
            # After the window the ordinary cadence is back.
            value.memory_window_until = 0
            count = len(self.events)
            value.ready_peek_next = 0
            value.ready_line_peek()
            self.assertEqual(len(self.events), count)

    def test_a_slow_sample_widens_the_window_and_a_failing_mark_fails_nothing(self):
        with tempfile.TemporaryDirectory() as directory:
            value = self.instance(directory)
            clock = iter([100.0, 100.0, 100.0, 100.4, 100.4, 100.4, 100.4])
            with patch.object(zoning.scheduler, 'memory_snapshot', return_value={'MemAvailable': 1}), \
                    patch.object(zoning.scheduler, 'memory_detail', return_value={}), \
                    patch.object(zoning.time, 'monotonic', side_effect=lambda: next(clock, 100.4)):
                value.memory_mark('zone_request_71')
            self.assertEqual(value.memory_window_interval, zoning.MEMORY_WINDOW_INTERVAL_SECONDS * 2)
            with patch.object(zoning.scheduler, 'memory_snapshot', side_effect=RuntimeError('hidden')):
                value.memory_mark('zone_stop_71')                     # no exception
            with patch.object(zoning.scheduler, 'memory_snapshot', side_effect=zoning.base.Cancelled('stop')):
                with self.assertRaises(zoning.base.Cancelled):
                    value.memory_mark('zone_stop_71')

    def test_the_clients_loading_lines_reach_the_live_log_once(self):
        with tempfile.TemporaryDirectory() as directory:
            value = self.instance(directory)
            log = Path(directory) / 'armport_stdio.txt'
            value.tick_client_markers()                               # no file yet: nothing
            log.write_text("ARMPORT_FRAME_RATE_V1 fps=61.2\nArmPort zone: 12.5 library.begin maps/City_Zones/V_City_01\n"
                           "Swapping texture 'a' for 'b'\nArmPort dialog: QuitNow\nARMPORT_MAP_LOAD_V1 other_ms=8300\nxfer.wait t=1\npartial line without its end")
            value.tick_client_markers()
            self.assertEqual(self.events[-1], ('client_markers', {
                'format': 1, 'session_id': SESSION, 'is_success_proof': False,
                'lines': ['ArmPort zone: 12.5 library.begin maps/City_Zones/V_City_01', 'ArmPort dialog: QuitNow',
                          'ARMPORT_MAP_LOAD_V1 other_ms=8300', 'xfer.wait t=1'], 'earlier_lines_not_shown': 0}))
            value.tick_client_markers()
            self.assertEqual(len(self.events), 1)                     # nothing new, nothing said
            with open(log, 'a') as handle:
                handle.write(' now ended\n' + ''.join('ArmPort zone: %d library.done x\n' % n for n in range(40)))
            value.tick_client_markers()
            kind, fields = self.events[-1]
            self.assertEqual((len(fields['lines']), fields['earlier_lines_not_shown'], fields['lines'][-1]),
                             (zoning.CLIENT_MARKER_LINES, 28, 'ArmPort zone: 39 library.done x'))
            log.write_text('xfer.scene.done\n')                       # a new client attempt began the file again
            value.tick_client_markers()
            self.assertEqual(self.events[-1][1]['lines'], ['xfer.scene.done'])
            value.owner.armport_work = None
            value.tick_client_markers()                               # the x86 client has no such file

    def test_process_detail_and_temperatures_read_what_the_kernel_shows(self):
        with tempfile.TemporaryDirectory() as directory:
            proc = Path(directory) / 'proc'; (proc / '3134').mkdir(parents=True)
            (proc / '3134/status').write_text('Name:\tCityOfHeroes.ex\nVmSwap:\t  307200 kB\nRssAnon:\t 1536000 kB\n'
                                             'RssFile:\t  614400 kB\nRssShmem:\t   20480 kB\nThreads:\t24\n')
            (proc / '3134/stat').write_text('3134 (City Of) Heroes.exe) S 1 2 3 4 5 6 7 8 9 10 7000 2000 0 0 20 0 24 0 1 2 3\n')
            (proc / '3134/statm').write_text('900000 543744 100 1 0 2 0\n')
            self.assertEqual(scheduler.process_detail([['CityOfHeroes.exe', 3134, 2124], ['gone.exe', 99, 60], ['bad']], proc),
                             [[3134, 1500, 600, 20, 300, 9000, 24], [99, None, None, None, None, None, None]])
            self.assertEqual(scheduler.resident_mib(3134, proc), 543744 * scheduler.PAGE_KIB // 1024)
            self.assertIsNone(scheduler.resident_mib(99, proc))
            thermal = Path(directory) / 'thermal'
            for index, (kind, value) in enumerate((('cpu-0-0-usr', '67100'), ('battery', '290'), ('broken', 'x'), ('gpu', '-1'))):
                (thermal / ('thermal_zone%d' % index)).mkdir(parents=True)
                (thermal / ('thermal_zone%d' % index) / 'type').write_text(kind + '\n')
                (thermal / ('thermal_zone%d' % index) / 'temp').write_text(value + '\n')
            self.assertEqual(scheduler.cpu_temperatures(thermal), [['cpu-0-0-usr', 671], ['battery', 290]])
            self.assertIsNone(scheduler.cpu_temperatures(Path(directory) / 'absent'))          # hidden from an app
        self.assertIn("result['largest_detail'] = process_detail(result['largest'], proc_root)",
                      (ROOT / 'android/guest/character_zoning_scheduler.py').read_text())


class KeptZoneData(unittest.TestCase):
    def test_the_sanity_bound_is_far_above_what_every_zone_writes_and_a_refusal_says_the_size(self):
        # Thor exports 2026-11-24 to 2026-12-20: 0.8 GB after a rebuild, 1.9 GB about ten sessions later,
        # refused at 2 GiB and rebuilt (61 to 68 s) on 12-07, 12-15, 12-19 and 12-20.
        self.assertGreaterEqual(cache.PRIVATE_BYTES_LIMIT, 8 * 1024**3)
        self.assertGreaterEqual(cache.PRIVATE_ENTRY_LIMIT, 65536)
        source = (ROOT / 'android/guest/character_server_data_cache.py').read_text()
        self.assertEqual(source.count('self.summary.update(private_entries_at_refusal=examined, private_bytes_at_refusal=total)'), 2)
        server = (ROOT / 'android/guest/local_character_server.py').read_text()
        self.assertIn("self.ctx.event('zone_tree_prepared', format=1", server)
        self.assertNotIn("kind=", server[server.index("self.ctx.event('zone_tree_prepared'"):][:600])


if __name__ == '__main__':
    unittest.main()
