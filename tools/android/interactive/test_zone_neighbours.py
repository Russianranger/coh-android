"""14.0.20: navigation graphs are made ready ahead only for the zones a hero is likely to go to.

Thor 14.0.18 (20261222-230011): 42 zones were made ready while the spare waited, 40 in full:
231 s of processor time and 493 s of work, for three zones visited. The zones are now the last
ones this install's heroes entered and the zones one step from where the hero is.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'android/guest'), str(ROOT / 'tools/android/interactive')]
import character_zoning as zoning
import generate_zone_neighbours as generator
import zone_index
import zone_travel

EVERY = set(zone_index.ZONES)


class TheTable(unittest.TestCase):
    @unittest.skipUnless(generator.MAPS.is_dir(), 'the game data is not checked out here')
    def test_the_shipped_table_is_what_the_games_map_files_say(self):
        self.assertEqual(generator.neighbours(generator.links()), zone_travel.NEIGHBOURS)
        self.assertIn(generator.render(zone_travel.NEIGHBOURS), (ROOT / 'android/guest/zone_travel.py').read_text())

    def test_every_entry_is_a_served_zone_other_than_itself_and_listed_once(self):
        for map_id, near in zone_travel.NEIGHBOURS.items():
            with self.subTest(map_id=map_id):
                self.assertIn(map_id, zone_index.ZONES)
                self.assertTrue(near and set(near) <= EVERY - {map_id})
                self.assertEqual(len(near), len(set(near)))

    def test_the_first_zones_from_the_two_starting_zones_are_the_ones_a_hero_goes_to(self):
        name = lambda map_id: zone_index.ZONES[map_id][0]
        self.assertEqual([name(m) for m in zone_travel.NEIGHBOURS[1][:6]],
                         ['steelcanyon', 'kingsrow', 'skywaycity', 'talosisland', 'perezpark', 'independenceport'])
        self.assertEqual([name(m) for m in zone_travel.NEIGHBOURS[71]],
                         ['portoakes', 'capaudiable', 'sharkheadisle', 'nervaarchipelago', 'stmartial', 'grandville'])
        # A line's platform name ("ParagonCityMonorail.SteelCanyonNorth") is the line.
        self.assertIn(6, zone_travel.NEIGHBOURS[5]); self.assertIn(5, zone_travel.NEIGHBOURS[6])


class TheGenerator(unittest.TestCase):
    def test_doors_and_stations_are_read_from_map_layers_and_teleporters_are_not_lines(self):
        with tempfile.TemporaryDirectory() as temporary:
            maps = Path(temporary)
            def layer(world, *properties):
                folder = maps / world; folder.mkdir(exist_ok=True)
                text = ''.join('\tProperty\t"%s"\t"%s"\t0\r\n' % pair for pair in properties)
                (folder / (world + '_layer_%d.txt' % len(list(folder.iterdir())))).write_text('Def grp1\r\n' + text + 'DefEnd\r\n')
            layer('city_01_01', ('GotoMap', 'City_02_01.txt'), ('GotoSpawn', 'LinkFrom_City_01_01'),
                  ('MonorailLine', 'ParagonCityMonorail'), ('MonorailLine', 'HeroTunnelTeleporter'))
            layer('city_01_01', ('GotoMap', 'maps/City_Zones/Hazard_01_01/Hazard_01_01.txt'), ('GotoMap', 'City_01_01.txt'),
                  ('GotoMap', 'Some_Mission.txt'))
            layer('city_01_02', ('MonorailLine', 'paragoncitymonorail'))
            layer('city_02_01', ('MonorailLine', 'ParagonCityMonorail.SteelCanyonNorth'), ('MonorailLine', '2048'))
            layer('city_03_01', ('MonorailLine', 'HeroTunnelTeleporter'))            # a teleporter only: no line
            layer('hazard_01_01')
            found = generator.links(maps)
            self.assertEqual(found[1], ([6, 12], ['paragoncitymonorail']))
            self.assertEqual(found[6], ([], ['paragoncitymonorail']))
            self.assertEqual(found[8], ([], []))
            table = generator.neighbours(found)
            self.assertEqual(table, {1: (6, 5, 12), 5: (1, 6), 6: (1, 5)})          # a door, a line zone, a door
            self.assertEqual(generator.render({1: (6, 5), 5: (1,)}), 'NEIGHBOURS = {\n    1: (6, 5),\n    5: (1,),\n}\n')


class LikelyZones(unittest.TestCase):
    def test_the_last_zones_entered_come_first_then_the_zones_one_step_away(self):
        visits = {71: 100, 5: 300, 72: 200, 999: 400, 1: 500}
        order = zone_travel.likely_zones(1, visits, EVERY)
        self.assertEqual(order[:3], [5, 72, 71])                       # newest first; not the zone itself, not an unknown id
        self.assertEqual(order[3:], [6, 7, 8, 12, 9, 23, 10, 55])      # Atlas Park's first eight that are not listed yet
        self.assertEqual(len(order), 3 + zone_travel.LIKELY_NEIGHBOURS)
        self.assertEqual(zone_travel.likely_zones(1, {}, EVERY), list(zone_travel.NEIGHBOURS[1][:8]))

    def test_only_zones_that_have_a_graph_and_at_most_six_of_the_history(self):
        visits = {map_id: 1000 + map_id for map_id in (3, 4, 6, 7, 8, 9, 10, 11, 12)}
        order = zone_travel.likely_zones(71, visits, EVERY - {12, 72})
        self.assertEqual(order[:6], [11, 10, 9, 8, 7, 6])
        self.assertNotIn(72, order); self.assertNotIn(12, order)
        self.assertEqual(order[6:], [m for m in zone_travel.NEIGHBOURS[71] if m != 72])   # Mercy Island's, without Port Oakes
        self.assertEqual(len(order), 11)
        # A mission map or a base has no neighbours: the history alone.
        self.assertEqual(zone_travel.likely_zones(10001, {5: 1, 1: 2}, EVERY), [1, 5])
        self.assertEqual(zone_travel.likely_zones(None, {}, EVERY), [])

    def test_far_fewer_zones_than_before(self):
        most = max(len(zone_travel.likely_zones(near, {m: m for m in EVERY}, EVERY)) for near in EVERY)
        self.assertLessEqual(most, zone_travel.LIKELY_HISTORY + zone_travel.LIKELY_NEIGHBOURS)
        self.assertLess(most, len(EVERY) // 4)


class VisitHistory(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(); self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.path = self.root / zone_travel.VISITS_FILE

    def test_visits_are_kept_newest_last_write_wins_and_bounded(self):
        self.assertEqual(zone_travel.load_visits(self.root), {})
        self.assertTrue(zone_travel.note_visit(self.root, 71, 100))
        self.assertTrue(zone_travel.note_visit(self.root, 1, 200))
        self.assertTrue(zone_travel.note_visit(self.root, 71, 300))
        self.assertEqual(zone_travel.load_visits(self.root), {1: 200, 71: 300})
        self.assertEqual(json.loads(self.path.read_text()), {'format': 1, 'visits': {'1': 200, '71': 300}})
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), [zone_travel.VISITS_FILE])
        for map_id in range(1000, 1100):
            zone_travel.note_visit(self.root, map_id, map_id)
        kept = zone_travel.load_visits(self.root)
        self.assertEqual(len(kept), zone_travel.VISITS_KEPT)
        self.assertEqual(min(kept), 1100 - zone_travel.VISITS_KEPT)

    def test_an_unusable_file_is_no_history_and_is_replaced_by_the_next_visit(self):
        for content in (b'', b'not json', b'[]', b'{"format": 2, "visits": {}}', b'{"format": 1, "visits": {"x": 1}}',
                        b'{"format": 1, "visits": {"5": "then"}}', b'{"format": 1, "visits": {"5": -1}}',
                        b'{"format": 1, "visits": ' + json.dumps({str(n): 1 for n in range(1, 200)}).encode() + b'}',
                        b'{"format": 1, "visits": {"5": 1}}' + b' ' * 70000):
            with self.subTest(content=content[:30]):
                self.path.write_bytes(content)
                self.assertEqual(zone_travel.load_visits(self.root), {})
        self.assertTrue(zone_travel.note_visit(self.root, 5, 50))
        self.assertEqual(zone_travel.load_visits(self.root), {5: 50})

    def test_a_link_a_missing_folder_or_a_bad_id_changes_nothing_and_raises_nothing(self):
        elsewhere = self.root / 'elsewhere.json'; elsewhere.write_text('{"format": 1, "visits": {"5": 1}}')
        self.path.symlink_to(elsewhere)
        self.assertEqual(zone_travel.load_visits(self.root), {})
        self.assertTrue(zone_travel.note_visit(self.root, 7, 70))       # the link is replaced by a file of ours
        self.assertFalse(self.path.is_symlink())
        self.assertEqual(json.loads(elsewhere.read_text()), {'format': 1, 'visits': {'5': 1}})
        self.assertFalse(zone_travel.note_visit(self.root / 'absent', 5, 1))
        for bad in (None, '5', 0, -1, 100000, True, 5.0):
            self.assertFalse(zone_travel.note_visit(self.root, bad, 1))
        self.assertEqual(zone_travel.load_visits(self.root), {7: 70})


class TheZoningServer(unittest.TestCase):
    def server(self, root, every):
        value = zoning.LocalCharacterZoningServer.__new__(zoning.LocalCharacterZoningServer)
        value.owner = SimpleNamespace(root=root)
        value.zone_graph_order = Mock(return_value=list(every))
        return value

    def test_the_order_ahead_is_the_likely_zones_and_the_switch_brings_every_zone_back(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            every = [72, 71, 5, 6, 7, 8, 9, 10, 11, 12, 13, 23, 55, 62, 73, 74]
            value = self.server(root, every)
            zone_travel.note_visit(root, 73, 10); zone_travel.note_visit(root, 71, 20)
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop(zone_travel.GRAPHS_AHEAD_ENVIRONMENT, None)
                self.assertEqual(value.graphs_ahead_order(1), [71, 73, 6, 5, 7, 8, 12, 9, 23, 10])
                value.zone_graph_order.assert_called_once_with(1)
            with patch.dict(os.environ, {zone_travel.GRAPHS_AHEAD_ENVIRONMENT: 'all'}):
                self.assertEqual(value.graphs_ahead_order(1), every)

    def test_entering_a_city_zone_is_remembered_and_a_mission_map_is_not(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            value = self.server(root, [])
            for map_id in (71, 10001, 101, None):
                value._note_zone_visit(map_id)
            self.assertEqual(set(zone_travel.load_visits(root)), {71})
            value.owner = SimpleNamespace(root=root / 'absent')
            value._note_zone_visit(5)                                   # nowhere to write: no error
            del value.owner
            value._note_zone_visit(5)                                   # not even an owner: no error
        source = (ROOT / 'android/guest/character_zoning.py').read_text()
        activate = source[source.index('    def _activate(self, map_id):'):source.index('    def start_map(self):')]
        self.assertIn('self._note_zone_visit(map_id)', activate)

    def test_a_hero_in_another_zone_gets_that_zones_neighbours_and_a_failure_still_ends_the_work(self):
        value = zoning.LocalCharacterZoningServer.__new__(zoning.LocalCharacterZoningServer)
        orders = {1: [6, 5], 5: [7, 6, 1]}
        value.graphs_ahead_order = Mock(side_effect=lambda near: list(orders[near]))
        value._graphs_ahead_must_yield = Mock(return_value=False)
        value._graphs_ahead_cost = Mock()
        value.ctx = SimpleNamespace(check=lambda: None)
        value.spare_report, value.pending, value.stock_starts = {}, None, []
        value.zone_tree_prepared = {'runtime': Path('/zones'), 'preparation': {'beacon_graph': {}}}
        value.maps, value.active_map_id = {1: {}}, 1
        value.shared_route_possible = Mock(return_value=False)
        installed = []
        def install(map_id, runtime, context=None, rows=None):
            installed.append(map_id)
            return {'verified': True, 'status': 'reused_verified_graph', 'input_validation': 'unchanged_directory_receipt'}
        value.install_zone_beacon_graph = install
        spare = {'runtime': Path('/zones')}
        for _ in range(4):
            value._check_graph_ahead(spare)
        self.assertEqual(installed, [6, 5])
        self.assertEqual(value.spare_report['graphs_ahead_zones'], {'near': 1, 'zones': [6, 5]})
        value.maps, value.active_map_id = {1: {}, 5: {}}, 5              # the hero took the train
        for _ in range(4):
            value._check_graph_ahead(spare)
        self.assertEqual(installed, [6, 5, 7])                          # 6 was done, 1 runs: only Skyway is new
        self.assertEqual(value.spare_report['graphs_ahead_zones'], {'near': 5, 'zones': [7, 6, 1]})
        self.assertEqual([call.args for call in value.graphs_ahead_order.call_args_list], [(1,), (5,)])
        value.active_map_id = 1
        value.graphs_ahead_order = Mock(side_effect=OSError('gone'))
        for _ in range(3):
            value._check_graph_ahead(spare)
        self.assertEqual(value.graphs_ahead_order.call_count, 1)
        value.active_map_id = 5                                         # a failure ends it for the session, wherever the hero is
        value._check_graph_ahead(spare)
        self.assertEqual(value.graphs_ahead_order.call_count, 1)
        self.assertEqual(value.spare_report['graphs_checked_ahead'][-1]['status'], 'error')


if __name__ == '__main__':
    unittest.main()
