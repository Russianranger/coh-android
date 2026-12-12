#!/usr/bin/env python3
"""The guest side of mission map navigation: bucket naming, manifest checks, install, and the zoning hook.

Thor 0.13.95 (20261201-005827): "Beacon file not loaded for map: MAPS/MISSIONS/UNIQUE/
I21_UNIQUE_MAPS/MERCY_ISLAND/OPERATIVE_KUZMIN/HIDDEN_LONGBOW_BASE.TXT".
"""
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'android/guest'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mission_beacon_package as package

THOR = 'maps/missions/unique/i21_unique_maps/mercy_island/operative_kuzmin/hidden_longbow_base.txt'
OFFICE = 'maps/missions/office/office_30/office_30_layout_02_01.txt'
DATE = struct.pack('<iII', 9, 0, 0x12345678)
NATIVE = {'full_world_crc': '0x12345678', 'combat_beacons': 412, 'connected_beacons': 400, 'ground_connections': 900,
          'raised_connections': 3, 'grid_blocks': 4, 'native_pathfinder_successes': 17, 'date_version': 9,
          'date_latest_data_time': 0, 'fresh_ordinary_world_crc_verified': True,
          'native_full_graph_readback_verified': True, 'missing_groups': 0, 'missing_root_models': 0,
          'native_collision_load_verified': True}


def pin(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def record(name, graph=b'native mission graph fixture', map_text=b'map text', extra_inputs=None):
    own = package.names(name)
    return {'files': {own['graph']: pin(graph), own['date']: pin(DATE)},
            'inputs': {'data/' + name: pin(map_text), **(extra_inputs or {})}, 'native': dict(NATIVE)}


def manifest(index, maps):
    return {'format': 1, 'role': package.ROLE, 'bucket': index, 'buckets': package.BUCKETS,
            'source_commit': package.SOURCE_COMMIT, 'data_commit': package.DATA_COMMIT,
            'collision': {'zone_files_sha256': package.zone_index.COLLISION_FILES_SHA256,
                          'mission_files_sha256': package.mission_index.COLLISION_FILES_SHA256},
            'shared_input_files_sha256': 'b' * 64, 'maps': maps}


class Names(unittest.TestCase):
    def test_a_maps_graph_is_the_file_the_mapserver_looks_for(self):
        # beaconGetBeaconFileName: "<before maps>server/<maps...>.v<version>.bcn".
        source = (ROOT / 'upstream/ouroboros/MapServer/src/beacon/beaconFile.c').read_text(errors='replace')
        self.assertIn('sprintf(outName, "%sserver/%s.v%d.bcn", preMaps, maps, version);', source)
        self.assertEqual(package.names(OFFICE)['graph'], 'data/server/' + OFFICE + '.v8.bcn')
        self.assertEqual(package.names(OFFICE)['date'], 'data/server/' + OFFICE + '.v8.bcn.date')
        self.assertEqual(package.map_name('MAPS\\MISSIONS\\Office\\Office_30\\Office_30_Layout_02_01.TXT'), OFFICE)
        for bad in ('maps/city_zones/city_01_01/city_01_01.txt', 'maps/missions/a.txt', 'maps/missions/x/../y/b.txt',
                    'Base(supergroupid=1,userid=0)', None, 7, 'maps/missions/a/' + 'b' * 200 + '.txt'):
            self.assertIsNone(package.map_name(bad))
            with self.assertRaises(ValueError): package.names(bad)

    def test_the_rule_is_the_zoning_modules_and_the_host_tools(self):
        import mission_maps
        self.assertEqual(package.MAP_NAME.pattern, mission_maps.MAP_NAME.pattern)
        self.assertEqual(package.MAX_NAME, mission_maps.MAX_NAME)
        zoning = (ROOT / 'android/guest/character_zoning.py').read_text()
        self.assertIn("MISSION_MAP_NAME = re.compile(r'" + package.MAP_NAME.pattern + "')", zoning)
        import generate_mission_beacons as host
        for name in (OFFICE, THOR):
            self.assertEqual(host.names(name), package.names(name))

    def test_the_module_needs_only_what_every_guest_has(self):
        # CI probe 46564264423: "No module named 'atlas_beacon_package'" (CI's guest has no Atlas graph installer).
        import ast
        guest = ROOT / 'android/guest'
        tree = ast.parse((guest / 'mission_beacon_package.py').read_text())
        local = set()
        for node in ast.walk(tree):
            names = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                     else [node.module] if isinstance(node, ast.ImportFrom) else [])
            local.update(name for name in names if name and (guest / (name + '.py')).is_file())
        self.assertEqual(local, {'mission_index', 'zone_index', 'atlas_world_assets'})
        server = (guest / 'local_character_server.py').read_text()
        self.assertIn('\nimport atlas_world_assets as world\n', server)      # imported by every session
        sys.path.insert(0, str(ROOT / 'armport/app'))
        import stage_app_assets
        staged = set(stage_app_assets.GUEST_DEPENDENCIES) | set(stage_app_assets.ZONING_HELPERS)
        self.assertLessEqual({'mission_beacon_package.py', 'mission_index.py', 'zone_index.py'}, staged)

    def test_every_map_has_one_bucket_and_the_buckets_are_all_used(self):
        import mission_maps
        names = sorted(mission_maps.maps())
        counts = [0] * package.BUCKETS
        for name in names:
            index = package.bucket(name)
            self.assertEqual(index, int(hashlib.sha256(name.encode()).hexdigest()[:8], 16) % 32)
            counts[index] += 1
        self.assertEqual(sum(counts), 2536)
        self.assertGreater(min(counts), 40); self.assertLess(max(counts), 130)
        self.assertEqual(package.bucket_names(7), {'archive': 'mission-beacons-07.zip',
                                                   'manifest': 'mission-beacons-07-manifest.json'})
        self.assertEqual(package.pack_member(31, 'archive'), 'runtime/mission-beacons-31.zip')
        for bad in (-1, 32, '3', None):
            with self.assertRaises(ValueError): package.bucket_names(bad)


class Manifest(unittest.TestCase):
    def test_a_complete_manifest_is_accepted(self):
        index = package.bucket(OFFICE)
        value = manifest(index, {OFFICE: record(OFFICE)})
        self.assertIs(package.check_manifest(value, index), value)

    def test_refused_manifests(self):
        index = package.bucket(OFFICE)
        def change(edit):
            value = manifest(index, {OFFICE: record(OFFICE)}); edit(value); return value
        other = next(name for name in (THOR, 'maps/missions/office/office_30/office_30_layout_01_01.txt',
                                       'maps/missions/caves/caves_15/caves_15_layout_01.txt')
                     if package.bucket(name) != index)
        cases = {
            'another bucket': lambda v: v.update(bucket=(index + 1) % 32),
            'another role': lambda v: v.update(role='authentic_native_zone_beacon_graph'),
            'another source': lambda v: v.update(source_commit='0' * 40),
            'another data': lambda v: v.update(data_commit='0' * 40),
            'other zone leaves': lambda v: v['collision'].update(zone_files_sha256='0' * 64),
            'other mission leaves': lambda v: v['collision'].update(mission_files_sha256='0' * 64),
            'no maps': lambda v: v.update(maps={}),
            'a map of another bucket': lambda v: v['maps'].update({other: record(other)}),
            'no beacons': lambda v: v['maps'][OFFICE]['native'].update(combat_beacons=0),
            'no fresh crc': lambda v: v['maps'][OFFICE]['native'].update(fresh_ordinary_world_crc_verified=False),
            'a missing group': lambda v: v['maps'][OFFICE]['native'].update(missing_groups=1),
            'a missing wall': lambda v: v['maps'][OFFICE]['native'].update(noncollision_missing_groups=['object_library/walls/a']),
            'no map file pin': lambda v: v['maps'][OFFICE].update(inputs={'data/maps/missions/office/x.txt': pin(b'x')}),
            'an input outside maps': lambda v: v['maps'][OFFICE]['inputs'].update({'data/server/db/x.txt': pin(b'x')}),
            'another graph name': lambda v: v['maps'][OFFICE].update(files={'data/server/x.bcn': pin(b'g' * 32),
                                                                         package.names(OFFICE)['date']: pin(DATE)}),
            'a date of another size': lambda v: v['maps'][OFFICE]['files'].update({package.names(OFFICE)['date']: pin(b'1234')}),
        }
        for label, edit in cases.items():
            with self.subTest(label), self.assertRaises(ValueError):
                package.check_manifest(change(edit), index)
        # An encounter spawn placeholder is the one missing group a graph may name.
        package.check_manifest(change(lambda v: v['maps'][OFFICE]['native'].update(
            noncollision_missing_groups=['Omni/EncounterSpawns/Universal/EG_A'])), index)


@unittest.skipIf(os.name == 'nt', 'The guest installer uses Android-side (POSIX) helpers')
class Install(unittest.TestCase):
    class Context:
        def check(self):
            pass

    def setUp(self):
        package._MANIFESTS.clear()
        self.temporary = tempfile.TemporaryDirectory(); self.addCleanup(self.temporary.cleanup)
        base = Path(self.temporary.name)
        self.runtime, self.assets, self.objects = base / 'runtime', base / 'assets', base / 'objects'
        (self.runtime / 'data/server/db').mkdir(parents=True); self.assets.mkdir(); self.objects.mkdir()
        self.graph = b'native mission graph fixture ' * 40
        self.write('data/maps/Missions/Office/Office_30/Office_30_Layout_02_01.txt', b'map text')
        self.index = package.bucket(OFFICE)
        self.publish({OFFICE: record(OFFICE, self.graph)}, {OFFICE: self.graph})

    def write(self, name, raw):
        path = self.runtime / name; path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists(): path.chmod(0o644)
        path.write_bytes(raw); path.chmod(0o444)

    def publish(self, maps, graphs, descriptor=True):
        """One bucket as the pack holds it: objects named by SHA-256 and the APK's descriptor."""
        raw = json.dumps(manifest(self.index, maps), sort_keys=True, separators=(',', ':')).encode()
        archive = Path(self.temporary.name) / 'bucket.zip'
        archive.unlink(missing_ok=True)
        with zipfile.ZipFile(archive, 'x', zipfile.ZIP_DEFLATED) as packed:
            for name, graph in graphs.items():
                own = package.names(name)
                packed.writestr(own['graph'], graph); packed.writestr(own['date'], DATE)
        packed_raw = archive.read_bytes()
        for value in (raw, packed_raw):
            (self.objects / hashlib.sha256(value).hexdigest()).write_bytes(value)
        self.pins = {'archive': pin(packed_raw), 'manifest': pin(raw)}
        if descriptor:
            files = {package.pack_member(self.index, key): value for key, value in self.pins.items()}
            files['runtime/zone-beacons-71.zip'] = pin(b'zone')
            (self.assets / package.NAVIGATION_DESCRIPTOR).write_text(json.dumps(
                {'format': 1, 'id': 'coh-navigation-maps', 'version': '1.1.0', 'files': files, 'volumes': {}}))

    def install(self, name=OFFICE):
        found = package.source(self.assets, self.objects, name)
        self.assertEqual(found['status'], 'found', found)
        return package.install(found, self.runtime, name, context=self.Context())

    def test_the_graph_is_written_where_the_mapserver_looks_and_reused_the_next_time(self):
        result = self.install()
        own = package.names(OFFICE)
        self.assertEqual((result['status'], result['verified'], result['installed_files'], result['map_files_checked'],
                          result['combat_beacons'], result['full_world_crc'], result['version'], result['bucket']),
                         ('installed_verified_graph', True, 2, 1, 412, '0x12345678', '1.1.0', self.index))
        self.assertEqual((self.runtime / own['graph']).read_bytes(), self.graph)
        self.assertEqual((self.runtime / own['date']).read_bytes(), DATE)
        # The tree's own spelling of the map's folders is not doubled in another letter case.
        self.assertEqual(sorted(p.name for p in (self.runtime / 'data').iterdir()), ['maps', 'server'])
        again = self.install()
        self.assertEqual((again['status'], again['installed_files']), ('reused_verified_graph', 0))

    def test_a_map_file_that_is_a_link_to_the_game_data_is_read_through_the_link(self):
        # A server tree's immutable inputs are links to the imported data (character_server_data_cache).
        source = Path(self.temporary.name) / 'game-import/Office_30_Layout_02_01.txt'
        source.parent.mkdir(); source.write_bytes(b'map text'); source.chmod(0o444)
        path = self.runtime / 'data/maps/Missions/Office/Office_30/Office_30_Layout_02_01.txt'
        path.chmod(0o644); path.unlink(); path.symlink_to(source)
        self.assertEqual(self.install()['status'], 'installed_verified_graph')
        target = self.runtime / package.names(OFFICE)['graph']
        self.assertFalse(target.is_symlink())
        # The graph itself is never written through a link.
        target.chmod(0o600); target.unlink(); target.symlink_to(source)
        with self.assertRaisesRegex(ValueError, 'Linked mission graph target'): self.install()
        self.assertEqual(source.read_bytes(), b'map text')

    def test_a_graph_file_that_differs_is_replaced(self):
        self.install()
        target = self.runtime / package.names(OFFICE)['graph']
        target.chmod(0o600); target.write_bytes(b'x' * len(self.graph))
        result = self.install()
        self.assertEqual((result['status'], result['installed_files']), ('installed_verified_graph', 1))
        self.assertEqual(target.read_bytes(), self.graph)

    def test_another_map_file_in_the_tree_means_no_graph(self):
        self.write('data/maps/Missions/Office/Office_30/Office_30_Layout_02_01.txt', b'map text of another build')
        with self.assertRaisesRegex(ValueError, 'map file differs'):
            self.install()
        self.assertFalse((self.runtime / package.names(OFFICE)['graph']).exists())

    def test_a_layer_that_differs_or_is_absent_means_no_graph(self):
        layer = 'data/maps/missions/office/office_30/office_30_layout_02_01_layer_geometry.txt'
        self.publish({OFFICE: record(OFFICE, self.graph, extra_inputs={layer: pin(b'layer')})}, {OFFICE: self.graph})
        with self.assertRaises(OSError): self.install()
        self.write('data/maps/Missions/Office/Office_30/Office_30_Layout_02_01_layer_Geometry.txt', b'another layer')
        with self.assertRaisesRegex(ValueError, 'map file differs'): self.install()
        self.write('data/maps/Missions/Office/Office_30/Office_30_Layout_02_01_layer_Geometry.txt', b'layer')
        self.assertEqual(self.install()['map_files_checked'], 2)

    def test_a_tampered_archive_or_manifest_is_refused(self):
        archive = self.objects / self.pins['archive']['sha256']
        raw = bytearray(archive.read_bytes())
        with zipfile.ZipFile(archive) as packed:
            offset = packed.getinfo(package.names(OFFICE)['graph']).header_offset
        tampered = Path(self.temporary.name) / 'tampered.zip'
        with zipfile.ZipFile(tampered, 'x', zipfile.ZIP_DEFLATED) as packed:
            packed.writestr(package.names(OFFICE)['graph'], b'y' * len(self.graph))
            packed.writestr(package.names(OFFICE)['date'], DATE)
        archive.write_bytes(tampered.read_bytes() + b'\0' * (len(raw) - tampered.stat().st_size)
                            if tampered.stat().st_size <= len(raw) else tampered.read_bytes()[:len(raw)])
        with self.assertRaises((ValueError, zipfile.BadZipFile, KeyError)): self.install()
        self.assertFalse((self.runtime / package.names(OFFICE)['graph']).exists())
        package._MANIFESTS.clear()
        manifest_object = self.objects / self.pins['manifest']['sha256']
        manifest_object.write_bytes(manifest_object.read_bytes().replace(b'"combat_beacons":412', b'"combat_beacons":413'))
        with self.assertRaisesRegex(ValueError, 'differs from the APK'):
            package.install(package.source(self.assets, self.objects, OFFICE), self.runtime, OFFICE, context=self.Context())

    def test_a_date_file_of_another_world_is_refused(self):
        maps = {OFFICE: record(OFFICE, self.graph)}
        maps[OFFICE]['native']['full_world_crc'] = '0x00000001'
        self.publish(maps, {OFFICE: self.graph})
        with self.assertRaisesRegex(ValueError, 'date CRC'): self.install()

    def test_why_a_map_has_no_graph(self):
        self.assertEqual(package.source(self.assets, None, OFFICE), {'status': 'no_pack'})
        other = next(name for name in ('maps/missions/office/office_30/office_30_layout_%02d_01.txt' % i for i in range(1, 9))
                     if package.bucket(name) == self.index and name != OFFICE) if any(
            package.bucket('maps/missions/office/office_30/office_30_layout_%02d_01.txt' % i) == self.index and i != 2
            for i in range(1, 9)) else None
        if other:
            found = package.source(self.assets, self.objects, other)
            self.assertEqual(package.install(found, self.runtime, other, context=self.Context())['status'],
                             'no_graph_for_this_map')
        elsewhere = next(name for name in (THOR, 'maps/missions/caves/caves_15/caves_15_layout_01.txt')
                         if package.bucket(name) != self.index)
        # The pack holds mission graphs, but no bucket for this map: no graph for it (0.13.97; before, this
        # read 'no_mission_graphs_in_pack', which a full pack never gives).
        self.assertEqual(package.source(self.assets, self.objects, elsewhere),
                         {'status': 'no_graph_for_this_map', 'version': '1.1.0'})
        (self.objects / self.pins['archive']['sha256']).unlink()
        self.assertEqual(package.source(self.assets, self.objects, OFFICE),
                         {'status': 'part_not_imported', 'version': '1.1.0', 'bucket': self.index})
        (self.assets / package.NAVIGATION_DESCRIPTOR).unlink()
        self.assertEqual(package.source(self.assets, self.objects, OFFICE), {'status': 'no_pack'})


@unittest.skipIf(os.name == 'nt', 'The guest installer uses Android-side (POSIX) helpers')
class ZoningHook(unittest.TestCase):
    """character_zoning installs a mission's graph before its server loads the map and reports the result."""

    def setUp(self):
        import test_stock_travel as travel
        self.travel = travel; self.zoning = travel.zoning
        fixture = Install('test_why_a_map_has_no_graph'); fixture.setUp(); self.addCleanup(fixture.doCleanups)
        self.fixture = fixture
        helper = travel.MissionMapTests('test_a_mission_map_name_is_a_file_under_maps_missions')
        self.value = helper.mission_instance(); self.addCleanup(helper.doCleanups)
        self.addCleanup(lambda: [self.zoning.MAPS.pop(key) for key in list(self.zoning.MAPS) if self.zoning.mission_map(key)])
        self.value.owner = Mock(); self.value.owner.args.assets = fixture.assets
        self.value.ctx = Install.Context()
        self.value.missions['navigation'] = {}
        self.zoning.register_mission(915, OFFICE)
        self.value.missions['starts'].append({'map_id': 915, 'cookie': 2, 'map_name': OFFICE})

    def run_install(self, objects):
        environment = {} if objects is None else {'COH_NAVIGATION_MAPS': '/opt/coh-navigation'}
        import mission_beacon_package
        with patch.dict('os.environ', environment, clear=False), \
                patch.object(mission_beacon_package, 'NAVIGATION_ROOT', '/opt/coh-navigation'):
            if objects is None:
                os.environ.pop('COH_NAVIGATION_MAPS', None)
                return self.value.install_mission_beacon_graph(915, self.fixture.runtime)
            real = mission_beacon_package.source
            with patch.object(mission_beacon_package, 'source', lambda assets, navigation, name: real(assets, objects, name)):
                return self.value.install_mission_beacon_graph(915, self.fixture.runtime)

    def test_the_graph_is_installed_and_named_in_the_missions_report_row(self):
        result = self.run_install(self.fixture.objects)
        self.assertEqual(result['status'], 'installed_verified_graph')
        row = self.value.missions['starts'][-1]['navigation']
        self.assertEqual((row['status'], row['verified'], row['combat_beacons'], row['bucket']),
                         ('installed_verified_graph', True, 412, self.fixture.index))
        self.assertNotIn('map', row)
        self.assertEqual(self.value.missions['navigation'], {'installed': 1})
        self.assertTrue((self.fixture.runtime / package.names(OFFICE)['graph']).is_file())

    def test_without_the_pack_or_with_another_map_file_the_mission_still_starts(self):
        self.assertEqual(self.run_install(None)['status'], 'no_pack')
        self.assertEqual(self.value.missions['navigation'], {'no_graph': 1})
        self.value.missions['starts'].append({'map_id': 915, 'cookie': 3, 'map_name': OFFICE})
        self.fixture.write('data/maps/Missions/Office/Office_30/Office_30_Layout_02_01.txt', b'another build')
        result = self.run_install(self.fixture.objects)
        self.assertEqual((result['status'], result['verified']), ('not_installed', False))
        self.assertIn('map file differs', result['error'])
        self.assertTrue(result['error'].startswith('ValueError: '))
        self.assertEqual(self.value.missions['navigation'], {'no_graph': 1, 'not_installed': 1})
        self.assertEqual(self.value.missions['starts'][-1]['navigation']['status'], 'not_installed')

    def test_a_missing_module_is_reported_and_the_mission_still_starts(self):
        import mission_beacon_package
        def absent(*arguments, **keywords): raise ModuleNotFoundError("No module named 'atlas_beacon_package'")
        with patch.object(mission_beacon_package, 'install', absent):
            result = self.run_install(self.fixture.objects)
        self.assertEqual((result['status'], result['verified']), ('not_installed', False))
        self.assertIn("ModuleNotFoundError: No module named 'atlas_beacon_package'", result['error'])
        self.assertEqual(self.value.missions['navigation'], {'not_installed': 1})

    def test_a_zone_and_a_base_are_left_alone(self):
        self.assertIsNone(self.value.install_mission_beacon_graph(7, self.fixture.runtime))
        self.zoning.register_base(916, 12)
        self.assertIsNone(self.value.install_mission_beacon_graph(916, self.fixture.runtime))
        self.assertEqual(self.value.missions['navigation'], {})

    def test_what_the_missions_server_said_about_its_beacons_is_recorded_once(self):
        process = Mock(); process.output = bytearray(b'loading groups..\nloading beacons.. ')
        self.value.maps[915] = {'process': process}
        self.value.note_mission_beacons(915)
        self.assertNotIn('beacons', self.value.missions['starts'][-1])
        process.output += b'Beacon file not loaded for map: MAPS/MISSIONS/OFFICE/OFFICE_30/OFFICE_30_LAYOUT_02_01.TXT\n'
        self.value.note_mission_beacons(915); self.value.note_mission_beacons(915)
        self.assertEqual(self.value.missions['starts'][-1]['beacons'], 'not_loaded')
        self.assertEqual(self.value.missions['navigation'], {'beacons_not_loaded': 1})
        self.value.missions['starts'].append({'map_id': 915, 'cookie': 4, 'map_name': OFFICE})
        process.output = bytearray(b'loading beacons.. done                         (0.21)\n')
        self.value.note_mission_beacons(915)
        self.assertEqual(self.value.missions['starts'][-1]['beacons'], 'loaded')
        self.assertEqual(self.value.missions['navigation'], {'beacons_not_loaded': 1, 'beacons_loaded': 1})

    def test_both_start_paths_install_the_graph_before_the_server_gets_its_map(self):
        source = (ROOT / 'android/guest/character_zoning.py').read_text()
        spawn = source[source.index('        def prepare_destination():'):source.index('        bounded = (self.pending is not None')]
        self.assertEqual(spawn.count('self.install_mission_beacon_graph(map_id, runtime)'), 2)
        assign = source[source.index('    def _assign_spare(self, map_id, cookie):'):source.index("        temporary = spare['assign_path']")]
        self.assertEqual(assign.count('self.install_mission_beacon_graph(map_id, runtime)'), 2)
        self.assertLess(assign.index('self.install_mission_beacon_graph'), len(assign))


if __name__ == '__main__':
    unittest.main()
