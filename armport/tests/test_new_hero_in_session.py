"""14.0.9 (owner, 2026-12-13: "go to the character select screen and create a new hero without
having to shutdown the entire server"): a hero made in the character list after one has played.

The client lets the creator open (patch 0149); the guest sets the new hero's row aside until it
has entered and its first save is in the database, then takes it as the session's hero.
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'android/guest'))
import local_character_server as character  # noqa: E402
import character_zoning as zoning  # noqa: E402


class Ctx:
    def __init__(self): self.events = []
    def event(self, kind, **fields): self.events.append((kind, fields))


class Owner:
    class args: session_id = 'a' * 32


def row(identifier, name):
    return {'containerid': identifier, 'authid': 77, 'authname': character.ACCOUNT, 'name': name}


class Fake:
    set_aside_new_heroes = character.LocalCharacterReopenServer.set_aside_new_heroes

    def __init__(self, connected=True):
        self.baseline = [row(1, 'Ralakar'), row(2, 'Prima')]
        self.creation_report = {'connected_on_atlas': connected, 'heroes': {'format': 1}}
        self.ctx, self.owner = Ctx(), Owner()


class NewHeroInSession(unittest.TestCase):
    def test_a_new_row_is_set_aside_only_with_the_switch_and_after_a_hero_has_played(self):
        rows = [row(1, 'Ralakar'), row(2, 'Prima'), row(3, 'Newcomer')]
        with mock.patch.dict(os.environ, {'COH_HERO_SWITCH': '1'}):
            fake = Fake()
            self.assertEqual(fake.set_aside_new_heroes(list(rows)), rows[:2])
            self.assertEqual(fake.new_heroes, {3: rows[2]})
            self.assertEqual(fake.creation_report['heroes']['made_in_session'], [{'character_id': 3, 'name': 'Newcomer'}])
            self.assertEqual([name for name, _ in fake.ctx.events], ['hero_made_in_session'])
            fake.set_aside_new_heroes(list(rows))           # asked again: recorded once
            self.assertEqual(len(fake.ctx.events), 1)
            # Before a hero has played the creator's hero is the session's own (adopt_created_hero): nothing is hidden.
            early = Fake(connected=False)
            self.assertEqual(early.set_aside_new_heroes(list(rows)), rows)
            # Another account's row, or an ID below the known ones, is not a hero made here.
            for bad in (dict(row(3, 'Newcomer'), authname='OTHER'), dict(row(3, 'Newcomer'), authid=78), row(0, 'Newcomer')):
                with self.assertRaises(Exception):
                    Fake().set_aside_new_heroes(rows[:2] + [bad])
        with mock.patch.dict(os.environ, {'COH_HERO_SWITCH': '0'}):
            self.assertEqual(Fake().set_aside_new_heroes(list(rows)), rows)

    def test_the_switch_adopts_it_after_its_first_save_and_the_proof_allows_no_earlier_login(self):
        text = (ROOT / 'android/guest/character_zoning.py').read_text()
        start = text.index('    def switch_hero(self, name, map_id, resume_ms, logs, now_ms):')
        body = text[start:text.index('\n    def _poll_reentry', start)]
        wait = body.index("if not (len(first) == 1 and type(first[0].get('logincount')) is int and first[0]['logincount'] > 0):")
        adopt = body.index('self.baseline = sorted(self.baseline + fresh, key=lambda item: item[\'containerid\'])')
        capture = body.index('character.LocalCharacterReopenServer.capture_baseline(self, switch_to=target_id, entered_map_id=map_id)')
        self.assertLess(wait, adopt); self.assertLess(adopt, capture)
        self.assertIn('counts[target_id] = 0', body[adopt:capture])
        self.assertIn("self.creation_report['hero_made_in_session'] = True", body)
        self.assertIn("self.creation_report.pop('hero_made_in_session', None)", body)
        proof = {'before_login_count': 0, 'login_count': 1, 'logins_in_session': 1}
        source = text[text.index('    before, after, logins = proof.get(\'before_login_count\')'):]
        self.assertIn("floor = 0 if proof.get('hero_made_in_session') is True else 1", source[:400])
        saved = (ROOT / 'android/guest/local_character_server.py').read_text()
        self.assertIn("**({'hero_made_in_session': True} if self.creation_report.get('hero_made_in_session') is True else {}),", saved)
        self.assertEqual(proof['login_count'], proof['before_login_count'] + proof['logins_in_session'])

    def test_the_client_lets_the_creator_open_after_a_hero_has_played_only_with_the_switch(self):
        patch = (ROOT / 'armport/patches/0149-armport-new-hero-after-one-has-played.patch').read_text()
        self.assertIn('+    if (armportLaunchHero[0] && !(armportHeroSwitch() && !armportMadeHero))', patch)
        self.assertIn('+    if (!armportLaunchHero[0])\n+        armportMadeHero = 1;    // ArmPort (patch 0147)', patch)
        self.assertIn('0149-armport-new-hero-after-one-has-played.patch', (ROOT / 'armport/patches/series').read_text())
        # Deleting stays refused after a hero has played.
        login = (ROOT / 'armport/patches/0141-armport-one-hero-per-launch.patch').read_text()
        self.assertIn('&& !armportLaunchHero[0];', login)

    def test_the_companion_file_is_written_by_the_client_and_read_by_the_app(self):
        patch = (ROOT / 'armport/patches/0150-armport-second-screen-companion-file.patch').read_text()
        for line in ('"consoleport-companion.txt"', '"COHCOMPANION 1\\nseq "', 'armportCompanionPoll(now);',
                     'int armportCompanionMapLines(char *b, int size, int at, char *picture, int picture_size)',
                     '"bounds %d %d %d %d %d\\n"', '"pos %d %d %d %d\\n"', '"mark %d %d %d "', '"mappic "', '"boost "', '"slot "',
                     '"salvage "', '"recipe "', '#include "bases/DetailRecipe.h"'):
            self.assertIn(line, patch)
        java = ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'
        state = (java / 'CpCompanionState.java').read_text()
        self.assertIn('public static final String FILE_NAME="consoleport-companion.txt";', state)
        panel = (java / 'CpCompanion.java').read_text()
        # The panel never takes the keyboard or the controller, and is nothing without a second display or its option.
        self.assertIn('getWindow().addFlags(WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);', panel)
        self.assertIn('Display display=started&&enabled?secondDisplay():null;\n        if(display==null){hide();return;}', panel)
        self.assertIn('.getBoolean(PREFERENCE,false);', panel)
        activity = (java / 'ClientActivity.java').read_text()
        self.assertIn('if(companion!=null)companion.start();', activity)
        self.assertIn('if(companion!=null)companion.stop();', activity)


if __name__ == '__main__':
    unittest.main()
