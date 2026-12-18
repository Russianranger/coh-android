"""14.0.4: another saved hero from the game's character list in the same launch; creation power sets; powers by set.

Owner, 2026-12-08 23:34 CST, 14.0.3 on the Thor, with a screenshot of the list's message "This launch
is playing Prima. To play, make or delete another hero, enter with Prima and use Save character /
log out in the app, then Finish and Play.": "we need the ability to log out to character screen and
play a different character, I'm still blocked there"; "Powersets at character creation should
always be unlocked"; "There should be a way to change the powers to drag and drop based on power
set".

Here: the guest's switch (character_zoning.switch_hero) over stand-ins for its database and zone
servers, the client patches' text, and the wiring of guest, app and CI. The app's grouping by set
runs in test_consoleport_java.py (case "powersets"); the CI script in test_character_reopen_host.py.
"""
import os
from pathlib import Path
import sys
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
JAVA = ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'
sys.path[:0] = [str(Path(__file__).parent), str(ROOT / 'armport/app'), str(ROOT / 'android/guest')]
import character_zoning as zoning
import local_character_server as character

T0 = 1700000000000
SESSION = 'a' * 32


def ready_line(utc_ms, name, map_id=1, account='COHLOCAL'):
    return b'ARMPORT_CLIENT_READY_V1 utc_ms=%d map_id=%d port=7010 name="%s" auth="%s"\r\n' % (
        utc_ms, map_id, name.encode(), account.encode())


def added(name):
    return '\n'.join(line[1:] for line in (ROOT / 'armport/patches' / name).read_text(errors='replace').splitlines()
                     if line.startswith('+') and not line.startswith('+++'))


class GuestSwitch(unittest.TestCase):
    def setUp(self):
        self.saved = (character.CHARACTER, character.CHARACTER_BOUND, character.HERO_ID)
        self.addCleanup(lambda: setattr(character, 'CHARACTER', self.saved[0]))
        self.addCleanup(lambda: setattr(character, 'CHARACTER_BOUND', self.saved[1]))
        self.addCleanup(lambda: setattr(character, 'HERO_ID', self.saved[2]))
        character.CHARACTER = 'THORHERO'
        self.rows = [{'containerid': 1, 'name': 'THORHERO', 'authname': 'COHLOCAL', 'authid': 7},
                     {'containerid': 2, 'name': 'HEROTWO', 'authname': 'COHLOCAL', 'authid': 7}]
        self.events, self.arrivals, self.clock = [], [], [100.0]
        server = self.server = object.__new__(zoning.LocalCharacterZoningServer)
        server.CHARACTER_ID, server.active_map_id, server.pending, server.auth_id = 1, 1, None, 7
        server.schema = {'expected_attributes': {}}
        server.baseline = list(self.rows)
        server.baseline_snapshot = {'identity': self.rows[0], 'login_count': 5}
        server.hero_baselines = {1: {'login_count': 5}, 2: {'login_count': 3}}
        server.creation_report = {'logins_in_session': 1, 'heroes': {'format': 1}, 'baseline': {'login_count': 5}}
        server.stock_last_arrival_ms = T0
        server.maps = {1: {'ready': True, 'process': types.SimpleNamespace(output=bytearray())},
                       29: {'ready': True, 'process': types.SimpleNamespace(output=bytearray())}}
        server.ctx = types.SimpleNamespace(event=lambda kind, **fields: self.events.append((kind, fields)))
        server.owner = types.SimpleNamespace(args=types.SimpleNamespace(session_id=SESSION))
        server.inventory = lambda: list(self.rows)
        server.character_rows = lambda identifier: {'asked': identifier}
        server._poll_reentry = lambda logs, now_ms: None
        server._settle_resumes = lambda logs, now_ms, settle=False: None
        server._stock_arrival = lambda target, sample: (self.arrivals.append((target, sample)), self.events.append(('arrival', {'map_id': target})), setattr(server, 'active_map_id', target))
        self.validated, self.read_count = {'login_count': 6}, 3

        def capture(this, *, switch_to=None, entered_map_id=None):
            # What LocalCharacterReopenServer.capture_baseline(switch_to=...) leaves behind.
            this.hero_baselines = {1: {'login_count': 6}, 2: {'login_count': self.read_count}}
            this.CHARACTER_ID = switch_to
            character.CHARACTER = 'HEROTWO'
            this.baseline_snapshot = {'identity': self.rows[1], 'login_count': self.read_count}
            this.creation_report.update(before_login_count=self.read_count, baseline={'login_count': self.read_count})
            self.captured = (switch_to, entered_map_id)

        def validate(rows, baseline, inventory, attributes, auth_id, **options):
            self.validation = (rows, options)
            if isinstance(self.validated, Exception):
                raise self.validated
            return self.validated

        for target, name, value in ((character.LocalCharacterReopenServer, 'capture_baseline', capture),
                                    (character, 'validate_character_rows', validate),
                                    (zoning, 'console_ready', lambda output, map_id, floor, now_ms: {
                                        'utc_ms': floor, 'map_id': map_id, 'name': character.CHARACTER,
                                        'log_route': zoning.CONSOLE_READY_ROUTE}),
                                    (zoning.time, 'monotonic', lambda: self.clock[0])):
            patcher = mock.patch.object(target, name, value)
            patcher.start(); self.addCleanup(patcher.stop)
        patcher = mock.patch.dict(os.environ, {zoning.HERO_SWITCH_ENV: '1'})
        patcher.start(); self.addCleanup(patcher.stop)

    def poll(self, now_ms=T0 + 9000):
        return self.server._poll_hero_switch([], now_ms)

    def test_only_another_heros_new_entry_on_an_owned_zone_counts(self):
        output = self.server.maps[1]['process'].output
        output += ready_line(T0 - 5, 'HEROTWO') + ready_line(T0 + 10, 'THORHERO') + ready_line(T0 + 20, 'HEROTWO', account='OTHER')
        output += ready_line(T0 + 30, 'HEROTWO', map_id=29)                   # another zone's id on this console
        self.assertIsNone(self.server._other_hero_resume([], T0 + 9000))
        self.assertFalse(self.poll())
        output += ready_line(T0 + 4000, 'HEROTWO')
        self.assertEqual(self.server._other_hero_resume([], T0 + 9000), (T0 + 4000, 'HEROTWO', 1))
        self.assertIsNone(self.server._other_hero_resume([], T0 + 2000))      # not from the future
        with mock.patch.dict(os.environ, {zoning.HERO_SWITCH_ENV: '0'}):
            self.assertFalse(self.poll())
        self.server.created_in_session = True                                 # a hero made in this launch is not left
        self.assertFalse(self.poll())
        self.assertEqual(self.events, [])

    def test_the_session_follows_the_hero_that_entered(self):
        self.server.maps[1]['process'].output += ready_line(T0 + 4000, 'HEROTWO')
        self.assertTrue(self.poll())
        server, report = self.server, self.server.creation_report
        # The hero that was left: read as saved, one login above its count before the launch.
        self.assertEqual(self.validation[0], {'asked': 1})
        self.assertEqual((self.validation[1]['expected_login_count'], self.validation[1]['existing_identity']), (6, self.rows[0]))
        self.assertEqual(self.captured, (2, 1))
        row = report['heroes']['switches'][0]
        self.assertEqual({key: row[key] for key in ('from_character_id', 'from_name', 'from_logins_in_session',
                          'from_before_login_count', 'from_rows_verified', 'from_login_count', 'to_character_id',
                          'to_name', 'to_map_id', 'to_before_login_count', 'resume_utc_ms')},
                         {'from_character_id': 1, 'from_name': 'THORHERO', 'from_logins_in_session': 1,
                          'from_before_login_count': 5, 'from_rows_verified': True, 'from_login_count': 6,
                          'to_character_id': 2, 'to_name': 'HEROTWO', 'to_map_id': 1, 'to_before_login_count': 3,
                          'resume_utc_ms': T0 + 4000})
        self.assertEqual(report['heroes']['switch_policy'], zoning.HERO_SWITCH_POLICY)
        self.assertEqual(report['heroes']['choice'], 'switched_in_the_character_list')
        # The session's hero, its logins, and the ready record the save check binds a logout to.
        self.assertEqual((server.CHARACTER_ID, report['character_id'], report['logins_in_session'], report['hero_switches']), (2, 2, 1, 1))
        self.assertEqual((report['client_ready_evidence']['name'], report['client_ready_evidence']['utc_ms']), ('HEROTWO', T0 + 4000))
        self.assertEqual(report['client_ready_observed_utc_ms'], T0 + 9000)
        self.assertEqual(server.stock_last_arrival_ms, T0 + 4000)
        self.assertEqual(server.hero_login_counts, {1: 6, 2: 3})
        self.assertEqual(self.arrivals, [])                                   # the same zone: no trip
        kind, event = self.events[-1]
        self.assertEqual((kind, event['character_id'], event['name'], event['from_character_id'], event['from_rows_verified'],
                          event['switches'], event['map_id'], event['session_id']), ('hero_switched', 2, 'HEROTWO', 1, True, 1, 1, SESSION))
        # 14.0.16: the one verified record both sides adopt the hero from; a same-zone switch has no arrival.
        self.assertEqual([kind for kind, _ in self.events], ['hero_switch_verified', 'hero_switched'])
        first = self.events[0][1]
        self.assertEqual({key: first[key] for key in ('format', 'session_id', 'character_id', 'name', 'account', 'map_id',
                          'from_character_id', 'from_map_id', 'same_map', 'created_in_session', 'from_rows_verified',
                          'switches', 'entry_utc_ms', 'next_epoch')},
                         {'format': 1, 'session_id': SESSION, 'character_id': 2, 'name': 'HEROTWO', 'account': 'COHLOCAL',
                          'map_id': 1, 'from_character_id': 1, 'from_map_id': 1, 'same_map': True, 'created_in_session': False,
                          'from_rows_verified': True, 'switches': 1, 'entry_utc_ms': T0 + 4000, 'next_epoch': 0})
        self.assertEqual(server.verified_hero_id, 2)
        # Its own entry is no second switch.
        self.assertFalse(self.poll(T0 + 20000))

    def test_a_hero_in_another_zone_arrives_like_a_trip(self):
        self.server.maps[29]['process'].output += ready_line(T0 + 4000, 'HEROTWO', map_id=29)
        self.assertTrue(self.poll())
        self.assertEqual([(target, sample['resume_utc_ms'], sample['source']) for target, sample in self.arrivals],
                         [(29, T0 + 4000, 'zone_console')])
        self.assertEqual(self.events[-1][1]['map_id'], 29)
        # 14.0.16 (Thor 14.0.15): the switch is announced BEFORE the arrival it causes. The other way
        # round, the app refused the arrival (another hero's ID) and every later one (a gap).
        self.assertEqual([kind for kind, _ in self.events], ['hero_switch_verified', 'arrival', 'hero_switched'])
        self.assertEqual((self.events[0][1]['map_id'], self.events[0][1]['from_map_id'], self.events[0][1]['same_map'],
                          self.events[0][1]['next_epoch']), (29, 1, False, 1))
        self.server.maps[29]['ready'] = False

    def test_the_saved_zone_of_the_hero_that_entered_is_compared_with_the_zone_it_entered(self):
        # Thor, 14.0.4 (export 20261210-045439): Ralakar played in Mercy Island (71), Prima was chosen from
        # the list and entered Atlas Park (1); the check compared Prima's saved zone with the zone still
        # active (71) and ended the session. The real check, not the capture this class replaces.
        server = object.__new__(zoning.LocalCharacterZoningServer)
        server.CHARACTER_ID, server.active_map_id = 2, 71
        row = {'containerid': 2, 'mapid': 1, 'staticmapid': 1, 'posx': 1.0, 'posy': 2.0, 'posz': 3.0}
        with mock.patch.object(zoning, 'supported', lambda map_id: True):
            position = server.character_position(allow_unassigned_active_map=True, value=dict(row), activate=False,
                                                 entered_map_id=1)
            self.assertEqual((position['staticmapid'], server.active_map_id), (1, 71))   # the arrival moves the zone
            with self.assertRaisesRegex(Exception, 'The game started .* who is saved in'):
                server.character_position(allow_unassigned_active_map=True, value=dict(row), activate=False)
            with self.assertRaisesRegex(Exception, 'The game started .* who is saved in'):
                server.character_position(allow_unassigned_active_map=True, value=dict(row), activate=False,
                                          entered_map_id=71)
        zone, base_class = (ROOT / 'android/guest/character_zoning.py').read_text(), (ROOT / 'android/guest/local_character_server.py').read_text()
        self.assertIn('return super().use_hero_baseline(identifier, chosen=True, switched=True, entered_map_id=entered_map_id)', zone)
        self.assertIn('activate=not chosen, entered_map_id=entered_map_id if switched else None)', base_class)
        self.assertIn('self.use_hero_baseline(switch_to, chosen=True, switched=True, entered_map_id=entered_map_id)', base_class)

    def test_rows_not_written_yet_are_asked_for_again_and_never_end_the_session(self):
        self.server.maps[1]['process'].output += ready_line(T0 + 4000, 'HEROTWO')
        for answer in (None, ValueError('not a diagnostic')):
            pass
        self.validated = None
        self.assertFalse(self.poll())
        self.assertEqual((self.server.CHARACTER_ID, self.events), (1, []))
        self.validated = character.base.DiagnosticError('Character LoginCount differs from the required graphical session')
        self.clock[0] += zoning.HERO_SWITCH_SAVE_SECONDS - 1
        self.assertFalse(self.poll())
        self.clock[0] += 2
        self.assertTrue(self.poll())                                          # followed all the same; said in the report
        row = self.server.creation_report['heroes']['switches'][0]
        self.assertEqual((row['from_rows_verified'], row['from_rows_problem'][:24]), (False, 'Character LoginCount dif'))
        self.assertNotIn('from_login_count', row)
        self.assertEqual(self.server.hero_login_counts[1], 6)                 # what it will be once written
        self.assertIs(self.events[-1][1]['from_rows_verified'], False)

    def test_a_count_read_after_the_zone_saved_the_new_hero_is_the_known_one(self):
        self.server.hero_login_counts = {1: 5, 2: 3}
        self.read_count = 4                                                   # saved once since it entered
        self.server.maps[1]['process'].output += ready_line(T0 + 4000, 'HEROTWO')
        self.assertTrue(self.poll())
        report = self.server.creation_report
        self.assertEqual((self.server.baseline_snapshot['login_count'], report['before_login_count'], report['baseline']['login_count']), (3, 3, 3))
        self.assertIs(report['heroes']['switches'][0]['to_login_count_read_after_a_save'], True)

    def test_a_hero_that_is_not_a_saved_one_of_this_launch_is_refused(self):
        self.server.maps[1]['process'].output += ready_line(T0 + 4000, 'STRANGER')
        with self.assertRaisesRegex(Exception, 'not a saved hero of this launch'):
            self.poll()


class SessionBudgetFollows(unittest.TestCase):
    """CI switch probe 48258689089: the first switch ended the session at the budget, which held the first hero's name."""
    def proof(self, **changes):
        value = {'session_id': SESSION, 'client_pid': 720, 'character_id': 1, 'before_character_id': 1, 'baseline_character_id': 1,
                 'map_id': 1, 'stock_travel': True, 'zoning_enabled': True, 'name': 'THORHERO', 'account': 'COHLOCAL',
                 'connected_on_atlas': True, 'reopen_verified': True, 'existing_character_verified': True,
                 'preserved_existing_identity': True, 'native_client_ready_observed': True}
        value.update(changes)
        return value

    def test_a_counted_switch_changes_the_budgets_hero_and_nothing_else_does(self):
        import character_session_budget as budget
        other = dict(character_id=2, before_character_id=2, baseline_character_id=2, name='HEROTWO')
        item = budget.SessionBudget(SESSION, 720, 10.0, 20.0, supported_maps=budget.STATIC_ZONES, manual=True, name='THORHERO')
        item.identity(self.proof())
        self.assertEqual((item.name, item.character_id), ('THORHERO', 1))
        for wrong in (other, dict(other, hero_switches=0), dict(other, hero_switches=33), dict(other, hero_switches='1')):
            with self.assertRaisesRegex(Exception, 'Reopen budget differs'):
                item.identity(self.proof(**wrong))
        item.identity(self.proof(hero_switches=1, **other))
        self.assertEqual((item.name, item.character_id, item.hero_switches), ('HEROTWO', 2, 1))
        item.identity(self.proof(hero_switches=1, **other))                       # the same hero, later
        with self.assertRaisesRegex(Exception, 'Reopen budget differs'):
            item.identity(self.proof(hero_switches=1))                            # back without a new switch
        item.identity(self.proof(hero_switches=2))
        self.assertEqual((item.name, item.character_id, item.hero_switches), ('THORHERO', 1, 2))


class Wiring(unittest.TestCase):
    def test_the_client_lets_another_saved_hero_in_and_still_refuses_making_and_deleting(self):
        series = (ROOT / 'armport/patches/series').read_text().split()
        self.assertEqual(series[146:148], ['0147-armport-another-saved-hero-in-a-launch.patch', '0148-armport-hud-powers-by-set.patch'])
        text = added('0147-armport-another-saved-hero-in-a-launch.patch')
        self.assertIn('const char *value = getenv("ARMPORT_HERO_SWITCH");', text)
        self.assertIn('if (name && name[0] && armportHeroSwitch() && !armportMadeHero) {\n'
                      '        printf("ArmPort heroes: another saved hero enters\\n");', text)
        self.assertIn('armportMadeHero = 1;    // ArmPort (patch 0147)', text)
        self.assertIn('Another saved hero can enter from here.', text)
        # The refusals at the creator and at delete are the ones of patch 0141, untouched.
        self.assertNotIn('armportSavedHeroes', text)

    def test_the_game_names_each_powers_set(self):
        text = added('0148-armport-hud-powers-by-set.patch')
        self.assertIn('armportHudAppend(b, size, &at, "pset ");\n'
                      '                    armportHudName(b, size, &at, textStd(set->psetBase->pchDisplayName));', text)
        self.assertIn('listed < 160', text)
        state = (JAVA / 'CpHudState.java').read_text()
        self.assertIn('case "pset":{String[] n=lines[i].split(" ",2);if(n.length==2)named.add(new String[]{"pset","",n[1]});}break;', state)
        view = (JAVA / 'CpHudView.java').read_text()
        # 14.0.5: up to three such rows a page.
        self.assertIn('}else pages=state.powerPages(perPage,PALETTE_ROWS);', view)   # 14.0.6: or the actions
        editor = (JAVA / 'CpHudEditor.java').read_text()
        self.assertIn('add(row,"Power set…",this::choosePowerSet);', editor)

    def test_guest_app_and_ci_pass_the_words(self):
        guest = (ROOT / 'armport/app/armport_interactive.py').read_text()
        self.assertIn("if os.environ.get('COH_HERO_SWITCH') == '1':\n            environment['ARMPORT_HERO_SWITCH'] = '1'", guest)
        self.assertIn("environment['ARMPORT_CREATION_SETS'] = '1'", guest)
        server = (ROOT / 'android/guest/local_character_server.py').read_text()
        self.assertIn("environment['ARMPORT_CREATION_SETS'] = '1'; unlock['applied'].append('ARMPORT_CREATION_SETS')", server)
        host = (ROOT / 'armport/app/interactive_host.py').read_text()
        self.assertIn("command.insert(command.index('/usr/bin/python3'), 'COH_HERO_SWITCH=1')", host)
        # Probe 48266523813: both switches and the stuck recovery passed; the travel events class then asked for
        # the round trip this script does not make. The plain reopen's events follow the switch script.
        self.assertIn('(reopen.SwitchInteraction, reopen.ReopenEvents)', host)
        runtime = (JAVA / 'ClientRuntime.java').read_text()
        self.assertIn('"COH_HERO_SWITCH="+(stockTravelRequested&&"arm64".equals(clientArchitecture(context))?"1":"0"),', runtime)
        self.assertIn('if (reopen && "hero_switched".equals(event.optString("type")) && session.equals(event.optString("session_id"))', runtime)
        self.assertIn('final long logoutCharacterId = sessionCharacterId();', runtime)
        import armport_interactive as armport
        counted = armport.client_line_counts(b'ArmPort heroes: another saved hero after the first on\n'
                                             b'ArmPort heroes: another saved hero enters\n' * 2, armport.ONE_HERO_LINES)
        self.assertEqual((counted['hero_switch_on'], counted['other_hero_entered'], counted['other_hero_refused']), (2, 2, 0))


if __name__ == '__main__':
    unittest.main()
