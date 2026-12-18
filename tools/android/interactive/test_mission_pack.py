#!/usr/bin/env python3
"""The navigation map pack with mission graphs: buckets from passed batches, the zone part kept byte for byte.

Owner, 2026-11-30: "The mission maps are missing beacon data, please work on adding that for all."
A phone that imported the zone pack imports only the new part; the guest then finds a mission
map's graph in its bucket and installs it.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
import package_navigation_maps as pack
import generate_mission_beacons as batch
import test_navigation_maps as zone_pack
import test_mission_beacons as batch_fixtures

ROOT = Path(__file__).resolve().parents[3]
guest = pack.mission_graphs
HEAD = 'a' * 40
OFFICE = ['maps/missions/office/office_30/office_30_layout_%02d_01.txt' % i for i in range(1, 6)]
THOR = 'maps/missions/unique/i21_unique_maps/mercy_island/operative_kuzmin/hidden_longbow_base.txt'
DATE = struct.pack('<iII', 9, 5, 0xabcd)


def pinned(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def write_batch(folder, maps, *, failed=(), skipped=(), index=0, batches=8, select='small', commit=HEAD, world='b' * 64):
    """A batch artifact as generate_mission_beacons writes it: `maps` is {name: graph bytes}."""
    folder = Path(folder); folder.mkdir(parents=True)
    rows = {}
    for name in maps:
        own = batch.names(name)
        rows[name] = {'status': 'passed', 'files': {own['graph']: pinned(maps[name]), own['date']: pinned(DATE)},
                      'inputs': {'data/' + name: pinned(b'map text of ' + name.encode())},
                      'generation_seconds': 12.5, 'proof_seconds': 5.0,
                      'native': batch.native_evidence(batch_fixtures.native_log(name), DATE, own)}
    value = {'format': 1, 'role': batch.ROLE, 'select': select, 'batch': index, 'batches': batches,
             'repository_commit': commit, 'build_input': batch.producer.expected(),
             'source_commit': guest.SOURCE_COMMIT, 'data_commit': guest.DATA_COMMIT,
             'generator': pinned(b'generator'),
             'collision': {'zone_files_sha256': batch.zone_index.COLLISION_FILES_SHA256,
                           'mission_files_sha256': batch.mission_index.COLLISION_FILES_SHA256},
             'shared_input_files_sha256': world, 'cleanup_complete': True, 'elapsed_seconds': 100.0,
             'planned': sorted([*maps, *failed, *skipped]), 'maps': rows,
             'failed': {name: {'reason': 'Native zone graph producer failed', 'native_line': 'Host zone collision missing group x'}
                        for name in failed},
             'not_attempted': sorted(skipped)}
    (folder / batch.MANIFEST).write_bytes(batch.canonical(value))
    with zipfile.ZipFile(folder / batch.ARCHIVE, 'x', zipfile.ZIP_DEFLATED) as archive:
        for name, graph in maps.items():
            own = batch.names(name)
            archive.writestr(own['graph'], graph); archive.writestr(own['date'], DATE)
    return value


def mission_run(root, run_id, batches, *, commit=HEAD, failed_jobs=(), rerun_jobs=()):
    """A run folder: run.json, jobs.json and one artifact folder per batch ({index: keyword arguments of write_batch}).

    `rerun_jobs`: batches that failed, were re-run and passed, with the records GitHub listed for
    run 46694687415's batch 21: the failed first attempt, the passed second one, and a duplicate
    record of the second attempt that stayed "queued" (the one its default listing showed).
    """
    folder = Path(root) / str(run_id); folder.mkdir(parents=True)
    (folder / 'run.json').write_text(json.dumps({'id': run_id, 'path': pack.WORKFLOW, 'status': 'completed',
                                                 'conclusion': 'success', 'head_sha': commit}))
    jobs = [{'id': 1, 'name': 'plan', 'status': 'completed', 'conclusion': 'success'},
            {'id': 2, 'name': 'generator', 'status': 'completed', 'conclusion': 'success'}]
    for index, arguments in batches.items():
        name = 'missions (%d)' % index
        if index in rerun_jobs:
            jobs += [{'id': run_id * 100 + index, 'name': name, 'status': 'completed', 'conclusion': 'failure', 'run_attempt': 1},
                     {'id': run_id * 1000 + index, 'name': name, 'status': 'completed', 'conclusion': 'success', 'run_attempt': 2},
                     {'id': run_id * 1000 + index + 36, 'name': name, 'status': 'queued', 'conclusion': None, 'run_attempt': 2}]
        else:
            jobs.append({'id': run_id * 100 + index, 'name': name, 'status': 'completed',
                         'conclusion': 'failure' if index in failed_jobs else 'success'})
        write_batch(folder / ('coh-mission-beacons-%s-%d' % (arguments.get('select', 'small'), index)),
                    index=index, commit=commit, **arguments)
    (folder / 'jobs.json').write_text(json.dumps({'jobs': jobs}))
    return folder


class MissionPack(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(); self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        zone_pack.run_folder(self.root / 'zone-runs', 1001)
        pack.build(self.root / 'zone-runs', [1001], self.root / 'base', '1.0.0')
        self.graphs = {name: ('graph of ' + name).encode() * 20 for name in [*OFFICE, THOR]}

    def build(self, order, version='1.1.0', base=None, **keywords):
        output = self.root / ('out-' + version + '-' + '-'.join(map(str, order)))
        report = pack.build(None, [], output, version, base=base or self.root / 'base', mission_runs=self.root / 'mission-runs',
                            mission_order=order, **keywords)
        return report, output, json.loads((output / pack.DESCRIPTOR).read_bytes())

    def test_mission_buckets_form_their_own_part_and_the_zone_part_keeps_its_files(self):
        mission_run(self.root / 'mission-runs', 2001, {
            0: {'maps': {name: self.graphs[name] for name in OFFICE[:3]}, 'failed': [OFFICE[3]]},
            1: {'maps': {THOR: self.graphs[THOR]}, 'skipped': [OFFICE[4]]}})
        report, output, descriptor = self.build([2001])
        base = json.loads((self.root / 'base' / pack.DESCRIPTOR).read_bytes())
        zone_files = sorted(base['files'])
        self.assertEqual({name: descriptor['files'][name] for name in zone_files}, base['files'])
        mission_files = sorted(name for name in descriptor['files'] if pack.is_mission_file(name))
        buckets = sorted({guest.bucket(name) for name in [*OFFICE[:3], THOR]})
        self.assertEqual(mission_files, sorted(guest.pack_member(index, key) for index in buckets
                                               for key in ('archive', 'manifest')))
        self.assertEqual(descriptor['volumes'], {'maps-1': zone_files, 'maps-2': mission_files})
        self.assertEqual(sorted(p.name for p in output.iterdir()), sorted([
            'COH-Navigation-Maps-1.1.0-Part-1.zip', 'COH-Navigation-Maps-1.1.0-Part-1.zip.sha256',
            'COH-Navigation-Maps-1.1.0-Part-2.zip', 'COH-Navigation-Maps-1.1.0-Part-2.zip.sha256',
            pack.DESCRIPTOR, 'navigation-maps-build-report.json']))
        for volume in ('maps-1', 'maps-2'):
            pack.verify_volume(output / pack.volume_filename('1.1.0', volume), descriptor, volume)
        missions = report['mission_maps']
        self.assertEqual((report['map_count'], report['maps']['71']['from_pack'], report['mission_volumes']), (1, '1.0.0', ['maps-2']))
        self.assertEqual(sorted(missions['series']), [''])
        first = missions['series']['']
        self.assertEqual((missions['map_count'], missions['maps_without_graph_count'], len(first['buckets']), missions['runs']),
                         (4, 2, len(buckets), [2001]))
        self.assertEqual(pack.mission_buckets(missions), {'': first['buckets']})
        self.assertEqual(missions['maps_without_graph'][OFFICE[3]]['native_line'], 'Host zone collision missing group x')
        self.assertIn('not attempted', missions['maps_without_graph'][OFFICE[4]]['reason'])
        self.assertEqual(sum(row['maps'] for row in first['buckets'].values()), 4)
        # Each bucket's manifest is the guest's own format and names only its maps.
        with zipfile.ZipFile(output / 'COH-Navigation-Maps-1.1.0-Part-2.zip') as volume:
            for index in buckets:
                value = json.loads(volume.read('payloads/' + guest.pack_member(index, 'manifest')))
                guest.check_manifest(value, index)
                self.assertTrue(all(guest.bucket(name) == index for name in value['maps']))

    def test_the_guest_installs_a_graph_from_the_imported_objects(self):
        mission_run(self.root / 'mission-runs', 2001, {0: {'maps': {name: self.graphs[name] for name in OFFICE[:3]}}})
        report, output, descriptor = self.build([2001])
        objects = self.root / 'objects'; objects.mkdir()
        for volume in descriptor['volumes']:
            with zipfile.ZipFile(output / pack.volume_filename('1.1.0', volume)) as archive:
                for name in descriptor['volumes'][volume]:
                    raw = archive.read('payloads/' + name)
                    (objects / hashlib.sha256(raw).hexdigest()).write_bytes(raw)
        assets = self.root / 'assets'; assets.mkdir()
        shutil.copyfile(output / pack.DESCRIPTOR, assets / guest.NAVIGATION_DESCRIPTOR)
        name = OFFICE[1]
        found = guest.source(assets, objects, name)
        self.assertEqual((found['status'], found['version'], found['bucket']), ('found', '1.1.0', guest.bucket(name)))
        if os.name == 'nt':
            return
        runtime = self.root / 'runtime'
        path = runtime / 'data/maps/Missions/Office/Office_30' / ('Office_30_Layout_%02d_01.txt' % 2)
        path.parent.mkdir(parents=True); path.write_bytes(b'map text of ' + name.encode())
        class Context:
            def check(self): pass
        guest._MANIFESTS.clear()
        result = guest.install(found, runtime, name, context=Context())
        self.assertEqual((result['status'], result['combat_beacons']), ('installed_verified_graph', 412))
        self.assertEqual((runtime / guest.names(name)['graph']).read_bytes(), self.graphs[name])
        # A map of the same bucket that no batch passed: the mission starts without a graph.
        for other in OFFICE[3:]:
            if guest.bucket(other) == found['bucket']:
                self.assertEqual(guest.install(guest.source(assets, objects, other), runtime, other, context=Context())['status'],
                                 'no_graph_for_this_map')

    def test_a_later_run_replaces_a_map_and_a_failed_job_adds_nothing(self):
        mission_run(self.root / 'mission-runs', 2001, {0: {'maps': {OFFICE[0]: b'first graph ' * 9}, 'failed': [OFFICE[1]]},
                                                        1: {'maps': {OFFICE[2]: b'from a failed job ' * 9}}}, failed_jobs={1})
        mission_run(self.root / 'mission-runs', 2002, {0: {'maps': {OFFICE[0]: b'second graph ' * 9, OFFICE[1]: b'rerun ' * 9},
                                                           'select': 'all'}})
        report, output, descriptor = self.build([2001, 2002])
        missions = report['mission_maps']
        self.assertEqual((missions['map_count'], missions['maps_without_graph_count']), (2, 0))
        index = guest.bucket(OFFICE[0])
        with zipfile.ZipFile(output / 'COH-Navigation-Maps-1.1.0-Part-2.zip') as volume:
            manifest = json.loads(volume.read('payloads/' + guest.pack_member(index, 'manifest')))
            self.assertEqual((manifest['maps'][OFFICE[0]]['run_id'], manifest['maps'][OFFICE[0]]['batch']), (2002, 0))
            with zipfile.ZipFile(volume.open('payloads/' + guest.pack_member(index, 'archive'))) as bucket:
                self.assertEqual(bucket.read(guest.names(OFFICE[0])['graph']), b'second graph ' * 9)
        self.assertEqual([(row['run_id'], row['batch'], row['passed']) for row in missions['series']['']['batches']],
                         [(2001, 0, 1), (2002, 0, 2)])
        # The same batches give the same bytes.
        again, other, _ = self.build([2001, 2002], version='1.1.1')
        self.assertEqual({k: v['archive'] for k, v in again['mission_maps']['series']['']['buckets'].items()},
                         {k: v['archive'] for k, v in missions['series']['']['buckets'].items()})

    def test_refused_inputs(self):
        runs = self.root / 'mission-runs'
        mission_run(runs, 2001, {0: {'maps': {OFFICE[0]: self.graphs[OFFICE[0]]}}})
        # Another collision world in a second run.
        mission_run(runs, 2002, {0: {'maps': {OFFICE[1]: self.graphs[OFFICE[1]]}, 'world': 'c' * 64}})
        with self.assertRaisesRegex(ValueError, 'different generators or collision worlds'): self.build([2001, 2002])
        # A batch made at another commit than its run's.
        folder = mission_run(runs, 2003, {0: {'maps': {OFFICE[1]: self.graphs[OFFICE[1]]}}})
        (folder / 'run.json').write_text(json.dumps({'id': 2003, 'path': pack.WORKFLOW, 'status': 'completed', 'head_sha': 'd' * 40}))
        with self.assertRaisesRegex(ValueError, 'identity differs'): self.build([2003])
        # A graph changed after its batch.
        folder = mission_run(runs, 2004, {0: {'maps': {OFFICE[1]: self.graphs[OFFICE[1]]}}})
        artifact = folder / 'coh-mission-beacons-small-0' / batch.ARCHIVE
        artifact.unlink()
        with zipfile.ZipFile(artifact, 'x') as archive:
            archive.writestr(batch.names(OFFICE[1])['graph'], b'x'); archive.writestr(batch.names(OFFICE[1])['date'], DATE)
        with self.assertRaisesRegex(ValueError, 'payload differs'): self.build([2004])
        # A passed job without its artifact; a run with no passed map at all.
        folder = mission_run(runs, 2005, {0: {'maps': {OFFICE[1]: self.graphs[OFFICE[1]]}}})
        shutil.rmtree(folder / 'coh-mission-beacons-small-0')
        with self.assertRaisesRegex(ValueError, 'has no artifact'): self.build([2005])
        mission_run(runs, 2006, {0: {'maps': {}, 'failed': [OFFICE[1]]}})
        with self.assertRaisesRegex(ValueError, 'No passed mission map'): self.build([2006])
        self.assertFalse(list(self.root.glob('out-*')))
        # A base pack whose volume differs from its report.
        volume = self.root / 'base/COH-Navigation-Maps-1.0.0.zip'
        volume.write_bytes(volume.read_bytes() + b'\0')
        with self.assertRaisesRegex(ValueError, 'differs from its build report'): self.build([2001])

    def test_descriptor_rules(self):
        mission_run(self.root / 'mission-runs', 2001, {0: {'maps': {name: self.graphs[name] for name in OFFICE[:3]}}})
        _, _, descriptor = self.build([2001])
        pack.validate_descriptor(descriptor)
        index = guest.bucket(OFFICE[0])
        lone = json.loads(json.dumps(descriptor)); member = guest.pack_member(index, 'manifest')
        del lone['files'][member]
        lone['volumes'] = {key: [n for n in names if n != member] for key, names in lone['volumes'].items()}
        with self.assertRaisesRegex(ValueError, 'archive and manifest together'): pack.validate_descriptor(lone)
        foreign = json.loads(json.dumps(descriptor))
        foreign['files']['runtime/mission-beacons-32.zip'] = pinned(b'x'); foreign['volumes']['maps-2'] = sorted(
            [*foreign['volumes']['maps-2'], 'runtime/mission-beacons-32.zip'])
        with self.assertRaisesRegex(ValueError, 'Invalid navigation map pin'): pack.validate_descriptor(foreign)
        # Zone and mission files never share a volume, whatever their sizes.
        files = {**{name: {'bytes': 10, 'sha256': '0' * 64} for name in descriptor['files'] if not pack.is_mission_file(name)},
                 **{name: {'bytes': 10, 'sha256': '0' * 64} for name in descriptor['files'] if pack.is_mission_file(name)}}
        volumes = pack.plan_volumes(files)
        self.assertEqual(sorted(volumes), ['maps-1', 'maps-2'])
        self.assertFalse(any(pack.is_mission_file(name) for name in volumes['maps-1']))
        self.assertTrue(all(pack.is_mission_file(name) for name in volumes['maps-2']))
        self.assertEqual(pack.plan_volumes({name: row for name, row in files.items() if not pack.is_mission_file(name)}),
                         {'maps': sorted(name for name in files if not pack.is_mission_file(name))})

    def test_the_apk_admits_the_descriptor_and_records_the_mission_maps(self):
        sys.path.insert(0, str(ROOT / 'armport/app'))
        import stage_app_assets
        mission_run(self.root / 'mission-runs', 2001, {0: {'maps': {name: self.graphs[name] for name in OFFICE[:3]},
                                                           'failed': [OFFICE[3]]}})
        report, output, descriptor = self.build([2001])
        artifact = self.root / 'artifact'; artifact.mkdir()
        for name in (pack.DESCRIPTOR, 'navigation-maps-build-report.json'):
            shutil.copyfile(output / name, artifact / name)
        run = self.root / 'pack-run.json'
        run.write_text(json.dumps({'id': 46600000001, 'path': pack.WORKFLOW, 'status': 'completed', 'conclusion': 'success',
                                   'head_sha': 'c' * 40}))
        payload, record = stage_app_assets.navigation_maps(artifact, run)
        self.assertEqual(payload, {pack.DESCRIPTOR: (output / pack.DESCRIPTOR).read_bytes()})
        self.assertEqual((record['version'], record['maps'], record['volumes']),
                         ('1.1.0', [71], {'COH-Navigation-Maps-1.1.0-Part-1.zip': 'maps-1',
                                          'COH-Navigation-Maps-1.1.0-Part-2.zip': 'maps-2'}))
        self.assertEqual(record['mission_maps'], {'maps': 3, 'buckets': len(report['mission_maps']['series']['']['buckets']),
                                                  'series': {'': 3},
                                                  'maps_without_graph': 1, 'volumes': ['maps-2'], 'runs': [2001]})
        changed = json.loads((artifact / 'navigation-maps-build-report.json').read_bytes())
        changed['mission_maps']['map_count'] = 4
        (artifact / 'navigation-maps-build-report.json').write_bytes(pack.encoded(changed))
        with self.assertRaisesRegex(ValueError, 'other mission archives'): stage_app_assets.navigation_maps(artifact, run)
        for name in ('build_thor_apk.py', 'stage_app_assets.py'):
            self.assertIn("'mission_beacon_package.py'", (ROOT / 'armport/app' / name).read_text(), name)

    # Owner, 2026-12-01: "Start the large maps now". Pack 1.2.0 adds them to pack 1.1.0.
    LARGE = ['maps/missions/outdoor_missions/outdoor_eden/outdoor_eden.txt',
             'maps/missions/unique/v_grandville/arach_conf_complete.txt',
             'maps/missions/safeguard/safeguard_kr/safeguard_kr.txt']

    def later_pack(self):
        """Pack 1.1.0 (three offices; one failed) and pack 1.2.0 on top of it (three large maps, the failed office, a repeat)."""
        runs = self.root / 'mission-runs'
        mission_run(runs, 2001, {0: {'maps': {name: self.graphs[name] for name in OFFICE[:3]}, 'failed': [OFFICE[3]]}})
        first = self.build([2001])
        large = {name: ('large graph of ' + name).encode() * 40 for name in self.LARGE}
        mission_run(runs, 2002, {0: {'maps': {**large, OFFICE[3]: self.graphs[OFFICE[3]], OFFICE[0]: b'made again ' * 9},
                                     'failed': [THOR], 'select': 'large'}})
        second = self.build([2002], version='1.2.0', base=first[1])
        return first, second, large

    def test_later_maps_are_a_new_series_and_every_earlier_file_keeps_its_bytes(self):
        (_, old_output, old), (report, output, descriptor), large = self.later_pack()
        self.assertEqual({name: descriptor['files'][name] for name in old['files']}, old['files'])
        added = sorted(set(descriptor['files']) - set(old['files']))
        new_maps = [*self.LARGE, OFFICE[3]]
        self.assertEqual(added, sorted(guest.pack_member(index, key, 'b') for index in {guest.bucket(name, 'b') for name in new_maps}
                                       for key in ('archive', 'manifest')))
        self.assertTrue(all(name.startswith('runtime/mission-beacons-b-') for name in added))
        self.assertEqual(descriptor['volumes'], {**old['volumes'], 'maps-3': added})
        for volume in descriptor['volumes']:
            pack.verify_volume(output / pack.volume_filename('1.2.0', volume), descriptor, volume)
        missions = report['mission_maps']
        self.assertEqual((missions['map_count'], sorted(missions['series']), missions['runs'], report['mission_volumes']),
                         (7, ['', 'b'], [2001, 2002], ['maps-2', 'maps-3']))
        self.assertEqual((missions['series']['']['from_pack'], missions['series']['']['map_count'],
                          missions['series']['b']['map_count'], 'from_pack' in missions['series']['b']), ('1.1.0', 3, 4, False))
        # The office that failed for 1.1.0 passed now; the Thor's map failed now; the repeated office stays where it was.
        self.assertEqual(sorted(missions['maps_without_graph']), [THOR])
        with zipfile.ZipFile(output / 'COH-Navigation-Maps-1.2.0-Part-3.zip') as volume:
            for index in {guest.bucket(name, 'b') for name in new_maps}:
                value = json.loads(volume.read('payloads/' + guest.pack_member(index, 'manifest', 'b')))
                guest.check_manifest(value, index, 'b')
                self.assertEqual(value['series'], 'b')
                self.assertNotIn(OFFICE[0], value['maps'])
                with self.assertRaisesRegex(ValueError, 'another world or bucket'): guest.check_manifest(value, index)
        # A third addition needs a third series, which this guest does not have.
        mission_run(self.root / 'mission-runs', 2003, {0: {'maps': {THOR: self.graphs[THOR]}}})
        with self.assertRaisesRegex(ValueError, 'No free mission graph series'):
            self.build([2003], version='1.3.0', base=output)
        # Nothing new at all is refused before anything is written.
        mission_run(self.root / 'mission-runs', 2004, {0: {'maps': {OFFICE[0]: self.graphs[OFFICE[0]]}}})
        with self.assertRaisesRegex(ValueError, 'already in the base pack'): self.build([2004], version='1.2.1', base=old_output)

    def test_the_guest_asks_every_series(self):
        (_, old_output, old), (report, output, descriptor), large = self.later_pack()
        assets = self.root / 'assets'; assets.mkdir()
        shutil.copyfile(output / pack.DESCRIPTOR, assets / guest.NAVIGATION_DESCRIPTOR)
        objects = self.root / 'objects'; objects.mkdir()
        def bring(volume):
            with zipfile.ZipFile(output / pack.volume_filename('1.2.0', volume)) as archive:
                for name in descriptor['volumes'][volume]:
                    raw = archive.read('payloads/' + name); (objects / hashlib.sha256(raw).hexdigest()).write_bytes(raw)
        guest._MANIFESTS.clear()
        # Only the zones imported: every mission map waits for its part.
        bring('maps-1')
        self.assertEqual(guest.source(assets, objects, OFFICE[0])['status'], 'part_not_imported')
        # The part of 1.1.0 imported: its maps are found; a large map waits for the new part.
        bring('maps-2')
        found = guest.source(assets, objects, OFFICE[0])
        self.assertEqual((found['status'], found['bucket'], 'series' in found), ('found', guest.bucket(OFFICE[0]), False))
        waiting = guest.source(assets, objects, self.LARGE[0])
        self.assertEqual((waiting['status'], waiting['series'], waiting['bucket']),
                         ('part_not_imported', 'b', guest.bucket(self.LARGE[0], 'b')))
        # Everything imported.
        bring('maps-3')
        found = guest.source(assets, objects, self.LARGE[0])
        self.assertEqual((found['status'], found['series'], found['version']), ('found', 'b', '1.2.0'))
        self.assertEqual(guest.source(assets, objects, OFFICE[0]).get('series'), None)
        self.assertEqual(guest.source(assets, objects, OFFICE[3])['series'], 'b')
        if os.name == 'nt':
            return
        class Context:
            def check(self): pass
        runtime = self.root / 'runtime'
        for name, folder, leaf in ((self.LARGE[0], 'data/maps/Missions/Outdoor_Missions/Outdoor_Eden', 'Outdoor_Eden.txt'),
                                   (OFFICE[0], 'data/maps/Missions/Office/Office_30', 'Office_30_Layout_01_01.txt')):
            (runtime / folder).mkdir(parents=True, exist_ok=True)
            (runtime / folder / leaf).write_bytes(b'map text of ' + name.encode())
        result = guest.install(guest.source(assets, objects, self.LARGE[0]), runtime, self.LARGE[0], context=Context())
        self.assertEqual((result['status'], result['series']), ('installed_verified_graph', 'b'))
        self.assertEqual((runtime / guest.names(self.LARGE[0])['graph']).read_bytes(), large[self.LARGE[0]])
        result = guest.install(guest.source(assets, objects, OFFICE[0]), runtime, OFFICE[0], context=Context())
        self.assertEqual((result['status'], 'series' in result), ('installed_verified_graph', False))
        self.assertEqual((runtime / guest.names(OFFICE[0])['graph']).read_bytes(), self.graphs[OFFICE[0]])
        # A map no series holds, with every part imported.
        answer = guest.source(assets, objects, THOR)
        if answer['status'] == 'found':     # a bucket of its own that does not hold it
            answer = guest.install(answer, runtime, THOR, context=Context())
        self.assertEqual((answer['status'], answer['version']), ('no_graph_for_this_map', '1.2.0'))
        # A pack without mission graphs says so.
        base = self.root / 'assets-base'; base.mkdir()
        shutil.copyfile(self.root / 'base' / pack.DESCRIPTOR, base / guest.NAVIGATION_DESCRIPTOR)
        self.assertEqual(guest.source(base, objects, THOR)['status'], 'no_mission_graphs_in_pack')

    def test_the_apk_records_both_series(self):
        sys.path.insert(0, str(ROOT / 'armport/app'))
        import stage_app_assets
        _, (report, output, descriptor), _ = self.later_pack()
        artifact = self.root / 'artifact'; artifact.mkdir()
        for name in (pack.DESCRIPTOR, 'navigation-maps-build-report.json'):
            shutil.copyfile(output / name, artifact / name)
        run = self.root / 'pack-run.json'
        run.write_text(json.dumps({'id': 46700000001, 'path': pack.WORKFLOW, 'status': 'completed', 'conclusion': 'success',
                                   'head_sha': 'c' * 40}))
        _, record = stage_app_assets.navigation_maps(artifact, run)
        buckets = pack.mission_buckets(report['mission_maps'])
        self.assertEqual(record['mission_maps'], {'maps': 7, 'buckets': len(buckets['']) + len(buckets['b']),
                                                  'series': {'': 3, 'b': 4}, 'maps_without_graph': 1,
                                                  'volumes': ['maps-2', 'maps-3'], 'runs': [2001, 2002]})

    def test_a_batch_that_passed_on_a_rerun_counts_whatever_else_github_lists_for_it(self):
        runs = self.root / 'mission-runs'
        mission_run(runs, 2001, {0: {'maps': {OFFICE[0]: self.graphs[OFFICE[0]]}},
                                 1: {'maps': {OFFICE[1]: self.graphs[OFFICE[1]]}}}, rerun_jobs=(1,))
        report, _, _ = self.build([2001])
        missions = report['mission_maps']
        self.assertEqual(missions['map_count'], 2)
        self.assertEqual([(row['batch'], row['job_id']) for row in missions['series']['']['batches']],
                         [(0, 200100), (1, 2001001)])
        # A job that is only queued, or that failed, still brings nothing.
        mission_run(runs, 2002, {0: {'maps': {OFFICE[2]: self.graphs[OFFICE[2]]}}})
        jobs = runs / '2002' / 'jobs.json'
        value = json.loads(jobs.read_text()); value['jobs'][-1].update(status='queued', conclusion=None)
        jobs.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, 'No passed mission map to pack'): self.build([2002])

    def test_a_phone_with_the_zone_pack_imports_only_the_new_part(self):
        """The shipped AssetPackArchive: 1.0.0 imported, then the 1.1.0 descriptor names only the mission part as missing."""
        mission_run(self.root / 'mission-runs', 2001, {0: {'maps': {name: self.graphs[name] for name in OFFICE[:3]}}})
        report, output, descriptor = self.build([2001])
        work = self.root / 'java'; (work / 'src').mkdir(parents=True)
        host = work / 'src/NavigationPartsHost.java'
        host.write_text(r'''
package io.github.russianranger.cohdiagnostic;
import java.io.*;
import java.nio.file.*;
import java.util.*;
public final class NavigationPartsHost {
    static AssetPackArchive open(File root,String descriptor,String pinsFile)throws Exception {
        Map<String,AssetPackArchive.Pin> pins=new TreeMap<>();Map<String,Set<String>> volumes=new TreeMap<>();
        for(String row:Files.readAllLines(new File(pinsFile).toPath())) {
            String[] f=row.split("\t");pins.put(f[0],new AssetPackArchive.Pin(Long.parseLong(f[1]),f[2]));
            volumes.computeIfAbsent(f[3],k->new TreeSet<>()).add(f[0]);
        }
        AssetPackArchive.Io io=new AssetPackArchive.Io(){public void before(){}public void read(long n){}
            public void written(long n,AssetPackArchive.Sync s)throws IOException{s.sync();}public void synced(){}};
        return new AssetPackArchive(new File(root,"store"),Files.readAllBytes(new File(descriptor).toPath()),
            pins,volumes,()->{},io,(p,d,t)->{},f->100L<<30);
    }
    public static void main(String[] args)throws Exception {
        File root=new File(args[0]);
        AssetPackArchive first=open(root,args[1],args[2]);
        String volume=first.importVolume(new FileInputStream(args[3]));
        System.out.println("old "+volume+" "+first.isAccepted()+" "+first.missingVolumes());
        AssetPackArchive second=open(root,args[4],args[5]);
        System.out.println("new-before "+second.isAccepted()+" "+second.missingVolumes());
        volume=second.importVolume(new FileInputStream(args[6]));
        System.out.println("new-after "+volume+" "+second.isAccepted()+" "+second.missingVolumes()+" "+second.resolve(args[7]).length());
    }
}
''')
        def pins_file(folder, name):
            value = json.loads((folder / pack.DESCRIPTOR).read_bytes())
            path = work / name
            path.write_text(''.join('%s\t%d\t%s\t%s\n' % (member, row['bytes'], row['sha256'],
                            next(v for v, members in value['volumes'].items() if member in members))
                            for member, row in value['files'].items()))
            return path
        classes = work / 'classes'; classes.mkdir()
        subprocess.run(['javac', '-d', str(classes), str(zone_pack.ARCHIVE_SOURCE), str(host)], check=True, capture_output=True)
        member = guest.pack_member(guest.bucket(OFFICE[0]), 'archive')
        result = subprocess.run(['java', '-cp', str(classes), 'io.github.russianranger.cohdiagnostic.NavigationPartsHost', str(work),
                                 str(self.root / 'base' / pack.DESCRIPTOR), str(pins_file(self.root / 'base', 'old.tsv')),
                                 str(self.root / 'base/COH-Navigation-Maps-1.0.0.zip'),
                                 str(output / pack.DESCRIPTOR), str(pins_file(output, 'new.tsv')),
                                 str(output / 'COH-Navigation-Maps-1.1.0-Part-2.zip'), member],
                                check=True, capture_output=True, text=True)
        self.assertEqual(result.stdout.splitlines(), [
            'old maps true []', 'new-before false [maps-2]',
            'new-after maps-2 true [] ' + str(descriptor['files'][member]['bytes'])])

    def test_the_app_names_the_file_still_to_import_and_binds_what_it_has(self):
        store = (ROOT / 'android/app/src/main/java/io/github/russianranger/cohdiagnostic/AssetPackStore.java').read_text()
        self.assertIn('public File objectsOfImportedParts()throws IOException{', store)
        self.assertIn('return archive.missingVolumes().size()<volumeCount?new File(base,"objects"):null;', store)
        self.assertIn('" · imported parts are in use; still to import: "', store)
        self.assertIn('"COH-Navigation-Maps-"+version+"-Part-"+volume.substring(5)+".zip"', store)
        for volume in ('maps-1', 'maps-2', 'maps-12'):
            self.assertEqual(pack.volume_filename('1.1.0', volume), 'COH-Navigation-Maps-1.1.0-Part-' + volume[5:] + '.zip')


if __name__ == '__main__':
    unittest.main()
