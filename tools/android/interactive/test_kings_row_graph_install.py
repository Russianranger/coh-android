#!/usr/bin/env python3
"""King's Row's graph installer, run for real on a small tree (14.0.13).

14.0.12 shipped an installer that raised UnboundLocalError at its first line of work, in King's
Row's own tree and in the shared zone tree alike. Every test that touched it replaced it with a
mock or read its source text, so all of them passed. These tests call the packaged function with a
real manifest, lock, archive and tree: nothing in kings_row_beacon_package is replaced.
"""
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'android/guest'))
import atlas_beacon_package as atlas  # noqa: E402
import kings_row_beacon_package as kings  # noqa: E402

ERRORS = (ValueError, atlas.world.client.base.DiagnosticError)
CRC = 0x1234abcd
OTHER_ZONE = 'data/object_library/buildings/style/deco/deco2/deco2.geo'
MISSION = 'data/object_library/missions/office/office.geo'


class Context:
    def __init__(self, stop_after=None):
        self.checks, self.stop_after = 0, stop_after

    def check(self):
        self.checks += 1
        if self.stop_after is not None and self.checks > self.stop_after:
            raise atlas.world.client.base.Cancelled('stop')

    def cancelled(self):
        return False


def pin(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


class KingsRowGraphInstall(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='coh-kings-graph-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.assets = self.root / 'assets'; self.assets.mkdir()
        self.inputs = {'data/' + kings.MAP: b'Def grp_kings\n'}
        for number in range(120):
            self.inputs['data/object_library/kings/part%03d/part%03d.geo' % (number, number)] = b'geo %d' % number
        self.inputs['data/tricks/kings.txt'] = b'Trick\n'
        graph = b'beacon graph of the fixture ' * 4
        date = struct.pack('<iII', 9, 1700000000, CRC)
        native = {'native_full_graph_readback_verified': True, 'fresh_ordinary_world_crc_verified': True,
                  'native_collision_load_verified': True, 'missing_groups': 0, 'missing_root_models': 0,
                  'native_pathfinder_successes': 32, 'date_version': 9, 'connected_beacons': 2000,
                  'combat_beacons': 3000, 'ground_connections': 5000, 'grid_blocks': 9,
                  'full_world_crc': '0x%08x' % CRC}
        pins = {name: pin(raw) for name, raw in self.inputs.items()}
        digest = hashlib.sha256(kings.canonical(pins)).hexdigest()
        manifest = {'format': 1, 'role': 'authentic_native_kings_row_beacon_graph', 'map': kings.MAP, 'map_id': 5,
                    'source_commit': atlas.SOURCE_COMMIT, 'data_commit': atlas.DATA_COMMIT,
                    'runtime_graph_readback': True, 'physical_zoning_verified': False,
                    'input_files': pins, 'input_files_sha256': digest,
                    'files': {kings.GRAPH: pin(graph), kings.DATE: pin(date)}, 'native': native,
                    'input_profiles': {name: {'native': native, 'input_files_sha256': digest} for name in kings.PROFILES}}
        raw = json.dumps(manifest, sort_keys=True).encode()
        (self.assets / kings.MANIFEST).write_bytes(raw)
        with zipfile.ZipFile(self.assets / kings.ARCHIVE, 'w') as archive:
            archive.writestr(kings.GRAPH, graph); archive.writestr(kings.DATE, date); archive.writestr(kings.MANIFEST, raw)
        (self.assets / kings.LOCK).write_text(json.dumps({'format': 1, 'map_id': 5, 'manifest': pin(raw),
            'archive': pin((self.assets / kings.ARCHIVE).read_bytes())}))
        self.graph = graph

    def tree(self, name, extra=()):
        runtime = self.root / name
        for leaf, raw in {**self.inputs, **{leaf: b'another zone' for leaf in extra}}.items():
            path = runtime / leaf
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw); path.chmod(0o444)
        (runtime / 'data/server/maps/city_zones/city_01_02').mkdir(parents=True)
        return runtime

    def install(self, runtime, *, shared=False, context=None, **more):
        return kings.install(self.assets / kings.ARCHIVE, self.assets / kings.MANIFEST, runtime,
                             context=context or Context(), imported_inputs_readonly=True, lock_path=self.assets / kings.LOCK,
                             allowed_extra_any=(OTHER_ZONE, MISSION) if shared else (), **more)

    def test_its_own_tree_cold_then_from_its_receipt(self):
        runtime = self.tree('own')
        first = self.install(runtime)
        self.assertEqual((first['status'], first['verified'], first['map_id'], first['installed_files'],
                          first['input_files_checked']), ('installed_verified_graph', True, 5, 2, len(self.inputs)))
        self.assertEqual(first['input_payload_bytes_hashed'], sum(len(raw) for raw in self.inputs.values()))
        self.assertEqual((runtime / kings.GRAPH).read_bytes(), self.graph)
        again = self.install(runtime)
        self.assertEqual((again['status'], again['input_payload_bytes_hashed']), ('reused_verified_graph', 0))

    def test_its_own_tree_stays_strict_about_any_other_leaf(self):
        runtime = self.tree('own', extra=(OTHER_ZONE,))
        with self.assertRaisesRegex(ERRORS, 'no qualified native profile'):
            self.install(runtime)

    def test_the_shared_zone_tree_cold_then_from_its_receipt(self):
        for extras in ((OTHER_ZONE,), (OTHER_ZONE, MISSION), ()):
            with self.subTest(extras=extras):
                runtime = self.tree('shared%d' % len(extras), extra=extras)
                first = self.install(runtime, shared=True)
                self.assertEqual((first['status'], first['verified'], first['input_files_checked']),
                                 ('installed_verified_graph', True, len(self.inputs)))
                self.assertEqual(self.install(runtime, shared=True)['status'], 'reused_verified_graph')

    def test_a_changed_input_is_found_cold_and_after_a_receipt(self):
        name = 'data/object_library/kings/part007/part007.geo'
        runtime = self.tree('cold')
        (runtime / name).chmod(0o644); (runtime / name).write_bytes(b'geo X'); (runtime / name).chmod(0o444)
        with self.assertRaisesRegex(ERRORS, 'Kings collision input differs: ' + name):
            self.install(runtime, shared=True)
        self.assertFalse((runtime / kings.GRAPH).exists())
        runtime = self.tree('warm')
        self.install(runtime, shared=True)
        (runtime / name).chmod(0o644); (runtime / name).write_bytes(b'geo Y'); (runtime / name).chmod(0o444)
        with self.assertRaisesRegex(ERRORS, 'Kings collision input differs'):     # the receipt no longer holds
            self.install(runtime, shared=True)

    def test_unknown_geometry_and_a_missing_input_are_refused_in_the_shared_tree(self):
        runtime = self.tree('unknown', extra=('data/object_library/stranger/stranger.geo',))
        with self.assertRaisesRegex(ERRORS, 'no qualified native profile'):
            self.install(runtime, shared=True)
        runtime = self.tree('missing', extra=(OTHER_ZONE,))
        (runtime / 'data/tricks/kings.txt').unlink()
        with self.assertRaisesRegex(ERRORS, 'no qualified native profile'):
            self.install(runtime, shared=True)

    def test_a_missing_manifest_or_a_wrong_lock_is_an_ordinary_refusal(self):
        runtime = self.tree('own')
        (self.assets / kings.MANIFEST).rename(self.assets / 'gone.json')
        with self.assertRaises((*ERRORS, OSError)):
            self.install(runtime)
        (self.assets / 'gone.json').rename(self.assets / kings.MANIFEST)
        (self.assets / kings.LOCK).write_text(json.dumps({'format': 1, 'map_id': 5, 'manifest': pin(b'other'), 'archive': pin(b'x')}))
        with self.assertRaisesRegex(ERRORS, 'Kings manifest differs'):
            self.install(runtime)

    def test_an_interrupted_check_leaves_nothing_half_done_and_the_next_one_completes(self):
        runtime = self.tree('interrupted', extra=(OTHER_ZONE,))
        with self.assertRaises(atlas.world.client.base.Cancelled):
            self.install(runtime, shared=True, context=Context(stop_after=200))
        self.assertFalse((runtime / kings.MARKER).exists())
        self.assertEqual(self.install(runtime, shared=True)['status'], 'installed_verified_graph')


class KingsRowGraphThroughTheSession(KingsRowGraphInstall):
    """The same real installer, called the way a session calls it (nothing of the installer mocked)."""

    def server(self):
        import local_character_server as character
        from types import SimpleNamespace
        value = character.LocalCharacterServer.__new__(character.LocalCharacterServer)
        value.kings_row_beacon_lock = json.loads((self.assets / kings.LOCK).read_text())
        value.zone_asset_document = {}
        value.owner = SimpleNamespace(args=SimpleNamespace(assets=self.assets), root=self.root)
        value.ctx = Context(); value.ctx.report = {}
        return value

    def test_the_shared_tree_route_installs_and_reuses_with_the_real_zone_and_mission_lists(self):
        import mission_index
        import zone_index
        runtime = self.tree('zones', extra=(zone_index.COLLISION_FILES[0], mission_index.COLLISION_FILES[0]))
        value = self.server()
        value.zone_tree_prepared = {'runtime': runtime, 'preparation': {}}
        first = value.install_zone_beacon_graph(5, runtime)
        self.assertEqual((first['status'], first['verified'], first['map_id'], first['tree']),
                         ('installed_verified_graph', True, 5, 'zones'))
        self.assertIs(value.install_zone_beacon_graph(5, runtime), first)          # once per session
        del value.zone_tree_prepared['preparation']['beacon_graph']                # the next session
        self.assertEqual(value.install_zone_beacon_graph(5, runtime)['status'], 'reused_verified_graph')

    def test_a_refusal_or_any_unexpected_error_is_a_result_and_a_cancel_still_passes(self):
        runtime = self.tree('zones', extra=('data/object_library/stranger/stranger.geo',))
        value = self.server()
        value.zone_tree_prepared = {'runtime': runtime, 'preparation': {}}
        result = value.install_zone_beacon_graph(5, runtime)
        self.assertEqual((result['verified'], result['status']), (False, 'not_installed'))
        self.assertIn('no qualified native profile', result['error'])
        from unittest import mock
        value.zone_tree_prepared = {'runtime': runtime, 'preparation': {}}
        with mock.patch.object(kings, 'install', side_effect=UnboundLocalError('as in 14.0.12')):
            result = value.install_zone_beacon_graph(5, runtime)
        self.assertEqual((result['verified'], result['error_type']), (False, 'UnboundLocalError'))
        value.zone_tree_prepared = {'runtime': self.tree('zones2'), 'preparation': {}}
        with self.assertRaises(atlas.world.client.base.Cancelled):
            value.install_zone_beacon_graph(5, value.zone_tree_prepared['runtime'], context=Context(stop_after=50))
        self.assertNotIn('5', value.zone_tree_prepared['preparation'].get('beacon_graph', {}))

    def test_the_route_decision_itself_with_the_real_installer_under_it(self):
        # _route_kings_row -> install_zone_beacon_graph -> install_kings_graph_on_zone_tree -> kings.install
        import character_zoning as zoning
        import zone_index
        from types import SimpleNamespace
        from unittest import mock
        def make(runtime):
            value = zoning.LocalCharacterZoningServer.__new__(zoning.LocalCharacterZoningServer)
            value.kings_row_beacon_lock = json.loads((self.assets / kings.LOCK).read_text())
            value.zone_asset_document = {}
            value.owner = SimpleNamespace(args=SimpleNamespace(assets=self.assets, session_id='s'), root=self.root)
            value.ctx = Context(); value.ctx.report = {}; value.ctx.event = lambda *a, **k: None
            value.stock, value.maps, value.stock_starts = {}, {}, {}
            value.stock_travel_active = lambda: True
            value.zone_tree_prepared = {'runtime': runtime, 'preparation': {}}
            value.prepare_zone_runtime = lambda: value.zone_tree_prepared
            return value
        with mock.patch.dict(zoning.MAPS[5]):
            value = make(self.tree('zones', extra=(zone_index.COLLISION_FILES[0],)))
            self.assertEqual(value._route_kings_row(), 'zones')
            row = value.stock['kings_row_tree']
            self.assertEqual((row['route'], row['graph']['status'], row['graph']['input_files_checked']),
                             ('zones', 'installed_verified_graph', len(self.inputs)))
            self.assertIs(zoning.MAPS[5]['shared_zone_tree'], True)
        with mock.patch.dict(zoning.MAPS[5]):
            value = make(self.tree('odd', extra=('data/object_library/stranger/stranger.geo',)))
            self.assertEqual(value._route_kings_row(), 'kings_row')
            self.assertEqual((value.stock['kings_row_tree']['reason'], zoning.MAPS[5]['port']), ('graph_not_verified', 7003))


if __name__ == '__main__':
    unittest.main()
