"""0.13.87, CI only: the heroes probe (a second hero made from the character list, then the first one chosen)."""
from pathlib import Path
import sys
import unittest
import unittest.mock

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'armport/app'), str(ROOT / 'android/guest'), str(ROOT / 'tools/android/interactive'),
                str(Path(__file__).resolve().parent)]
import interactive_host as host
from test_creator_transitions import tsv


class HeroesProbe(unittest.TestCase):
    def test_the_second_hero_s_script_opens_the_second_slot_and_then_follows_the_creator(self):
        names = [action[2] for action in host.SecondHeroInteraction.ACTIONS]
        start = names.index('wait_existing_character_list')
        self.assertEqual(names[start + 1:start + 5], ['clear_cursor_before_second_slot',
            'preposition_open_second_character_creator', 'open_second_character_creator', 'verify_creator_opened'])
        actions = dict((action[2], action) for action in host.SecondHeroInteraction.ACTIONS)
        self.assertEqual(actions['open_second_character_creator'][1], host.SECOND_SLOT)
        self.assertEqual(actions['enter_character_name'][1], host.SECOND_HERO)
        self.assertNotIn('open_character_creator', names)       # the first slot holds the first hero
        # From the origin page on it is the first hero's creator script, with its page checks.
        first = [action[2] for action in host.ArmPortCharacterInteraction.ACTIONS]
        tail = first[first.index('preposition_select_primal_earth'):]
        self.assertEqual(names[-len(tail):], tail)
        self.assertRegex(host.SECOND_HERO, r'\A[A-Z]{3,15}\Z')
        self.assertNotEqual(host.SECOND_HERO, host.character.CHARACTER)

    def test_the_creator_is_recognised_by_its_origin_page(self):
        self.assertIs(host.creator_opened(tsv([('Primal', 90), ('Earth', 88), ('Praetorian', 80)])), True)
        listed = tsv([('THORHERO', 90), ('Create', 85), ('Character', 85)])
        self.assertIs(host.creator_opened(listed, 'THORHERO'), False)      # the list is still shown
        self.assertIsNone(host.creator_opened(tsv([('Origin', 90), ('Next', 85)]), 'THORHERO'))
        self.assertIsNone(host.creator_opened(listed))

    def proof(self, **changes):
        proof = {'verified': True, 'created_in_session': True, 'name': host.SECOND_HERO, 'character_id': 2,
                 'saved_heroes_at_start': 1, 'map_id': 1,
                 'heroes': {'count': 1, 'expected_character_id': 1, 'chosen_character_id': 2,
                            'choice': 'created_in_the_character_list'}}
        proof.update(changes)
        return {'passed': True, 'character_reopen': proof}

    def test_the_second_hero_must_be_followed_as_made_in_the_character_list(self):
        summary = host.heroes_probe_validate(self.proof(), created=True)
        self.assertEqual((summary['character_id'], summary['created_in_session']), (2, True))
        for change in ({'created_in_session': False}, {'character_id': 1}, {'name': 'THORHERO'},
                       {'baseline_character_id': 2}, {'verified': False},
                       {'heroes': {'count': 1, 'expected_character_id': 1, 'chosen_character_id': 2,
                                   'choice': 'another_saved_hero'}}):
            with self.subTest(change=change), self.assertRaises(Exception):
                host.heroes_probe_validate(self.proof(**change), created=True)

    def test_the_first_hero_must_be_followed_as_another_saved_hero(self):
        chosen = {'verified': True, 'character_id': 1, 'baseline_character_id': 1, 'before_character_id': 1,
                  'name': 'THORHERO', 'login_count': 3, 'before_login_count': 2, 'map_id': 1,
                  'heroes': {'count': 2, 'expected_character_id': 2, 'chosen_character_id': 1,
                             'choice': 'another_saved_hero'}}
        report = {'passed': True, 'character_reopen': chosen}
        self.assertEqual(host.heroes_probe_validate(report, created=False)['character_id'], 1)
        # 0.13.99: a return from the character list is a second login of the same hero
        # (CI 47098674682: login_count 5, before 3, logins_in_session 2).
        back = {'passed': True, 'character_reopen': dict(chosen, login_count=4, logins_in_session=2)}
        self.assertEqual(host.heroes_probe_validate(back, created=False)['character_id'], 1)
        for change in ({'character_id': 2}, {'login_count': 2}, {'created_in_session': True},
                       {'logins_in_session': 2}, {'logins_in_session': 0}, {'logins_in_session': True},
                       {'heroes': dict(chosen['heroes'], chosen_character_id=None, choice=None)},
                       {'heroes': dict(chosen['heroes'], expected_character_id=1)}):
            with self.subTest(change=change), self.assertRaises(Exception):
                host.heroes_probe_validate({'passed': True, 'character_reopen': dict(chosen, **change)}, created=False)


class AccountProbe(unittest.TestCase):
    """0.13.94, CI only: the launcher login, quick login and a hero deleted in the character list."""

    def test_the_probe_is_the_heroes_probe_with_another_last_session(self):
        workflow = (ROOT / '.github/workflows/armport-app-runtime.yml').read_text()
        self.assertIn("  COH_ACCOUNT_PROBE: ${{ inputs.single_player_probe == 'account' && '1' || '' }}\n", workflow)
        source = (ROOT / 'armport/app/interactive_host.py').read_text()
        self.assertIn("(('second-hero', True), ('delete-hero' if account else 'first-hero', False))", source)
        self.assertIn("for setting in (probe_login_settings() if made else ['COH_QUICK_LOGIN=1']):", source)
        self.assertIn("custom=(DeleteHeroInteraction, reopen.ReopenEvents)", source)
        with unittest.mock.patch.dict(host.os.environ, {'COH_ACCOUNT_PROBE': '1', 'COH_HEROES_PROBE': ''}):
            self.assertTrue(host.account_probe_requested() and host.heroes_probe_requested())
        with unittest.mock.patch.dict(host.os.environ, {'COH_ACCOUNT_PROBE': '', 'COH_HEROES_PROBE': '1'}):
            self.assertTrue(host.heroes_probe_requested() and not host.account_probe_requested())

    def test_ci_s_launcher_login_is_what_the_login_script_types(self):
        import hashlib
        import armport_interactive as guest
        name, password, salt = host.PROBE_LOGIN
        self.assertEqual((name, password), ('COHLOCAL', 'offline'))        # login_host_smoke.replace_field's two values
        settings = dict(setting.split('=', 1) for setting in host.probe_login_settings())
        self.assertEqual(settings['COH_LOGIN_KEY'],
                         hashlib.pbkdf2_hmac('sha512', b'offline', bytes.fromhex(salt), 10000, 64).hex())
        report, variables = guest.client_login_environment(settings)
        self.assertEqual((report['launcher_login'], variables['ARMPORT_LOGIN_NAME']), (True, 'COHLOCAL'))

    def test_the_delete_script_types_nothing_at_the_login_screen(self):
        script = host.DeleteHeroInteraction
        names = [action[2] for action in script.ACTIONS]
        # One step before the list: a client that stops at "Select a server" gets its entry clicked.
        self.assertEqual(script.LOGIN_ACTIONS, (host.QUICK_SERVER_ACTION,))
        self.assertEqual(names[:12], ['choose_server_if_shown', 'wait_existing_character_list',
            'clear_cursor_before_second_hero',
            'preposition_select_second_hero', 'select_second_hero', 'preposition_open_delete_dialog',
            'open_delete_dialog', 'type_deleted_hero_name', 'clear_cursor_before_delete_ok', 'find_delete_ok',
            'confirm_delete', 'clear_cursor_after_delete'])
        self.assertEqual(names[12], 'verify_second_hero_deleted')
        actions = dict((action[2], action) for action in script.ACTIONS)
        self.assertEqual((actions['select_second_hero'][1], actions['open_delete_dialog'][1]),
                         (host.SECOND_SLOT, host.DELETE_BUTTON))
        self.assertEqual(actions['type_deleted_hero_name'][:2], ('command', host.SECOND_HERO))
        # Then the ordinary reopen of the first hero, to its committed save.
        self.assertEqual(tuple(script.ACTIONS[13:]), tuple(host.reopen.reopen_actions()[1:]))
        self.assertEqual(names[-1], 'wait_committed_save')
        for typed in ('replace_account', 'replace_dummy_password', 'submit_local_login'):
            self.assertNotIn(typed, names)
        # The delete button of the 1024x768 layout, at 800x600.
        self.assertEqual(host.DELETE_BUTTON, (round(900 * 800 / 1024), round(31 * 600 / 768)))

    def deleted(self, **changes):
        proof = {'verified': True, 'character_id': 1, 'baseline_character_id': 1, 'name': 'THORHERO',
                 'login_count': 3, 'before_login_count': 2, 'map_id': 1,
                 'heroes': {'count': 1, 'order': [1], 'expected_character_id': 2, 'chosen_character_id': 1,
                            'choice': 'another_saved_hero',
                            'deleted': [{'character_id': 2, 'name': host.SECOND_HERO, 'was_the_expected_hero': True}]}}
        login = {'launcher_login': False, 'quick_login': True,
                 'client': {'launcher_login_set': 0, 'launcher_login_malformed': 0, 'launcher_login_accepted': 0,
                            'launcher_login_refused': 0, 'quick_login_submitted': 1, 'quick_login_chose_server': 1}}
        report = {'passed': True, 'character_reopen': proof, 'client_login': login}
        for key, value in changes.items():
            target = login if key in login else proof
            target[key] = value
        return report

    def test_the_deletion_must_be_followed_and_the_first_hero_saved(self):
        summary = host.account_probe_validate(self.deleted(), label='delete-hero')
        self.assertEqual((summary['character_id'], summary['quick_login'], summary['heroes']['count']), (1, True, 1))
        base = self.deleted()['character_reopen']['heroes']
        for change in ({'quick_login': False}, {'verified': False}, {'character_id': 2}, {'login_count': 2},
                       {'client': {'quick_login_submitted': 0}}, {'client': {'quick_login_submitted': 2}},
                       {'client': {'quick_login_submitted': 1, 'quick_login_chose_server': 0}},
                       {'heroes': dict(base, deleted=[])}, {'heroes': dict(base, count=2)},
                       {'heroes': dict(base, choice=None, chosen_character_id=None)},
                       {'heroes': dict(base, deleted=[dict(base['deleted'][0], name='THORHERO')])},
                       {'heroes': dict(base, deleted=[dict(base['deleted'][0], was_the_expected_hero=False)])}):
            with self.subTest(change=change), self.assertRaises(Exception):
                host.account_probe_validate(self.deleted(**change), label='delete-hero')

    def test_the_launcher_login_must_have_been_accepted_by_the_client(self):
        login = {'launcher_login': True, 'quick_login': False,
                 'client': {'launcher_login_set': 1, 'launcher_login_malformed': 0, 'launcher_login_accepted': 1,
                            'launcher_login_refused': 0, 'quick_login_submitted': 0}}
        self.assertTrue(host.account_probe_validate({'client_login': login}, label='second-hero')['launcher_login'])
        for change in ({'launcher_login': False}, {'client': dict(login['client'], launcher_login_accepted=0)},
                       {'client': dict(login['client'], launcher_login_refused=1)},
                       {'client': dict(login['client'], launcher_login_set=0)}, {'client': None}):
            with self.subTest(change=change), self.assertRaises(Exception):
                host.account_probe_validate({'client_login': dict(login, **change)}, label='second-hero')


if __name__ == '__main__':
    unittest.main()
