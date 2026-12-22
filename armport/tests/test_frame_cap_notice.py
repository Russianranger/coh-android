"""14.0.18: CI prints what the client itself said about its frame cap.

The first CI run with the real client and a cap below its own (51012103939) left a question the
writer's counters could not answer: after a zone's wait, did the client go back to its own cap?
interactive_host.client_frame_caps lists the client's cap file lines and the cap its frame-rate
lines name, from the client's own output in the session's report.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'armport/app'), str(ROOT / 'android/guest')]

import interactive_host as host  # noqa: E402

THOR = '''Renderer initialization complete
ARMPORT_FRAME_RATE_V1 fps=10.05 frames=51 seconds=5.07 maxfps=60 menu=10
ARMPORT_FRAME_RATE_V1 fps=60.67 frames=304 seconds=5.01 maxfps=60 menu=10
ARMPORT_FPS_CAP_V1 event=applied cap=10 saved=60 maxfps=10
ARMPORT_FRAME_RATE_V1 fps=10.01 frames=51 seconds=5.09 maxfps=10 menu=10
ARMPORT_FRAME_RATE_V1 fps=10.00 frames=50 seconds=5.00 maxfps=10 menu=10
ARMPORT_FPS_CAP_V1 event=restored cap=10 saved=60 maxfps=60
ARMPORT_FRAME_RATE_V1 fps=59.80 frames=300 seconds=5.02 maxfps=60 menu=10
'''


class ClientFrameCaps(unittest.TestCase):
    def test_the_thors_pairs_of_2026_11_05(self):
        """Export 20261105-043833: applied and restored in the world, the frame-rate lines between."""
        result = host.client_frame_caps(THOR)
        self.assertEqual(result['cap_line_count'], 2)
        self.assertEqual(result['cap_lines'], [[4, 'event=applied cap=10 saved=60 maxfps=10', False],
                                               [7, 'event=restored cap=10 saved=60 maxfps=60', False]])
        self.assertEqual(result['maxfps_runs'], [[60, 2, 2, 3], [10, 2, 5, 6], [60, 1, 8, 8]])

    def test_a_cap_line_after_unfinished_output_is_found_and_marked(self):
        result = host.client_frame_caps('Loading ....ARMPORT_FPS_CAP_V1 event=applied cap=8 saved=10 maxfps=8\n')
        self.assertEqual(result['cap_lines'], [[1, 'event=applied cap=8 saved=10 maxfps=8', True]])

    def test_bounds_and_nothing_to_say(self):
        self.assertIsNone(host.client_frame_caps('Renderer initialization complete\n'))
        many = ''.join('ARMPORT_FPS_CAP_V1 event=applied cap=%d saved=60 maxfps=9\n' % (5 + n % 50) for n in range(100))
        result = host.client_frame_caps(many)
        self.assertEqual((result['cap_line_count'], len(result['cap_lines'])), (100, 24))
        changing = ''.join('ARMPORT_FRAME_RATE_V1 fps=1 frames=1 seconds=5 maxfps=%d menu=10\n' % (10 + n % 2) for n in range(100))
        self.assertEqual(len(host.client_frame_caps(changing)['maxfps_runs']), 32)

    def test_the_notice_is_its_own_and_the_writer_record_is_in_the_power_notice(self):
        timings = {'reopen': {'power': {'frame_cap': {'written': 3}}, 'client_frame_caps': host.client_frame_caps(THOR)}}
        notices = host.timing_notices(timings, True, True)
        own = [line for line in notices if 'client frame caps reopen' in line]
        self.assertEqual(len(own), 1)
        self.assertIn('"maxfps_runs":[[60,2,2,3],[10,2,5,6],[60,1,8,8]]', own[0])
        self.assertEqual(sum('client_frame_caps' in line for line in notices), 1)
        report = {'character_zoning': {'frame_cap': {
            'client_cap': 60, 'choice': 40, 'written': 3, 'removed': 2, 'client_applied': 3, 'client_restored': 2,
            'waited_for_client': 4, 'reasons': {'choice': 1, 'trip': 1}, 'error': None, 'frame_rate_lines': 30,
            'client_maxfps': 40, 'applied_seen_in_frame_rate': 0, 'released_seen_in_frame_rate': 0,
            'lower_cap_let_go': 0, 'current': 40, 'recent': [[1.0, 'written', 40]] * 30}}}
        summary = host.power_summary(report)['frame_cap']
        self.assertEqual((summary['client_maxfps'], summary['lower_cap_let_go'], len(summary['recent'])), (40, 0, 24))


if __name__ == '__main__':
    unittest.main()
