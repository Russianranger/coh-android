"""CI's mission probe with navigation maps bound: the pack's mission parts as objects, and what the run must show.

Owner, 2026-11-30: "The mission maps are missing beacon data, please work on adding that for all."
The probe's proof is the mission server's own console line: "loading beacons.. done".
"""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'armport/app')]
import interactive_host as host


def report(navigation=None, beacons=None, starts=True, base=False):
    row = {'map_id': 915, 'map_name': 'maps/missions/office/office_30/office_30_layout_02_01.txt'}
    if navigation is not None: row['navigation'] = navigation
    if beacons is not None: row['beacons'] = beacons
    if base: row['base'] = True
    return {'character_zoning': {'stock_travel': {'mission_maps': {'starts': [row] if starts else [],
                                                                   'navigation': {'installed': 1}}}}}


INSTALLED = {'status': 'installed_verified_graph', 'verified': True, 'combat_beacons': 412}


class MissionNavigationProbe(unittest.TestCase):
    def check(self, value, *, probe='1', mission='1'):
        with patch.dict(os.environ, {host.NAVIGATION_PROBE_ENV: probe, 'COH_MISSION_PROBE': mission}):
            host.require_mission_navigation(value)

    def test_an_installed_graph_that_the_server_loaded_passes(self):
        self.check(report(INSTALLED, 'loaded'))
        self.check(report(dict(INSTALLED, status='reused_verified_graph'), 'loaded'))

    def test_what_fails_the_probe(self):
        for label, value in (('no mission', report(starts=False)), ('only a base', report(INSTALLED, 'loaded', base=True)),
                             ('no graph', report({'status': 'no_graph_for_this_map', 'verified': False}, 'not_loaded')),
                             ('not installed', report({'status': 'not_installed', 'verified': False, 'error': 'map file differs'}, 'not_loaded')),
                             ('part missing', report({'status': 'part_not_imported', 'verified': False})),
                             ('installed, not loaded', report(INSTALLED, 'not_loaded')),
                             ('installed, server silent', report(INSTALLED))):
            with self.subTest(label), self.assertRaises(Exception):
                self.check(value)

    def test_without_bound_maps_or_without_the_mission_probe_nothing_is_asked(self):
        self.check(report(starts=False), probe='')
        self.check(report(starts=False), mission='')

    def test_the_parts_become_objects_named_by_sha256_and_are_checked(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); folder = root / 'descriptor'; parts = root / 'parts'; folder.mkdir(); parts.mkdir()
            payloads = {'runtime/mission-beacons-07.zip': b'archive bytes', 'runtime/mission-beacons-07-manifest.json': b'{"maps":{}}'}
            descriptor = {'format': 1, 'id': 'coh-navigation-maps', 'version': '1.1.0',
                          'files': {name: {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
                                    for name, raw in payloads.items()} | {'runtime/zone-beacons-71.zip': {'bytes': 4, 'sha256': '0' * 64}},
                          'volumes': {'maps-1': ['runtime/zone-beacons-71.zip'], 'maps-2': sorted(payloads)}}
            (folder / 'navigation-maps-manifest.json').write_text(json.dumps(descriptor))
            def part(name, members, embedded=descriptor):
                with zipfile.ZipFile(parts / name, 'w') as archive:
                    archive.writestr('asset-pack-manifest.json', json.dumps(embedded))
                    for member, raw in members.items(): archive.writestr('payloads/' + member, raw)
            part('COH-Navigation-Maps-1.1.0-Part-2.zip', payloads)
            self.assertEqual(host.navigation_objects(folder, parts, root / 'objects'), {'objects': 2, 'version': '1.1.0'})
            for raw in payloads.values():
                self.assertEqual((root / 'objects' / hashlib.sha256(raw).hexdigest()).read_bytes(), raw)
            for label, members, embedded in (('a changed member', dict(payloads, **{'runtime/mission-beacons-07.zip': b'other'}), descriptor),
                                             ('an unlisted member', dict(payloads, **{'runtime/x.zip': b'x'}), descriptor),
                                             ('another descriptor', payloads, dict(descriptor, version='1.1.1'))):
                (parts / 'COH-Navigation-Maps-1.1.0-Part-2.zip').unlink()
                part('COH-Navigation-Maps-1.1.0-Part-2.zip', members, embedded)
                with self.subTest(label), self.assertRaises(Exception):
                    host.navigation_objects(folder, parts, root / ('objects-' + label.replace(' ', '-')))
            (parts / 'COH-Navigation-Maps-1.1.0-Part-2.zip').unlink()
            with self.assertRaises(Exception): host.navigation_objects(folder, parts, root / 'objects-none')

    def test_the_host_binds_the_objects_as_the_app_does_and_the_workflows_carry_them(self):
        source = (ROOT / 'armport/app/interactive_host.py').read_text()
        self.assertIn("command[command.index('-w'):command.index('-w')] = ['-b', str(args.work / 'navigation-objects') + ':/opt/coh-navigation']", source)
        self.assertIn("command.insert(command.index('/usr/bin/python3'), 'COH_NAVIGATION_MAPS=/opt/coh-navigation')", source)
        self.assertIn('navigation=((args.navigation_maps, args.navigation_maps_run_json) if args.navigation_maps else None),', source)
        self.assertLess(source.index('                require_early_zone_decision(report)\n                require_mission_navigation(report)'),
                        len(source))
        runtime = (ROOT / '.github/workflows/armport-app-runtime.yml').read_text()
        self.assertIn("COH_MISSION_PROBE: ${{ (inputs.mission_probe != '' && inputs.mission_probe != 'false') && '1' || '' }}", runtime)
        self.assertIn("NAVIGATION_MAPS_RUN_ID: ${{ (inputs.mission_probe != 'true' && inputs.mission_probe != 'false') && inputs.mission_probe || '' }}", runtime)
        self.assertIn('name: coh-navigation-maps-mission-parts', runtime)
        self.assertIn('--navigation-parts "$RUNNER_TEMP/navigation-parts"', runtime)
        # GitHub accepts at most 25 dispatch inputs; this workflow is at the limit.
        import re
        inputs = runtime[runtime.index('    inputs:\n'):runtime.index('\npermissions:')] if '\npermissions:' in runtime else runtime
        self.assertLessEqual(len(re.findall(r'^      [a-z_0-9]+:\n', inputs, re.M)), 25)
        pack = (ROOT / '.github/workflows/armport-zone-beacons.yml').read_text()
        self.assertIn('name: coh-navigation-maps-mission-parts', pack)
        self.assertIn("if: inputs.pack_runs != '' || inputs.pack_mission_runs != ''", pack)
        self.assertIn('arguments+=(--mission-runs out/mission-runs --mission-order "$PACK_MISSION_ORDER")', pack)
        self.assertIn('arguments+=(--base out/pack-base)', pack)


if __name__ == '__main__':
    unittest.main()
