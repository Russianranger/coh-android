"""Two real sessions, unchanged saved rows, ordinary recovery and frame gates."""
import base64
import copy
import hashlib
import importlib.util
import os
import json
import io
from pathlib import Path
import shutil
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

spec = importlib.util.spec_from_file_location('character_reopen_host_test', Path(__file__).with_name('character_reopen_host_smoke.py'))
reopen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reopen)
character, host = reopen.character, reopen.host
SESSION, PREVIOUS, PID = '0123456789abcdef0123456789abcdef', 'f'*32, 460


class Connection:
    def __init__(self): self.sent = []
    def sendall(self, data): self.sent.append(data)


def save(path, pixels, *geometry): path.write_bytes(b'bounded-image-fixture')


def events():
    return [
        {'type': 'client_interaction_ready', 'session_id': SESSION, 'client_pid': PID},
        {'type': 'client_login_ready', 'session_id': SESSION, 'client_pid': PID, 'character_list_sent': True},
        {'type': 'character_connected', 'session_id': SESSION, 'client_pid': PID,
         'character_id': 1, 'baseline_character_id': 1, 'name': 'THORHERO', 'account': 'COHLOCAL', 'map_id': 1,
         'reopen_verified': True, 'existing_character_verified': True},
        {'type': 'character_relocated', 'session_id': SESSION, 'client_pid': PID, 'character_id': 1,
         'name': 'THORHERO', 'account': 'COHLOCAL', 'map_id': 1, 'ordinary_stuck_observed': True,
         'on_atlas_safe_position': True, 'stable_ground_verified': True},
        {'type': 'character_saved', 'session_id': SESSION, 'client_pid': PID,
         'character_id': 1, 'name': 'THORHERO', 'committed_sql_verified': True}]


class CharacterReopenHostTests(unittest.TestCase):
    def test_character_label_ocr_retains_gray_outline_and_requires_exact_name(self):
        from PIL import Image
        tsv = ('level\tleft\ttop\twidth\theight\tconf\ttext\n'
               '5\t69\t24\t187\t24\t70.01\tTHORHERO\n')
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            frame = host.ClientFramebuffer()
            # A gray outlined edge would be discarded by the dialog threshold.
            frame.pixels[:] = bytes((130,130,130,0))*(800*600)
            def recognize(command, **kwargs):
                self.assertEqual(command, ['tesseract','stdin','stdout','--psm','7','tsv'])
                rendered = Image.open(io.BytesIO(kwargs['input']))
                self.assertEqual(rendered.size, (690,69))
                self.assertEqual(rendered.getpixel((300,30)), 125)
                return SimpleNamespace(stdout=tsv.encode())
            with mock.patch.object(character.shutil,'which',return_value='/usr/bin/tesseract'), \
                 mock.patch.object(character.subprocess,'run',side_effect=recognize), \
                 mock.patch.object(host,'save_png',side_effect=save):
                match, stem = character.read_button(frame,root,'THORHERO','name',1,reopen.CHARACTER_REGION)
            self.assertEqual(match,(154,72,70.01))
            self.assertEqual(json.loads((root/(stem+'.json')).read_text())['preprocessing'],'inverted_grayscale')
            for rejected in ('THOAMERG','THORHERD','OTHERHERO','THORHERO2'):
                self.assertIsNone(character.ocr_button(tsv.replace('THORHERO',rejected),'THORHERO',
                    reopen.CHARACTER_REGION,offset=reopen.CHARACTER_REGION[:2]))
            self.assertIsNone(character.ocr_button(tsv.replace('70.01','5'),'THORHERO',
                reopen.CHARACTER_REGION,offset=reopen.CHARACTER_REGION[:2]))

    @unittest.skipUnless(shutil.which('tesseract'),'retained name-row regression requires tesseract')
    def test_retained_reopen_name_row_recognizes_literal_thorhero(self):
        from PIL import Image
        row = Image.open(Path(__file__).with_name('fixtures')/'character-name-36920583713.png').convert('RGB')
        self.assertEqual(row.size,(230,23))
        rendered = Image.new('RGB',(800,600));rendered.paste(row,reopen.CHARACTER_REGION[:2])
        frame = host.ClientFramebuffer();frame.pixels[:] = rendered.tobytes('raw','BGRX')
        with tempfile.TemporaryDirectory() as temporary:
            match, _ = character.read_button(frame,Path(temporary),'THORHERO','retained-name',1,reopen.CHARACTER_REGION)
        self.assertIsNotNone(match)
        self.assertEqual(match[:2],(154,72))
        self.assertGreaterEqual(match[2],20)

    def test_world_receipt_works_without_ignored_zip_and_binds_apk_and_private_map_tree(self):
        contract = {'scope':'atlas_world_geometry_texture_supplement', 'archive_pin':{'bytes':20,'sha256':'a'*64},
            'manifest_pin':{'bytes':30,'sha256':'b'*64}, 'file_count':2,'payload_bytes':40,'files_sha256':'c'*64}
        worktree = {'import':{'receipt_sha256':'d'*64}, 'package_sha256':'e'*64,
            'cache_archive_sha256':'f'*64, 'prerequisites_archive_sha256':'1'*64,'normalized_mtime_epoch':1767225600}
        key = hashlib.sha256(('d'*64+'e'*64+'f'*64+'1'*64+'1767225600').encode()).hexdigest()[:24]
        receipt = {'format':1,'scope':contract['scope'],'manifest_sha256':'b'*64,'archive_sha256':'a'*64,
            'file_count':2,'payload_bytes':40,'verified_file_count':2,'files_sha256':'c'*64,
            'normalized_mtime_epoch':1767225600,'imported_files_modified':False,'worktree_identity_modified':False,
            'accepted_cache_archive_modified':False,'runtime_visual_validated':False,
            'visual_scope':{'includes':['selected_atlas_world_assets']},
            'installed_files':2,'reused_files':0,'worktree':'client-work-'+key,
            'cache_refresh':{'policy':reopen.WORLD_CACHE_POLICY,'performed':True,
                'removed_files':1,'removed_bytes':50,'removed_inventory_sha256':'2'*64,'accepted_cache_archive_modified':False}}
        report = {'atlas_world_supplement':receipt,'client_worktree':worktree,
            'character_reopen':{'private_map_data':{'source_worktree':receipt['worktree'],'imported_inputs_readonly':True}}}
        manifest = {'files':{'world.zip':contract['archive_pin'],'world.json':contract['manifest_pin']}}
        world = SimpleNamespace(ARCHIVE='world.zip', MANIFEST='world.json',
            bundle_contract=lambda:contract, read_manifest=mock.Mock(return_value={'visual_scope':receipt['visual_scope']}),
            verify=mock.Mock(side_effect=AssertionError('The ignored world ZIP is absent in a fresh runtime checkout')))
        with tempfile.TemporaryDirectory() as temporary, \
                mock.patch.object(host, 'ROOT', Path(temporary)), \
                mock.patch.object(host.assets_tool,'world_tools',return_value=world):
            metadata = Path(temporary)/'assets/world.json'
            metadata.parent.mkdir(); metadata.write_text('{"pinned_metadata":true}')
            self.assertFalse((metadata.parent/'world.zip').exists())
            reopen.validate_world_supplement(report,manifest)
            world.read_manifest.assert_called_once_with(metadata)
            world.verify.assert_not_called()
            for changes in ({'imported_files_modified':True},{'archive_sha256':'3'*64},
                    {'worktree':'client-work-another'},{'verified_file_count':1}):
                invalid = copy.deepcopy(report); invalid['atlas_world_supplement'].update(changes)
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    reopen.validate_world_supplement(invalid,manifest)
            invalid = copy.deepcopy(report); invalid['character_reopen']['private_map_data']['source_worktree'] = 'other'
            with self.assertRaisesRegex(ValueError,'MapServer did not mirror'):
                reopen.validate_world_supplement(invalid,manifest)

    def test_report_independently_rejects_missing_ground_and_preserved_row_proofs(self):
        flags = ('reopen_verified','existing_character_verified','preserved_existing_identity','native_client_ready_observed',
            'powers_preserved','costume_preserved','selected_rows_preserved','ordinary_stuck_observed',
            'on_atlas_safe_position','stable_ground_verified','committed_safe_position_verified')
        baseline = {'character_id':1,'auth_id':7,'snapshot_sha256':'a'*64,'identity_sha256':'b'*64,
            'login_count':1,'table_sha256':{'powers':'c'*64,'costumeparts':'d'*64},'row_counts':{'powers':7,'costumeparts':14}}
        proof = dict.fromkeys(flags,True)
        proof.update(character_id=1,before_character_id=1,baseline_character_id=1,baseline_character_count=1,
            auth_id=7,baseline=baseline,before_login_count=1,login_count=2,
            table_sha256=baseline['table_sha256'],row_counts=baseline['row_counts'])
        report = {'scope':'actual_character_reopen_guest','diagnostic_mode':'actual_character_reopen',
            'local_login':{'profile_reused':True,'character_count':1},'character_reopen':proof}
        with mock.patch.object(character,'validate_report'), mock.patch.object(reopen,'validate_world_supplement'):
            reopen.validate_report(report,SESSION,{})
            for flag in flags:
                invalid = copy.deepcopy(report); invalid['character_reopen'].pop(flag)
                with self.subTest(flag=flag), self.assertRaises(ValueError): reopen.validate_report(invalid,SESSION,{})
            invalid = copy.deepcopy(report); invalid['character_reopen']['login_count'] = 1
            with self.assertRaisesRegex(ValueError,'increment'): reopen.validate_report(invalid,SESSION,{})

    def test_a_session_that_was_to_take_powers_saved_exactly_those_fewer_and_every_other_power_as_it_was(self):
        # 14.0.22 (run 52762746331): CI's hero is saved holding one power that came with the account
        # and the next session's login pass takes it. That session's saved power rows then differ from
        # the baseline; the check accepts exactly that difference, bound to the two saves, and nothing else.
        flags = ('reopen_verified','existing_character_verified','preserved_existing_identity','native_client_ready_observed',
            'powers_preserved','costume_preserved','selected_rows_preserved','ordinary_stuck_observed',
            'on_atlas_safe_position','stable_ground_verified','committed_safe_position_verified')
        ghoul = 'Inherent.Inherent.Event_Ghoul'
        baseline = {'character_id':1,'auth_id':7,'snapshot_sha256':'a'*64,'identity_sha256':'b'*64,
            'login_count':1,'table_sha256':{'powers':'c'*64,'costumeparts':'d'*64},'row_counts':{'powers':7,'costumeparts':14}}
        proof = dict.fromkeys(flags,True)
        proof.update(character_id=1,before_character_id=1,baseline_character_id=1,baseline_character_count=1,
            auth_id=7,baseline=baseline,before_login_count=1,login_count=2,
            table_sha256={'powers':'e'*64,'costumeparts':'d'*64},row_counts={'powers':6,'costumeparts':14},
            saved_power_changes={'format':1,'rows_before':7,'rows_after':6,'before_sha256':'c'*64,'after_sha256':'e'*64,
                'removed_count':1,'removed':['inherent.inherent.event_ghoul'],'added_count':0,'added':[],
                'a_power_is':'one_selected_row_without_its_packing_indexes_subid_and_powerid','sql_game_mutations_performed':False})
        report = {'scope':'actual_character_reopen_guest','diagnostic_mode':'actual_character_reopen',
            'local_login':{'profile_reused':True,'character_count':1},'character_reopen':proof}
        taken = 'Saved powers differ from the pre-reopen baseline by more or less than the powers this session was to take'
        with mock.patch.object(character,'validate_report'), mock.patch.object(reopen,'validate_world_supplement'):
            reopen.validate_report(report,SESSION,{},powers_taken=(ghoul,))
            # A session that was to take nothing keeps the old rule: the same rows.
            with self.assertRaisesRegex(ValueError,'Saved powers differ from the pre-reopen baseline$'):
                reopen.validate_report(report,SESSION,{})
            def changed(**fields):
                invalid = copy.deepcopy(report); invalid['character_reopen']['saved_power_changes'].update(fields); return invalid
            def section(**fields):
                invalid = copy.deepcopy(report); invalid['character_reopen'].update(fields); return invalid
            for label, invalid in (
                    ('nothing said', section(saved_power_changes=None)),
                    ('another format', changed(format=2)),
                    ('another power', changed(removed=['Inherent.Inherent.Brawl'])),
                    ('two powers', changed(removed=[ghoul,'Inherent.Inherent.Brawl'],removed_count=2)),
                    ('more than listed', changed(removed_count=2)),
                    ('none', changed(removed=[],removed_count=0)),
                    ('a new power', changed(added=['Temporary_Powers.Temporary_Powers.Jump_Pack'],added_count=1)),
                    ('a changed power', changed(removed=[ghoul,'Inherent.Inherent.Brawl'],removed_count=2,
                                                 added=['Inherent.Inherent.Brawl'],added_count=1)),
                    ('a new power counted only', changed(added_count=1)),
                    ('not the baseline', changed(before_sha256='f'*64)),
                    ('not this save', changed(after_sha256='c'*64)),
                    ('other row counts', changed(rows_before=8,rows_after=7)),
                    ('the save kept every row', section(row_counts={'powers':7,'costumeparts':14})),
                    ('the save lost two rows', section(row_counts={'powers':5,'costumeparts':14})),
                    ('no count', section(row_counts={'costumeparts':14})),
                    ('no hash', section(table_sha256={'costumeparts':'d'*64}))):
                with self.subTest(label=label), self.assertRaisesRegex(ValueError,taken):
                    reopen.validate_report(invalid,SESSION,{},powers_taken=(ghoul,))
            # Nothing was taken although the session was to take the power: the same rows are refused too.
            same = section(table_sha256=baseline['table_sha256'],row_counts=baseline['row_counts'],saved_power_changes=None)
            reopen.validate_report(same,SESSION,{})
            with self.assertRaisesRegex(ValueError,taken): reopen.validate_report(same,SESSION,{},powers_taken=(ghoul,))
            # The costume is judged as before, with or without powers to take.
            costume = section(table_sha256={'powers':'e'*64,'costumeparts':'f'*64})
            with self.assertRaisesRegex(ValueError,'Saved costumeparts differ from the pre-reopen baseline'):
                reopen.validate_report(costume,SESSION,{},powers_taken=(ghoul,))
            # The refusal says what the guest found.
            with self.assertRaises(ValueError) as refused:
                reopen.validate_report(changed(removed=['Inherent.Inherent.Brawl']),SESSION,{},powers_taken=(ghoul,))
            self.assertIn('"to_take": ["inherent.inherent.event_ghoul"]',str(refused.exception))
            self.assertIn('"removed": ["Inherent.Inherent.Brawl"]',str(refused.exception))
            self.assertIn('"row_counts": [7, 6]',str(refused.exception))

    def test_reopen_event_requires_same_existing_character_and_native_recovery_before_save(self):
        initial = events()
        invalid = [([], initial[3]), (initial[:2], initial[3]), (initial[:3], initial[4]),
            (initial[:2], dict(initial[2], character_id=2)),
            (initial[:2], dict(initial[2], reopen_verified=False)),
            (initial[:3], dict(initial[3], client_pid=PID+1)),
            (initial[:3], dict(initial[3], character_id=2)),
            (initial[:3], dict(initial[3], stable_ground_verified=False)),
            (initial[:4], initial[3])]
        for prefix, change in invalid:
            with self.subTest(change=change), tempfile.TemporaryDirectory() as temporary:
                path = Path(temporary)/'events'
                path.write_text(''.join(json.dumps(item)+'\n' for item in prefix+[change]))
                with self.assertRaises(ValueError): reopen.ReopenEvents(path, SESSION).poll()
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)/'events'
            terminal = {'type': 'stage', 'stage': 'actual_client_interaction', 'status': 'passed'}
            path.write_text(''.join(json.dumps(item)+'\n' for item in initial+[terminal]))
            proof = reopen.ReopenEvents(path, SESSION); proof.poll()
            self.assertTrue(proof.terminal)
            self.assertEqual(proof.relocated_generation, 1)
            self.assertEqual(proof.saved_generation, 1)

    def test_second_command_reuses_exact_mounts_profile_and_arguments_with_new_session(self):
        command = ['proot', '-b', '/owned/state:/state', '/usr/bin/python3',
            '/opt/coh/character_creation_diagnostic.py', '--session-id', PREVIOUS,
            '--profile', 'android-local-login', '--interaction-seconds', '1200']
        result = reopen.reopen_command(command, PREVIOUS, SESSION)
        self.assertEqual(result, command[:4]+['/opt/coh/character_reopen_diagnostic.py',
            '--session-id', SESSION]+command[7:])
        self.assertEqual(command[4], '/opt/coh/character_creation_diagnostic.py')
        with self.assertRaises(ValueError): reopen.reopen_command(command, PREVIOUS, PREVIOUS)
        with self.assertRaises(ValueError): reopen.reopen_command(command+['--other', PREVIOUS], PREVIOUS, SESSION)

    def test_restart_preserves_database_and_prefix_but_clears_only_completed_requests(self):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary); state = work/'state'; state.mkdir()
            (work/'socket').mkdir()
            root = state/'diagnostic'; root.mkdir()
            profile = root/'android-local-login'; profile.mkdir()
            cluster = profile/'pgdata'; cluster.mkdir()
            prefix = root/'wine'; prefix.mkdir()
            (profile/'profile.json').write_text('{"initialized":true}')
            (cluster/'PG_VERSION').write_text('17\n')
            (prefix/'.coh-wine-ready.json').write_text('{"format":1}')
            (cluster/'preserved-database-page').write_bytes(b'actual-saved-page')
            for name in ('character-logout.json', 'interaction-finish.json'): (state/name).write_text('{}')
            before = reopen.persistent_profile_identity(work)
            self.assertEqual(reopen.reset_session_requests(state), ['interaction-finish.json', 'character-logout.json'])
            self.assertEqual(reopen.persistent_profile_identity(work), before)
            self.assertEqual((cluster/'preserved-database-page').read_bytes(), b'actual-saved-page')
            (cluster/'postmaster.pid').write_text('123')
            with self.assertRaisesRegex(ValueError, 'PostgreSQL survived'): reopen.persistent_profile_identity(work)

    def test_prior_reports_are_archived_so_second_failure_cannot_export_stale_creation_report(self):
        with tempfile.TemporaryDirectory() as temporary:
            state = Path(temporary)
            (state/'latest-report.json').write_text(json.dumps({'session_id': PREVIOUS, 'passed': True}))
            (state/'report.zip').write_bytes(b'atomic-first-session-report')
            directory = reopen.archive_completed_reports(state, PREVIOUS)
            self.assertFalse((state/'latest-report.json').exists())
            self.assertFalse((state/'report.zip').exists())
            self.assertEqual((state/directory/'report.zip').read_bytes(), b'atomic-first-session-report')
            with self.assertRaises(ValueError): reopen.archive_completed_reports(state, PREVIOUS)

    def test_full_reopen_script_never_creates_character_and_waits_for_three_native_proof_frames(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); finish = root/'finish.json'
            script = reopen.ReopenInteraction(SESSION, root, finish)
            frame = host.ClientFramebuffer(); frame.pixels[:] = bytes((32,64,96,0))*(800*600)
            frame.request_login_generation = 1
            frame.request_connected_generation = frame.request_relocated_generation = frame.request_saved_generation = 0
            proof = SimpleNamespace(client_pid=PID, character_id=1, login_generation=1,
                connected_generation=0, relocated_generation=0, saved_generation=0)
            connection = Connection(); clock = [0.0]; sequence = [0]
            def tick():
                sequence[0] += 1; clock[0] += 2
                script.on_frame(connection, frame, proof, sequence[0], [{},{},{}], clock[0])
            with mock.patch.object(host.time, 'monotonic', side_effect=lambda: clock[0]), \
                    mock.patch.object(host.time, 'time', side_effect=lambda: 1000000+clock[0]), \
                    mock.patch.object(host.time, 'sleep', side_effect=lambda seconds: clock.__setitem__(0, clock[0]+seconds)), \
                    mock.patch.object(host, 'save_png', side_effect=save), \
                    mock.patch.object(character, 'read_rendered_account', return_value=(True, 'whole-account-ocr')), \
                    mock.patch.object(character, 'read_button', side_effect=lambda _f,_e,label,*_args:
                        (((200,72,95), 'actual-thorhero-ocr') if label == 'THORHERO' else (None, 'no-help-dialog'))):
                connected = next(i for i,a in enumerate(script.ACTIONS) if a[0] == 'connected')
                for _ in range(100):
                    tick()
                    if script.action == connected: break
                self.assertEqual(script.action, connected)
                proof.connected_generation = 1
                tick(); self.assertEqual(script.result['connected_captures'], [])
                frame.request_connected_generation = 1
                for _ in range(60):
                    tick()
                    if script.ACTIONS[script.action][0] == 'relocated': break
                self.assertTrue((root/'character-relocation.json').is_file())
                self.assertFalse((root/'character-logout.json').exists())
                for _ in range(3): tick()
                self.assertEqual(script.result['world_after_stuck_captures'], [])
                proof.relocated_generation = 1
                tick(); self.assertEqual(script.result['world_after_stuck_captures'], [])
                frame.request_relocated_generation = 1
                for _ in range(20):
                    tick()
                    if script.ACTIONS[script.action][0] == 'saved': break
                self.assertEqual(len(script.result['world_after_stuck_captures']), 3)
                self.assertTrue((root/'character-logout.json').is_file())
                self.assertFalse(finish.exists())
                proof.saved_generation = 1
                tick(); self.assertEqual(script.result['post_save_captures'], [])
                frame.request_saved_generation = 1
                for _ in range(4): tick()
            self.assertTrue(finish.is_file())
            observer = {'failure': None, 'terminal_event_observed': True, 'client_pid': PID, 'interaction_script': script.result}
            report = {'session_id': SESSION, 'client_launch': {'pid': PID}}
            reopen.validate_observer(observer, report)
            names = [step['action'] for step in script.result['steps']]
            self.assertNotIn('open_character_creator', names)
            self.assertNotIn('register_play', names)
            self.assertEqual([button['label'] for button in script.result['ocr_buttons']], ['THORHERO'])
            invalid = copy.deepcopy(observer)
            invalid['interaction_script']['world_after_stuck_captures'][0]['frame_sequence'] = 1
            with self.assertRaisesRegex(ValueError, 'preceded ordinary stuck'): reopen.validate_observer(invalid, report)

    def test_owned_children_accept_the_zoning_flows_atlas_label_but_never_both(self):
        base = [{'label': name, 'exit_code': 0} for name in
                ('actual-coh-client', 'runtime-probe', 'private-presentation-x', 'local-dbserver')]
        character.validate_owned_children(base + [{'label': 'local-character-atlas', 'exit_code': 0}])
        character.validate_owned_children(base + [{'label': 'local-character-zoning-1', 'exit_code': 0},
                                                  {'label': 'local-character-zoning-101', 'exit_code': 0}])
        for children in (base, base + [{'label': 'local-character-atlas'}, {'label': 'local-character-zoning-1'}],
                         base[1:] + [{'label': 'local-character-atlas'}],
                         [dict(base[1], exit_code=1)] + base[:1] + base[2:] + [{'label': 'local-character-atlas'}]):
            with self.subTest(children=[c['label'] for c in children]), self.assertRaises(ValueError):
                character.validate_owned_children(children)

    def test_stock_travel_events_need_the_round_trip_in_order_before_stuck_and_save(self):
        def arrival(epoch, current, origin, **changes):
            return dict({'type': 'character_zoning', 'session_id': SESSION, 'client_pid': PID, 'character_id': 1,
                         'status': 'arrived', 'travel_method': 'stock_travel', 'epoch': epoch,
                         'current_map_id': current, 'target_map_id': current, 'from_map_id': origin,
                         'current_map_verified': True, 'character_identity_preserved': True,
                         'generated_utc_ms': 1000 + epoch}, **changes)
        initial = events()
        good = initial[:3] + [arrival(1, 101, 1), arrival(2, 1, 101)] + initial[3:]
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)/'events'
            path.write_text(''.join(json.dumps(item)+'\n' for item in good))
            proof = reopen.StockTravelReopenEvents(path, SESSION); proof.poll()
            self.assertEqual([a['current_map_id'] for a in proof.arrivals], [101, 1])
            self.assertEqual((proof.relocated_generation, proof.saved_generation), (1, 1))
        for bad in (initial[:3] + [arrival(1, 5, 1)], initial[:3] + [arrival(2, 101, 1)],
                    initial[:3] + [arrival(1, 101, 1, travel_method='mapmove')],
                    initial[:3] + [arrival(1, 101, 1, client_pid=PID+1)],
                    initial[:3] + [arrival(1, 101, 1, character_identity_preserved=False)],
                    initial[:3] + [arrival(1, 101, 1), arrival(2, 1, 5)],
                    initial[:3] + [arrival(1, 101, 1), initial[3]], initial[:2] + [arrival(1, 101, 1)]):
            with self.subTest(bad=bad[-1]), tempfile.TemporaryDirectory() as temporary:
                path = Path(temporary)/'events'
                path.write_text(''.join(json.dumps(item)+'\n' for item in bad))
                with self.assertRaises(ValueError): reopen.StockTravelReopenEvents(path, SESSION).poll()

    def test_the_mission_probe_types_startmission_and_follows_the_guests_mission_mark(self):
        # 0.13.84, COH_MISSION_PROBE=1: in through "/startmission <task> *", out through "/exitmission".
        def arrival(epoch, current, origin, **changes):
            return dict({'type': 'character_zoning', 'session_id': SESSION, 'client_pid': PID, 'character_id': 1,
                         'status': 'arrived', 'travel_method': 'stock_travel', 'epoch': epoch,
                         'current_map_id': current, 'target_map_id': current, 'from_map_id': origin,
                         'current_map_verified': True, 'character_identity_preserved': True,
                         'generated_utc_ms': 1000 + epoch}, **changes)
        self.assertEqual([trip[2] for trip in reopen.travel_trips()], ['/mapmove 101', '/mapmove 1'])
        initial = events()
        with mock.patch.dict('os.environ', {reopen.MISSION_PROBE_ENV: '1'}):
            self.assertEqual(reopen.travel_trips(), (
                (reopen.MISSION, 'mission', '/startmission L1_P_Clockwork_Mission1 *'), (1, 'atlas', '/exitmission')))
            actions = reopen.stock_travel_actions()
            self.assertIn(('command', '/startmission L1_P_Clockwork_Mission1 *', 'type_stock_travel_mission'), actions)
            self.assertIn(('arrived', reopen.MISSION, 'wait_stock_arrival_mission'), actions)
            self.assertIn(('command', '/exitmission', 'type_stock_travel_atlas'), actions)
            # 0.13.98: the mission is finished inside before the hero leaves (its server then leaves too).
            names = [action[2] for action in actions]
            self.assertIn(('command', '/completemission', 'type_complete_mission'), actions)
            self.assertLess(names.index('wait_stock_arrival_mission'), names.index('type_complete_mission'))
            self.assertLess(names.index('submit_complete_mission'), names.index('open_travel_chat_atlas'))
            good = initial[:3] + [arrival(1, 700, 1, mission_map=True), arrival(2, 1, 700, from_mission_map=True)] + initial[3:]
            with tempfile.TemporaryDirectory() as temporary:
                path = Path(temporary)/'events'
                path.write_text(''.join(json.dumps(item)+'\n' for item in good))
                proof = reopen.StockTravelReopenEvents(path, SESSION); proof.poll()
                self.assertEqual([(a['current_map_id'], a.get('mission_map')) for a in proof.arrivals],
                                 [(700, True), (1, None)])
                self.assertEqual((proof.relocated_generation, proof.saved_generation), (1, 1))
            for bad in (initial[:3] + [arrival(1, 700, 1)],                          # not marked as a mission
                        initial[:3] + [arrival(1, 101, 1, mission_map=True)],        # a zone's id
                        initial[:3] + [arrival(1, 700, 1, mission_map=True), arrival(2, 1, 700, mission_map=True)],
                        initial[:3] + [arrival(1, 700, 1, mission_map=True), arrival(2, 101, 700)],
                        initial[:3] + [arrival(1, 700, 1, mission_map=True), initial[3]]):
                with self.subTest(bad=bad[-1]), tempfile.TemporaryDirectory() as temporary:
                    path = Path(temporary)/'events'
                    path.write_text(''.join(json.dumps(item)+'\n' for item in bad))
                    with self.assertRaises(ValueError): reopen.StockTravelReopenEvents(path, SESSION).poll()

    def test_the_base_probe_makes_a_supergroup_enters_its_base_and_leaves(self):
        # 0.13.94, COH_BASE_PROBE=1: "/sgcreate <name>", in through "/enterbase", out through "/exitbase".
        with mock.patch.dict('os.environ', {reopen.BASE_PROBE_ENV: '1'}):
            self.assertEqual(reopen.travel_trips(), ((reopen.MISSION, 'base', '/enterbase'), (1, 'atlas', '/exitbase')))
            actions = reopen.stock_travel_actions()
            names = [action[2] for action in actions]
            self.assertEqual(names[:3], ['open_supergroup_chat', 'type_create_supergroup', 'submit_create_supergroup'])
            self.assertEqual(actions[1][:2], ('command', '/sgcreate ' + reopen.BASE_PROBE_GROUP))
            self.assertLess(names.index('submit_create_supergroup'), names.index('type_stock_travel_base'))
            self.assertIn(('command', '/enterbase', 'type_stock_travel_base'), actions)
            self.assertIn(('arrived', reopen.MISSION, 'wait_stock_arrival_base'), actions)
            self.assertIn(('command', '/exitbase', 'type_stock_travel_atlas'), actions)
            # The mission probe, when both are set, keeps its own script.
            with mock.patch.dict('os.environ', {reopen.MISSION_PROBE_ENV: '1'}):
                self.assertNotIn('type_create_supergroup', [action[2] for action in reopen.stock_travel_actions()])
        self.assertNotIn('type_create_supergroup', [action[2] for action in reopen.stock_travel_actions()])
        self.assertRegex(reopen.BASE_PROBE_GROUP, r'\A[A-Za-z]{4,20}\Z')
        # The commands are typed letter by letter, like the other chat commands.
        source = Path(reopen.__file__).read_text()
        self.assertIn("if value in ('/stuck', '/enterbase', '/exitbase', COMPLETE_MISSION, '/bind_load', QUIT_TO_LIST, SCREEN_ASK) or value.startswith(('/mapmove ', '/startmission ', '/exitmission',", source)

    def probe_script(self, root, other_slot=None):
        """A reopen script with the controller and return probes (0.13.99), driven frame by frame."""
        (root / 'state').mkdir(); (root / 'socket').mkdir(); (root / 'evidence').mkdir()
        with mock.patch.dict('os.environ', {reopen.CONTROLLER_PROBE_ENV: '1', reopen.RELOG_PROBE_ENV: '1'}):
            actions = character.CharacterInteraction.LOGIN_ACTIONS + reopen.reopen_actions()
            probe = type('Probe', (reopen.ReopenInteraction,), {'ACTIONS': actions, 'OTHER_HERO_SLOT': other_slot})
            script = probe(SESSION, root / 'evidence', root / 'state/finish.json')
        frame = host.ClientFramebuffer(); frame.pixels[:] = bytes((32, 64, 96, 0)) * (800 * 600)
        frame.request_login_generation = frame.request_connected_generation = 1
        frame.request_relocated_generation = frame.request_saved_generation = 0
        proof = SimpleNamespace(client_pid=PID, character_id=1, login_generation=1, connected_generation=1,
                                relocated_generation=0, saved_generation=0, reentries=[])
        return script, frame, proof

    def test_the_controller_probe_loads_the_apps_binds_presses_its_chords_and_reads_the_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            script, frame, proof = self.probe_script(root)
            names = [action[2] for action in script.ACTIONS]
            # 14.0.1 (patch 0144): the game loads the bind file itself when the hero enters, and starts the stick
            # look. The first thing after the connection, before anything needs the cursor, looks at that; and
            # nothing types "/bind_load" any more: the five chords answer only if the game loaded the file.
            self.assertEqual(names[names.index('wait_reopened_atlas_connection') + 1:names.index('check_atlas_help_1')],
                             ['entry_look_taken_over_or_over', 'clear_cursor_before_atlas_help'])
            self.assertNotIn('type_bind_load', names)
            self.assertEqual(names[names.index('verify_atlas_help_dismissed') + 1:names.index('open_quit_chat')],
                ['settle_before_chords',
                 'chord_ctrl_f3', 'settle_chord_ctrl_f3', 'chord_shift_f12', 'settle_chord_shift_f12', 'chord_ctrl_0',
                 'settle_chord_ctrl_0', 'chord_ctrl_y', 'settle_chord_ctrl_y', 'chord_shift_z', 'settle_chord_shift_z',
                 # 14.0.3 (patch 0146): the bind file is replaced as the app's Save replaces it and nothing is typed;
                 # the moved chord must answer and the one that lost its command must not.
                 'second_bind_file_followed', 'chord_moved_ctrl_f5', 'settle_chord_moved_ctrl_f5',
                 'chord_old_ctrl_f3', 'settle_chord_old_ctrl_f3',
                 # 0.13.100: the pictures, then the stick's mouse look: on, turn, off; on again and silence.
                 'wait_controller_pictures', 'read_controller_state', 'stick_look_on_turn_off_and_silence',
                 'pointer_back_after_look',
                 # 14.0.2 (patch 0145): another screen size is asked for, as the game's options window does;
                 # the game keeps its size and answers with a dialog, which is read and closed by its button.
                 'check_welcome_dialog', 'dismiss_welcome_dialog', 'settle_after_welcome_dialog',
                 # 14.0.3: with the chat line open for the request, the state must say "chat 1".
                 'open_screen_size_chat', 'settle_chat_line_open', 'read_state_with_chat_line_open',
                 'type_screen_size', 'submit_screen_size', 'settle_after_screen_size',
                 'check_screen_size_dialog', 'dismiss_screen_size_dialog', 'settle_after_screen_size_dialog',
                 'verify_screen_size_dialog_gone', 'pointer_back_after_screen_size'])
            self.assertEqual(reopen.SCREEN_ASK, '/screen 1280 720')
            # The file is the app's default one with one chord of each kind on the command that answers in the log.
            written = (root / 'socket/consoleport-keybinds.txt').read_text().splitlines()
            default = reopen.CONTROLLER_BINDS.read_text().splitlines()
            changed = [(a, b) for a, b in zip(default, written) if a != b]
            self.assertEqual(len(written), 73)
            self.assertEqual(sorted(line for line in written if line.endswith('"interact_nearest"')),
                             ['CTRL+0 "interact_nearest"', 'CTRL+F3 "interact_nearest"', 'CTRL+Y "interact_nearest"',
                              'SHIFT+F12 "interact_nearest"', 'SHIFT+Z "interact_nearest"'])
            self.assertEqual(len(changed), 4)
            self.assertEqual(written[-1], 'LCTRL "nop"')
            # The look chords are the default file's own lines (the app presses them by itself).
            self.assertEqual((written[10], written[11]), ('CTRL+F11 "stick_look 180"', 'CTRL+F12 "stick_look 0"'))
            self.assertEqual(script.result['controller_probe']['binds_sha256'],
                             hashlib.sha256(reopen.controller_probe_binds().encode()).hexdigest())
            connection = Connection(); clock = [0.0]; sequence = [0]
            def tick(step=2):
                sequence[0] += 1; clock[0] += step
                script.on_frame(connection, frame, proof, sequence[0], [{}, {}, {}], clock[0])
            state = root / 'socket/consoleport-hud.txt'
            state.write_bytes(b'COHHUD 1\nseq 9\ngame 1 1\nui 0\nlook 0\nbinds 1\nside 0\ntray 0 1\ntray 1 2\ntray 2 3\n'
                              b'slot 0 1 1000 0 Brawl\nicon 0 1 brawl\nslot 0 2 640 1 Fire Blast\nicon 0 2 fire_blast\n'
                              b'power sprint Sprint\ninsp heal_1 Respite\npower gone Rest\nend\n')
            # Three whole pictures as the client writes them (patch 0142), one cut short; "gone" has no file.
            def picture(width, height, alpha=255):
                return (b'COHICON1' + width.to_bytes(2, 'little') + height.to_bytes(2, 'little') + bytes(4)
                        + bytes((10, 20, 30, alpha)) * (width * height))
            (root / 'socket/consoleport-icon-brawl.rgba').write_bytes(picture(32, 32))
            (root / 'socket/consoleport-icon-fire_blast.rgba').write_bytes(picture(32, 32, 0))
            (root / 'socket/consoleport-icon-sprint.rgba').write_bytes(picture(64, 64))
            (root / 'socket/consoleport-icon-heal_1.rgba').write_bytes(picture(32, 32)[:-1])
            with mock.patch.object(host.time, 'monotonic', side_effect=lambda: clock[0]), \
                    mock.patch.object(host.time, 'time', side_effect=lambda: 1000000 + clock[0]), \
                    mock.patch.object(host.time, 'sleep', side_effect=lambda seconds: clock.__setitem__(0, clock[0] + seconds)), \
                    mock.patch.object(reopen.time, 'monotonic', side_effect=lambda: clock[0]), \
                    mock.patch.object(reopen.time, 'sleep', side_effect=lambda seconds: clock.__setitem__(0, round(clock[0] + seconds, 3))), \
                    mock.patch.object(host, 'save_png', side_effect=save), \
                    mock.patch.object(character, 'read_rendered_account', return_value=(True, 'whole-account-ocr')), \
                    mock.patch.object(character, 'read_button', side_effect=lambda _f, _e, label, step, *_args:
                        (((200, 72, 95), 'actual-thorhero-ocr') if label == 'THORHERO' else
                         ((401, 331, 95), 'screen-dialog-ok') if step == 'check_screen_size_dialog' else
                         ((399, 357, 95), 'welcome-none') if (step, label) == ('check_welcome_dialog', 'None') else (None, 'no-help-dialog'))):
                target = names.index('open_quit_chat')
                for _ in range(400):
                    if script.action == names.index('chord_ctrl_f3'):
                        connection.sent.clear()
                    tick()
                    if script.action == target: break
                self.assertEqual(script.action, target)
            key = lambda code, down: struct.pack('!BBHI', 4, down, 0, code)
            sent = b''.join(connection.sent)
            # Each chord: modifier down, key down, key up, modifier up (a Shift letter is the upper-case keysym).
            for modifier, code in ((0xffe3, 0xffc0), (0xffe1, 0xffc9), (0xffe3, 0x30), (0xffe3, 0x79), (0xffe1, 0x5a)):
                self.assertIn(key(modifier, 1) + key(code, 1) + key(code, 0) + key(modifier, 0), sent)
            self.assertEqual([row['action'] for row in script.result['controller_probe']['chords']],
                             ['chord_ctrl_f3', 'chord_shift_f12', 'chord_ctrl_0', 'chord_ctrl_y', 'chord_shift_z'])
            read = script.result['controller_probe']['state']
            self.assertEqual((read['game'], read['slots'], read['trays'], read['ui'], read['seq']),
                             ([1, 1], 2, ['0:1', '1:2', '2:3'], '0', 9))
            self.assertEqual(read['first_slot'], 'slot 0 1 1000 0 Brawl')
            # 0.13.100: the pictures as the app reads them, one of them whole in the result; the look line each time.
            self.assertEqual((read['look'], read['icons'], read['powers'], read['insps']), ('0', 2, 2, 1))
            self.assertEqual(read['pictures'], {'keys': 5, 'valid': 3, 'sizes': ['32x32', '64x64'], 'first': 'brawl'})
            shown = script.result['controller_probe']['picture']
            self.assertEqual((shown['key'], shown['width'], shown['height'], shown['opaque_pixels'], shown['clear_pixels'], shown['colours']),
                             ('brawl', 32, 32, 1024, 0, 1))
            self.assertEqual(base64.b64decode(shown['base64']), picture(32, 32))
            self.assertNotIn('data', shown)
            json.dumps(script.result['controller_probe'])
            self.assertEqual(reopen.read_controller_picture(root / 'socket', 'fire_blast')['clear_pixels'], 1024)
            for bad in ('heal_1', 'gone', '../brawl', 'Brawl', ''):
                self.assertIsNone(reopen.read_controller_picture(root / 'socket', bad), bad)
            for name in ('look_on', 'look_off', 'look_silent'):
                self.assertEqual(script.result['controller_probe'][name]['look'], '0')
            # 14.0.2: the dialog was found on an 800x600 frame, its button clicked, and it was gone afterwards.
            screen = script.result['controller_probe']['screen']
            self.assertEqual(screen['asked'], '/screen 1280 720')
            self.assertEqual((screen['shown']['found'], screen['shown']['frame'], screen['shown']['position'], screen['shown']['evidence']),
                             (True, [800, 600], [401, 331], 'screen-dialog-ok'))
            self.assertEqual((screen['gone']['found'], screen['gone']['frame'], screen['gone']['position']), (False, [800, 600], None))
            typed = b''.join(bytes([struct.unpack('!BBHI', item)[3]]) for item in connection.sent
                             if item[0] == 4 and struct.unpack('!BBHI', item)[1] == 1 and struct.unpack('!BBHI', item)[3] < 128)
            self.assertIn(b'/screen 1280 720', typed)
            clicks = [struct.unpack('!BBHH', item)[2:] for item in connection.sent if item[0] == 5 and item[1] == 1]
            self.assertIn((401, 331), clicks)
            # The new hero's "Welcome!" dialog was answered first, by its middle button, before the size was asked for.
            self.assertEqual((screen['welcome']['found'], screen['welcome']['position']), (True, [399, 357]))
            self.assertLess(clicks.index((399, 357)), clicks.index((401, 331)))
            # 14.0.1: at the hero's entry this state said the look was over: recorded, nothing pressed, no wait.
            entry = script.result['controller_probe']['entry']
            self.assertEqual((entry['action'], entry['taken_over'], entry['waited_seconds']), ('entry_look_taken_over_or_over', False, 0.0))
            self.assertEqual(entry['state'], {'game': [1, 1], 'look': '0', 'binds': 1, 'side': '0', 'ui': '0', 'seq': 9})
            self.assertEqual((read['binds'], read['side']), (1, '0'))
            # The look is one action on its own clock. The state file here never says "look 1": the waits for it
            # run out their bound (twenty seconds, a beat every tenth of one) and say what they saw.
            self.assertEqual([(row['action'], row['expected'], row['seen'], row['seconds'], row['pointer_events'], row['offset'])
                              for row in script.result['controller_probe']['waits']],
                             [('wait_look_reported_on', '1', '0', 20.0, 200, 0), ('stick_look_turn_right', None, '0', 4.0, 40, 240),
                              ('wait_look_reported_off', '0', '0', 0.1, 1, 0), ('wait_look_reported_on_again', '1', '0', 20.0, 200, 0),
                              ('say_nothing_to_the_game', '0', '0', 0.1, 0, 0)])
            self.assertEqual([(row['action'], row['offset']) for row in script.result['controller_probe']['looks']],
                             [('stick_look_on_turn_off_and_silence', 240)])
            # What went to the game after the five chords, in order: K = a key event, P = a pointer event.
            trail = []
            for item in connection.sent:
                if item[0] == 4:
                    trail.append(('K',) + struct.unpack('!BBHI', item)[1::2])
                elif item[0] == 5:
                    trail.append(('P',) + struct.unpack('!BBHH', item)[2:])
            on = [('K', 1, 0xffe3), ('K', 1, 0xffc8), ('K', 0, 0xffc8), ('K', 0, 0xffe3)]
            off = [('K', 1, 0xffe3), ('K', 1, 0xffc9), ('K', 0, 0xffc9), ('K', 0, 0xffe3)]
            find = lambda part, start=0: next(i for i in range(start, len(trail)) if trail[i:i + len(part)] == part)
            first_on = find(on); first_off = find(off, first_on); second_on = find(on, first_off)
            # Look on: the pointer at the middle, then CTRL+F11 (as CpInput parks before it asks).
            self.assertEqual(trail[first_on - 1], ('P', 400, 300))
            held = trail[first_on + 4:first_off]
            self.assertTrue(all(event[0] == 'P' for event in held))
            # The beat never pauses: at the middle while the report is awaited, then forty events at the full
            # reach to the right (240), then one at rest; every event is the next of the four beats.
            self.assertEqual(len(held), 241)
            self.assertTrue(all(event[1] in (400, 401) and event[2] in (300, 301) for event in held[:200] + held[-1:]))
            self.assertTrue(all(event[1] in (640, 641) and event[2] in (300, 301) for event in held[200:240]))
            beats = [(event[1] & 1) | (event[2] & 1) << 1 for event in held]
            self.assertTrue(all((before + 1) % 4 == after for before, after in zip(beats, beats[1:])), beats[:12])
            # Look off, one beat while its report is read; look on again with the beat; then nothing at all
            # until the pointer goes back.
            self.assertEqual(trail[first_off + 4:second_on], [trail[first_off + 4], ('P', 400, 300)])
            self.assertEqual(trail[first_off + 4][0], 'P')
            after = trail[second_on + 4:]
            after = after[:after.index(('P', 600, 100)) + 1]              # 14.0.2: the screen size steps follow
            self.assertEqual(len(after), 201)
            self.assertTrue(all(event[0] == 'P' and event[1] in (400, 401) and event[2] in (300, 301) for event in after[:-1]))
            self.assertEqual(after[-1], ('P', 600, 100))
            self.assertEqual(len([i for i in range(len(trail)) if trail[i:i + 4] == on]), 2)
            self.assertEqual(len([i for i in range(len(trail)) if trail[i:i + 4] == off]), 1)
            for broken in (b'', b'COHHUD 1\nseq 1\n', b'x' * 20000):
                state.write_bytes(broken)
                with self.assertRaises(ValueError):
                    reopen.read_controller_state(state)

    def test_a_look_the_game_started_at_the_heros_entry_is_held_turned_and_ended_as_the_app_does(self):
        # 14.0.1 (client patch 0144). The state says the look is on when the hero is connected: the script
        # keeps it alive with the app's beat at the middle, turns right, and ends it with the look-off chord,
        # a bind of the file the game loaded by itself. Nothing was typed before.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            script, frame, proof = self.probe_script(root)
            names = [action[2] for action in script.ACTIONS]
            (root / 'socket/consoleport-hud.txt').write_bytes(b'COHHUD 1\nseq 3\ngame 1 1\nui 0\nlook 1\nbinds 1\nside 0\nend\n')
            connection = Connection(); clock = [0.0]; sequence = [0]
            def tick(step=2):
                sequence[0] += 1; clock[0] += step
                script.on_frame(connection, frame, proof, sequence[0], [{}, {}, {}], clock[0])
            with mock.patch.object(host.time, 'monotonic', side_effect=lambda: clock[0]), \
                    mock.patch.object(host.time, 'time', side_effect=lambda: 1000000 + clock[0]), \
                    mock.patch.object(host.time, 'sleep', side_effect=lambda seconds: clock.__setitem__(0, clock[0] + seconds)), \
                    mock.patch.object(reopen.time, 'monotonic', side_effect=lambda: clock[0]), \
                    mock.patch.object(reopen.time, 'sleep', side_effect=lambda seconds: clock.__setitem__(0, round(clock[0] + seconds, 3))), \
                    mock.patch.object(host, 'save_png', side_effect=save), \
                    mock.patch.object(character, 'read_rendered_account', return_value=(True, 'whole-account-ocr')), \
                    mock.patch.object(character, 'read_button', side_effect=lambda _f, _e, label, *_args:
                        (((200, 72, 95), 'actual-thorhero-ocr') if label == 'THORHERO' else (None, 'no-help-dialog'))):
                before, after = names.index('entry_look_taken_over_or_over'), names.index('clear_cursor_before_atlas_help')
                for _ in range(200):
                    if script.action == before:
                        connection.sent.clear()
                    tick()
                    if script.action == after: break
                self.assertEqual(script.action, after)
            entry = script.result['controller_probe']['entry']
            self.assertEqual((entry['taken_over'], entry['look_while_held'], entry['state']['look'], entry['state']['binds']), (True, '1', '1', 1))
            self.assertEqual([(row['action'], row['expected'], row['seen'], row['seconds'], row['pointer_events'], row['offset'])
                              for row in script.result['controller_probe']['waits']],
                             [('entry_look_beat_at_the_middle', None, '1', 2.0, 20, 0), ('entry_look_turn_right', None, '1', 2.0, 20, 240),
                              ('entry_look_reported_off', '0', '1', 20.0, 200, 0)])       # this file never says the look ended
            trail = []
            for item in connection.sent:
                if item[0] == 4:
                    trail.append(('K',) + struct.unpack('!BBHI', item)[1::2])
                elif item[0] == 5:
                    trail.append(('P',) + struct.unpack('!BBHH', item)[2:])
            off = [('K', 1, 0xffe3), ('K', 1, 0xffc9), ('K', 0, 0xffc9), ('K', 0, 0xffe3)]
            at = next(i for i in range(len(trail)) if trail[i:i + 4] == off)
            self.assertEqual(at, 41)
            self.assertTrue(all(event[0] == 'P' and event[1] in (400, 401) and event[2] in (300, 301) for event in trail[:20] + trail[40:41]))
            self.assertTrue(all(event[0] == 'P' and event[1] in (640, 641) and event[2] in (300, 301) for event in trail[20:40]))
            self.assertEqual(len(trail), 41 + 4 + 200)
            self.assertFalse(any(event[0] == 'K' for event in trail[:41] + trail[45:]))

    def test_the_return_probe_quits_to_the_list_asks_for_the_other_hero_and_waits_for_the_hero(self):
        for other in (None, (200, 112)):
            with self.subTest(other=other), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                script, frame, proof = self.probe_script(root, other)
                names = [action[2] for action in script.ACTIONS]
                self.assertIn(('command', '/quittocharacterselect', 'type_quit_to_character_list'), script.ACTIONS)
                self.assertLess(names.index('wait_hero_reentered'), names.index('open_stuck_chat'))
                connection = Connection(); clock = [0.0]; sequence = [0]; clicks = []
                def tick(step=2):
                    sequence[0] += 1; clock[0] += step
                    script.on_frame(connection, frame, proof, sequence[0], [{}, {}, {}], clock[0])
                def button(_frame, _evidence, label, step, attempt, region):
                    if label == 'THORHERO': return (200, 72, 95), 'actual-thorhero-ocr'
                    if step == 'dismiss_one_hero_message':
                        return ((400, 330, 90), 'message-ok') if attempt >= 2 else (None, 'not-yet')
                    return None, 'no-help-dialog'
                (root / 'socket/consoleport-hud.txt').write_bytes(b'COHHUD 1\nseq 1\ngame 1 1\nui 0\nend\n')
                with mock.patch.object(host.time, 'monotonic', side_effect=lambda: clock[0]), \
                        mock.patch.object(host.time, 'time', side_effect=lambda: 1000000 + clock[0]), \
                        mock.patch.object(host.time, 'sleep', side_effect=lambda seconds: clock.__setitem__(0, clock[0] + seconds)), \
                        mock.patch.object(reopen.time, 'monotonic', side_effect=lambda: clock[0]), \
                        mock.patch.object(reopen.time, 'sleep', side_effect=lambda seconds: clock.__setitem__(0, round(clock[0] + seconds, 3))), \
                        mock.patch.object(host, 'save_png', side_effect=save), \
                        mock.patch.object(host, 'pointer_click', side_effect=lambda _c, x, y: clicks.append((x, y))), \
                        mock.patch.object(host, 'pointer_move'), \
                        mock.patch.object(character, 'read_rendered_account', return_value=(True, 'whole-account-ocr')), \
                        mock.patch.object(character, 'read_button', side_effect=button):
                    pause = names.index('wait_logout_timer')
                    for _ in range(600):
                        if script.action == names.index('open_quit_chat'): clicks.clear()
                        tick()
                        if script.action == pause: break
                    self.assertEqual(script.action, pause)
                    started = clock[0]
                    while script.action == pause: tick()
                    self.assertGreaterEqual(clock[0] - started, reopen.LOGOUT_TIMER_SECONDS)     # the game's 30 s timer
                    wait = names.index('wait_hero_reentered')
                    for _ in range(200):
                        tick()
                        if script.action == wait: break
                    self.assertEqual(script.action, wait)
                    for _ in range(5): tick()
                    self.assertEqual(script.action, wait)                         # waits for the guest's event
                    proof.reentries.append({'map_id': 1, 'logins_in_session': 2})
                    tick(); self.assertGreater(script.action, wait)
                    done = names.index('open_stuck_chat')
                    for _ in range(40):
                        tick()
                        if script.action == done: break
                    self.assertEqual(script.action, done)
                result = script.result['relog_probe']
                self.assertEqual(result['reentries'][0]['logins_in_session'], 2)
                self.assertEqual([check['found'] for check in result['help_checks']], [False])
                if other is None:
                    self.assertEqual((result['other_hero_asked'], result['message_checks']), (False, []))
                    self.assertEqual(clicks, [(200, 72), (757, 579)])                 # the hero, then Play
                else:
                    # 14.0.4: the plain return asks for nobody else (the switch has its own script). With another
                    # hero in the account the hero's own slot is clicked first (run 47088145838: with the other
                    # hero selected its name was not read), then its read name, then Play.
                    self.assertEqual((result['other_hero_asked'], result['message_checks']), (False, []))
                    self.assertEqual(clicks, [(200, 72), (200, 72), (757, 579)])
                    self.assertLess(names.index('select_own_slot_again'), names.index('preposition_existing_character_again'))
                    self.assertEqual(reopen.ReopenInteraction.HERO_SLOT, (200, 72))
        # A hero that does not come back is a failure with a bound.
        with tempfile.TemporaryDirectory() as temporary:
            script, frame, proof = self.probe_script(Path(temporary))
            script.action = [action[2] for action in script.ACTIONS].index('wait_hero_reentered')
            self.assertTrue(script.probe_wait(frame, proof, 1, 10.0))
            with self.assertRaisesRegex(ValueError, 'did not come back from the character list within 900 seconds'):
                script.probe_wait(frame, proof, 2, 10.0 + reopen.REENTRY_SECONDS)

    def test_the_switch_script_enters_with_the_other_hero_and_comes_back(self):
        """14.0.4 (owner, 2026-12-08: "we need the ability to log out to character screen and play a different character")."""
        with mock.patch.dict(os.environ, {reopen.RELOG_PROBE_ENV: '1'}):
            names = [action[2] for action in reopen.reopen_actions(switch=True)]
            plain = [action[2] for action in reopen.reopen_actions()]
        order = ['type_quit_to_character_list', 'wait_logout_timer', 'select_other_hero', 'play_other_hero',
                 'wait_other_hero_entered', 'type_second_quit_to_character_list', 'wait_second_logout_timer',
                 'select_own_slot_again', 'preposition_existing_character_again', 'play_existing_character_again',
                 'wait_first_hero_entered', 'open_stuck_chat', 'type_ordinary_logout', 'wait_committed_save']
        places = [next(index for index, name in enumerate(names) if name.startswith(step)) for step in order]
        self.assertEqual(places, sorted(places))
        self.assertNotIn('wait_hero_reentered', names)
        self.assertNotIn('select_other_hero', plain)
        self.assertNotIn('dismiss_one_hero_message', names + plain)
        self.assertTrue(issubclass(reopen.SwitchInteraction, reopen.StockTravelReopenInteraction))
        # The guest's events, in order; the script waits for each with a bound.
        with tempfile.TemporaryDirectory() as temporary:
            proof = reopen.ReopenEvents(Path(temporary) / 'events.log', SESSION)
            proof.active, proof.connected_generation, proof.saved_generation = True, 1, 0
            proof.client_pid, proof.character_id = PID, 1
            event = {'type': 'hero_switched', 'session_id': SESSION, 'character_id': 2, 'name': 'HEROTWO', 'account': 'COHLOCAL',
                     'map_id': 1, 'from_character_id': 1, 'from_rows_verified': True, 'switches': 1}
            # 14.0.16: the verified announcement comes first; hero_switched without it is refused.
            with self.assertRaisesRegex(ValueError, 'not announced as verified first'):
                proof.consume(event)
            verified = dict(event, type='hero_switch_verified', format=1, client_pid=PID, same_map=True,
                            created_in_session=False, baseline_character_id=2)
            for wrong in (dict(verified, switches=2), dict(verified, character_id=1), dict(verified, baseline_character_id=1),
                          dict(verified, format=2), dict(verified, account='OTHER'), dict(verified, same_map=None)):
                with self.assertRaisesRegex(ValueError, 'verified hero switch is foreign, incomplete or out of order'):
                    proof.consume(wrong)
            proof.consume(verified)
            with self.assertRaisesRegex(ValueError, 'out of order'):
                proof.consume(verified)                                           # twice before hero_switched
            for wrong in (dict(event, switches=2), dict(event, account='OTHER'), dict(event, name='x')):
                with self.assertRaisesRegex(ValueError, 'foreign or out of order'):
                    proof.consume(wrong)
            with self.assertRaisesRegex(ValueError, 'not announced as verified first'):
                proof.consume(dict(event, character_id=3))
            proof.consume(event)
            proof.consume(dict(verified, character_id=1, name='THORHERO', from_character_id=2, switches=2, baseline_character_id=1))
            proof.consume(dict(event, character_id=1, name='THORHERO', from_character_id=2, switches=2))
            self.assertEqual([(row['from_character_id'], row['character_id']) for row in proof.switches], [(1, 2), (2, 1)])
            proof.consume(dict(event, session_id='0' * 32, switches=9))           # another session's: not this one's
            self.assertEqual(len(proof.switches), 2)

    def test_the_guests_return_event_is_counted_in_order(self):
        with tempfile.TemporaryDirectory() as temporary:
            proof = reopen.ReopenEvents(Path(temporary) / 'events.log', SESSION)
            proof.active, proof.connected_generation, proof.saved_generation = True, 1, 0
            proof.client_pid, proof.character_id = PID, 1
            event = {'type': 'hero_reentered', 'session_id': SESSION, 'character_id': 1, 'name': character.CHARACTER,
                     'account': 'COHLOCAL', 'map_id': 1, 'logins_in_session': 2}
            proof.consume(event)
            self.assertEqual(proof.reentries, [{'map_id': 1, 'logins_in_session': 2}])
            for wrong in (dict(event), dict(event, logins_in_session=4), dict(event, logins_in_session=3, name='Somebody'),
                          dict(event, logins_in_session=3, character_id=2)):
                with self.assertRaisesRegex(ValueError, 'foreign or out of order'):
                    proof.consume(wrong)
            proof.consume(dict(event, logins_in_session=3))
            self.assertEqual(len(proof.reentries), 2)
            proof.consume(dict(event, session_id='0' * 32))                      # another session's: not this one's
            self.assertEqual(len(proof.reentries), 2)

    def test_stock_travel_script_types_mapmove_and_waits_for_each_arrival_with_a_bound(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); finish = root/'finish.json'
            script = reopen.StockTravelReopenInteraction(SESSION, root, finish)
            names = [action[2] for action in script.ACTIONS]
            self.assertLess(names.index('verify_atlas_help_dismissed'), names.index('submit_stock_travel_instance_2'))
            self.assertLess(names.index('wait_stock_arrival_atlas'), names.index('submit_ordinary_stuck'))
            self.assertIn(('command', '/mapmove 101', 'type_stock_travel_instance_2'), script.ACTIONS)
            frame = host.ClientFramebuffer(); frame.pixels[:] = bytes((32,64,96,0))*(800*600)
            frame.request_login_generation = frame.request_connected_generation = 1
            frame.request_relocated_generation = frame.request_saved_generation = 0
            proof = SimpleNamespace(client_pid=PID, character_id=1, login_generation=1, connected_generation=1,
                relocated_generation=0, saved_generation=0, arrivals=[])
            connection = Connection(); clock = [0.0]; sequence = [0]
            def tick(step=2):
                sequence[0] += 1; clock[0] += step
                script.on_frame(connection, frame, proof, sequence[0], [{},{},{}], clock[0])
            with mock.patch.object(host.time, 'monotonic', side_effect=lambda: clock[0]), \
                    mock.patch.object(host.time, 'time', side_effect=lambda: 1000000+clock[0]), \
                    mock.patch.object(host.time, 'sleep', side_effect=lambda seconds: clock.__setitem__(0, clock[0]+seconds)), \
                    mock.patch.object(reopen.time, 'monotonic', side_effect=lambda: clock[0]), \
                    mock.patch.object(host, 'save_png', side_effect=save), \
                    mock.patch.object(character, 'read_rendered_account', return_value=(True, 'whole-account-ocr')), \
                    mock.patch.object(character, 'read_button', side_effect=lambda _f,_e,label,*_args:
                        (((200,72,95), 'actual-thorhero-ocr') if label == 'THORHERO' else (None, 'no-help-dialog'))):
                first = names.index('wait_stock_arrival_instance_2')
                for _ in range(200):
                    tick()
                    if script.action == first: break
                self.assertEqual(script.action, first)
                typed = b''.join(connection.sent)
                self.assertIn(struct.pack('!BBHI', 4, 1, 0, ord('/')), typed)
                for _ in range(5): tick()
                self.assertEqual(script.action, first)                    # waits for the guest
                proof.arrivals.append({'epoch': 1, 'current_map_id': 101, 'from_map_id': 1, 'generated_utc_ms': 1})
                tick(); self.assertGreater(script.action, first)
                second = names.index('wait_stock_arrival_atlas')
                for _ in range(40):
                    tick()
                    if script.action == second: break
                self.assertEqual(script.action, second)
                # Run 44732475821: a return trip the server never heard of is asked for again, twice at most.
                sent_at, enter = script.travel_sent_at, struct.pack('!BBHI', 4, 1, 0, 0xff0d)
                def at(seconds):
                    del connection.sent[:]
                    sequence[0] += 1; clock[0] = sent_at + seconds
                    script.on_frame(connection, frame, proof, sequence[0], [{},{},{}], clock[0])
                    return b''.join(connection.sent)
                first_delay, second_delay = reopen.STOCK_TRAVEL_RESEND_SECONDS
                self.assertEqual(at(first_delay - 1), b'')
                typed = at(first_delay)
                self.assertEqual((typed.count(enter), struct.pack('!BBHI', 4, 1, 0, ord('/')) in typed), (1, False))
                self.assertEqual(at(second_delay - 1), b'')
                typed = at(second_delay + 0.5)
                self.assertEqual(typed.count(enter), 1)
                self.assertEqual([typed.find(struct.pack('!BBHI', 4, 1, 0, ord(letter))) >= 0 for letter in '/mapmove 1'],
                                 [True] * 10)
                self.assertLess(typed.find(struct.pack('!BBHI', 4, 1, 0, ord('/'))), typed.find(enter))
                self.assertEqual(at(second_delay + 200), b'')
                self.assertEqual(script.result['stock_travel_resends'], [
                    {'map_id': 1, 'keys': 'enter', 'seconds_after_submit': float(first_delay)},
                    {'map_id': 1, 'keys': 'command_and_enter', 'seconds_after_submit': second_delay + 0.5}])
                self.assertEqual(script.action, second)
                with self.assertRaisesRegex(ValueError, 'did not arrive within 900 seconds'):
                    tick(reopen.STOCK_TRAVEL_SECONDS)
            self.assertEqual(len(script.result['stock_travel_arrivals']), 1)
            self.assertEqual(script.result['stock_travel_arrivals'][0]['current_map_id'], 101)
            self.assertEqual(len(script.result['travel_help_checks']), 1)

    def test_with_a_spare_zone_server_the_first_trip_waits_for_it_to_be_warm_with_a_bound(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plain = reopen.StockTravelReopenInteraction(SESSION, root, root/'finish.json')
            self.assertIsNone(plain.spare_wait)
            self.assertNotIn('spare_zone_wait', plain.result)
            names = [action[2] for action in plain.ACTIONS]
            travel = names.index('open_travel_chat_instance_2')
            plain.action = travel
            self.assertFalse(plain.holding_for_spare(SimpleNamespace(spare_status=None), 5.0))
            for status, waited, expected in (('warm', 40.0, 'warm'), (None, reopen.SPARE_WARM_SECONDS, None),
                                             ('loading', reopen.SPARE_WARM_SECONDS + 1.0, 'loading')):
                with self.subTest(status=status), mock.patch.dict(reopen.os.environ, {'COH_SPARE_ZONE': '1'}):
                    script = reopen.StockTravelReopenInteraction(SESSION, root, root/'finish.json')
                    proof = SimpleNamespace(spare_status=None)
                    script.action = travel - 1
                    self.assertFalse(script.holding_for_spare(proof, 1.0))        # not at the trip yet
                    script.action = travel
                    self.assertTrue(script.holding_for_spare(proof, 10.0))
                    proof.spare_status = 'loading'
                    self.assertTrue(script.holding_for_spare(proof, 20.0))
                    proof.spare_status = status
                    self.assertFalse(script.holding_for_spare(proof, 10.0 + waited))
                    self.assertEqual(script.result['spare_zone_wait'], {'waited_seconds': waited,
                        'status_at_travel': expected, 'bound_seconds': reopen.SPARE_WARM_SECONDS})
                    proof.spare_status = 'loading'                                # decided once
                    self.assertFalse(script.holding_for_spare(proof, 11.0 + waited))
            path = root/'events'
            path.write_text(''.join(json.dumps(item)+'\n' for item in events()[:3] + [
                {'type': 'character_spare_zone', 'session_id': SESSION, 'status': 'loading', 'ordinal': 1},
                {'type': 'character_spare_zone', 'session_id': '0'*32, 'status': 'warm', 'ordinal': 1},
                {'type': 'character_spare_zone', 'session_id': SESSION, 'status': 'unknown', 'ordinal': 1}]))
            proof = reopen.StockTravelReopenEvents(path, SESSION); proof.poll()
            self.assertEqual(proof.spare_status, 'loading')

    def test_recovery_wait_is_bounded_and_delivered_receipt_follows_final_return_release(self):
        for fail in (False, True):
            with self.subTest(fail=fail), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary); receipt = root/'character-relocation.json'
                script = reopen.ReopenInteraction(SESSION, root, root/'finish.json')
                script.ready_at = 0
                script.action = next(i for i,a in enumerate(script.ACTIONS) if a[2] == 'submit_ordinary_stuck')
                frame = host.ClientFramebuffer(); script.frame_generation = frame.generation
                proof = SimpleNamespace(client_pid=PID, character_id=1, relocated_generation=0)
                class CheckConnection(Connection):
                    def sendall(self, data):
                        self.assert_receipt = receipt.exists()
                        if fail and data == struct.pack('!BBHI',4,0,0,0xff0d): raise BrokenPipeError('lost release')
                        super().sendall(data)
                connection = CheckConnection()
                with mock.patch.object(host.time, 'sleep'), mock.patch.object(host.time, 'monotonic', return_value=5), \
                        mock.patch.object(host, 'save_png', side_effect=save):
                    if fail:
                        with self.assertRaises(BrokenPipeError): script.on_frame(connection, frame, proof, 1, [{},{},{}], 5)
                    else:
                        script.on_frame(connection, frame, proof, 1, [{},{},{}], 5)
                        self.assertFalse(connection.assert_receipt)
                        with self.assertRaisesRegex(ValueError, 'within 180 seconds'):
                            script.on_frame(connection, frame, proof, 2, [{},{},{}], 185)
                self.assertEqual(receipt.exists(), not fail)

    def test_optional_help_dismissal_requires_rendered_button_and_absent_final_popup(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            script = reopen.ReopenInteraction(SESSION, root, root/'finish.json')
            frame = host.ClientFramebuffer(); proof = SimpleNamespace(client_pid=PID)
            connection = Connection()
            with mock.patch.object(character, 'read_button', side_effect=[((512,474,95),'actual-ok'),
                        (None,'dialog-absent'), ((512,474,95),'still-open')]):
                self.assertTrue(script.custom_action('optional_ocr_move',None,'check_atlas_help_1',
                    connection,frame,proof,5,10))
                self.assertEqual(connection.sent, [struct.pack('!BBHH',5,0,512,474)])
                with mock.patch.object(host.time, 'sleep'):
                    script.custom_action('optional_ocr_click',None,'dismiss_atlas_help_1',connection,frame,proof,7,14)
                self.assertIn(struct.pack('!BBHH',5,1,512,474), connection.sent)
                connection.sent.clear()
                script.custom_action('optional_ocr_move',None,'check_atlas_help_2',connection,frame,proof,9,18)
                script.custom_action('optional_ocr_click',None,'dismiss_atlas_help_2',connection,frame,proof,11,22)
                self.assertEqual(connection.sent, [])
                with self.assertRaisesRegex(ValueError, 'three bounded'):
                    script.custom_action('modal_clear',None,'verify_atlas_help_dismissed',connection,frame,proof,13,26)
            self.assertFalse((root/'character-relocation.json').exists())

    def test_continuity_rejects_changed_full_snapshot_profiles_and_character_identity(self):
        saved = {'character_id':1, 'auth_id':7, 'snapshot_sha256':'a'*64,
            'table_sha256': {'ents':'b'*64,'ents2':'c'*64,'powers':'d'*64,'costumeparts':'e'*64},
            'row_counts': {'ents':1,'ents2':1,'powers':7,'costumeparts':14}}
        created = {'session_id':PREVIOUS, 'character_creation':saved, 'cleanup_complete':True,
                   'cleanup':{'postgres_graceful':True,'wine_prefix_stopped':True,'owned_processes_reaped':True}}
        reopened = {'session_id':SESSION, 'character_reopen':dict(saved, baseline=copy.deepcopy(saved)),
                    'local_login':{'profile_reused':True}}
        reopen.validate_continuity(created, reopened, {'profile_inode':1}, {'profile_inode':1})
        for field, value in [('snapshot_sha256','f'*64),('character_id',2),('auth_id',8)]:
            invalid = copy.deepcopy(reopened); invalid['character_reopen']['baseline'][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                reopen.validate_continuity(created, invalid, {}, {})
        with self.assertRaisesRegex(ValueError, 'profile was replaced'):
            reopen.validate_continuity(created, reopened, {'profile_inode':1}, {'profile_inode':2})
        invalid = copy.deepcopy(reopened); invalid['session_id'] = PREVIOUS
        with self.assertRaisesRegex(ValueError, 'session identity'): reopen.validate_continuity(created, invalid, {}, {})


if __name__ == '__main__': unittest.main()
