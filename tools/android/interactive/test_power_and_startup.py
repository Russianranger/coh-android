"""14.0.18: less work while nothing needs it, and a shorter start.

Thor 14.0.16 (export 20261220-204632), in the world at 60 FPS: the client 156 to 166 % of a
processor core, the display server 27 to 32, the Wine server 23, the DbServer 20 with nothing to
do, an empty zone server 8; the display server cut every frame into 1,025 rectangles on average;
the GPU check took 30 to 36 s of every launch; the first zone server in a freshly prepared data
folder spent 57 to 77 s compiling the power definitions again. The cases below are the rules that
change those, with the session's own figures where a rule has one.
"""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'android/guest'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import character_zoning as zoning
import character_zoning_scheduler as scheduler
import client_gpu_profile as gpu
import diagnostic as base
import presentation_diagnostic as presentation
import single_player_content
import test_client_gpu_profile as gpu_fixtures

SESSION = 'c' * 32


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class FrameCapFile(unittest.TestCase):
    """scheduler.FrameCap: one writer, the lowest cap any reason asks for, the client's own rules kept."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.path, self.log, self.clock = self.work / 'armport-fps-cap.txt', self.work / 'armport_stdio.txt', Clock()
        self.log.write_text('Renderer initialization complete\n')
        self.cap = scheduler.FrameCap(self.path, self.log, 60, clock=self.clock)

    def client(self, event, cap, saved=60):
        with self.log.open('a') as stream:
            stream.write('ARMPORT_FPS_CAP_V1 event=%s cap=%d saved=%d maxfps=%d\n' % (event, cap, saved, cap))

    def step(self, seconds=0.5):
        self.clock.now += seconds
        return self.cap.sync()

    def test_no_reason_no_file_and_the_lowest_reason_wins(self):
        self.assertIsNone(self.cap.sync())
        self.assertFalse(self.path.exists())
        self.cap.want('choice', 40)
        self.assertEqual(self.cap.sync(), 40)
        self.assertEqual(self.path.read_text(), '40\n')
        self.assertFalse(self.path.with_name(self.path.name + '.tmp').exists())
        self.assertEqual(self.cap.record['written'], 1)
        self.assertEqual(self.cap.sync(), 40)                 # nothing to do: no second write
        self.assertEqual(self.cap.record['written'], 1)

    def test_a_cap_at_or_above_the_clients_own_is_never_written(self):
        cap = scheduler.FrameCap(self.path, self.log, 30, clock=self.clock)     # the 60 FPS option is off
        cap.want('choice', 40)
        self.assertIsNone(cap.sync())
        cap.want('choice', 30)
        self.assertIsNone(cap.sync())
        self.assertFalse(self.path.exists())
        cap.want('trip', 10)
        self.assertEqual(cap.sync(), 10)

    def test_values_outside_the_clients_range_are_brought_into_it(self):
        self.cap.want('background', 1)
        self.assertEqual(self.cap.sync(), scheduler.FRAME_CAP_MIN)
        self.assertEqual(self.path.read_text(), '5\n')

    def test_another_value_waits_until_the_client_says_it_went_back(self):
        """The client does not follow a value that changes while one is applied (patch 0121)."""
        self.cap.want('choice', 40)
        self.cap.sync()
        self.client('applied', 40)
        self.cap.want('trip', 10)
        self.assertIsNone(self.step())                          # the 40 is taken away first
        self.assertFalse(self.path.exists())
        for _ in range(8):                                      # the client is loading: it has not looked
            self.assertIsNone(self.step())
        self.assertFalse(self.path.exists())
        self.assertGreaterEqual(self.cap.record['waited_for_client'], 8)
        self.client('restored', 40)
        self.assertEqual(self.step(), 10)
        self.assertEqual(self.path.read_text(), '10\n')
        # And back: the trip ends while the client holds 10.
        self.client('applied', 10)
        self.cap.want('trip', None)
        self.assertIsNone(self.step())
        self.assertIsNone(self.step())
        self.client('restored', 10)
        self.assertEqual(self.step(), 40)
        self.assertEqual((self.cap.record['client_applied'], self.cap.record['client_restored']), (2, 2))

    def test_a_value_the_client_never_applied_holds_nothing_back(self):
        self.cap.want('trip', 10)
        self.cap.sync()                                         # written; the client never looked
        self.cap.want('trip', None)
        self.cap.want('background', 5)
        self.assertIsNone(self.step(0.1))                       # removed
        self.assertIsNone(self.step(0.1))                       # not yet: a line may still be on its way
        self.assertEqual(self.step(0.5), 5)

    def test_the_same_value_again_needs_no_wait(self):
        self.cap.want('station', 10)
        self.cap.sync()
        self.client('applied', 10)
        self.cap.want('station', None)
        self.assertIsNone(self.step(0.01))
        self.cap.want('trip', 10)
        self.assertEqual(self.step(0.01), 10)                   # the client keeps 10 either way

    def test_a_change_made_with_maxfps_counts_as_going_back(self):
        self.cap.want('choice', 40)
        self.cap.sync()
        self.client('applied', 40)
        self.cap.want('choice', None)
        self.cap.want('trip', 10)
        self.step()
        self.client('kept_user_change', 40)
        self.assertEqual(self.step(), 10)

    def test_a_new_client_process_holds_nothing(self):
        self.cap.want('choice', 40)
        self.cap.sync()
        self.client('applied', 40)
        self.cap.want('trip', 10)
        self.step()
        self.log.write_text('')                                 # the retry's process began the file again
        self.assertEqual(self.step(), 10)

    def test_without_the_clients_output_a_different_value_waits_three_seconds(self):
        cap = scheduler.FrameCap(self.path, self.work / 'absent.txt', 60, clock=self.clock)
        cap.want('choice', 40)
        cap.sync()
        cap.want('trip', 10)
        self.clock.now += 0.5; self.assertIsNone(cap.sync())
        self.clock.now += 1.0; self.assertIsNone(cap.sync())
        self.clock.now += 1.0; self.assertIsNone(cap.sync())
        self.clock.now += 1.1; self.assertEqual(cap.sync(), 10)

    def test_a_folder_that_cannot_be_written_is_reported_and_nothing_is_raised(self):
        cap = scheduler.FrameCap(self.work / 'missing' / 'cap.txt', self.log, 60, clock=self.clock)
        cap.want('trip', 10)
        self.assertIsNone(cap.sync())
        self.assertIn('FileNotFoundError', cap.record['error'])

    def test_close_removes_the_file(self):
        self.cap.want('trip', 10)
        self.cap.sync()
        self.cap.close()
        self.assertFalse(self.path.exists())

    def test_a_file_removed_by_a_new_client_start_is_written_again(self):
        """Each client start unlinks the cap file; the second attempt must get the cap too."""
        self.cap.want('choice', 40)
        self.assertEqual(self.cap.sync(), 40)
        self.path.unlink()
        self.log.write_text('')                                 # the new process's output
        self.assertEqual(self.step(), 40)
        self.assertEqual(self.path.read_text(), '40\n')
        self.assertEqual(self.cap.record['written'], 2)


class FrameCapSecondWitness(unittest.TestCase):
    """The client's frame-rate line names the cap it draws with: a second witness beside its cap lines.

    CI run 51012103939, the first with the real client: after a zone's wait the client's "restored"
    line was not read for the rest of the session (788 looks), and the player's cap was never
    written again. Thor exports of 2026-11-04 and -05 show applied and restored in pairs in the world.
    """

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.path, self.log, self.clock = self.work / 'armport-fps-cap.txt', self.work / 'armport_stdio.txt', Clock()
        self.log.write_text('Renderer initialization complete\n')
        self.cap = scheduler.FrameCap(self.path, self.log, 60, clock=self.clock)

    def say(self, text):
        with self.log.open('a') as stream:
            stream.write(text)

    def client(self, event, cap, saved=60):
        self.say('ARMPORT_FPS_CAP_V1 event=%s cap=%d saved=%d maxfps=%d\n' % (event, cap, saved, cap))

    def frames(self, maxfps, fps=None):
        self.say('ARMPORT_FRAME_RATE_V1 fps=%.2f frames=300 seconds=5.00 maxfps=%d menu=10\n' % (fps or maxfps, maxfps))

    def step(self, seconds=0.5):
        self.clock.now += seconds
        return self.cap.sync()

    def hold(self, value):
        self.cap.want('choice', value)
        self.assertEqual(self.step(), value)
        self.client('applied', value)
        self.assertEqual(self.step(), value)

    def test_a_restored_line_that_never_comes_is_made_up_for_by_the_frame_rate_line(self):
        self.hold(40)
        self.cap.want('trip', 10)
        self.assertIsNone(self.step())                          # 40 taken away
        for _ in range(6):
            self.assertIsNone(self.step())                      # no word from the client: waits
        self.frames(60)                                         # it draws with its own cap again
        self.assertEqual(self.step(), 10)
        self.assertEqual(self.cap.record['released_seen_in_frame_rate'], 1)
        self.assertEqual(self.cap.record['client_maxfps'], 60)
        # Back: the trip ends, and again only the frame-rate line tells.
        self.client('applied', 10, saved=60)
        self.step()
        self.cap.want('trip', None)
        self.assertIsNone(self.step())
        self.frames(10)                                         # still the cap taken away: not yet
        self.assertIsNone(self.step())
        self.assertIsNone(self.step())
        self.frames(60)
        self.assertEqual(self.step(), 40)
        self.assertEqual(self.cap.record['released_seen_in_frame_rate'], 2)
        self.assertEqual(self.path.read_text(), '40\n')

    def test_a_frame_rate_line_from_before_the_change_does_not_count(self):
        """Printed while the old cap was still in the file, read just after it was taken away."""
        self.hold(10)
        self.cap.want('choice', 40)
        self.frames(60)                                         # the client's line of five seconds ago
        self.assertIsNone(self.step())                          # read in the same look that takes 10 away
        self.frames(60)                                         # printed between that look and the next
        self.assertIsNone(self.step())                          # the look before it was not after the change
        self.assertEqual(self.cap.record['released_seen_in_frame_rate'], 0)
        self.frames(10)
        self.assertIsNone(self.step())
        self.frames(60)
        self.assertEqual(self.step(), 40)

    def test_frames_at_the_files_value_stand_in_for_a_missed_applied_line(self):
        self.cap.want('trip', 10)
        self.assertEqual(self.step(), 10)
        self.step()
        self.frames(10)                                         # no "applied" was read
        self.step()
        self.assertEqual((self.cap.client_value, self.cap.record['applied_seen_in_frame_rate']), (10, 1))
        self.cap.want('trip', None)
        self.cap.want('choice', 40)
        self.assertIsNone(self.step())
        self.assertIsNone(self.step(2.0))                       # known to hold 10: 40 is not written over it
        self.assertFalse(self.path.exists())
        self.client('restored', 10)
        self.assertEqual(self.step(), 40)

    def test_a_client_that_still_draws_with_a_lower_cap_is_made_to_let_go(self):
        """The one way to be left at 10 FPS: the file names 40 while the client never let go of 10."""
        self.cap.want('trip', 10)
        self.assertEqual(self.step(), 10)                       # written; its "applied" is never read
        self.cap.want('trip', None)
        self.cap.want('choice', 40)
        self.assertIsNone(self.step())                          # 10 taken away
        self.assertEqual(self.step(), 40)                       # nothing said it was applied: 40 written
        self.frames(60)
        self.step()                                             # a line from before: nothing
        self.frames(10)                                         # but its frames are drawn with 10
        self.assertIsNone(self.step())                          # the file is taken away once more
        self.assertFalse(self.path.exists())
        self.assertEqual(self.cap.record['lower_cap_let_go'], 1)
        self.frames(10)
        self.assertIsNone(self.step())                          # not before it lets go
        self.frames(60)                                         # it has: 40 is written in the same look
        self.assertEqual(self.step(), 40)
        self.frames(60)                                         # printed before it looked at the file again
        self.assertEqual(self.step(), 40)
        self.frames(40)
        self.assertEqual(self.step(), 40)
        self.frames(40)
        self.assertEqual(self.step(), 40)
        self.assertEqual(self.cap.record['lower_cap_let_go'], 1)
        self.assertEqual(self.cap.client_value, 40)

    def test_the_players_own_lower_maxfps_is_left_alone_until_it_changes(self):
        """/maxfps 10 by hand looks the same in the line; nothing is forced, and 40 comes back after it."""
        self.cap.want('trip', 10)
        self.step()
        self.client('applied', 10)
        self.step()
        self.cap.want('trip', None)
        self.cap.want('choice', 40)
        self.step()
        self.client('restored', 10)
        self.assertEqual(self.step(), 40)
        for _ in range(3):
            self.frames(10)                                     # the player typed /maxfps 10
            self.step()
        self.assertFalse(self.path.exists())
        self.assertEqual(self.cap.record['lower_cap_let_go'], 1)
        self.frames(60)                                         # and later 60
        self.step()
        self.assertEqual(self.step(), 40)

    def test_a_cap_line_glued_to_unfinished_output_is_read(self):
        self.cap.want('choice', 40)
        self.assertEqual(self.step(), 40)
        self.say('Loading zone .......ARMPORT_FPS_CAP_V1 event=applied cap=40 saved=60 maxfps=40\n')
        self.step()
        self.assertEqual((self.cap.client_value, self.cap.record['client_applied']), (40, 1))
        self.cap.want('choice', None)
        self.assertIsNone(self.step())
        self.say('...ARMPORT_FPS_CAP_V1 event=restored cap=40 saved=60 maxfps=60\n')
        self.step()
        self.assertEqual((self.cap.client_value, self.cap.record['client_restored']), (None, 1))

    def test_the_record_keeps_what_happened_in_order(self):
        self.hold(40)
        self.cap.want('trip', 10)
        self.step()
        self.client('restored', 40)
        self.step()
        events = [row[1:] for row in self.cap.record['recent']]
        self.assertEqual(events, [['written', 40], ['applied', 40], ['removed', 40], ['restored', '40'], ['written', 10]])
        self.assertTrue(all(type(row[0]) is float for row in self.cap.record['recent']))
        for _ in range(40):
            self.cap._note('x', 1)
        self.assertEqual(len(self.cap.record['recent']), scheduler.FRAME_CAP_RECENT)

    def test_without_frame_rate_lines_nothing_changes(self):
        self.hold(40)
        self.cap.want('trip', 10)
        self.assertIsNone(self.step())
        for _ in range(20):
            self.assertIsNone(self.step())
        self.assertEqual(self.cap.record['frame_rate_lines'], 0)
        self.client('restored', 40)
        self.assertEqual(self.step(), 10)


def zone(ready):
    process = SimpleNamespace(process=Mock(), overflow=False, output=bytearray())
    process.process.poll.return_value = None
    return {'process': process, 'ready': ready}


class FrameCapReasons(unittest.TestCase):
    """character_zoning: which moments ask for a lower cap."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        (self.work / 'state').mkdir()
        (self.work / 'client').mkdir()
        value = zoning.LocalCharacterZoningServer.__new__(zoning.LocalCharacterZoningServer)
        value.owner = SimpleNamespace(args=SimpleNamespace(state=self.work / 'state', session_id=SESSION),
                                      armport_fps_cap_file=self.work / 'client' / 'armport-fps-cap.txt',
                                      armport_work=self.work / 'client')
        self.events = []
        value.ctx = SimpleNamespace(event=lambda kind, **fields: self.events.append((kind, fields)),
                                    report={'armport_gameplay_fps': {'requested_cap': 60}})
        value.zoning_report = {}
        value.maps = {}
        value.frame_cap = None
        value.frame_cap_trip = None
        self.value, self.path = value, value.owner.armport_fps_cap_file

    def visibility(self, visible, session=SESSION):
        (self.work / 'state' / 'app-visibility.json').write_text(json.dumps(
            {'format': 1, 'session_id': session, 'visible': visible, 'utc_ms': int(time.time() * 1000)}))

    def test_nothing_asks_nothing_is_written(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(zoning.FRAME_CAP_ENV, None)
            self.assertIsNone(self.value.tick_frame_cap())
        self.assertFalse(self.path.exists())
        self.assertEqual(self.value.zoning_report['frame_cap']['client_cap'], 60)
        self.assertEqual(self.events, [])

    def test_the_players_choice_of_40_is_held_from_the_first_tick(self):
        with patch.dict(os.environ, {zoning.FRAME_CAP_ENV: '40'}):
            self.assertEqual(self.value.tick_frame_cap(), 40)
        self.assertEqual(self.path.read_text(), '40\n')
        self.assertEqual(self.value.zoning_report['frame_cap']['choice'], 40)
        self.assertEqual(self.events, [('frame_cap', {'format': 1, 'session_id': SESSION, 'is_success_proof': False,
                                                      'cap': 40, 'reasons': ['choice'], 'client_cap': 60})])

    def test_a_choice_that_is_not_a_cap_is_ignored(self):
        for text in ('', '0', '60', '4', '100', 'fast', '45.5'):
            self.value.frame_cap = None
            with patch.dict(os.environ, {zoning.FRAME_CAP_ENV: text}):
                self.assertIsNone(self.value.tick_frame_cap(), text)
            self.assertNotIn('choice', self.value.frame_cap.wants)

    def test_on_the_device_a_zone_wait_holds_nothing(self):
        """The 26 s Atlas Park took on 2026-12-20 were at the character list, where the client's own
        lines show 10 FPS; the waits in the world that day were 2.2 s and 0.5 s. Nothing was measured
        against a wait in the world, so no cap is named there and the file is not touched."""
        os.environ.pop(zoning.TRIP_FPS_CAP_ENV, None)
        self.assertIsNone(zoning.trip_fps_cap())
        self.value.maps[1] = zone(ready=False)
        self.value.frame_cap_trip = {'map_id': 1, 'since': time.monotonic()}
        self.assertIsNone(self.value.tick_frame_cap())
        self.assertFalse(self.path.exists())
        self.assertNotIn('trip', self.value.frame_cap.record['reasons'])
        self.assertIsNotNone(self.value.frame_cap_trip)         # the wait itself is still followed
        self.value.maps[1]['ready'] = True
        self.assertIsNone(self.value.tick_frame_cap())
        self.assertIsNone(self.value.frame_cap_trip)
        # The player's own cap stays through a wait.
        self.value.frame_cap = None
        with patch.dict(os.environ, {zoning.FRAME_CAP_ENV: '40'}):
            self.value.maps[1] = zone(ready=False)
            self.value.frame_cap_trip = {'map_id': 1, 'since': time.monotonic()}
            self.assertEqual(self.value.tick_frame_cap(), 40)
            self.assertEqual(self.value.tick_frame_cap(), 40)
        self.assertEqual(self.value.frame_cap.record['removed'], 0)

    def test_a_zone_wait_holds_the_named_cap_until_the_zone_is_ready(self):
        with patch.dict(os.environ, {zoning.TRIP_FPS_CAP_ENV: '10'}):
            self.value.maps[1] = zone(ready=False)
            self.value.frame_cap_trip = {'map_id': 1, 'since': time.monotonic()}
            self.assertEqual(self.value.tick_frame_cap(), 10)
            self.assertEqual(self.path.read_text(), '10\n')
            self.value.maps[1]['ready'] = True
            self.assertIsNone(self.value.tick_frame_cap())
        self.assertFalse(self.path.exists())
        self.assertIsNone(self.value.frame_cap_trip)

    def test_ci_may_name_another_cap_for_the_wait_and_the_app_never_does(self):
        """CI's client runs at 10 FPS: with 9 as the player's cap and 8 for the wait the exchange runs there."""
        os.environ.pop(zoning.TRIP_FPS_CAP_ENV, None)
        self.assertIsNone(zoning.trip_fps_cap())
        for text, expected in (('8', 8), ('5', 5), ('59', 59), ('', None), ('4', None), ('60', None), ('100', None),
                               ('8.0', None), ('-8', None), ('eight', None), (' 8', None)):
            with patch.dict(os.environ, {zoning.TRIP_FPS_CAP_ENV: text}):
                self.assertEqual(zoning.trip_fps_cap(), expected, text)
        runtime = (ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive/ClientRuntime.java').read_text()
        self.assertNotIn('COH_TRIP_FPS_CAP', runtime)
        host = (ROOT / 'armport/app/interactive_host.py').read_text()
        self.assertIn("command.insert(command.index('/usr/bin/python3'), 'COH_FRAME_CAP=9')", host)
        self.assertIn("command.insert(command.index('/usr/bin/python3'), 'COH_TRIP_FPS_CAP=8')", host)

    def test_the_whole_exchange_as_ci_runs_it(self):
        """9 held, 8 while a zone loads, 9 again: each change waits for the client's own word."""
        self.value.ctx.report['armport_gameplay_fps'] = {'requested_cap': 10}
        log = self.work / 'client' / 'armport_stdio.txt'
        log.write_text('')

        def client(event, cap):
            with log.open('a') as stream:
                stream.write('ARMPORT_FPS_CAP_V1 event=%s cap=%d saved=10 maxfps=%d\n' % (event, cap, cap))

        with patch.dict(os.environ, {zoning.FRAME_CAP_ENV: '9', zoning.TRIP_FPS_CAP_ENV: '8'}):
            self.assertEqual(self.value.tick_frame_cap(), 9)
            client('applied', 9)
            self.value.maps[1] = zone(ready=False)
            self.value.frame_cap_trip = {'map_id': 1, 'since': time.monotonic()}
            self.assertIsNone(self.value.tick_frame_cap())          # 9 taken away
            self.assertIsNone(self.value.tick_frame_cap())          # the client still holds it
            client('restored', 9)
            self.assertEqual(self.value.tick_frame_cap(), 8)
            client('applied', 8)
            self.value.maps[1]['ready'] = True
            self.assertIsNone(self.value.tick_frame_cap())
            client('restored', 8)
            self.assertEqual(self.value.tick_frame_cap(), 9)
        record = self.value.zoning_report['frame_cap']
        self.assertEqual((record['written'], record['removed'], record['client_applied'], record['client_restored']),
                         (3, 2, 2, 2))
        self.assertGreaterEqual(record['waited_for_client'], 1)
        self.assertEqual(record['client_cap'], 10)

    def test_a_start_that_failed_or_never_ends_lets_go_of_the_cap(self):
        with patch.dict(os.environ, {zoning.TRIP_FPS_CAP_ENV: '10'}):
            for change in (lambda: setattr(self.value.maps[1]['process'].process.poll, 'return_value', 1),
                           lambda: self.value.frame_cap_trip.update(since=time.monotonic() - zoning.TRIP_FPS_CAP_SECONDS - 1)):
                self.value.maps[1] = zone(ready=False)
                self.value.frame_cap_trip = {'map_id': 1, 'since': time.monotonic()}
                self.assertEqual(self.value.tick_frame_cap(), 10)
                change()
                self.assertIsNone(self.value.tick_frame_cap())
                self.assertIsNone(self.value.frame_cap_trip)

    def test_the_cap_holds_while_room_is_made_before_the_launch(self):
        """The client waits from the request on; the zone's process exists only after the old one has gone."""
        with patch.dict(os.environ, {zoning.TRIP_FPS_CAP_ENV: '10'}):
            self.value.maps.pop(1, None)
            self.value.frame_cap_trip = {'map_id': 1, 'since': time.monotonic()}
            self.assertEqual(self.value.tick_frame_cap(), 10)
            self.assertIsNotNone(self.value.frame_cap_trip)
            self.value.maps[1] = zone(ready=False)                  # launched
            self.assertEqual(self.value.tick_frame_cap(), 10)
            self.value.maps[1]['ready'] = True
            self.assertIsNone(self.value.tick_frame_cap())
            # A request that never gets a process does not hold the cap for ever.
            self.value.maps.pop(1)
            self.value.frame_cap_trip = {'map_id': 1, 'since': time.monotonic() - zoning.TRIP_FPS_CAP_SECONDS - 1}
            self.assertIsNone(self.value.tick_frame_cap())

    def test_the_first_zone_started_early_is_followed_from_the_games_request(self):
        """A hold only where a cap is named (CI); the client is at its menu's 10 FPS there in any case."""
        source = (ROOT / 'android/guest/character_zoning.py').read_text()
        early = source.index('def _tick_early_zone(self, supervisor):')
        asked = source.index("self.initial_zone_event('starting', map_id)", early)
        self.assertIn("self.frame_cap_trip = {'map_id': map_id, 'since': now}", source[asked:asked + 420])
        self.assertLess(asked - early, 1600)

    def test_a_refused_start_takes_the_trip_away(self):
        source = (ROOT / 'android/guest/character_zoning.py').read_text()
        failed = source.index('supervisor.start_failed(entry, failure)')
        self.assertIn("if trip is not None and trip.get('map_id') == entry.get('map_id'):\n                    self.frame_cap_trip = None",
                      source[failed:failed + 520])

    def test_the_app_in_the_background_holds_ten_frames_for_this_session_only(self):
        self.visibility(False)
        self.assertEqual(self.value.tick_frame_cap(), zoning.BACKGROUND_FPS_CAP)
        self.assertEqual((zoning.BACKGROUND_FPS_CAP, self.path.read_text()), (10, '10\n'))     # the game's own menu rate
        self.visibility(True)
        self.assertIsNone(self.value.tick_frame_cap())
        self.visibility(False, session='d' * 32)                # another session's file
        time.sleep(0.45)
        self.assertIsNone(self.value.tick_frame_cap())
        self.assertTrue(self.value.read_app_visibility())
        (self.work / 'state' / 'app-visibility.json').write_text('not json')
        self.assertTrue(self.value.read_app_visibility())

    def test_without_the_arm64_clients_cap_file_nothing_happens(self):
        del self.value.owner.armport_fps_cap_file
        self.assertIsNone(self.value.tick_frame_cap())
        self.assertNotIn('frame_cap', self.value.zoning_report)

    def test_a_zone_request_starts_the_trip(self):
        source = (ROOT / 'android/guest/character_zoning.py').read_text()
        request = source.index("self.memory_mark('zone_request_%d' % map_id)")
        self.assertIn("self.frame_cap_trip = {'map_id': map_id, 'since': received}", source[request:request + 520])
        # Written at once when no other cap is held: nothing looks at the file again until the launch.
        self.assertIn("if getattr(getattr(self, 'frame_cap', None), 'file_value', None) is None:\n            self.tick_frame_cap()",
                      source[request:request + 700])
        peek = source.index('def ready_line_peek(self):')
        self.assertIn('self.tick_frame_cap()', source[peek:peek + 1600])


class ProgramCpu(unittest.TestCase):
    def test_every_part_of_the_game_gets_its_own_name(self):
        label = scheduler.program_label
        cases = {
            b'python3\0/state/armport_interactive.py\0--wineserver\0/opt/wine/bin/wineserver\0--xserver\0/usr/bin/Xtigervnc': 'supervisor',
            b'/opt/wine/bin/wineserver\0': 'wine_server', b'/usr/bin/Xtigervnc\0:101\0-geometry\0001280x720': 'display',
            b'postgres: checkpointer \0': 'postgres', b'/usr/lib/postgresql/15/bin/postgres\0-D\0/state/pg': 'postgres',
            b'Z:\\state\\diagnostic\\local-login-server-abc-zones\\MapServer.exe\0-db\000127.0.0.1': 'zone_server',
            b'Z:\\state\\diagnostic\\local-login-server-abc\\DbServer.exe\0-start\0000': 'dbserver',
            b'/opt/wine/bin/wine\0Z:\\client\\CityOfHeroes.exe\0-project\0coh': 'client',
            b'C:\\windows\\system32\\explorer.exe\0/desktop': 'wine_other',
            b'/data/app/~~x/io.github.russianranger.cohclientinteractive-y/lib/arm64/libproot.so\0-r\0rootfs': 'proot',
            b'/data/app/~~x/io.github.russianranger.cohclientinteractive-y/lib/arm64/libproot-ioctl.so\0-r\0rootfs': 'proot',
            b'/data/user/0/pkg/files/m2/runtime/libproot.so\0-r\0rootfs': 'proot', b'proot\0-0': 'proot',
            b'io.github.russianranger.cohclientinteractive\0': 'app', b'sh\0-c\0sleep 1': 'other', b'': 'other'}
        for command, expected in cases.items():
            self.assertEqual(label(command), expected, command)

    def test_ticks_and_memory_are_added_up_by_program(self):
        with tempfile.TemporaryDirectory() as temporary:
            proc = Path(temporary)
            rows = {'100': (b'/opt/wine/bin/wine\0Z:\\c\\CityOfHeroes.exe', 7000, 900, 590000),
                    '101': (b'/usr/bin/Xtigervnc\0:101', 300, 500, 15000),
                    '102': (b'Z:\\s\\MapServer.exe\0-db', 100, 20, 400000), '103': (b'Z:\\s\\MapServer.exe\0-db', 60, 30, 280000),
                    '104': (b'python3\0/state/armport_interactive.py', 40, 80, 40000)}
            for pid, (command, user, system, pages) in rows.items():
                (proc / pid).mkdir()
                (proc / pid / 'cmdline').write_bytes(command)
                fields = ['S'] + ['0'] * 10 + [str(user), str(system)] + ['0'] * 8 + [str(pages)] + ['0'] * 10
                (proc / pid / 'stat').write_text('%s (some (name)) %s\n' % (pid, ' '.join(fields)))
            (proc / 'self').mkdir()
            (proc / '105').mkdir()                              # a process that ended between the two reads
            result = scheduler.program_cpu(proc)
        page = scheduler.PAGE_KIB
        self.assertEqual(result['client'], [1, 7900, 590000 * page // 1024])
        self.assertEqual(result['display'], [1, 800, 15000 * page // 1024])
        self.assertEqual(result['zone_server'], [2, 210, 400000 * page // 1024 + 280000 * page // 1024])
        self.assertEqual(result['supervisor'][:2], [1, 120])
        self.assertGreater(result['ticks_per_second'], 0)
        self.assertIsNone(scheduler.program_cpu(Path(temporary) / 'gone'))

    def test_a_sample_goes_to_the_report_every_thirty_seconds_up_to_its_bound(self):
        instance = SimpleNamespace(zoning_report={'program_cpu': {'samples': []}})
        with patch.object(scheduler, 'program_cpu', return_value={'client': [1, 5, 9], 'ticks_per_second': 100}):
            first = zoning.program_cpu_sample(instance, 100.0)
            self.assertEqual(first['programs']['client'], [1, 5, 9])
            self.assertIsNone(zoning.program_cpu_sample(instance, 100.0 + zoning.PROGRAM_CPU_INTERVAL_SECONDS - 1))
            self.assertIsNotNone(zoning.program_cpu_sample(instance, 100.0 + zoning.PROGRAM_CPU_INTERVAL_SECONDS))
            self.assertEqual(len(instance.zoning_report['program_cpu']['samples']), 2)
            instance.zoning_report['program_cpu']['samples'] = [first] * zoning.PROGRAM_CPU_SAMPLES
            instance.program_cpu_next = 0
            self.assertIsNotNone(zoning.program_cpu_sample(instance, 500.0))
            self.assertEqual(len(instance.zoning_report['program_cpu']['samples']), zoning.PROGRAM_CPU_SAMPLES)
            self.assertIs(instance.zoning_report['program_cpu']['truncated'], True)
            # After the listed two hours the newest sample is still kept (the session's whole use).
            self.assertEqual(instance.zoning_report['program_cpu']['latest']['programs']['client'], [1, 5, 9])
        self.assertIsNone(zoning.program_cpu_sample(SimpleNamespace(zoning_report={}), 1.0))


class DisplayServer(unittest.TestCase):
    def start(self, environment):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        work = Path(temporary.name)
        owner = presentation.PresentationDiagnostic.__new__(presentation.PresentationDiagnostic)
        socket_path = work / 'view.sock'
        started = {}

        def start(label, command, env=None):
            started['command'] = [str(part) for part in command]
            raise RuntimeError('stop here')
        owner.ctx = SimpleNamespace(stage=lambda name: None, start=start, report={}, check=lambda: None)
        owner.args = SimpleNamespace(xserver='/usr/bin/Xtigervnc')
        owner.wine_env, owner.base_env, owner.presentation_socket = {}, {}, socket_path
        owner.screen_size = lambda: (1280, 720)
        with patch.dict(os.environ, environment):
            if 'COH_DISPLAY_COMPARE' not in environment:
                os.environ.pop('COH_DISPLAY_COMPARE', None)
            with self.assertRaises(RuntimeError):
                owner.start_wine()
        return started['command']

    def test_frames_are_no_longer_compared_unless_the_old_path_is_asked_for(self):
        """Thor 14.0.16: 35,232,941 rectangles for 34,357 frames, and 27 to 32 % of a core in the display server."""
        command = self.start({})
        self.assertEqual(command[-2:], ['-CompareFB', '0'])
        self.assertIn('1280x720', command)
        self.assertEqual(self.start({'COH_DISPLAY_COMPARE': '1'})[-1], '-localhost')
        self.assertEqual(self.start({'COH_DISPLAY_COMPARE': '0'})[-2:], ['-CompareFB', '0'])


class GpuCheckMemory(unittest.TestCase):
    """A passed Wine GL check is kept for one launch and written again only after the game drew."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.owner, self.baseline = gpu_fixtures.make_owner(self.directory)
        for name in ('wine', 'wineserver'):
            (self.directory / name).write_bytes(name.encode())
        self.owner.ctx.report.update({'wine_initialization': {'runtime_lock_sha256': 'e' * 64}})
        self.owner.ctx.report['asset_sha256']['runtime-lock.json'] = 'e' * 64
        self.wine_runs = 0
        self.path = self.owner.root / gpu.PASS_MEMORY_FILE

    def launch(self, enabled=True, label='actual-coh-client'):
        def wine(_owner, environment, executable, directory, receipt):
            self.wine_runs += 1
            receipt['probe_cleanup_safe'] = True
            return gpu_fixtures.wgl_result()
        with (mock.patch.object(gpu, 'platform_is_arm64', return_value=True),
              mock.patch.object(base, 'arm64_elf'), mock.patch.object(base, 'verify_pe32'),
              mock.patch.object(gpu, 'run_probe', return_value=gpu_fixtures.marker(gpu.NATIVE_PREFIX, gpu_fixtures.native_result())),
              mock.patch.object(gpu, 'private_wgl_probe', side_effect=wine),
              patch.dict(os.environ, {gpu.PASS_MEMORY_ENV: '1' if enabled else '0'})):
            environment = gpu.apply_profile(self.owner, self.baseline, label)
        return environment, self.owner.ctx.report['client_gpu_profile']

    def drew(self, renderer=None):
        self.owner.ctx.report['graphics_observation'] = {
            'renderer': gpu_fixtures.wgl_result()['gl_renderer'] if renderer is None else renderer,
            'renderer_classification': 'unclassified'}
        self.owner.ctx.report['renderer_initialized'] = True
        return gpu.remember_pass(self.owner)

    def next_session(self):
        report = self.owner.ctx.report
        for key in ('client_gpu_profile', 'client_gpu_profile_attempts', 'client_gpu_profile_attempt_count',
                    'graphics_observation', 'renderer_initialized'):
            report.pop(key, None)
        self.owner.args.session_id = '%032x' % (int(self.owner.args.session_id, 16) + 1)

    def test_the_first_launch_runs_the_whole_check_and_keeps_it_once_the_game_has_drawn(self):
        environment, receipt = self.launch()
        self.assertEqual((receipt['state'], self.wine_runs), ('selected_after_probes', 1))
        self.assertEqual(receipt['pass_memory']['reason'], 'none_remembered')
        self.assertFalse(self.path.exists())                    # not yet: nothing has drawn
        self.assertTrue(self.drew())
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)
        saved = json.loads(self.path.read_text())
        self.assertEqual(saved['game_renderer'], 'zink Vulkan 1.3(Turnip Adreno 740)')
        self.assertEqual(saved['launches_since_check'], 0)
        self.assertIs(receipt['pass_memory']['recorded'], True)
        self.assertFalse(self.drew())                           # once a launch

    def test_the_next_launch_skips_the_wine_part_and_uses_the_pass_once(self):
        self.launch(); self.drew(); self.next_session()
        environment, receipt = self.launch()
        self.assertEqual(self.wine_runs, 1)                     # not run again
        self.assertEqual((receipt['selected'], receipt['state']), ('turnip', gpu.REMEMBERED_STATE))
        self.assertEqual(environment['MESA_LOADER_DRIVER_OVERRIDE'], 'zink')
        probe = receipt['wine_gl_probe']
        self.assertEqual((probe['status'], probe['passed'], probe['remembered']), ('passed', True, True))
        self.assertEqual(receipt['vulkan_probe']['status'], 'passed')       # the native check ran now
        self.assertIs(receipt['pass_memory']['used'], True)
        self.assertEqual(receipt['pass_memory']['launches_since_check'], 1)
        self.assertFalse(self.path.exists())                    # taken: gone until this launch has drawn
        for flag in ('game_rendering_validated', 'hardware_acceleration_validated'):
            self.assertIs(receipt[flag], False)
        self.assertTrue(self.drew())
        self.assertEqual(json.loads(self.path.read_text())['launches_since_check'], 1)
        self.assertNotIn('remembered', json.loads(self.path.read_text())['wine_gl_probe'])

    def test_a_launch_that_never_draws_leaves_nothing_so_the_next_one_checks_in_full(self):
        self.launch(); self.drew(); self.next_session()
        self.launch()                                           # used the pass; the game then failed to start
        self.next_session()
        _, receipt = self.launch()
        self.assertEqual((receipt['state'], self.wine_runs), ('selected_after_probes', 2))

    def test_a_retry_in_the_same_launch_checks_in_full(self):
        self.launch(); self.drew(); self.next_session()
        self.launch()
        _, receipt = self.launch(label='actual-coh-client-retry')
        self.assertEqual((receipt['state'], self.wine_runs), ('selected_after_probes', 2))

    def test_anything_the_pass_depends_on_changing_means_the_whole_check(self):
        def kernel():
            patcher = mock.patch.object(os, 'uname', return_value=('Linux', 'localhost', '5.15.999-android', '#2 SMP', 'aarch64'))
            patcher.start(); self.addCleanup(patcher.stop)

        def client():
            original = gpu.current_game_producer
            gpu.current_game_producer = lambda owner: {'policy': 'armport_arm64_client_v1', 'client_executable_sha256': 'a' * 64}
            self.addCleanup(setattr, gpu, 'current_game_producer', original)
        changes = {
            'the kernel (an Android update)': kernel,
            'the Wine program': lambda: (self.directory / 'wine').write_bytes(b'another build'),
            'the runtime': lambda: (self.owner.ctx.report['wine_initialization'].update(runtime_lock_sha256='f' * 64),
                                    self.owner.ctx.report['asset_sha256'].update({'runtime-lock.json': 'f' * 64})),
            'the game client': client,
            'the driver settings': lambda: self.baseline.update(FEX_ROOTFS='/another-fex')}
        for name, change in changes.items():
            self.setUp()                                        # a device of its own for every case
            self.launch(); self.drew(); self.next_session()
            self.assertEqual(self.wine_runs, 1, name)
            change()
            _, receipt = self.launch()
            self.assertEqual(receipt['state'], 'selected_after_probes', name)
            self.assertEqual(receipt['pass_memory']['reason'], 'something_it_depends_on_changed', name)
            self.assertEqual(self.wine_runs, 2, name)
            self.assertFalse(self.path.exists(), name)          # the old pass is gone; a new one needs a drawn game

    def test_a_pass_older_than_thirty_days_is_not_used(self):
        self.launch(); self.drew(); self.next_session()
        saved = json.loads(self.path.read_text())
        saved['checked_utc'] -= gpu.PASS_MEMORY_SECONDS + 60
        self.path.write_text(json.dumps(saved)); os.chmod(self.path, 0o600)
        _, receipt = self.launch()
        self.assertEqual((receipt['state'], receipt['pass_memory']['reason']), ('selected_after_probes', 'older_than_30_days'))

    def test_a_damaged_or_foreign_record_is_removed_and_not_used(self):
        for write in (lambda: self.path.write_text('{"format": 1'),
                      lambda: self.path.write_text(json.dumps({'format': 1, 'policy': 'another'})),
                      lambda: (self.path.write_text('{}'), os.chmod(self.path, 0o644)),
                      lambda: os.symlink(self.directory / 'wine', self.path)):
            self.next_session()
            write()
            _, receipt = self.launch()
            self.assertEqual(receipt['state'], 'selected_after_probes')
            self.assertIs(receipt['pass_memory']['used'], False)
            self.assertFalse(os.path.lexists(self.path))
            self.assertTrue((self.directory / 'wine').exists())

    def test_the_option_off_neither_uses_nor_keeps_a_pass(self):
        self.launch(); self.drew(); self.next_session()
        _, receipt = self.launch(enabled=False)
        self.assertEqual((receipt['state'], self.wine_runs), ('selected_after_probes', 2))
        self.assertEqual(receipt['pass_memory']['reason'], 'not_enabled')
        self.assertTrue(self.path.exists())                     # the earlier pass is not touched
        self.assertFalse(self.drew())

    def test_the_pass_is_kept_only_when_the_game_names_the_checked_renderer(self):
        for renderer, classification in (('llvmpipe (LLVM 15.0.6, 128 bits)', 'software'), ('', 'unclassified'),
                                         ('zink Vulkan 1.3(another device)', 'unclassified')):
            self.next_session()
            self.launch()
            self.owner.ctx.report['graphics_observation'] = {'renderer': renderer, 'renderer_classification': classification}
            self.owner.ctx.report['renderer_initialized'] = True
            self.assertFalse(gpu.remember_pass(self.owner), renderer)
            self.assertFalse(self.path.exists())
        self.next_session()
        self.launch()
        self.owner.ctx.report['graphics_observation'] = {'renderer': gpu_fixtures.wgl_result()['gl_renderer'],
                                                         'renderer_classification': 'unclassified'}
        self.owner.ctx.report['renderer_initialized'] = False
        self.assertFalse(gpu.remember_pass(self.owner))

    def test_without_an_authenticated_runtime_the_whole_check_runs_and_nothing_is_kept(self):
        self.owner.ctx.report['wine_initialization'] = {}
        _, receipt = self.launch()
        self.assertEqual(receipt['state'], 'selected_after_probes')
        self.assertTrue(receipt['pass_memory']['reason'].startswith('no_identity_'))
        self.assertFalse(self.drew())

    def test_software_and_a_failed_check_keep_nothing(self):
        self.baseline['COH_CLIENT_GPU_PROFILE'] = 'software'
        with patch.dict(os.environ, {gpu.PASS_MEMORY_ENV: '1'}):
            gpu.apply_profile(self.owner, self.baseline, 'actual-coh-client')
        self.assertFalse(self.drew())
        self.assertFalse(self.path.exists())

    def test_the_session_calls_it_when_the_games_window_is_drawn_and_the_app_accepts_the_state(self):
        source = (ROOT / 'android/guest/client_interactive_diagnostic.py').read_text()
        observed = source.index("self.ctx.event('client_startup_observed'")
        self.assertIn('startup.client_gpu_profile.remember_pass(self)', source[observed:observed + 700])
        java = (ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive/ClientRuntime.java').read_text()
        self.assertIn('"' + gpu.REMEMBERED_STATE + '"', java)
        self.assertIn('"COH_GPU_CHECK_MEMORY="', java)


class KeptCompiledBins(unittest.TestCase):
    """The bins a zone server compiled for the Primalist are kept and put into the next fresh tree."""

    IMPORT = {'generation': 'generation-1', 'contract_sha256': 'a' * 64, 'file_count': 3, 'total_bytes': 9}
    SERVER = '09d7809a' + '0' * 56              # the zone server program that compiled them

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / 'diagnostic'
        self.root.mkdir()
        self.content = SimpleNamespace(identity='2215c556' + '0' * 56)
        self.names = ['server/bin/classes.bin', 'server/bin/powers.bin']

    def tree(self, name, bins=None):
        data = self.root / name / 'data'
        (data / 'server/bin').mkdir(parents=True)
        for relative, payload in (bins or {}).items():
            (data / relative).write_bytes(payload)
        return data

    def test_the_first_tree_has_nothing_to_take_and_gives_what_its_server_compiled(self):
        first = self.tree('zones')
        seeded = single_player_content.seed_kept_bins(self.content, first, self.root, self.IMPORT, self.names, self.SERVER)
        self.assertEqual((seeded['status'], seeded['seeded']), ('none_kept', []))
        (first / 'server/bin/classes.bin').write_bytes(b'CrypticS classes with Class_Primalist')
        (first / 'server/bin/powers.bin').write_bytes(b'CrypticS powers ' * 4096)
        kept = single_player_content.keep_compiled_bins(self.content, first, self.root, self.IMPORT, self.names, self.SERVER)
        self.assertEqual((kept['status'], kept['files']), ('kept', self.names))
        folder = self.root / kept['folder']
        self.assertTrue(folder.name.startswith(single_player_content.KEPT_BINS_PREFIX))
        self.assertEqual(sorted(path.name for path in folder.iterdir()), ['classes.bin', 'kept-bins.json', 'powers.bin'])
        again = single_player_content.keep_compiled_bins(self.content, first, self.root, self.IMPORT, self.names, self.SERVER)
        self.assertEqual(again['status'], 'already_kept')

    def test_a_fresh_tree_gets_them_right_after_its_stale_ones_were_dropped(self):
        """2026-12-20: 76.7 s of Mercy Island's start went to compiling powers.bin again (definitions 96.6 s)."""
        first = self.tree('zones', {'server/bin/classes.bin': b'compiled classes', 'server/bin/powers.bin': b'compiled powers'})
        single_player_content.keep_compiled_bins(self.content, first, self.root, self.IMPORT, self.names, self.SERVER)
        fresh = self.tree('kings-row')
        seeded = single_player_content.seed_kept_bins(self.content, fresh, self.root, self.IMPORT, self.names, self.SERVER)
        self.assertEqual((seeded['status'], seeded['seeded'], seeded['not_kept']), ('seeded', self.names, []))
        self.assertEqual((fresh / 'server/bin/powers.bin').read_bytes(), b'compiled powers')
        info = (fresh / 'server/bin/powers.bin').lstat()
        self.assertEqual((info.st_nlink, info.st_mode & 0o777), (1, 0o600))         # a copy of the tree's own
        self.assertEqual([path.name for path in (fresh / 'server/bin').iterdir() if path.name.startswith('.')], [])

    def test_only_what_was_dropped_is_put_there_and_nothing_is_replaced(self):
        first = self.tree('zones', {'server/bin/classes.bin': b'compiled classes', 'server/bin/powers.bin': b'compiled powers'})
        single_player_content.keep_compiled_bins(self.content, first, self.root, self.IMPORT, self.names, self.SERVER)
        fresh = self.tree('next', {'server/bin/powers.bin': b'this tree already has one'})
        seeded = single_player_content.seed_kept_bins(self.content, fresh, self.root, self.IMPORT,
                                                      ['server/bin/powers.bin', 'server/bin/origins.bin', '../escape.bin'], self.SERVER)
        self.assertEqual(seeded['seeded'], [])
        self.assertEqual((fresh / 'server/bin/powers.bin').read_bytes(), b'this tree already has one')
        self.assertFalse((fresh / 'server/bin/classes.bin').exists())

    def test_other_content_or_game_data_shares_nothing_and_replaces_the_older_folder(self):
        first = self.tree('zones', {'server/bin/classes.bin': b'compiled classes', 'server/bin/powers.bin': b'compiled powers'})
        older = single_player_content.keep_compiled_bins(self.content, first, self.root, self.IMPORT, self.names, self.SERVER)
        other_content = SimpleNamespace(identity='f' * 64)
        other_import = dict(self.IMPORT, contract_sha256='b' * 64)
        for content, imported in ((other_content, self.IMPORT), (self.content, other_import)):
            fresh = self.tree('fresh-%d' % len(list(self.root.iterdir())))
            self.assertEqual(single_player_content.seed_kept_bins(content, fresh, self.root, imported, self.names, self.SERVER)['status'], 'none_kept')
        newer = single_player_content.keep_compiled_bins(other_content, first, self.root, self.IMPORT, self.names, self.SERVER)
        self.assertEqual((newer['status'], newer['older_folders_removed']), ('kept', 1))
        self.assertFalse((self.root / older['folder']).exists())
        self.assertNotEqual(newer['folder'], older['folder'])

    def test_another_build_of_the_zone_server_compiles_its_own(self):
        """Its parse tables may be the same while it fills a bin differently: nothing is shared."""
        first = self.tree('zones', {'server/bin/classes.bin': b'compiled classes', 'server/bin/powers.bin': b'compiled powers'})
        older = single_player_content.keep_compiled_bins(self.content, first, self.root, self.IMPORT, self.names, self.SERVER)
        other = 'f00d' + '1' * 60
        fresh = self.tree('fresh')
        self.assertEqual(single_player_content.seed_kept_bins(self.content, fresh, self.root, self.IMPORT, self.names, other)['status'],
                         'none_kept')
        self.assertFalse((fresh / 'server/bin/powers.bin').exists())
        newer = single_player_content.keep_compiled_bins(self.content, first, self.root, self.IMPORT, self.names, other)
        self.assertEqual((newer['status'], newer['older_folders_removed']), ('kept', 1))
        self.assertNotEqual(newer['folder'], older['folder'])
        manifest = json.loads((self.root / newer['folder'] / 'kept-bins.json').read_text())
        self.assertEqual(manifest['identity']['mapserver_sha256'], other)

    def test_a_kept_file_that_changed_is_not_used(self):
        first = self.tree('zones', {'server/bin/classes.bin': b'compiled classes', 'server/bin/powers.bin': b'compiled powers'})
        kept = single_player_content.keep_compiled_bins(self.content, first, self.root, self.IMPORT, self.names, self.SERVER)
        (self.root / kept['folder'] / 'powers.bin').write_bytes(b'compiled POWERS')       # same size, other bytes
        fresh = self.tree('fresh')
        seeded = single_player_content.seed_kept_bins(self.content, fresh, self.root, self.IMPORT, self.names, self.SERVER)
        self.assertEqual((seeded['seeded'], seeded['not_kept']), (['server/bin/classes.bin'], ['server/bin/powers.bin']))
        (self.root / kept['folder'] / 'kept-bins.json').write_text('{}')
        self.assertEqual(single_player_content.seed_kept_bins(self.content, self.tree('fresh-2'), self.root, self.IMPORT,
                                                              self.names, self.SERVER)['status'], 'none_kept')

    def test_links_missing_files_and_unknown_game_data_keep_nothing(self):
        tree = self.tree('zones', {'server/bin/classes.bin': b'compiled classes'})
        os.symlink(tree / 'server/bin/classes.bin', tree / 'server/bin/powers.bin')
        kept = single_player_content.keep_compiled_bins(self.content, tree, self.root, self.IMPORT, self.names, self.SERVER)
        self.assertEqual(kept['files'], ['server/bin/classes.bin'])                        # the link is not a compiled file
        empty = self.tree('empty')
        self.assertEqual(single_player_content.keep_compiled_bins(self.content, empty, self.root, self.IMPORT, self.names, self.SERVER)['status'],
                         'nothing_compiled_to_keep')
        for imported, server in ((None, self.SERVER), ({}, self.SERVER), ({'contract_sha256': 'short'}, self.SERVER),
                                 (self.IMPORT, None), (self.IMPORT, 'short'), (self.IMPORT, 7)):
            self.assertEqual(single_player_content.keep_compiled_bins(self.content, tree, self.root, imported, self.names, server)['status'],
                             'identity_unknown')
            self.assertEqual(single_player_content.seed_kept_bins(self.content, empty, self.root, imported, self.names, server)['status'],
                             'identity_unknown')

    def test_the_server_program_is_read_from_the_payloads_contract_first(self):
        import local_character_server as character_server
        value = character_server.LocalCharacterServer.__new__(character_server.LocalCharacterServer)
        self.assertIsNone(value.single_player_server_program())
        value.creation_report = {'mapserver_producer': {'mapserver_sha256': 'a' * 64}}
        self.assertEqual(value.single_player_server_program(), 'a' * 64)
        value.map_contract = {'producer': {'mapserver_sha256': 'b' * 64}}
        self.assertEqual(value.single_player_server_program(), 'b' * 64)
        value.map_contract = {'producer': {'mapserver_sha256': 'short'}}
        self.assertEqual(value.single_player_server_program(), 'a' * 64)
        value.map_contract, value.creation_report = None, {'mapserver_producer': None}
        self.assertIsNone(value.single_player_server_program())

    def test_the_trees_marker_names_what_was_dropped(self):
        tree = self.tree('zones')
        self.assertEqual(single_player_content.dropped_bins(tree), [])
        (tree / single_player_content.MARKER).write_text(json.dumps({'format': 1, 'identity': 'x', 'dropped': self.names}))
        self.assertEqual(single_player_content.dropped_bins(tree), self.names)

    def test_the_server_hooks_call_both(self):
        source = (ROOT / 'android/guest/local_character_server.py').read_text()
        dropped = source.index('record = single_player_content.drop_stale_bins(content, data, installed)')
        self.assertIn("record['kept_bins'] = single_player_content.seed_kept_bins(", source[dropped:dropped + 700], self.SERVER)
        ready = source.index("row['single_player_class_compiled'] = single_player_content.class_compiled(")
        self.assertIn("row['single_player_bins_kept'] = self.keep_single_player_bins(", source[ready:ready + 300])


class KeptBinsOnTheDevicePath(unittest.TestCase):
    """The Thor's zone servers are started on the game's own request: no startup observation row
    exists for them (report of 2026-12-20: none), so the keeping runs from the half-second look."""

    IMPORT = {'contract_sha256': 'a' * 64}
    SERVER = '09d7809a' + '0' * 56

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / 'diagnostic'
        self.runtime = self.root / ('local-login-server-' + SESSION + '-zones')
        (self.runtime / 'data/server/bin').mkdir(parents=True)
        value = zoning.LocalCharacterZoningServer.__new__(zoning.LocalCharacterZoningServer)
        value.owner = SimpleNamespace(root=self.root, args=SimpleNamespace(session_id=SESSION))
        value.ctx = SimpleNamespace(report={'import_identity': self.IMPORT}, event=lambda *a, **k: None)
        value.creation_report = {'mapserver_producer': {'mapserver_sha256': self.SERVER}}
        value.single_player_content = SimpleNamespace(identity='2215c556' + '0' * 56)
        value.zoning_report = {}
        value.maps = {41: dict(zone(ready=False), runtime=self.runtime)}
        value.compiled_bins_trees = {}
        self.value = value

    def compile(self):
        data = self.runtime / 'data'
        (data / 'server/bin/classes.bin').write_bytes(b'CrypticS ' + single_player_content.CLASS_ATTRIBUTE.encode())
        (data / 'server/bin/powers.bin').write_bytes(b'CrypticS powers ' * 1024)
        (data / single_player_content.MARKER).write_text(json.dumps(
            {'format': 1, 'identity': 'x', 'dropped': ['server/bin/classes.bin', 'server/bin/powers.bin']}))

    def test_twenty_seconds_after_a_zone_is_ready_its_trees_definitions_are_kept_once(self):
        self.compile()
        self.assertIsNone(self.value.tick_compiled_bins(100.0))                 # not ready: nothing
        self.assertEqual(self.value.compiled_bins_trees, {})
        self.value.maps[41]['ready'] = True
        self.assertIsNone(self.value.tick_compiled_bins(100.5))                 # seen ready
        self.assertIsNone(self.value.tick_compiled_bins(100.5 + zoning.KEEP_COMPILED_BINS_AFTER_SECONDS - 0.1))
        row = self.value.tick_compiled_bins(100.5 + zoning.KEEP_COMPILED_BINS_AFTER_SECONDS)
        self.assertEqual((row['map_id'], row['class_compiled'], row['record']['status']), (41, True, 'kept'))
        folder = self.root / row['record']['folder']
        self.assertEqual(sorted(path.name for path in folder.iterdir()), ['classes.bin', 'kept-bins.json', 'powers.bin'])
        self.assertEqual(self.value.zoning_report['compiled_bins_kept'][self.runtime.name], row)
        self.assertIsNone(self.value.tick_compiled_bins(500.0))                 # once for a tree
        # Another zone of the same tree asks nothing more; a zone of another tree is its own.
        self.value.maps[29] = dict(zone(ready=True), runtime=self.runtime)
        self.assertIsNone(self.value.tick_compiled_bins(600.0))
        self.assertEqual(list(self.value.compiled_bins_trees), [self.runtime.name])

    def test_a_fresh_tree_of_the_next_session_gets_them(self):
        self.compile()
        self.value.maps[41]['ready'] = True
        self.value.tick_compiled_bins(0.0)
        self.value.tick_compiled_bins(0.0 + zoning.KEEP_COMPILED_BINS_AFTER_SECONDS)
        fresh = self.root / 'local-login-server-next-zones' / 'data'
        (fresh / 'server/bin').mkdir(parents=True)
        seeded = single_player_content.seed_kept_bins(self.value.single_player_content, fresh, self.root, self.IMPORT,
                                                      ['server/bin/classes.bin', 'server/bin/powers.bin'], self.SERVER)
        self.assertEqual(seeded['status'], 'seeded')
        self.assertEqual((fresh / 'server/bin/powers.bin').read_bytes(), b'CrypticS powers ' * 1024)

    def test_without_the_content_or_the_class_nothing_is_kept(self):
        self.value.maps[41]['ready'] = True
        self.value.tick_compiled_bins(0.0)
        row = self.value.tick_compiled_bins(60.0)                               # no classes.bin in the tree
        self.assertEqual((row['class_compiled'], row['record']['status']), (None, 'class_not_compiled'))
        self.assertEqual([path.name for path in self.root.iterdir() if path.name.startswith('single-player-bins-')], [])
        self.value.single_player_content = None
        self.value.compiled_bins_trees = {}
        self.assertIsNone(self.value.tick_compiled_bins(120.0))
        self.assertEqual(self.value.compiled_bins_trees, {})

    def test_a_broken_record_is_never_the_sessions_failure(self):
        self.value.maps = {41: 'not a record', 42: {'ready': True}}             # no runtime, no dict
        self.assertIsNone(self.value.tick_compiled_bins(0.0))
        self.value.maps = None
        self.assertIsNone(self.value.tick_compiled_bins(0.0))

    def test_the_half_second_look_calls_it(self):
        source = (ROOT / 'android/guest/character_zoning.py').read_text()
        peek = source.index('def ready_line_peek(self):')
        self.assertIn('self.tick_compiled_bins(now)', source[peek:peek + 1700])


class DbServerRest(unittest.TestCase):
    """The guest gives the DbServer its idle wait only when asked and when the DbServer knows it."""

    CONTRACT = {'environment_variable': 'COH_WINE_DB_IDLE_WAIT_MS', 'whole_milliseconds': [2, 50]}

    def server(self, contract):
        import local_character_server as character
        value = character.LocalCharacterServer.__new__(character.LocalCharacterServer)
        value.manual_atlas_startup = {'external_maps': {'build_input_sha256': 'd' * 64, 'idle_wait_contract': contract}}
        value.creation_report = {}
        value.ctx = SimpleNamespace(report={})
        return character, value

    def test_fifteen_milliseconds_with_the_option_and_a_dbserver_that_knows_the_variable(self):
        character, value = self.server(self.CONTRACT)
        environment = {'COH_WINE_DB_IDLE_WAIT_MS': '50'}            # nothing is inherited
        with patch.dict(os.environ, {character.SERVER_IDLE_REST_ENV: '1'}):
            record = value.dbserver_idle_wait_environment(environment)
        self.assertEqual(environment, {'COH_WINE_DB_IDLE_WAIT_MS': '15'})
        self.assertEqual((record['milliseconds'], record['requested'], record['supported_by_the_dbserver']), (15, True, True))
        self.assertIs(value.ctx.report['dbserver_idle_wait'], record)
        value.note_dbserver_acknowledgements('x\nCOH_WINE_DB_IDLE_WAIT_MS active: the main loop waits for the network '
                                             'while nothing is pending, at most ms=15\n')
        self.assertIs(record['acknowledged'], True)
        value.note_dbserver_acknowledgements('DbServer Ready.')
        self.assertIs(record['acknowledged'], False)

    def test_off_without_the_option_or_with_an_older_dbserver(self):
        for option, contract in (('0', self.CONTRACT), ('1', None), ('1', {'environment_variable': 'ANOTHER'}),
                                 ('1', dict(self.CONTRACT, whole_milliseconds=[2, 20]))):
            character, value = self.server(contract)
            environment = {'COH_WINE_DB_IDLE_WAIT_MS': '50'}
            with patch.dict(os.environ, {character.SERVER_IDLE_REST_ENV: option}):
                record = value.dbserver_idle_wait_environment(environment)
            self.assertEqual(environment, {}, (option, contract))
            self.assertIsNone(record['milliseconds'])

    def test_the_layer_receipt_names_the_variable_the_guest_sets(self):
        sys.path.insert(0, str(ROOT / 'armport/server'))
        import package_external_maps_dbserver as layer
        import local_character_server as character
        contract = layer.idle_wait_contract()
        self.assertEqual(contract['environment_variable'], character.DBSERVER_IDLE_WAIT_ENVIRONMENT)
        self.assertEqual(contract['whole_milliseconds'], [2, 50])
        self.assertTrue(2 <= character.DBSERVER_IDLE_WAIT_MS <= 50)
        header = (ROOT / 'database/external-maps/overlay/DBServer/src/wine_external_maps.h').read_text()
        self.assertIn('#define COH_DB_IDLE_WAIT_ENVIRONMENT "COH_WINE_DB_IDLE_WAIT_MS"', header)
        self.assertIn(contract['acknowledgement'], header)
        patch_text = (ROOT / 'patches/external-maps/0001-external-map-requests.patch').read_text()
        self.assertIn('+        NMMonitor(idle_wait);', patch_text)
        self.assertEqual(patch_text.count('-    NMMonitor(1);'), 1)                       # only msgScan, not the startup loops


class OwnershipScan(unittest.TestCase):
    def test_a_process_that_ends_between_the_open_and_the_read_is_gone_not_a_failure(self):
        """Found by this suite under load: any process of the app ending at that moment ended the whole scan."""
        owner = base.WineProcessOwner.__new__(base.WineProcessOwner)
        owner.proc_root = Path('/proc')
        owner.status = Mock(side_effect=ProcessLookupError(3, 'No such process'))
        self.assertIsNone(owner.inspect(424242))
        source = (ROOT / 'android/guest/diagnostic.py').read_text()
        scan = source[source.index('class WineProcessOwner'):source.index('def cleanup(self, deadline')]
        self.assertNotIn('except FileNotFoundError:', scan)
        self.assertGreaterEqual(scan.count('except (FileNotFoundError, ProcessLookupError'), 7)


class AppOptions(unittest.TestCase):
    JAVA = ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'

    def test_the_four_options_reach_the_guest_and_the_report(self):
        runtime = (self.JAVA / 'ClientRuntime.java').read_text()
        for line in ('"COH_FRAME_CAP="+(frameCap40Requested&&gameplay60Requested?"40":"0")',
                     '"COH_DISPLAY_COMPARE="+(displayCompareRequested?"1":"0")',
                     '"COH_GPU_CHECK_MEMORY="+(gpuCheckMemoryRequested?"1":"0")',
                     '"COH_SERVER_IDLE_REST="+(serverIdleRestRequested?"1":"0")'):
            self.assertEqual(runtime.count(line), 1, line)
        for name, default in (('frame-cap-40', 'false'), ('display-compare', 'false'),
                              ('gpu-check-memory', 'true'), ('server-idle-rest', 'true')):
            self.assertIn('.getBoolean("%s", %s)' % (name, default), runtime)
            self.assertIn('{"%s",' % name, runtime)
        for field in ('frame_cap_40_requested', 'display_compare_requested', 'gpu_check_memory_requested',
                      'server_idle_rest_requested'):
            self.assertEqual(runtime.count('"%s"' % field), 1)
        self.assertEqual(zoning.FRAME_CAP_ENV, 'COH_FRAME_CAP')
        self.assertEqual(presentation.DISPLAY_COMPARE_ENV, 'COH_DISPLAY_COMPARE')
        self.assertEqual(gpu.PASS_MEMORY_ENV, 'COH_GPU_CHECK_MEMORY')

    def test_new_installs_have_the_two_savers_on_and_the_two_choices_off(self):
        activity = (self.JAVA / 'ClientActivity.java').read_text()
        ticked = activity[activity.index('private CheckBox[] recommendedTicked()'):]
        ticked = ticked[:ticked.index('\n')]
        unticked = activity[activity.index('private CheckBox[] recommendedUnticked()'):]
        unticked = unticked[:unticked.index('\n')]
        for name in ('gpuCheckMemory', 'serverIdleRest'):
            self.assertIn(name, ticked); self.assertNotIn(name, unticked)
        for name in ('frameCap40', 'displayCompare'):
            self.assertIn(name, unticked); self.assertNotIn(name, ticked)
        for name in ('frameCap40', 'displayCompare', 'gpuCheckMemory', 'serverIdleRest'):
            self.assertEqual(activity.count(name + '=new CheckBox(this)'), 1)
            self.assertEqual(activity.count(name + '.setEnabled(idle)'), 1)

    def test_the_app_says_when_it_is_not_on_screen_and_names_its_frame_rate(self):
        runtime = (self.JAVA / 'ClientRuntime.java').read_text()
        service = (self.JAVA / 'ClientService.java').read_text()
        activity = (self.JAVA / 'ClientActivity.java').read_text()
        # The service tells the running session beside every visibility change, and at its start.
        self.assertIn('{active.setUiVisible(visible);active.noteAppVisibility(visible);}', service)
        self.assertIn('instance.setUiVisible(uiVisible);instance.noteAppVisibility(uiVisible);', service)
        self.assertEqual(runtime.count('public void noteAppVisibility(final boolean visible) {'), 1)
        # Two changes close together: only the writer with the newest answer writes (never "not on
        # screen" left behind by a slower thread while the player looks at the game).
        note = runtime[runtime.index('public void noteAppVisibility(final boolean visible) {'):]
        note = note[:note.index('public synchronized void setUiVisible(')]
        self.assertIn('final long mine = visibilityNoted.incrementAndGet()', note)
        self.assertIn('synchronized (visibilityFileLock) {\n                if (mine != visibilityNoted.get()) return;', note)
        self.assertNotIn('visibilityWritten', runtime)
        self.assertIn('new File(state, "app-visibility.json")', runtime)
        self.assertIn('"memory-pressure.json", "app-visibility.json"', runtime)             # retired with the session's files
        self.assertIn('return gameplay60FpsEnabled(context) ? (frameCap40Enabled(context) ? 40 : 60) : 30;', runtime)
        # The frame-rate hint has its own class; the drawing code is as it was.
        hint = (self.JAVA / 'ClientFrameRate.java').read_text()
        self.assertIn('surface.setFrameRate(rate, Surface.FRAME_RATE_COMPATIBILITY_FIXED_SOURCE);', hint)
        self.assertIn('if (Build.VERSION.SDK_INT < 30) {', hint)
        self.assertIn('view.getHolder().addCallback(this);', hint)
        self.assertNotIn('setFrameRate', (self.JAVA / 'ClientSurface.java').read_text())
        self.assertIn('frameRate=new ClientFrameRate(display,this::ui);', activity)
        self.assertIn('frameRate.set(ClientRuntime.worldFrameRate(this));', activity)

    def test_each_new_box_is_in_its_category(self):
        activity = (self.JAVA / 'ClientActivity.java').read_text()
        marks = {name: activity.index('category(controls,"%s",' % name)
                 for name in ('Recommended', 'Optional', 'Test', 'Experimental')}
        place = {name: activity.index('controls.addView(%s);' % name)
                 for name in ('gpuCheckMemory', 'serverIdleRest', 'frameCap40', 'displayCompare')}
        self.assertTrue(marks['Recommended'] < place['gpuCheckMemory'] < place['serverIdleRest'] < marks['Optional'])
        self.assertTrue(marks['Optional'] < place['frameCap40'] < marks['Test'])
        self.assertTrue(marks['Test'] < place['displayCompare'] < marks['Experimental'])
        # 40 FPS is the owner's choice: named on the status line, never "off recommended", left by Restore.
        self.assertIn('private CheckBox[] optionalOptions(){return new CheckBox[]{keepPreviousZone,frameCap40};}', activity)

class DbServerAcknowledgementLater(unittest.TestCase):
    """The line is printed at the DbServer's first loop pass; a look that came before it is repeated."""

    LINE = 'COH_WINE_DB_IDLE_WAIT_MS active: the main loop waits for the network while nothing is pending, at most ms=15'

    def setUp(self):
        value = zoning.LocalCharacterZoningServer.__new__(zoning.LocalCharacterZoningServer)
        self.text = 'DbServer Ready.\n'
        value.process = SimpleNamespace(text=lambda: self.text)
        value.creation_report = {'dbserver_idle_wait': {'format': 1, 'milliseconds': 15, 'acknowledged': False}}
        self.value, self.record = value, value.creation_report['dbserver_idle_wait']

    def test_a_line_that_came_after_the_first_look_is_found(self):
        self.assertIs(self.value.tick_dbserver_acknowledgement(), False)
        self.text += '\n' + self.LINE + '\n'
        self.assertIs(self.value.tick_dbserver_acknowledgement(), True)
        self.assertIs(self.record['acknowledged'], True)
        self.text = ''
        self.assertIsNone(self.value.tick_dbserver_acknowledgement())           # seen: not read again
        self.assertIs(self.record['acknowledged'], True)

    def test_twenty_looks_and_no_more(self):
        looks = []
        self.value.process = SimpleNamespace(text=lambda: looks.append(1) or 'nothing')
        for _ in range(50):
            self.value.tick_dbserver_acknowledgement()
        self.assertEqual(len(looks), 20)
        self.assertIs(self.record['acknowledged'], False)

    def test_a_dbserver_that_was_not_given_the_wait_is_not_read(self):
        self.record['milliseconds'] = None
        self.value.process = SimpleNamespace(text=lambda: self.fail('read'))
        self.assertIsNone(self.value.tick_dbserver_acknowledgement())
        self.value.creation_report = None
        self.assertIsNone(self.value.tick_dbserver_acknowledgement())

    def test_the_line_is_the_one_the_dbserver_prints(self):
        source = (ROOT / 'database/external-maps/overlay/DBServer/src/wine_external_maps.h').read_text()
        self.assertIn('"COH_WINE_DB_IDLE_WAIT_MS active: the main loop waits for the network while nothing is pending, at most ms="',
                      source)


if __name__ == '__main__':
    unittest.main()
