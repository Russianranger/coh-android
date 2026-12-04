#!/usr/bin/env python3
"""Mission map plan, the batch generator's witness and artifact checks, and the generator patch."""
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_mission_beacons as batch
import mission_maps

ROOT = Path(__file__).resolve().parents[3]
OFFICE = 'maps/missions/office/office_30/office_30_layout_02_01.txt'
THOR = 'maps/missions/unique/i21_unique_maps/mercy_island/operative_kuzmin/hidden_longbow_base.txt'


def native_log(name, crc=0xabcd, combat=412, connected=400, ground=900, raised=3, blocks=4, paths=17, extra=b''):
    return (b'COH_ZONE_BEACON_MAP_V1 map=' + name.encode() + b'\r\n'
            b'COH_ZONE_COLLISION_LOAD_V1 missing_groups=0 missing_root_models=0\r\n' + extra
            + b'COH_ZONE_BEACON_FRESH_WORLD_V1 crc=0x%08x\r\n' % crc
            + b'COH_ZONE_BEACON_NATIVE_V1 crc=0x%08x combat=%d connected=%d ground=%d raised=%d blocks=%d paths=%d\r\n'
            % (crc, combat, connected, ground, raised, blocks, paths))


class Plan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.weights = mission_maps.maps()

    def test_maps_are_the_files_no_other_map_imports(self):
        files = mission_maps.inventory()
        imported = {target for _, targets in files.values() for target in targets}
        self.assertEqual((len(files), len(self.weights)), (5105, 2536))
        self.assertIn(THOR, self.weights); self.assertIn(OFFICE, self.weights)
        self.assertFalse(set(self.weights) & imported)
        self.assertFalse([name for name in self.weights if '_layer_' in name.rsplit('/', 1)[1]])
        self.assertTrue(all(mission_maps.MAP_NAME.fullmatch(name) and len(name) <= mission_maps.MAX_NAME
                            for name in self.weights))
        # Every map the random mission sets name is one of them.
        spec = (mission_maps.DATA / 'maps/missions/mission.mapspecs').read_bytes().decode('latin-1').lower()
        named = {line.split()[1].replace('\\', '/') for line in spec.splitlines()
                 if line.split()[:1] == ['map'] and len(line.split()) > 1}
        self.assertGreater(len(named), 1800)
        self.assertLessEqual(named, set(self.weights))

    def test_a_layered_maps_inputs_are_its_file_and_its_layers(self):
        files = mission_maps.inventory()
        name = 'maps/missions/outdoor_missions/v_outdoor_mercy/inst_kalinda/inst_kalinda.txt'
        closure = mission_maps.closure(name, files)
        self.assertIn(name, closure)
        self.assertIn(name[:-4] + '_layer_geometry.txt', closure)
        self.assertEqual(self.weights[name], sum(closure.values()))
        self.assertEqual(mission_maps.closure(OFFICE, files), {OFFICE: files[OFFICE][0]})

    def test_selections_partition_the_maps(self):
        small, large = (mission_maps.select(kind, self.weights) for kind in ('small', 'large'))
        self.assertEqual(sorted(small + large), mission_maps.select('all', self.weights))
        self.assertEqual((len(small), len(large)), (2260, 276))
        pilot = mission_maps.select('pilot', self.weights)
        self.assertIn(THOR, pilot)
        self.assertEqual(sum(1 for name in pilot if name.startswith(mission_maps.PILOT_FOLDER)), 15)
        self.assertEqual(sum(1 for name in pilot if self.weights[name] >= mission_maps.SMALL_BYTES), 3)

    def test_batches_hold_every_selected_map_once_lightest_first(self):
        for kind, count in (('small', 8), ('large', 16), ('pilot', 2)):
            plan = mission_maps.plan(kind, count)
            flat = [name for group in plan['groups'] for name in group]
            self.assertEqual(sorted(flat), mission_maps.select(kind, self.weights))
            self.assertEqual(len(plan['groups']), count)
            for group in plan['groups']:
                self.assertEqual(group, sorted(group, key=lambda n: (self.weights[n], n)))
            if kind != 'pilot':
                loads = [sum(self.weights[n] + 200000 for n in group) for group in plan['groups']]
                self.assertLess(max(loads) - min(loads), 8 * 1024 * 1024)
        with self.assertRaises(ValueError): mission_maps.plan('pilot', 3)
        with self.assertRaises(ValueError): mission_maps.plan('small', 65)
        self.assertEqual(mission_maps.plan('small', 8)['groups'], mission_maps.plan('small', 8)['groups'])


class Witness(unittest.TestCase):
    def test_names_follow_the_map_servers_beacon_file_rule(self):
        self.assertEqual(batch.names(OFFICE), {'map': OFFICE, 'graph': 'data/server/' + OFFICE + '.v8.bcn',
                                               'date': 'data/server/' + OFFICE + '.v8.bcn.date'})
        for bad in ('maps/city_zones/city_01_01/city_01_01.txt', 'maps/missions/a.txt', 'maps/missions/../a/b.txt',
                    'maps/Missions/office/a.txt', 'maps/missions/office/a.bin', 'maps/missions/' + 'a' * 61 + '/' * 1 + 'b' * 140 + '.txt'):
            with self.assertRaises(ValueError): batch.names(bad)

    def test_a_small_mission_graph_is_a_witness_and_a_zone_sized_bound_is_not_asked(self):
        names = batch.names(OFFICE); date = struct.pack('<iII', 9, 5, 0xabcd)
        value = batch.native_evidence(native_log(OFFICE), date, names)
        self.assertEqual((value['combat_beacons'], value['native_pathfinder_successes'], value['full_world_crc']),
                         (412, 17, '0x0000abcd'))
        self.assertEqual(batch.native_evidence(native_log(OFFICE, combat=1, connected=0, ground=0, paths=0), date, names)
                         ['connected_beacons'], 0)
        placeholder = b'COH_ZONE_NONCOLLISION_MISSING_V1 group=Omni/EncounterSpawns/Universal/EG_A\r\n'
        self.assertEqual(batch.native_evidence(native_log(OFFICE, extra=placeholder), date, names)
                         ['noncollision_missing_groups'], ['Omni/EncounterSpawns/Universal/EG_A'])

    def test_refused_witnesses(self):
        names = batch.names(OFFICE); date = struct.pack('<iII', 9, 5, 0xabcd)
        for log, sidecar in ((native_log(THOR), date), (native_log(OFFICE, combat=0, connected=0), date),
                             (native_log(OFFICE, connected=413), date), (native_log(OFFICE, paths=33), date),
                             (native_log(OFFICE, blocks=0), date), (native_log(OFFICE), struct.pack('<iII', 8, 5, 0xabcd)),
                             (native_log(OFFICE), struct.pack('<iII', 9, 5, 0xabce)), (native_log(OFFICE) * 2, date),
                             (native_log(OFFICE).replace(b'missing_groups=0', b'missing_groups=1'), date),
                             (native_log(OFFICE, extra=b'Host zone collision missing group x in y\r\n'), date),
                             (native_log(OFFICE, extra=b'COH_ZONE_NONCOLLISION_MISSING_V1 group=object_library/walls/a\r\n'), date)):
            with self.assertRaises((ValueError, struct.error)): batch.native_evidence(log, sidecar, names)


class Artifact(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(); self.directory = Path(self.temporary.name)
        self.addCleanup(self.temporary.cleanup)

    def write(self, change=None, graph=b'G' * 64):
        names = batch.names(OFFICE); date = struct.pack('<iII', 9, 5, 0xabcd)
        pinned = lambda raw: {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
        row = {'status': 'passed', 'files': {names['graph']: pinned(b'G' * 64), names['date']: pinned(date)},
               'inputs': {'data/' + OFFICE: pinned(b'map')}, 'generation_seconds': 12.5, 'proof_seconds': 5.0,
               'native': batch.native_evidence(native_log(OFFICE), date, names)}
        value = {'format': 1, 'role': batch.ROLE, 'select': 'small', 'batch': 1, 'batches': 8, 'repository_commit': 'a' * 40,
                 'build_input': batch.producer.expected(),
                 'collision': {'zone_files_sha256': batch.zone_index.COLLISION_FILES_SHA256,
                               'mission_files_sha256': batch.mission_index.COLLISION_FILES_SHA256},
                 'shared_input_files_sha256': 'b' * 64, 'cleanup_complete': True,
                 'planned': sorted([OFFICE, THOR, 'maps/missions/office/office_30/office_30_layout_01_01.txt']),
                 'maps': {OFFICE: row}, 'failed': {THOR: {'reason': 'Native zone graph producer failed'}},
                 'not_attempted': ['maps/missions/office/office_30/office_30_layout_01_01.txt']}
        if change: change(value)
        (self.directory / batch.MANIFEST).write_bytes(batch.canonical(value))
        (self.directory / batch.ARCHIVE).unlink(missing_ok=True)
        with zipfile.ZipFile(self.directory / batch.ARCHIVE, 'x', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(names['graph'], graph); archive.writestr(names['date'], date)
        return value

    def test_a_batch_with_passed_failed_and_unstarted_maps_validates(self):
        value = self.write()
        self.assertEqual(batch.validate_batch(self.directory, 'a' * 40), value)
        with self.assertRaises(ValueError): batch.validate_batch(self.directory, 'c' * 40)

    def test_the_jobs_notice_counts_the_batch(self):
        def timed(value): value.update(setup_seconds=379.0, elapsed_seconds=1577.4)
        self.write(timed)
        line = batch.summary(self.directory)
        self.assertEqual((line['planned'], line['passed'], line['failed'], line['not_attempted'], line['beacons'],
                          line['graph_bytes'], line['generation_seconds_median'], line['setup_seconds']),
                         (3, 1, 1, 1, 412, 76, 12.5, 379.0))
        self.assertEqual(line['failed_sample'], {THOR: 'Native zone graph producer failed'})
        workflow = (ROOT / '.github/workflows/armport-zone-beacons.yml').read_text()
        self.assertIn('run: python tools/android/interactive/generate_mission_beacons.py --summary out/mission-beacons', workflow)

    def test_refused_batches(self):
        def other_generator(value): value['build_input'] = dict(value['build_input'], patch_sha256='0' * 64)
        def other_world(value): value['collision']['mission_files_sha256'] = '0' * 64
        def lost_map(value): value['not_attempted'] = []
        def no_beacons(value): value['maps'][OFFICE]['native']['combat_beacons'] = 0
        def no_map_file(value): value['maps'][OFFICE]['inputs'] = {'data/maps/missions/office/x.txt': {'bytes': 1, 'sha256': '0' * 64}}
        def unclean(value): value['cleanup_complete'] = False
        for change in (other_generator, other_world, lost_map, no_beacons, no_map_file, unclean):
            self.write(change)
            with self.assertRaises(ValueError, msg=change.__name__): batch.validate_batch(self.directory)
        self.write(graph=b'H' * 64)
        with self.assertRaises(ValueError): batch.validate_batch(self.directory)


class GeneratorPatch(unittest.TestCase):
    def test_the_host_generator_takes_a_mission_map_and_keeps_a_zones_bounds(self):
        patch = (ROOT / batch.producer.PATCH).read_text()
        for line in ('+    if(n < 24 || n > 200 || (strncmp(map, "maps/city_zones/", 16) && strncmp(map, "maps/missions/", 14))',
                     '+       || strcmp(map + n - 4, ".txt") || strstr(map, "..") || strstr(map, "//")){',
                     '+    return !strncmp(beaconHostZoneMap(), "maps/missions/", 14);',
                     '+    char freshMapName[208];',
                     '+    beaconHostRequire(combatBeaconArray.size > (mission ? 0 : 1000) && combatBeaconArray.size <= 1000000, "native combat beacon count");',
                     '+    beaconHostRequire(mission || (connected > 1000 && ground > 1000), "native graph connections");',
                     '+    beaconHostRequire(mission || paths == 32, "32 native pathfinder routes");'):
            self.assertEqual(patch.count(line + '\n'), 1, line)
        expected = batch.producer.expected()
        self.assertEqual(expected['patch_sha256'], hashlib.sha256((ROOT / batch.producer.PATCH).read_bytes()).hexdigest())
        self.assertEqual(set(expected['patched_sha256']), set(batch.producer.FILES))
        # The longest mission map name fits the generator's buffer and bound.
        self.assertLessEqual(max(len(name) for name in mission_maps.maps()), 200)

    def test_the_workflow_runs_mission_batches_with_the_zone_generator(self):
        text = (ROOT / '.github/workflows/armport-zone-beacons.yml').read_text()
        for needle in ("if: needs.plan.outputs.maps != '[]' || needs.plan.outputs.mission != '[]'",
                       'python tools/android/interactive/generate_mission_beacons.py --select $env:MISSION_SELECT',
                       'name: coh-mission-beacons-${{ env.MISSION_SELECT }}-${{ env.BATCH }}',
                       'python test_mission_beacons.py -v', 'max-parallel: 8'):
            self.assertIn(needle, text)
        self.assertEqual(text.count('max-parallel: 8'), 2)


if __name__ == '__main__':
    unittest.main()
