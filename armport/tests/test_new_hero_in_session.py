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
        self.assertIn('+        int wanted = armportCompanionWanted();', patch)
        self.assertIn('+        if (!wanted)\n+            return;', patch)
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


class Thor14011(unittest.TestCase):
    """14.0.12: the owner's report on 14.0.11 (2026-12-16) and the second review of that session."""
    JAVA = ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'

    def test_the_panel_reads_the_folder_the_game_writes_and_keeps_its_marker_there(self):
        # "Second screen map did not show": since 14.0.9 the panel read files/, the game wrote files/s.
        activity = (self.JAVA / 'ClientActivity.java').read_text()
        self.assertIn('companion=new CpCompanion(this,new File(getFilesDir(),"s"),new CpCompanion.Host(){', activity)
        self.assertIn('socketDir=new File(filesDir,"s");', (self.JAVA / 'CpController.java').read_text())   # the same folder
        panel = (self.JAVA / 'CpCompanion.java').read_text()
        poll = panel[panel.index('private final Runnable poll=new Runnable(){'):]
        self.assertIn('if(!polling||panel==null)return;\n        wanted(true);', poll[:400])
        patch = (ROOT / 'armport/patches/0150-armport-second-screen-companion-file.patch').read_text()
        self.assertIn('+            printf("ARMPORT_COMPANION_WANTED_V1 on=%d\\n", wanted);', patch)
        self.assertIn('+        if (!wanted)\n+            return;', patch)

    def test_a_bare_x_requirement_is_answered_without_an_error(self):
        patch = (ROOT / 'armport/patches/0151-armport-base-requires-x-without-errors.patch').read_text()
        self.assertIn('+    if( ppchReq && e && eaSize(&ppchReq) == 1 && ppchReq[0] && !strcmp(ppchReq[0], "x") )\n+        return true;', patch)
        self.assertEqual([line for line in patch.splitlines() if line.startswith('-') and not line.startswith('---')], [])
        self.assertIn('0151-armport-base-requires-x-without-errors.patch', (ROOT / 'armport/patches/series').read_text())

    def test_a_quit_from_the_games_menu_reads_the_hero_back(self):
        # 14.0.14: where the hook is called from is tested in Thor14013 below.
        sys.path.insert(0, str(ROOT / 'android/guest'))
        import character_zoning as zoning
        from unittest.mock import Mock, patch as mock_patch
        def make(**more):
            value = zoning.LocalCharacterZoningServer.__new__(zoning.LocalCharacterZoningServer)
            value.creation_report = {'connected_on_atlas': True, 'logins_in_session': 2}
            value.ctx = Mock(); value.ctx.report = {}
            value.owner = Mock(); value.CHARACTER_ID = 4; value.active_map_id = 5
            value.baseline_snapshot = {'login_count': 7, 'identity': {'containerid': 4}}
            value.baseline, value.schema, value.auth_id = [], {'expected_attributes': {}}, 1
            value.character_rows = Mock(return_value={}); value.inventory = Mock(return_value=[])
            value.__dict__.update(more)
            return value
        value = make()
        with mock_patch.object(zoning.character, 'validate_character_rows', return_value={'login_count': 9}) as check:
            record = value.read_back_after_client_quit(0)
        self.assertEqual((record['rows_verified'], record['login_count'], record['expected_login_count']), (True, 9, 9))
        self.assertEqual(check.call_args.kwargs['expected_login_count'], 9)
        self.assertIs(value.ctx.report['client_quit_save'], record)
        value = make()
        clock = iter(range(0, 1000, 5))
        with mock_patch.object(zoning.character, 'validate_character_rows', side_effect=zoning.base.DiagnosticError('LoginCount')), \
                mock_patch.object(zoning.time, 'sleep'), mock_patch.object(zoning.time, 'monotonic', side_effect=lambda: next(clock)):
            record = value.read_back_after_client_quit(0)
        self.assertEqual((record['rows_verified'], record['reason']), (False, 'rows_did_not_show_the_logout_in_time'))
        for code, more, reason in ((1, {}, 'the_client_did_not_exit_cleanly'),
                                   (0, {'creation_report': {}}, 'no_hero_was_in_the_world'),
                                   (0, {'created_in_session': True}, 'a_hero_made_in_this_session_has_no_earlier_rows_to_compare')):
            record = make(**more).read_back_after_client_quit(code)
            self.assertEqual((record['rows_verified'], record['reason']), (None, reason))
        # 14.0.13 (review of 14.0.12): the validator answers None for rows that are not complete yet;
        # that ended the polling with a TypeError. It is asked again within the same 20 seconds.
        value = make()
        with mock_patch.object(zoning.character, 'validate_character_rows', side_effect=[None, None, {'login_count': 9}]) as check, \
                mock_patch.object(zoning.time, 'sleep'):
            record = value.read_back_after_client_quit(0)
        self.assertEqual((record['rows_verified'], record['login_count'], check.call_count), (True, 9, 3))
        value = make(); value.character_rows = Mock(side_effect=RuntimeError('sql'))
        self.assertEqual(value.read_back_after_client_quit(0)['reason'], 'read_back_failed')     # never an error

    def test_a_login_zone_still_starting_is_followed_to_its_exit_when_another_hero_is_chosen(self):
        # 14.0.13 (review of 14.0.12): it was marked ended while alive; the chosen zone started beside it.
        sys.path.insert(0, str(ROOT / 'android/guest'))
        import character_zoning as zoning
        from unittest.mock import Mock
        for refuses in (False, True):
            value = zoning.LocalCharacterZoningServer.__new__(zoning.LocalCharacterZoningServer)
            value.ctx, value.owner, value.map_process = Mock(), Mock(), None
            process = Mock(); process.poll.return_value = None
            if refuses:
                process.terminate.side_effect = PermissionError('refused')
            path = Mock(); path.exists.return_value = False; path.is_symlink.return_value = False
            holder = Mock(); holder.process = process
            value.maps = {7: {'early': True, 'early_requested_monotonic': None, 'ready': False,
                              'process': holder, 'progress_path': path}}
            value.initial_zone = {'activated': False, 'early_start': {'map_id': 7, 'started': True}}
            value.creation_report = {}
            self.assertTrue(value.stop_unrequested_early_zone(36))
            self.assertEqual((sorted(value.maps), [(item['role'], item['map_id']) for item in value.stopping_alive()],
                              value.loaded_zone_count()), ([], [('zone', 7)], 1))
            names = [call.args[0] for call in value.ctx.event.call_args_list]
            self.assertIn('zone_stop_refused' if refuses else 'zone_stop_requested', names)
            process.poll.return_value = -15
            value.tick_stopping()
            self.assertEqual((value.stopping, value.loaded_zone_count()), ([], 0))

    def test_the_unused_login_zone_goes_when_the_player_enters_with_another_hero(self):
        sys.path.insert(0, str(ROOT / 'android/guest'))
        import character_zoning as zoning
        from unittest.mock import Mock
        def make(keep=False, asked=None):
            value = zoning.LocalCharacterZoningServer.__new__(zoning.LocalCharacterZoningServer)
            value.creation_report, value.stock, value.stock_starts = {}, {'evictions': []}, {}
            value.initial_zone = {'activated': True}
            value.active_map_id, value.keep_previous_zone = 7, keep
            value.maps = {7: {'early': True, 'early_requested_monotonic': asked, 'ready': True},
                          36: {'ready': True, 'launch_utc_ms': 5000}}
            value._activate = lambda map_id: setattr(value, 'active_map_id', map_id)
            value._evict_map = Mock(return_value=True)
            return value
        value = make()
        value.enter_chosen_zone(36)
        value._evict_map.assert_called_once_with(7, 'the_player_chose_a_hero_in_another_zone')
        self.assertEqual((value.active_map_id, value.initial_zone['unused_early_zone_stopped']), (36, True))
        for value in (make(keep=True), make(asked=12.0)):         # the owner keeps one; the game asked for it
            value.enter_chosen_zone(36)
            value._evict_map.assert_not_called()


class Thor14013(unittest.TestCase):
    """14.0.14: the owner's report on 14.0.13 (2026-12-17) and what its exports showed."""
    JAVA = ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'

    def test_a_base_is_saved_at_every_edit(self):
        # "It did not save the added room": the buy came 13 s after a save, inside the game's ten-minute
        # wait, and the base's server was then stopped with a signal (no shutdown save).
        for name in ('patches/mapserver-single-player/0002-unlock-account-content.patch',
                     'armport/patches/0136-armport-single-player-unlock.patch'):
            patch = (ROOT / name).read_text()
            hunk = patch[patch.index('+++ b/MapServer/src/entity/SgrpServer.c'):patch.index('+++ b/MapServer/src/storyarc/contactInteraction.c')]
            self.assertIn('void sgroup_SaveBase(Base *pBase, Supergroup *sg, int force_save)', hunk)
            self.assertIn('\n         save = true;\n     }\n', hunk.replace('\r', ''))       # right after the timer's own block
            added = [line[1:].strip() for line in hunk.replace('\r', '').splitlines() if line.startswith('+') and not line.startswith('+++')]
            self.assertEqual([line for line in added if line and not line.startswith('//')], ['save = true;'])
            self.assertEqual([line for line in hunk.splitlines() if line.startswith('-') and not line.startswith('---')], [])

    def test_the_panel_map_zooms_about_the_fingers_and_cannot_be_dragged_away(self):
        panel = (self.JAVA / 'CpCompanion.java').read_text()
        self.assertIn('float before=zoom,after=Math.max(1f,Math.min(MAX_ZOOM,zoom*detector.getScaleFactor()));', panel)
        self.assertIn('panX=fx-(fx-panX)*ratio;panY=fy-(fy-panY)*ratio;zoom=after;', panel)
        self.assertIn('@Override public boolean onDoubleTap(MotionEvent event){zoom=1f;panX=panY=0f;invalidate();return true;}', panel)
        self.assertIn('if(!key.equals(zoomedKey)){zoomedKey=key;zoom=1f;panX=panY=0f;}', panel)
        self.assertIn('float left=(w-drawW)/2f+panX,top=(h-drawH)/2f+panY;', panel)
        # clampPan, as written: the same arithmetic here.
        self.assertIn('float limit=Math.max(0f,(fitted*zoom-fitted)/2f);\n        return Math.max(-limit,Math.min(limit,pan));', panel)
        def clamp(pan, fitted, zoom):
            limit = max(0.0, (fitted * zoom - fitted) / 2)
            return max(-limit, min(limit, pan))
        self.assertEqual((clamp(500, 400, 1), clamp(500, 400, 2), clamp(-500, 400, 2), clamp(90, 400, 2)), (0, 200, -200, 90))

    def test_every_way_the_game_closes_reads_the_hero_back_once(self):
        sys.path.insert(0, str(ROOT / 'android/guest'))
        import character_creation_diagnostic as creation
        from types import SimpleNamespace
        from unittest.mock import Mock, patch as mock_patch
        source = (ROOT / 'android/guest/character_creation_diagnostic.py').read_text()
        self.assertIn("            status='failed', passed=False, failures=context.report['failures'])\n"
                      "        read_back_after_quit(diagnostic, context, str(exc))\n", source)
        self.assertNotIn('self.client_exited(self.client.process.poll())',
                         (ROOT / 'android/guest/client_interactive_diagnostic.py').read_text())
        def run(failure, polls, report=None):
            process = Mock(); process.poll.side_effect = polls
            diagnostic = SimpleNamespace(client=SimpleNamespace(process=process), client_exited=Mock())
            context = SimpleNamespace(report={} if report is None else report)
            with mock_patch.object(creation.time, 'sleep'):
                creation.read_back_after_quit(diagnostic, context, failure)
            return diagnostic, context
        for failure in creation.QUIT_FAILURES:                     # the window goes a moment before the process
            diagnostic, _ = run(failure, [None, None, 0, 0])
            diagnostic.client_exited.assert_called_once_with(0)
        diagnostic, _ = run('Owned presentation display exited', [0, 0])
        diagnostic.client_exited.assert_not_called()
        diagnostic, _ = run(creation.QUIT_FAILURES[0], [0, 0], report={'client_quit_save': {}})
        diagnostic.client_exited.assert_not_called()               # once
        clock = iter(range(0, 1000, 3))
        with mock_patch.object(creation.time, 'monotonic', side_effect=lambda: next(clock)):
            diagnostic, context = run(creation.QUIT_FAILURES[1], lambda: None)
        diagnostic.client_exited.assert_not_called()
        self.assertEqual(context.report['client_quit_save']['reason'], 'the_client_was_still_running')
        creation.read_back_after_quit(None, SimpleNamespace(report={}), creation.QUIT_FAILURES[0])   # never an error


class Thor14014(unittest.TestCase):
    """14.0.15: the kill on 2026-12-18 that nothing explained, and the reviews of 14.0.14."""
    JAVA = ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'

    def test_every_signal_this_side_sends_is_on_record_first(self):
        sys.path.insert(0, str(ROOT / 'android/guest'))
        import contextlib, io, json as json_module, signal
        import diagnostic
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            diagnostic.note_signal('process_group_stop', 4242, signal.SIGKILL)
        row = json_module.loads(out.getvalue())
        self.assertEqual((row['type'], row['kind'], row['pid'], row['signal'], row['own_pid']),
                         ('guest_signal', 'process_group_stop', 4242, 9, os.getpid()))
        source = (ROOT / 'android/guest/diagnostic.py').read_text()
        for send in ('os.killpg(self.process.pid, signal.SIGTERM)', 'os.killpg(self.process.pid, signal.SIGKILL)',
                     'signal.pidfd_send_signal(pidfd, sig, None, 0)'):
            before = source[:source.index(send)]
            self.assertIn('note_signal(', before[-260:], send)        # the line is written before the signal goes
        self.assertEqual(source.count('os.kill('), 1)                  # the one identity-checked sender, noted above it

    def test_memory_is_sampled_every_two_seconds_for_45_s_after_an_arrival(self):
        sys.path.insert(0, str(ROOT / 'android/guest'))
        import character_zoning as zoning
        from unittest.mock import patch as mock_patch
        value = zoning.LocalCharacterZoningServer.__new__(zoning.LocalCharacterZoningServer)
        value.zoning_report = {'memory_trace': {'samples': [], 'policy': 'x'}}
        value.maps, value.creation_report = {}, {}
        with mock_patch.object(zoning.scheduler, 'memory_snapshot', return_value={}):
            for arrived, expected in ((990.0, zoning.MEMORY_TRACE_BUSY_INTERVAL_SECONDS),
                                      (1000.0 - zoning.MEMORY_TRACE_ARRIVAL_SECONDS - 1, zoning.MEMORY_TRACE_INTERVAL_SECONDS),
                                      (None, zoning.MEMORY_TRACE_INTERVAL_SECONDS)):
                value.active_since_monotonic, value.memory_trace_next = arrived, 0
                try:
                    value.tick_memory_trace(1000.0)
                except Exception:
                    pass                                              # the sample's own bookkeeping is not under test
                self.assertEqual(value.memory_trace_next, 1000.0 + expected, arrived)
        self.assertEqual((zoning.MEMORY_TRACE_ARRIVAL_SECONDS, zoning.MEMORY_TRACE_BUSY_INTERVAL_SECONDS), (45, 2))

    def test_the_menu_and_the_window_leave_words_in_the_record_at_once(self):
        activity = (self.JAVA / 'ClientActivity.java').read_text()
        for line in ('if(menuTab!=index)ui("tab "+index+(menuOpen?" menu_open":" menu_closed"));',
                     'if(changed)ui(open?"gear_open":"gear_close");', 'ui("window_focus="+focus);',
                     'super.onStart();ui("activity_start");', 'protected void onStop(){ui("activity_stop");',
                     'ui("command "+command);'):
            self.assertIn(line, activity)
        self.assertIn('public void recordUi(String event){lifecycle("ui_"+event);}', (self.JAVA / 'ClientService.java').read_text())
        runtime = (self.JAVA / 'ClientRuntime.java').read_text()
        self.assertIn('|| event.startsWith("trim_memory ") || event.startsWith("ui_"))checkpoint();', runtime)
        self.assertIn('if (event.startsWith("ui_") && uiEvents >= 96) {', runtime)
        for field in ('.put("android_app_pid",android.os.Process.myPid())',
                      '.put("low_memory_kill_report_supported",lowMemoryKillReportSupported())', '.put("last_trim_level",'):
            self.assertIn(field, runtime)
        crash = (self.JAVA / 'ClientCrash.java').read_text()
        self.assertIn('result.put("low_memory_kill_report_supported", ClientRuntime.lowMemoryKillReportSupported())', crash)

    def test_the_smaller_points_of_the_review(self):
        panel = (self.JAVA / 'CpCompanion.java').read_text()
        self.assertIn('if(mapKey!=null&&!key.equals(mapKey)){mapKey=null;mapBitmap=null;if(panel!=null)panel.update(true);}', panel)
        activity = (self.JAVA / 'ClientActivity.java').read_text()
        self.assertIn('basesServerNote.setVisibility(supergroupBases!=null&&supergroupBases.isChecked()', activity)
        self.assertIn('&&trustedBins!=null&&!trustedBins.isChecked()?View.VISIBLE:View.GONE);', activity)
        zoning = (ROOT / 'android/guest/character_zoning.py').read_text()
        self.assertEqual(zoning.count("process.terminate()"), 2)       # _evict_map and _stop_and_follow; no bare stop elsewhere


if __name__ == '__main__':
    unittest.main()


class Thor14015(unittest.TestCase):
    """14.0.16: what the Thor's 14.0.15 sessions of 2026-12-18 and the review of them showed."""

    def server(self, tmp):
        import types
        value = object.__new__(character.LocalCharacterServer)
        value.creation_report = {}
        value.owner = types.SimpleNamespace(args=types.SimpleNamespace(state=Path(tmp), session_id='a' * 32))
        return value

    def test_the_save_check_says_which_condition_it_waited_on(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            value = self.server(tmp)
            # Ordinary play (no logout asked for): nothing is recorded, however often it is polled.
            for _ in range(5):
                self.assertIsNone(value.note_save_wait('player_still_connected_or_in_transfer'))
            self.assertIsNone(value.note_save_wait(None))
            self.assertNotIn('save_wait', value.creation_report)
            (Path(tmp) / 'character-logout.json').write_text('{}')
            delivery = {'sent_utc_ms': 1797600646580}
            with mock.patch.object(character.time, 'time', side_effect=[1797600650.0, 1797600665.0, 1797600680.0, 1797600722.4]):
                self.assertIsNone(value.note_save_wait('player_still_connected_or_in_transfer'))
                self.assertIsNone(value.note_save_wait('no_native_logout_record_after_the_delivery', delivery))
                self.assertIsNone(value.note_save_wait('no_native_logout_record_after_the_delivery', delivery))
                self.assertIsNone(value.note_save_wait('satisfied', delivery))
            wait = value.creation_report['save_wait']
            self.assertEqual(wait['conditions']['no_native_logout_record_after_the_delivery'],
                             {'first_utc_ms': 1797600665000, 'polls': 2, 'last_utc_ms': 1797600680000})
            self.assertEqual((wait['seconds_from_delivery'], wait['is_success_proof'], wait['delivery_sent_utc_ms']),
                             (75.82, False, 1797600646580))
            value.creation_report = None                      # measurement never fails the session
            self.assertIsNone(value.note_save_wait('satisfied', delivery))
        source = (ROOT / 'android/guest/local_character_server.py').read_text()
        for needle in ("return self.note_save_wait('no_logout_delivery_for_this_hero')",
                       "return self.note_save_wait('no_native_logout_record_after_the_delivery', delivery)",
                       "return self.note_save_wait('saved_rows_not_valid_yet', delivery)",
                       "self.note_save_wait('satisfied', delivery)"):
            self.assertIn(needle, source)

    def test_a_quit_with_its_rows_read_back_is_named_and_is_never_a_pass(self):
        import types
        import character_creation_diagnostic as creation
        def run(record):
            events = []
            import diagnostic as base
            context = types.SimpleNamespace(report={} if record is None else {'client_quit_save': record})
            # The real method's signature (its first parameter is named "kind"): a field of that name would throw.
            real = base.Context.event if hasattr(base, 'Context') else None
            def event(kind, **fields): events.append((kind, fields))
            context.event = event
            creation.note_quit_outcome(context, 'a' * 32)
            return context.report.get('session_outcome'), events
        good = {'format': 1, 'client_exit_code': 0, 'rows_verified': True, 'character_id': 2, 'map_id': 1}
        outcome, events = run(dict(good))
        self.assertEqual((outcome['kind'], outcome['is_a_pass'], outcome['character_id']), ('game_quit_saved_rows_verified', False, 2))
        self.assertEqual(events, [('character_session_outcome', {'format': 1, 'session_id': 'a' * 32,
                                   'outcome': 'game_quit_saved_rows_verified', 'is_a_pass': False, 'character_id': 2})])
        # Both must agree: a crash with rows that happen to be saved, or a clean exit with nothing read back, is not a quit.
        for record in (None, dict(good, client_exit_code=3), dict(good, client_exit_code=None), dict(good, rows_verified=False),
                       dict(good, rows_verified=None), dict(good, character_id=None)):
            self.assertEqual(run(record), (None, []))
        runtime = (ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive/ClientRuntime.java').read_text()
        self.assertIn('"game_quit_saved_rows_verified".equals(event.optString("outcome")) && !event.optBoolean("is_a_pass", true)', runtime)
        self.assertIn('quitSaveReadBack ? "Game quit, save read back"', runtime)
        self.assertLess(runtime.index(': guestPassed ? label + " check incomplete. Export the latest report."'),
                        runtime.index(': quitSaveReadBack ? "You quit from the game\'s own menu.'))

    def test_the_spares_age_is_measured_when_the_request_reaches_it(self):
        source = (ROOT / 'android/guest/character_zoning.py').read_text()
        body = source[source.index('    def _assign_spare(self, map_id, cookie):'):source.index('    def _graphs_ahead_must_yield')
                      if '    def _graphs_ahead_must_yield' in source else None]
        self.assertLess(body.index('asked = time.monotonic()'), body.index('self.install_zone_beacon_graph(map_id, runtime)'))
        self.assertIn("spare['loaded_seconds'] = round(asked - spare['launch_monotonic'], 3)", body)
        self.assertIn("spare['assignment_graph_seconds'] = round(now - asked, 3)", body)

    def test_an_oversized_old_report_cannot_refuse_play_and_the_record_is_retired(self):
        java = ROOT / 'android'
        reports = (java / 'recovery/src/main/java/io/github/russianranger/cohclientinteractive/ClientReports.java').read_text()
        runtime = (java / 'interactive/src/main/java/io/github/russianranger/cohclientinteractive/ClientRuntime.java').read_text()
        preserve = reports[reports.index('public static synchronized File preservePrevious(File filesRoot)'):]
        self.assertLess(preserve.index('setAsideOversized(state);'), preserve.index('List<Path> sources = guestSources(state);'))
        self.assertIn('ClientReports.SET_ASIDE_RECORD', runtime[runtime.index('static void retirePreviousGuestOutput'):])
        # Play preserves, then retires: the order the Thor was stuck in is unchanged, only its first step can no longer refuse.
        self.assertLess(runtime.index('ClientReports.preservePrevious(home.getParentFile());'), runtime.index('removePreviousGuestOutput();'))

    def test_no_event_carries_a_field_named_like_the_event_methods_own_parameter(self):
        # diagnostic.Context.event(self, kind, **fields): "kind=..." among the fields is a TypeError at run time.
        import ast
        found = []
        for path in sorted((ROOT / 'android/guest').glob('*.py')) + [ROOT / 'armport/app/armport_interactive.py']:
            for node in ast.walk(ast.parse(path.read_text())):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ('event', '_spare_event')
                        and any(keyword.arg == 'kind' for keyword in node.keywords)):
                    found.append('%s:%d' % (path.name, node.lineno))
        self.assertEqual(found, [])
