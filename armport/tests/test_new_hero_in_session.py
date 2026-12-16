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


class LowMemoryCloses(unittest.TestCase):
    """14.0.10 (Thor, 2026-12-14 and -15: Android ended the app as "low memory" with 5 GB available)."""

    def test_a_hero_switch_stops_the_zone_left_behind_but_not_the_occupied_or_a_starting_one(self):
        class Fake:
            stop_zones_left_behind = zoning.LocalCharacterZoningServer.stop_zones_left_behind
            def __init__(self):
                self.stock, self.maps, self.active_map_id, self.stock_starts = {}, {1: 'a', 36: 'b', 5: 'c'}, 36, {5: 'x'}
                self.evicted = []
            def _evict_map(self, map_id, reason):
                if map_id == 7:
                    return False            # 14.0.11: a zone that refused the request is not reported as stopping
                self.evicted.append((map_id, reason)); del self.maps[map_id]
                return True
        fake = Fake()
        self.assertEqual(fake.stop_zones_left_behind('hero_switched_to_36'), [1])
        self.assertEqual(fake.evicted, [(1, 'hero_switched_to_36')])
        self.assertEqual(sorted(fake.maps), [5, 36])
        legacy = Fake(); legacy.stock = None
        self.assertEqual(legacy.stop_zones_left_behind('x'), [])
        text = (ROOT / 'android/guest/character_zoning.py').read_text()
        refusing = Fake(); refusing.maps[7] = 'd'
        self.assertEqual(refusing.stop_zones_left_behind('x'), [1])
        self.assertIn(7, refusing.maps)
        # 14.0.11 (review of 14.0.10, finding 2): only when the hero left behind was read back saved.
        self.assertIn("""        if saved is not None:
            row['zones_stop_requested'] = self.stop_zones_left_behind('hero_switched_to_' + str(self.active_map_id))
        else:
            row['zones_stop_deferred'] = 'the_hero_left_was_not_read_back_saved'""", text)

    def test_the_memory_line_names_the_largest_processes_and_the_reclaim_counts(self):
        import tempfile
        import character_zoning_scheduler as scheduler
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'vmstat').write_text('nr_free_pages 5\nworkingset_refault_file 77\npgscan_direct 3\noom_kill 0\nother 9\n')
            for pid, pages, words in ((10, 600000, b'wine\0Z:\\game\\MapServer.exe\0-db\0'), (11, 20000, b'/usr/lib/postgresql/bin/postgres\0-D\0'),
                                      (12, 100, b'sh\0'), (13, 900000, b'C:\\coh\\CityOfHeroes.exe\0')):
                (root / str(pid)).mkdir()
                (root / str(pid) / 'statm').write_text('1 %d 0 0 0 0 0\n' % pages)
                (root / str(pid) / 'cmdline').write_bytes(words)
            (root / 'self').mkdir()
            self.assertEqual(scheduler.reclaim_counters(root), {'workingset_refault_file': 77, 'pgscan_direct': 3, 'oom_kill': 0})
            self.assertEqual(scheduler.largest_processes(root), [['CityOfHeroes.exe', 13, 3515], ['MapServer.exe', 10, 2343], ['postgres', 11, 78]])
            self.assertIsNone(scheduler.reclaim_counters(root / 'absent'))
            detail = scheduler.memory_detail(root)
            self.assertEqual(detail['largest'][0][0], 'CityOfHeroes.exe')
            self.assertEqual(detail['reclaim']['workingset_refault_file'], 77)


class ReviewOf14010(unittest.TestCase):
    """14.0.11: the parts of the review of 14.0.10 that live in the app and the client, and the Thor's two reports."""
    JAVA = ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'

    def test_the_map_has_bounds_in_a_city_zone_and_a_tap_does_not_go_through_the_chat(self):
        patch = (ROOT / 'armport/patches/0150-armport-second-screen-companion-file.patch').read_text()
        # Thor, 2026-12-16: "map on second screen never loads". A city zone has no sections.
        self.assertIn('+        MapState *state = minimap_getMapState();\n'
                      '+        if (state && state->max[0] > state->min[0] && state->max[2] > state->min[2]) {', patch)
        self.assertIn('+        } else if (sections && count > 0) {', patch)
        # "Powers on second screen activate with a delay": the game reads the tap from a file.
        for line in ('"consoleport-command.txt"', 'if (strncmp(line, "powexec_name ", 13) == 0)',
                     'else if (strncmp(line, "inspexec_name ", 14) == 0)', '+    cmdParse(line);',
                     '+    armportCompanionCommand();              // patch 0150: a tap on the second-screen panel'):
            self.assertIn(line, patch)
        # Review, finding 6: the companion's file is gathered only while the panel shows.
        self.assertIn('+    if (!armportCompanionWanted())\n+        return;', patch)
        panel = (self.JAVA / 'CpCompanion.java').read_text()
        self.assertIn('static final String WANTED_FILE="consoleport-companion-on";', panel)
        self.assertIn('static final String COMMAND_FILE="consoleport-command.txt";', panel)
        self.assertIn('panel.show();\n            wanted(true);', panel)
        self.assertIn('private void hide(){\n        wanted(false);', panel)
        self.assertIn('try{sent=tapped?tap(command,name,host.hud()):host.send(command,name);}', panel)

    def test_the_app_side_of_the_review(self):
        surface = (self.JAVA / 'ClientSurface.java').read_text()
        start = surface.index('    public void setFrameSnapshot(int[] argb, int width, int height, long sequence) {')
        self.assertIn('pending = new Frame(session, argb, width, height, sequence);', surface[start:start + 700])
        self.assertIn('pending = new Frame(session, argb.clone(), width, height, sequence);', surface)     # other callers still copy
        self.assertIn('display.setFrameSnapshot(pixels,width,height,sequence);', (self.JAVA / 'ClientActivity.java').read_text())
        self.assertIn('if (changed) listener.onFrame(pixels.clone(), width, height, ++sequence);',
                      (self.JAVA / 'InteractiveRfbClient.java').read_text())          # the one copy that remains
        runtime = (self.JAVA / 'ClientRuntime.java').read_text()
        self.assertIn('if (selected == null || (level != 10 && level != 15)) return;', runtime)
        self.assertIn('write(new File(state, "memory-pressure.json"),', runtime)
        self.assertIn('"character-logout.json", "memory-pressure.json",', runtime)
        self.assertIn('ClientRuntime active=runtime;if(active!=null)active.noteMemoryPressure(level);',
                      (self.JAVA / 'ClientService.java').read_text())
        self.assertIn('if(!hashed){hash=CpBindFile.hash(bytes());hashed=true;}', (self.JAVA / 'CpBindFile.java').read_text())
        guest = (ROOT / 'armport/app/armport_interactive.py').read_text()
        at = guest.index("                cache['counters_error_type'] = type(error).__name__")
        self.assertIn("\n        try:\n            profile = call_profile_record()", guest[at:at + 500])     # outside the handler now


if __name__ == '__main__':
    unittest.main()
