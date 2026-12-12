"""0.13.92: a player whose mission map is gone returns to the mission door (server patch
patches/mapserver-single-player/0003). Text and contract checks; the changed function itself is
run with stand-ins by server_metrics_native.py (cases mission_*), and compiled for Windows in CI."""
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

PATCH = ROOT / producer.MISSION_RETURN_PATCH


class MissionReturn(unittest.TestCase):
    def test_one_branch_is_added_before_the_old_one_and_nothing_is_removed(self):
        text = PATCH.read_text()
        self.assertEqual([line[6:] for line in text.splitlines() if line.startswith('+++ b/')],
                         [producer.PARSECLIENTINPUT])
        self.assertEqual([line for line in text.splitlines() if line.startswith('-') and not line.startswith('---')], [])
        added = [line[1:] for line in text.splitlines() if line.startswith('+') and not line.startswith('+++')]
        self.assertEqual(added[0], '    else if ((e->db_flags & DBFLAG_MISSION_ENTER) && db_state.is_static_map)')
        self.assertEqual(text.count('\n@@ -'), 1)
        self.assertIn('void setInitialPosition(Entity *e, int new_character)', text)
        # The branch that follows is the unchanged one: a mission map still looks for MissionStart.
        lines = text.splitlines()
        last = max(index for index, line in enumerate(lines) if line.startswith('+') and not line.startswith('+++'))
        after = lines[last + 1:last + 4]
        self.assertEqual([line.strip() for line in after],
                         ['else if (e->db_flags & DBFLAG_MISSION_ENTER)', '{', 'door = dbFindSpawnLocation("MissionStart");'])
        code = [line.strip() for line in added if not line.strip().startswith('//')]
        self.assertEqual(code, ['else if ((e->db_flags & DBFLAG_MISSION_ENTER) && db_state.is_static_map)', '{',
                                'dest_pyr[1] = addAngle(dest_pyr[1], RAD(180));',
                                'printf("ARMPORT_MISSION_GONE_V1 map_id=%d name=\\"%s\\" pos=%.1f,%.1f,%.1f\\n",',
                                'db_state.map_id, e->name, dest_pos[0], dest_pos[1], dest_pos[2]);',
                                'fflush(fileGetStdout());', '}'])

    def test_it_applies_after_the_other_change_to_the_same_file(self):
        self.assertIn(producer.PARSECLIENTINPUT, producer.SINGLE_PLAYER_SOURCES)
        source = (ROOT / 'armport/scripts/prepare_server_metrics_source.py').read_text()
        self.assertLess(source.index('apply_patch(stage, single_player_patch_bytes())'),
                        source.index('apply_patch(stage, mission_return_patch_bytes())'))
        # The build workflow's two metrics jobs check out the patch folder (test_server_metrics_source).
        self.assertTrue(producer.MISSION_RETURN_PATCH.startswith('patches/mapserver-single-player/'))

    def test_the_guest_reads_the_line_the_server_prints(self):
        self.assertEqual(zoning.MISSION_GONE.findall(native.MISSION_LINE.encode() + b'\n'),
                         [(b'71', b'-2705.0', b'239.0', b'151.0')])
        self.assertEqual(contract.MISSION_GONE_PREFIX, native.MISSION_LINE.split()[0])
        self.assertEqual(native.MISSION_CASES, ['mission_gone', 'mission_gone_no_spawn', 'mission_enter',
                                                'mission_other_arrivals'])

    def test_the_server_claim_is_the_exact_patch_and_its_file(self):
        self.assertEqual(producer.digest(producer.mission_return_patch_bytes()), contract.MISSION_RETURN_PATCH)
        self.assertEqual(producer.PARSECLIENTINPUT, contract.MISSION_RETURN_SOURCE)
        entry = producer.CONTRACT['mission_return']
        single = {'single_player_patch': {'path': producer.SINGLE_PLAYER_PATCH, 'sha256': contract.SINGLE_PLAYER_PATCH},
                  'contract': {'single_player': json.loads(json.dumps(producer.CONTRACT['single_player']))},
                  'patched_sha256': {name: '0' * 64 for name in contract.SINGLE_PLAYER_SOURCES}}
        build = {'build_input': json.loads(json.dumps(single))}
        self.assertFalse(contract.mission_return_changed(build))          # 0.13.91's server: no claim, no change
        build['build_input'].update(
            mission_return_patch={'path': producer.MISSION_RETURN_PATCH, 'sha256': contract.MISSION_RETURN_PATCH})
        build['build_input']['contract']['mission_return'] = json.loads(json.dumps(entry))
        self.assertTrue(contract.mission_return_changed(build))
        for change in (lambda b: b['mission_return_patch'].update(sha256='1' * 64),
                       lambda b: b.pop('mission_return_patch'),
                       lambda b: b['contract'].pop('mission_return'),
                       lambda b: b['contract']['mission_return'].update(mission_maps_changed=True),
                       lambda b: b['contract']['mission_return'].update(mission_start_lookup_on_a_static_map=True),
                       lambda b: b['contract']['mission_return'].update(database_rows_written_by_the_patch=True),
                       lambda b: b['contract']['mission_return'].update(disabled_by_default=True),
                       lambda b: b['contract']['mission_return'].update(record_prefix='OTHER'),
                       lambda b: b['patched_sha256'].pop(contract.MISSION_RETURN_SOURCE)):
            changed = json.loads(json.dumps(build))
            change(changed['build_input'])
            with self.assertRaisesRegex(ValueError, 'outside the reviewed'):
                contract.mission_return_changed(changed)
        # Without the single player patch the same file would carry this change alone: refused.
        alone = json.loads(json.dumps(build))
        alone['build_input'].pop('single_player_patch')
        with self.assertRaisesRegex(ValueError, 'outside the reviewed'):
            contract.mission_return_changed(alone)


if __name__ == '__main__':
    unittest.main()
