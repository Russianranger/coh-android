"""0.13.87: several heroes in the one local account, chosen (or made) in the game's own character list.

Owner, 2026-11-25: "every account can create multiple characters - I don't like the whole
'switch hero' method". Until now a session followed exactly container 1 of the account; a second
hero made in the character list stopped the session and the saved game was refused afterwards.
A Play session now reads every saved hero before login, expects the one played last, and follows
whichever hero enters the game: another saved hero keeps the reopen's checks under its own ID, a
new hero turns the session into a creation.
"""
import copy
import os
from pathlib import Path
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'android/guest'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import character_reopen_diagnostic as reopen
import character_session_budget as budget
import character_zoning as zoning
import local_character_server as server
import zone_travel
import test_dynamic_initial_map as dynamic_tests
import test_saved_map_startup as saved
import test_stock_travel as stock
from test_character_server import fixture

SESSION = saved.SESSION


def ready_line(name, map_id, utc_ms, port=7001):
    return ('ARMPORT_CLIENT_READY_V1 utc_ms=%d map_id=%d port=%d name="%s" auth="COHLOCAL"\r\n'
            % (utc_ms, map_id, port, name)).encode()


class SeveralHeroesTests(unittest.TestCase):
    def test_the_save_proof_names_the_hero_s_class(self):
        # 0.13.88: for the report (and CI's Primalist probe); never a reason to fail a save.
        owner = SimpleNamespace(schema={'expected_attributes': {'attributes': [
            {'id': 1, 'name': 'race'}, {'id': 2, 'name': 'class_scrapper'}, {'id': 3, 'name': 'class_primalist'}]}})
        name = lambda rows: server.LocalCharacterServer.saved_class_name(owner, rows)
        self.assertEqual(name({'ents': [{'class': 3}]}), 'class_primalist')
        self.assertEqual(name({'ents': [{'class': 2}]}), 'class_scrapper')
        for rows in ({'ents': [{'class': 9}]}, {'ents': [{}]}, {'ents': []}, {}, None):
            self.assertIsNone(name(rows))

    instance = saved.SavedMapStartupTests.instance
    dynamic = dynamic_tests.DynamicInitialMapTests.dynamic
    layer = dynamic_tests.DynamicInitialMapTests.layer
    serve = dynamic_tests.DynamicInitialMapTests.serve

    def setUp(self):
        self.addCleanup(server.reset_character)
        waiting = patch.object(zoning, 'NEW_HERO_ROW_SECONDS', 0)
        waiting.start()
        self.addCleanup(waiting.stop)

    def tearDown(self):
        for map_id in [m for m in zoning.MAPS if m not in (1, 5, 101)]:
            del zoning.MAPS[map_id]

    def heroes(self, value, *, second_map=1, second_last='2026-11-20 10:00:00', first_last='2026-11-25 10:00:00'):
        """Hero 1 (THORHERO) keeps the fixture's zone; hero 2 (Second Hero) is saved in second_map."""
        rows2 = copy.deepcopy(self.rows)
        for values in rows2.values():
            for row in values:
                row['containerid'] = 2
        rows2['ents'][0]['name'] = 'Second Hero'
        self.all_rows = {1: self.rows, 2: rows2}
        self.inventory.append({key: rows2['ents'][0][key] for key in server.evidence.IDENTITY_FIELDS})
        self.positions = {1: self.saved_position,
                          2: dict(containerid=2, mapid=None, staticmapid=second_map, posx=1.0, posy=2.0, posz=3.0)}
        self.last = {1: first_last, 2: second_last}
        value.schema['expected_tables'] = {'ents': ['containerid', 'active', 'lastactive', 'staticmapid', 'authname']}

        def selected(table, fields, keys, where='TRUE'):
            ids = [int(part) for part in where.replace('containerid IN (', '').replace('containerid=', '')
                   .rstrip(')').split(',')] if where != 'TRUE' else sorted(self.all_rows)
            if fields == ('containerid', 'mapid', 'staticmapid', 'posx', 'posy', 'posz'):
                return [copy.deepcopy(self.positions[i]) for i in ids]
            if fields == ('containerid', 'lastactive'):
                return [{'containerid': i, 'lastactive': self.last[i]} for i in ids]
            if fields == ('containerid', 'authname', 'staticmapid'):
                return [{'containerid': row['containerid'], 'authname': row['authname'],
                         'staticmapid': self.positions[row['containerid']]['staticmapid']} for row in self.inventory]
            return [copy.deepcopy(row) for i in ids for row in self.all_rows[i][table]]
        value.sql_rows = Mock(side_effect=selected)
        return rows2

    def test_every_saved_hero_is_read_before_login_and_the_one_played_last_is_expected(self):
        value = self.instance(5)
        self.heroes(value)
        value.capture_baseline()
        self.assertEqual(sorted(value.hero_baselines), [1, 2])
        self.assertEqual((value.CHARACTER_ID, server.HERO_ID, server.CHARACTER), (1, 1, 'THORHERO'))
        heroes = value.creation_report['heroes']
        self.assertEqual((heroes['count'], heroes['order'], heroes['expected_character_id']), (2, [1, 2], 1))
        self.assertEqual(value.active_map_id, 5)
        self.assertEqual(value.creation_report['baseline']['character_id'], 1)
        ready = [call.kwargs for call in value.ctx.event.call_args_list if call.args == ('existing_character_ready',)]
        self.assertEqual((ready[0]['character_id'], ready[0]['hero_count']), (1, 2))
        # 14.0.21: why it is the expected one, and the saved heroes by name for the app's Play tab.
        self.assertEqual((heroes['expected_by'], heroes['player_choice']), ('last_played', None))
        told = [call.kwargs for call in value.ctx.event.call_args_list if call.args == ('saved_heroes',)]
        self.assertEqual(len(told), 1)
        self.assertEqual((told[0]['heroes'], told[0]['expected_character_id'], told[0]['expected_by']),
                         ([{'id': 1, 'name': 'THORHERO'}, {'id': 2, 'name': 'Second Hero'}], 1, 'last_played'))

    def test_the_hero_picked_on_the_play_tab_is_expected_instead_of_the_one_played_last(self):
        # Thor, 2026-12-23: the zone made ready while the game started was another hero's in four
        # sessions of four (the owner plays a different hero each time).
        from unittest.mock import patch
        value = self.instance(5)
        self.heroes(value, second_map=5)
        with patch.dict(os.environ, {server.EXPECTED_HERO_ENV: '2'}):
            value.capture_baseline()
        heroes = value.creation_report['heroes']
        self.assertEqual((heroes['order'], heroes['expected_character_id'], heroes['expected_by'], heroes['player_choice']),
                         ([2, 1], 2, 'player_choice', 2))
        self.assertEqual((value.CHARACTER_ID, server.CHARACTER), (2, 'Second Hero'))
        told = [call.kwargs for call in value.ctx.event.call_args_list if call.args == ('saved_heroes',)][0]
        self.assertEqual(([row['id'] for row in told['heroes']], told['expected_character_id'], told['expected_by']), ([2, 1], 2, 'player_choice'))

    def test_a_choice_that_is_no_saved_hero_changes_nothing(self):
        from unittest.mock import patch
        for text in ('', '0', '7', '-1', '1.0', 'two', '01', '12345678901'):
            with self.subTest(choice=text), patch.dict(os.environ, {server.EXPECTED_HERO_ENV: text}):
                value = self.instance(5)
                self.inventory[:] = self.inventory[:1]
                self.heroes(value)
                value.capture_baseline()
                heroes = value.creation_report['heroes']
                self.assertEqual((heroes['order'], heroes['expected_character_id'], heroes['expected_by']), ([1, 2], 1, 'last_played'))
                self.assertEqual(heroes['player_choice'], 7 if text == '7' else None)
        self.assertIsNone(server.expected_hero_choice() if server.EXPECTED_HERO_ENV not in os.environ else None)
        # Played last: the other hero is expected and its zone is the one prepared.
        other = self.instance(5)
        self.heroes(other, second_last='2026-11-26 09:00:00')
        other.capture_baseline()
        self.assertEqual((other.CHARACTER_ID, server.HERO_ID, server.CHARACTER), (2, 2, 'Second Hero'))
        self.assertEqual(other.active_map_id, 1)
        self.assertEqual(other.creation_report['before_character_id'], 2)
        self.assertEqual(other.creation_report['heroes']['order'], [2, 1])

    def test_two_heroes_with_one_name_or_another_account_are_refused(self):
        value = self.instance(5)
        rows2 = self.heroes(value)
        self.inventory[1]['name'] = rows2['ents'][0]['name'] = 'THORHERO'
        with self.assertRaisesRegex(server.base.DiagnosticError, 'differs from the accepted local account'):
            value.capture_baseline()
        value = self.instance(5)
        rows2 = self.heroes(value)
        self.inventory[1]['authname'] = 'OTHER'
        with self.assertRaisesRegex(server.base.DiagnosticError, 'saved heroes of the one COHLOCAL account'):
            value.capture_baseline()

    def chosen(self, *, second_map=1):
        """A launch that expects hero 1 (King's Row); the game asks for hero 2's zone and hero 2 enters it."""
        value = self.dynamic(5)
        self.heroes(value, second_map=second_map)
        value.capture_baseline()
        sup = self.layer(value)
        value._activate = Mock(wraps=lambda map_id: setattr(value, 'active_map_id', map_id)
                               or value.creation_report.update(map_id=map_id))
        return value, sup

    def test_the_game_may_start_another_saved_hero_s_zone_and_nothing_else(self):
        value, sup = self.chosen()
        # A zone no saved hero is in stays refused (owner: no Atlas Park unless the character is there).
        value.created_hero_supported = Mock(return_value=False)
        self.assertEqual(value.zone_policy.decide(stock.record(101, 3, 1))[0], 'start')   # Atlas Park instance 2: hero 2's zone
        value, sup = self.chosen()
        value.created_hero_supported = Mock(return_value=False)
        self.assertEqual(value.zone_policy.decide(stock.record(5, 3, 1))[0], 'start')     # the expected hero's own
        value, sup = self.chosen(second_map=5)
        value.created_hero_supported = Mock(return_value=False)
        self.assertEqual(value.zone_policy.decide(stock.record(1, 3, 1)), ('delink', 'not_the_saved_zone'))

    def test_another_saved_hero_entering_the_game_becomes_the_session_s_hero(self):
        value, sup = self.chosen()
        launched = self.serve(value, sup, 1, 9, 3, ready=True)
        initial = value.dynamic_initial()
        self.assertEqual((initial['zone_choice'], initial['launch_expected_map_id'], initial['expected_map_id']),
                         ('another_saved_hero', 5, 1))
        value.tick_dynamic_initial()
        self.assertEqual(value.active_map_id, 1)
        # Nobody has resumed yet: nothing changes.
        self.assertFalse(value.observe_chosen_hero())
        value.maps[1]['process'].output = bytearray(ready_line('Second Hero', 1, launched + 5000))
        value.current_logs = Mock(return_value=[])
        self.assertEqual(value.entered_heroes(), [('Second Hero', 1)])
        self.assertTrue(value.observe_chosen_hero())
        self.assertEqual((value.CHARACTER_ID, server.HERO_ID, server.CHARACTER), (2, 2, 'Second Hero'))
        proof = value.creation_report
        self.assertEqual((proof['before_character_id'], proof['baseline_character_id'], proof['name']),
                         (2, 2, 'Second Hero'))
        self.assertEqual(proof['baseline']['saved_position'], self.positions[2])
        self.assertIs(value.baseline_snapshot, value.hero_baselines[2]['snapshot'])
        self.assertEqual((proof['heroes']['chosen_character_id'], proof['heroes']['choice']), (2, 'another_saved_hero'))
        self.assertEqual(value.active_map_id, 1)        # the zone the game started is kept
        self.assertEqual(value.zoning_report['saved_startup']['map_id'], 1)
        events = [call.kwargs for call in value.ctx.event.call_args_list if call.args == ('session_hero',)]
        self.assertEqual([(row['character_id'], row['name'], row['created_in_session']) for row in events],
                         [(2, 'Second Hero', False)])
        # The session's row among the two, and the unchanged inventory, are what the reopen checks.
        identity = value.session_identity(copy.deepcopy(self.inventory))
        self.assertEqual(identity['containerid'], 2)
        value.auth_id = identity['authid']
        value.verify_current_identity(identity, copy.deepcopy(self.inventory))
        # It cannot change again, and not after the hero is in the game.
        self.assertFalse(value.observe_chosen_hero())
        proof['connected_on_atlas'] = True
        with self.assertRaisesRegex(server.base.DiagnosticError, 'cannot change after it entered the game'):
            value.use_hero_baseline(1, chosen=True)

    # ---- 0.13.94: a hero deleted in the game's character list ----------------------------------

    @staticmethod
    def delete_log(*heroes, name='logs/dbserver/delete_2026-11-29-05-00-00.log'):
        return [(name, ''.join('261129 05:23:%02d 0 127.0.0.1 account "COHLOCAL" deleted "%s" (%d)\n'
                               % (index, hero, identifier) for index, (identifier, hero) in enumerate(heroes)))]

    def deleting(self, value, *identifiers, logs=None):
        """The account's rows without those heroes, read through the session's own inventory()."""
        names = {row['containerid']: row['name'] for row in self.inventory}
        self.inventory[:] = [row for row in self.inventory if row['containerid'] not in identifiers]
        value.current_logs = Mock(return_value=self.delete_log(*[(i, names[i]) for i in identifiers])
                                  if logs is None else logs)
        del value.inventory
        plain = patch.object(server.LocalCharacterServer, 'inventory', lambda owner: copy.deepcopy(self.inventory))
        plain.start()
        self.addCleanup(plain.stop)

    def test_the_dbserver_s_delete_lines_are_read_whole(self):
        logs = self.delete_log((2, 'Second Hero'), (7, 'Prima'))
        self.assertEqual(server.delete_records(logs), [(2, 'Second Hero'), (7, 'Prima')])
        # Another log, another account, a line without its end, an ID that is not one.
        self.assertEqual(server.delete_records(self.delete_log((2, 'Second Hero'), name='logs/dbserver/debug_x.log')), [])
        self.assertEqual(server.delete_records([('delete_1.log',
            '261129 05:23:00 0 127.0.0.1 account "OTHER" deleted "Second Hero" (2)\n'
            '261129 05:23:01 0 127.0.0.1 account "COHLOCAL" deleted "Zero" (0)\n'
            '261129 05:23:02 0 127.0.0.1 account "COHLOCAL" deleted "Cut" (3)')]), [])

    def test_a_hero_deleted_in_the_character_list_leaves_the_baseline(self):
        value, sup = self.chosen()
        self.assertEqual(value.other_hero_zone(101), 'another_saved_hero')
        self.deleting(value, 2)
        self.assertEqual([row['containerid'] for row in value.inventory()], [1])
        self.assertEqual(([row['containerid'] for row in value.baseline], sorted(value.hero_baselines)), ([1], [1]))
        heroes = value.creation_report['heroes']
        self.assertEqual((heroes['count'], heroes['order'], heroes['expected_character_id']), (1, [1], 1))
        self.assertEqual(heroes['deleted'], [{'character_id': 2, 'name': 'Second Hero', 'was_the_expected_hero': False}])
        self.assertEqual(heroes['deleted_policy'], server.DELETED_HEROES_POLICY)
        self.assertEqual(value.creation_report['baseline_character_count'], 1)
        events = [call.kwargs for call in value.ctx.event.call_args_list if call.args == ('hero_deleted',)]
        self.assertEqual([(row['character_id'], row['name'], row['saved_heroes_left']) for row in events],
                         [(2, 'Second Hero', 1)])
        # The expected hero is still the session's, and the reopen's checks hold against one hero.
        self.assertEqual((value.CHARACTER_ID, server.CHARACTER), (1, 'THORHERO'))
        identity = value.session_identity(value.inventory())
        value.auth_id = identity['authid']
        value.verify_current_identity(identity, value.inventory())
        self.assertEqual(len(heroes['deleted']), 1)             # read again: nothing more happens
        # The zone of a hero that is gone is no longer one the game may ask for.
        value.created_hero_supported = Mock(return_value=False)
        self.assertIsNone(value.other_hero_zone(101))

    def test_a_hero_gone_without_the_dbserver_s_line_is_refused(self):
        value, sup = self.chosen()
        self.deleting(value, 2, logs=self.delete_log((2, 'Someone Else'), (3, 'Second Hero')))
        with patch.object(server, 'DELETE_RECORD_SECONDS', 0):
            with self.assertRaisesRegex(server.base.DiagnosticError, "gone without the DbServer's record"):
                value.inventory()
        self.assertEqual(sorted(value.hero_baselines), [1, 2])
        self.assertNotIn('deleted', value.creation_report['heroes'])

    def test_the_delete_line_may_be_a_moment_behind_the_rows(self):
        value, sup = self.chosen()
        self.deleting(value, 2)
        value.current_logs = Mock(side_effect=[[], [], self.delete_log((2, 'Second Hero'))])
        with patch.object(server.time, 'sleep') as slept:
            self.assertEqual(len(value.inventory()), 1)
        self.assertEqual(slept.call_count, 2)
        self.assertEqual(sorted(value.hero_baselines), [1])

    def test_no_hero_may_go_after_the_session_s_hero_entered_and_never_all_of_them(self):
        value, sup = self.chosen()
        value.creation_report['connected_on_atlas'] = True
        self.deleting(value, 2)
        with self.assertRaisesRegex(server.base.DiagnosticError, 'disappeared after the session'):
            value.inventory()
        value, sup = self.chosen()
        self.deleting(value, 1, 2)
        with self.assertRaisesRegex(server.base.DiagnosticError, 'Every saved hero is gone'):
            value.inventory()

    def test_the_expected_hero_deleted_and_the_other_one_enters(self):
        value, sup = self.chosen()
        launched = self.serve(value, sup, 1, 9, 3, ready=True)
        value.tick_dynamic_initial()
        value.maps[1]['process'].output = bytearray(ready_line('Second Hero', 1, launched + 5000))
        self.deleting(value, 1)
        self.assertTrue(value.observe_chosen_hero())
        heroes = value.creation_report['heroes']
        self.assertEqual(heroes['deleted'], [{'character_id': 1, 'name': 'THORHERO', 'was_the_expected_hero': True}])
        self.assertEqual((heroes['count'], heroes['chosen_character_id'], heroes['choice']), (1, 2, 'another_saved_hero'))
        self.assertEqual((value.CHARACTER_ID, server.CHARACTER), (2, 'Second Hero'))
        identity = value.session_identity(value.inventory())
        self.assertEqual(identity['containerid'], 2)
        value.auth_id = identity['authid']
        value.verify_current_identity(identity, value.inventory())

    def test_a_hero_in_a_zone_it_is_not_saved_in_is_refused(self):
        value, sup = self.chosen()
        launched = self.serve(value, sup, 1, 9, 3, ready=True)
        value.tick_dynamic_initial()
        # The expected hero (saved in King's Row) resumes in Atlas Park: nothing of this is accepted.
        value.baseline_snapshot = value.hero_baselines[1]['snapshot']
        value.creation_report['existing_character_verified'] = True
        with self.assertRaisesRegex(server.base.DiagnosticError, 'not the saved zone'):
            value.connection_metadata()

    def test_the_zone_started_beside_the_client_makes_way_for_the_chosen_hero_s_zone(self):
        # 14.0.13: started before the fixture's own environment patch and stopped after it (cleanups run
        # last first). As a `with` around the fixture it ended first, and the fixture's patch then
        # put COH_EARLY_ZONE=1 back for every test that ran later (found by running suites in another order).
        early = patch.dict('os.environ', {zoning.EARLY_ZONE_ENV: '1'})
        early.start(); self.addCleanup(early.stop)
        if True:
            value, sup = self.chosen()
            process = Mock(); process.poll.return_value = None

            def spawn(target, **keywords):
                value.maps[target] = dict(stock.owned(ready=False), launch_utc_ms=int(time.time() * 1000),
                                          launch_monotonic=time.monotonic())
                value.maps[target]['process'].process = process
            value._spawn_map = Mock(side_effect=spawn)
            with patch.object(zoning, 'available_memory_mib', return_value=9000):
                record = value.start_early_zone()
            self.assertTrue(record['started'])
            self.assertEqual(sorted(value.maps), [5])
            # The game asks for hero 2's Atlas Park: King's Row, never asked for, is stopped.
            self.assertEqual(value.admit_zone_request(1), None)
            self.assertEqual(sorted(value.maps), [])
            process.terminate.assert_called_once_with()
            self.assertEqual((record['ended'], record['stopped_for_map_id']), (True, 1))
            self.assertEqual(value.dynamic_initial()['zone_servers_before_enter_game'], 0)

    def test_a_loaded_zone_beside_the_client_stays_and_the_chosen_hero_s_zone_becomes_the_session_s(self):
        # 14.0.13: started before the fixture's own environment patch and stopped after it (cleanups run
        # last first). As a `with` around the fixture it ended first, and the fixture's patch then
        # put COH_EARLY_ZONE=1 back for every test that ran later (found by running suites in another order).
        early = patch.dict('os.environ', {zoning.EARLY_ZONE_ENV: '1'})
        early.start(); self.addCleanup(early.stop)
        if True:
            value, sup = self.chosen()

            def spawn(target, **keywords):
                value.maps[target] = dict(stock.owned(ready=False), launch_utc_ms=int(time.time() * 1000),
                                          launch_monotonic=time.monotonic())
            value._spawn_map = Mock(side_effect=spawn)
            with patch.object(zoning, 'available_memory_mib', return_value=9000):
                self.assertTrue(value.start_early_zone()['started'])
            # King's Row is ready before anyone pressed Enter Game: it is the session's zone for now.
            value.maps[5]['ready'] = True
            value.tick_dynamic_initial()
            initial = value.dynamic_initial()
            self.assertEqual((initial['activated'], value.active_map_id), (True, 5))
            # A zone no hero is saved in is still refused; hero 2's Atlas Park starts beside King's Row.
            value.created_hero_supported = Mock(return_value=False)
            self.assertEqual(value.admit_zone_request(36), 'not_the_saved_zone')
            self.assertEqual(value.admit_zone_request(5), None)
            self.assertEqual(value.admit_zone_request(1), None)
            self.assertEqual((initial['zone_choice'], initial['chosen_zone_map_id'], sorted(value.maps)),
                             ('another_saved_hero', 1, [5]))
            launched = int(time.time() * 1000)
            value.maps[1] = dict(stock.owned(ready=True), launch_utc_ms=launched, launch_monotonic=time.monotonic())
            value.maps[1]['process'].output = bytearray(ready_line('Second Hero', 1, launched + 4000))
            value.maps[5]['process'].output = bytearray()
            value.current_logs = Mock(return_value=[])
            self.assertTrue(value.observe_chosen_hero())
            # 14.0.12 (Thor 14.0.11): the zone nobody entered and the game never asked for goes at once.
            self.assertEqual((value.CHARACTER_ID, value.active_map_id, sorted(value.maps)), (2, 1, [1]))
            self.assertEqual(([item['map_id'] for item in value.stopping], value.stock['evictions'][-1]['reason'],
                              initial['unused_early_zone_stopped']),
                             ([5], 'the_player_chose_a_hero_in_another_zone', True))
            self.assertEqual((initial['map_id'], initial['expected_map_id'], initial['left_loaded_zone_map_id']), (1, 1, 5))
            value.verify_initial_connection(initial)
            self.assertEqual(value.ready_floor_ms, launched - 999)

    def test_a_hero_made_in_the_character_list_turns_the_session_into_its_creation(self):
        value, sup = self.chosen(second_map=5)        # both saved heroes are in King's Row
        created = dict(self.inventory[0], containerid=3, name='New Hero')
        # The game asks for Atlas Park before the new row is visible: refused; once it is there, started.
        with patch.object(zoning, 'NEW_HERO_ROW_SECONDS', 0):
            self.assertEqual(value.zone_policy.decide(stock.record(1, 3, 1)), ('delink', 'not_the_saved_zone'))
        self.inventory.append(created)
        self.positions[3] = dict(containerid=3, mapid=1, staticmapid=1, posx=0.0, posy=0.0, posz=0.0)
        launched = self.serve(value, sup, 1, 9, 3, ready=True)
        self.assertEqual(value.dynamic_initial()['zone_choice'], 'new_hero')
        value.tick_dynamic_initial()
        value.maps[1]['process'].output = bytearray(ready_line('New Hero', 1, launched + 5000))
        value.current_logs = Mock(return_value=[])
        self.assertTrue(value.observe_chosen_hero())
        self.assertIsInstance(value, zoning.LocalCharacterZoningCreatedHeroServer)
        self.assertEqual((value.CHARACTER_ID, server.HERO_ID, server.CHARACTER), (3, 3, 'New Hero'))
        proof = value.creation_report
        self.assertIs(value.ctx.report['character_reopen'], proof)
        self.assertEqual((proof['created_in_session'], proof['operation'], proof['saved_heroes_at_start']),
                         (True, 'hero_created_in_the_character_list', 2))
        for key in ('before_character_id', 'baseline_character_id', 'existing_character_verified', 'baseline'):
            self.assertNotIn(key, proof)
        self.assertFalse(value.requires_saved_character)
        # A creation's checks: the new row is the only change, and the saved heroes are the baseline.
        identity = value.session_identity(copy.deepcopy(self.inventory))
        self.assertEqual(identity, created)
        value.auth_id = created['authid']
        value.verify_current_identity(identity, copy.deepcopy(self.inventory))
        metadata = value.connection_metadata()
        self.assertEqual((metadata['created_in_session'], metadata['stock_travel'], metadata['starting_zone_map_id']),
                         (True, True, 1))
        with self.assertRaisesRegex(server.base.DiagnosticError, 'More than one character exists'):
            value.session_identity(self.inventory + [dict(created, containerid=4, name='Fourth')])
        events = [call.kwargs for call in value.ctx.event.call_args_list if call.args == ('session_hero',)]
        self.assertEqual([(row['character_id'], row['created_in_session']) for row in events], [(3, True)])

    def test_the_orchestrator_reads_a_created_hero_s_proof_as_a_creation(self):
        server.bind_hero('New Hero', 3)
        proof = {'session_id': SESSION, 'name': 'New Hero', 'account': 'COHLOCAL', 'character_id': 3,
                 'auth_id': 77, 'map_id': 1, 'connected_on_atlas': True, 'connected_on_supported_map': True,
                 'zoning_enabled': True, 'stock_travel': True, 'created_in_session': True}
        diagnostic = reopen.ZoningCharacterReopenDiagnostic
        self.assertTrue(diagnostic.identity_verified(proof, SESSION))
        self.assertFalse(diagnostic.identity_verified(dict(proof, character_id=1), SESSION))
        self.assertFalse(diagnostic.identity_verified(dict(proof, created_in_session=False), SESSION))
        self.assertFalse(diagnostic.proof_verified(proof, SESSION))
        saved_proof = dict(proof, verified=True, committed_sql_verified=True, requested_logout_observed=True,
                           logout_timer_observed=True, disconnected_before_sql=True, forced_stop_before_save=False)
        self.assertTrue(diagnostic.proof_verified(saved_proof, SESSION))
        data = diagnostic.connected_event_data(SimpleNamespace(), proof)
        self.assertEqual((data['created_in_session'], data['stock_travel'], data['map_name']), (True, True, 'Atlas Park'))
        self.assertNotIn('reopen_verified', data)
        self.assertEqual(diagnostic.saved_event_data(SimpleNamespace(), saved_proof)['map_id'], 1)

    def test_a_first_creation_follows_the_one_new_row_not_a_saved_hero(self):
        # Heroes probe 45784712557: the zoning creation inherited the reopen's rule (the session's
        # saved hero among an unchanged inventory) and refused the first hero ever created.
        first = {'containerid': 1, 'authid': 77, 'authname': 'COHLOCAL', 'name': 'THORHERO'}
        second = dict(first, containerid=2, name='HEROTWO')
        for cls in (zoning.LocalCharacterZoningCreationServer, zoning.LocalCharacterZoningCreatedHeroServer):
            value = SimpleNamespace(baseline=[], CHARACTER_ID=1)
            self.assertIsNone(cls.session_identity(value, []))
            self.assertEqual(cls.session_identity(value, [first]), first)
            self.assertIs(cls.observe_chosen_hero(value), False)
            value.baseline = [first]
            self.assertEqual(cls.session_identity(value, [first, second]), second)
            with self.assertRaisesRegex(server.base.DiagnosticError, 'More than one character'):
                cls.session_identity(value, [first, second, dict(first, containerid=3, name='THREE')])
        # A reopen keeps its own rule.
        self.assertIsNot(zoning.LocalCharacterZoningServer.session_identity,
                         zoning.LocalCharacterZoningCreationServer.session_identity)

    def test_every_check_of_the_hero_s_id_follows_the_session_s_hero(self):
        server.bind_hero('Second Hero', 2)
        proof = {'session_id': SESSION, 'name': 'Second Hero', 'account': 'COHLOCAL', 'character_id': 2,
                 'auth_id': 77, 'map_id': 1, 'before_character_id': 2, 'baseline_character_id': 2,
                 'zoning_enabled': True, 'connected_on_atlas': True, 'connected_on_supported_map': True,
                 'existing_character_verified': True, 'reopen_verified': True, 'preserved_existing_identity': True,
                 'native_client_ready_observed': True}
        self.assertTrue(zoning.character_identity(proof, SESSION))
        self.assertFalse(zoning.character_identity(dict(proof, character_id=1), SESSION))
        self.assertFalse(zoning.character_identity(dict(proof, baseline_character_id=1), SESSION))
        server.reset_character()
        self.assertEqual(server.HERO_ID, 1)
        self.assertFalse(zoning.character_identity(proof, SESSION))
        # The first name binds the session; a different hero needs the explicit replacement.
        server.bind_hero('THORHERO', 1)
        with self.assertRaisesRegex(server.base.DiagnosticError, 'changed during this session'):
            server.bind_hero('THORHERO', 2)
        server.bind_hero('Second Hero', 2, replace=True)
        self.assertEqual((server.CHARACTER, server.HERO_ID), ('Second Hero', 2))


class MemorySampleLineTests(unittest.TestCase):
    """0.13.90: every memory sample is also an output line (the app logs lines as they arrive)."""

    def subject(self):
        events = []
        ctx = SimpleNamespace(event=lambda kind, **fields: events.append((kind, fields)))
        return SimpleNamespace(
            zoning_report={'memory_trace': {'samples': []}}, memory_trace_next=0, maps={71: {}, 1: {}},
            creation_report={}, ctx=ctx, owner=SimpleNamespace(args=SimpleNamespace(session_id='s' * 32))), events

    def test_a_sample_is_recorded_and_sent(self):
        subject, events = self.subject()
        figures = {'MemTotal': 15255, 'MemAvailable': 8076, 'SwapFree': 3342, 'pressure': 'some avg10=0.20'}
        # A new dictionary for each sample, as the real reader returns (one shared object made the
        # two samples the same record, and the test failed when a millisecond passed between them).
        with patch.object(zoning.scheduler, 'memory_snapshot', side_effect=lambda: dict(figures)):
            zoning.LocalCharacterZoningServer.tick_memory_trace(subject, 100.0)
            zoning.LocalCharacterZoningServer.tick_memory_trace(subject, 105.0)      # inside the interval
            zoning.LocalCharacterZoningServer.tick_memory_trace(subject, 100.0 + zoning.MEMORY_TRACE_INTERVAL_SECONDS)
        samples = subject.zoning_report['memory_trace']['samples']
        self.assertEqual(len(samples), 2)
        self.assertEqual([kind for kind, _ in events], ['guest_memory_sample'] * 2)
        sent = events[0][1]
        self.assertEqual({key: sent[key] for key in figures}, figures)
        self.assertEqual((sent['zone_servers'], sent['client_connected'], sent['session_id'], sent['is_success_proof']),
                         ([1, 71], False, 's' * 32, False))
        self.assertEqual(sent['utc_ms'], samples[0]['utc_ms'])

    def test_busy_samples_are_lines_only_and_lines_go_on_after_the_report_is_full(self):
        """0.13.91: every 2 s while the guest lays out a zone's files; the report keeps its bound."""
        subject, events = self.subject()
        detail = {'MemFree': 310, 'Dirty': 164, 'io_pressure': 'some avg10=3.10'}
        with patch.object(zoning.scheduler, 'memory_snapshot', return_value={'MemAvailable': 7760}), \
                patch.object(zoning.scheduler, 'memory_detail', return_value=dict(detail)):
            run = zoning.LocalCharacterZoningServer.tick_memory_trace
            run(subject, 100.0, busy='map_data_directories')
            run(subject, 101.0, busy='map_data_directories')                # inside the busy interval
            run(subject, 100.0 + zoning.MEMORY_TRACE_BUSY_INTERVAL_SECONDS, busy='map_data_directories')
            self.assertEqual(subject.zoning_report['memory_trace']['samples'], [])
            self.assertEqual([fields['busy'] for _, fields in events], ['map_data_directories'] * 2)
            self.assertEqual({key: events[0][1][key] for key in detail}, detail)
            run(subject, 200.0)
            self.assertEqual(len(subject.zoning_report['memory_trace']['samples']), 1)
            self.assertNotIn('MemFree', subject.zoning_report['memory_trace']['samples'][0])   # the report stays small
            self.assertNotIn('busy', events[-1][1])
            subject.zoning_report['memory_trace']['samples'] = [{}] * zoning.MEMORY_TRACE_SAMPLES
            run(subject, 300.0)
            self.assertEqual(len(subject.zoning_report['memory_trace']['samples']), zoning.MEMORY_TRACE_SAMPLES)
            self.assertEqual(len(events), 4)                                 # the line was still sent

    def test_the_detail_reads_the_kernels_own_figures(self):
        import tempfile
        from pathlib import Path as P
        with tempfile.TemporaryDirectory() as temp:
            root = P(temp); (root / 'pressure').mkdir()
            (root / 'meminfo').write_text('MemTotal:       15620000 kB\nMemFree:          317440 kB\nDirty:            167936 kB\n'
                                          'Writeback:          2048 kB\nShmem:            512000 kB\nActive(file):    3072000 kB\n'
                                          'Inactive(file):  4096000 kB\nSReclaimable:     204800 kB\nSUnreclaim:       307200 kB\n')
            (root / 'pressure/io').write_text('some avg10=3.10 avg60=1.00 avg300=0.20 total=5\nfull avg10=2.00 avg60=0.50 avg300=0.10 total=4\n')
            self.assertEqual(zoning.scheduler.memory_detail(root), {
                'MemFree': 310, 'Dirty': 164, 'Writeback': 2, 'Shmem': 500, 'ActiveFile': 3000, 'InactiveFile': 4000,
                'SReclaimable': 200, 'SUnreclaim': 300,
                'io_pressure': 'some avg10=3.10 avg60=1.00 avg300=0.20 total=5 | full avg10=2.00 avg60=0.50 avg300=0.10 total=4',
                # 14.0.10: the reclaim counts and the largest processes (none in this folder).
                'reclaim': None, 'largest': [],
                # 14.0.17: what each of the largest is made of, and its CPU time (none in this folder).
                'largest_detail': []})
            self.assertEqual(zoning.scheduler.memory_detail(root / 'absent'),
                             {'io_pressure': None, 'reclaim': None, 'largest': None, 'largest_detail': []})

    def test_the_file_layout_loop_asks_for_a_sample_and_never_fails_on_it(self):
        source = (ROOT / 'android/guest/local_character_server.py').read_text()
        loop = source[source.index("next_memory = time.monotonic() + 2"):source.index("message='Preparing private map data directories'")]
        self.assertIn("sample(time.monotonic(), busy='map_data_directories')", loop)
        self.assertIn('except (AttributeError, KeyError, TypeError, OSError, ValueError):', loop)

    def test_a_missing_output_channel_does_not_stop_the_sample(self):
        subject, _ = self.subject()
        subject.ctx = SimpleNamespace()
        with patch.object(zoning.scheduler, 'memory_snapshot', return_value={'MemAvailable': 1}):
            zoning.LocalCharacterZoningServer.tick_memory_trace(subject, 1.0)
        self.assertEqual(len(subject.zoning_report['memory_trace']['samples']), 1)


if __name__ == '__main__':
    unittest.main()
