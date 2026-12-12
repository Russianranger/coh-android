"""0.13.93: the nearest navigation beacon is never one without connections, and the zone server
prints its waypoint answers (server patch patches/mapserver-single-player/0004). Text and contract
checks; the two changed pieces of code are run with stand-ins by server_metrics_native.py (cases
nearest_beacon_* and waypoint_*), and compiled for Windows in CI."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'armport/scripts'), str(ROOT / 'armport/tests'), str(ROOT / 'android/guest')]
import armport_server_metrics_contract as contract
import character_zoning as zoning
import prepare_server_metrics_source as producer
import server_metrics_native as native

PATCH = ROOT / producer.WAYPOINT_PATCH


def added_code(text, name):
    """The added lines of one file's part of the patch, without comments."""
    part = text[text.index('+++ b/' + name):]
    part = part[:part.index('\ndiff --git ')] if '\ndiff --git ' in part else part
    return [line[1:].strip() for line in part.splitlines()
            if line.startswith('+') and not line.startswith('+++') and line[1:].strip()
            and not line[1:].strip().startswith('//')]


class Waypoint(unittest.TestCase):
    def test_the_lookup_gains_one_test_and_the_request_one_line(self):
        text = PATCH.read_text()
        self.assertEqual([line[6:] for line in text.splitlines() if line.startswith('+++ b/')],
                         [producer.BEACON, producer.PARSECLIENTINPUT])
        self.assertEqual(text.count('\n@@ -'), 2)
        self.assertIn('static void beaconGetNearestBeaconHelper(Array* beaconArray, void* userData){', text)
        self.assertEqual(added_code(text, producer.BEACON),
                         ['if(!beacon->gbConns.size && !beacon->rbConns.size){', 'continue;', '}'])
        # The one line removed is the call whose result is now kept; the answer packet is untouched.
        removed = [line[1:].strip() for line in text.splitlines() if line.startswith('-') and not line.startswith('---')]
        self.assertEqual(removed, ['beaconGetNextClusterWaypoint(sourceCluster, targetCluster, pos);'])
        code = added_code(text, producer.PARSECLIENTINPUT)
        self.assertEqual(code[:5], ['static int armportWaypointLines;', 'Vec3 armportAsked;', 'int armportPath;',
                                    'copyVec3(pos, armportAsked);',
                                    'armportPath = beaconGetNextClusterWaypoint(sourceCluster, targetCluster, pos);'])
        self.assertIn('if(armportWaypointLines < %d)' % native.WAYPOINT_LINE_LIMIT, code)
        self.assertIn('fflush(fileGetStdout());', code)             # never fflush(stdout): see the ready line
        self.assertNotIn('fflush(stdout)', text)
        self.assertNotIn('START_PACKET', '\n'.join(code))
        self.assertNotIn('pktSend', '\n'.join(code))

    def test_it_applies_after_the_other_changes_to_the_same_file(self):
        source = (ROOT / 'armport/scripts/prepare_server_metrics_source.py').read_text()
        self.assertLess(source.index('apply_patch(stage, mission_return_patch_bytes())'),
                        source.index('apply_patch(stage, waypoint_patch_bytes())'))
        self.assertIn(producer.BEACON, producer.FILES)
        self.assertEqual(producer.WAYPOINT_SOURCES, (producer.BEACON,))
        self.assertTrue(producer.WAYPOINT_PATCH.startswith('patches/mapserver-single-player/'))

    def test_the_guest_reads_the_lines_the_server_prints(self):
        output = '\n'.join([native.WAYPOINT_LINE, native.WAYPOINT_DOOR_LINE + '\r', 'ARMPORT_WAYPOINT_V1 map_id=71',
                            native.WAYPOINT_NO_PATH_LINE, native.WAYPOINT_LINE + ' more', '']).encode()
        report = zoning.waypoint_answers(output)
        self.assertEqual((report['count'], report['to_a_door_on_the_way'], report['no_path']), (3, 1, 1))
        self.assertIs(report['is_success_proof'], False)
        self.assertEqual(report['lines_per_map_process'], native.WAYPOINT_LINE_LIMIT)
        self.assertEqual(report['last'][0], {'map_id': 71, 'from': [-1453.0, 239.0, 318.0], 'to': [-2707.5, 239.0, 152.0],
                                             'same_cluster': True, 'path': True, 'answer': [-2707.5, 239.0, 152.0]})
        self.assertEqual(report['last_to_a_door'], [{'map_id': 71, 'from': [-1425.0, 170.0, 279.5],
                                                     'to': [-2707.5, 239.0, 152.0], 'same_cluster': False, 'path': True,
                                                     'answer': [-1450.5, 170.0, 320.5]}])
        many = zoning.waypoint_answers(((native.WAYPOINT_DOOR_LINE + '\n') * 3 + (native.WAYPOINT_LINE + '\n') * 61).encode())
        self.assertEqual((many['count'], len(many['last']), len(many['last_to_a_door'])), (64, zoning.WAYPOINT_ROWS, 3))
        self.assertTrue(all(row['same_cluster'] for row in many['last']))      # the doors are kept all the same
        self.assertEqual(contract.WAYPOINT_PREFIX, native.WAYPOINT_LINE.split()[0])
        self.assertEqual(native.WAYPOINT_CASES[:2], ['nearest_beacon_unconnected', 'nearest_beacon_connected'])

    def test_the_server_claim_is_the_exact_patch_and_its_files(self):
        self.assertEqual(producer.digest(producer.waypoint_patch_bytes()), contract.WAYPOINT_PATCH)
        self.assertEqual(tuple(producer.WAYPOINT_SOURCES), contract.WAYPOINT_SOURCES)
        before = {'single_player_patch': {'path': producer.SINGLE_PLAYER_PATCH, 'sha256': contract.SINGLE_PLAYER_PATCH},
                  'mission_return_patch': {'path': producer.MISSION_RETURN_PATCH, 'sha256': contract.MISSION_RETURN_PATCH},
                  'contract': {name: json.loads(json.dumps(producer.CONTRACT[name]))
                               for name in ('single_player', 'mission_return')},
                  'patched_sha256': {name: '0' * 64 for name in contract.SINGLE_PLAYER_SOURCES}}
        build = {'build_input': json.loads(json.dumps(before))}
        self.assertFalse(contract.waypoint_changed(build))                # 0.13.92's server: no claim, no change
        build['build_input'].update(
            waypoint_patch={'path': producer.WAYPOINT_PATCH, 'sha256': contract.WAYPOINT_PATCH})
        build['build_input']['contract']['waypoint'] = json.loads(json.dumps(producer.CONTRACT['waypoint']))
        build['build_input']['patched_sha256'][contract.WAYPOINT_SOURCES[0]] = '0' * 64
        self.assertTrue(contract.waypoint_changed(build))
        for change in (lambda b: b['waypoint_patch'].update(sha256='1' * 64),
                       lambda b: b.pop('waypoint_patch'),
                       lambda b: b['contract'].pop('waypoint'),
                       lambda b: b['contract']['waypoint']['nearest_beacon'].update(search_radii_changed=True),
                       lambda b: b['contract']['waypoint']['nearest_beacon'].update(beacon_data_changed=True),
                       lambda b: b['contract']['waypoint']['nearest_beacon'].update(left_out='every_beacon'),
                       lambda b: b['contract']['waypoint']['record'].update(answer_sent_to_the_client_changed=True),
                       lambda b: b['contract']['waypoint']['record'].update(lines_per_map_process=65),
                       lambda b: b['contract']['waypoint']['record'].update(record_prefix='OTHER'),
                       lambda b: b['contract']['waypoint'].update(database_rows_written_by_the_patch=True),
                       lambda b: b['contract']['waypoint'].update(disabled_by_default=True),
                       lambda b: b['patched_sha256'].pop(contract.WAYPOINT_SOURCES[0])):
            changed = json.loads(json.dumps(build))
            change(changed['build_input'])
            with self.assertRaisesRegex(ValueError, 'outside the reviewed'):
                contract.waypoint_changed(changed)
        # beacon.c changed with no claim at all is refused too.
        silent = {'build_input': json.loads(json.dumps(before))}
        silent['build_input']['patched_sha256'][contract.WAYPOINT_SOURCES[0]] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'outside the reviewed waypoint patch'):
            contract.waypoint_changed(silent)
        # Without the mission return patch the same file would carry this change without it: refused.
        alone = json.loads(json.dumps(build))
        alone['build_input'].pop('mission_return_patch')
        with self.assertRaisesRegex(ValueError, 'outside the reviewed'):
            contract.waypoint_changed(alone)


if __name__ == '__main__':
    unittest.main()
