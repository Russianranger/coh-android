"""Patch 0138 (0.13.95): the client stops serving windows once a window's code has quit to login.

CI run 46487856366 (reopen session): two seconds after /quittologin the ARM64 client read address
0x38 at 0x1403D7B84. In the 0.13.94 client, built from the same source, that address is
recipeInventoryWindow's `e->pl` with `e = playerPtr()`. serveWindows checks the hero once, before its
loop; commSendQuitGame without CS_CONNECTED calls quitToLogin at once, from the chat window's code,
and the loop went on. The patch is text only here: the client is built in CI.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'armport/app')]
import interactive_host
PATCH = ROOT / 'armport/patches/0138-armport-windows-stop-when-the-hero-is-gone.patch'


def hunks(text, path):
    part = text.split('diff --git a/' + path + ' ')[1].split('\ndiff --git ')[0]
    return part


class WindowsHeroGone(unittest.TestCase):
    def test_series_and_files(self):
        text = PATCH.read_text()
        self.assertEqual((ROOT / 'armport/patches/series').read_text().split()[137], PATCH.name)   # the 138th patch
        self.assertEqual([line[6:] for line in text.splitlines() if line.startswith('+++ b/')],
                         ['Game/src/UI/uiWindows.c', 'Game/src/clientcomm/clientcomm.c'])
        # Nothing is removed from either file.
        self.assertEqual([line for line in text.splitlines() if line.startswith('-') and not line.startswith('---')], [])

    def test_loop_stops_only_when_a_hero_was_there_and_is_gone(self):
        part = hunks(PATCH.read_text(), 'Game/src/UI/uiWindows.c')
        added = [line[1:].strip() for line in part.splitlines() if line.startswith('+') and not line.startswith('+++')]
        code = [line for line in added if line and not line.startswith('//')]
        self.assertEqual(code, [
            'int armport_player_at_entry = 0;',
            'armport_player_at_entry = 1;',
            'if (armport_player_at_entry && !playerPtr())',
            '{',
            'printf("ARMPORT_WINDOWS_V1 window=%d player_gone=1 rest_skipped=1\\n", i);',
            'PERFINFO_AUTO_STOP();',
            'return;',
            '}'])
        # The flag is set after the stock check of the hero, inside the in-game branch.
        self.assertRegex(part, r' +if \(!playerPtr\(\)\)\n +return;\n\+ +armport_player_at_entry = 1;\n +\}\n +else if \(isMenu\(MENU_LOGIN\)\)')
        # The check follows the block that returns when the window's own code says so, before the mode switch.
        self.assertRegex(part, r' +PERFINFO_AUTO_STOP\(\);\n +return;\n +\}\n(\+ +//[^\n]*\n)+\+ +if \(armport_player_at_entry')
        source = ROOT / 'upstream/ouroboros/Game/src/UI/uiWindows.c'
        if source.is_file():      # not in every sparse checkout
            stock = source.read_text(errors='replace').replace('\r\n', '\n')
            before = stock[:stock.index('switch( winDefs[i].loc.mode )')]
            self.assertTrue(' '.join(before.split()).endswith('if (winDefs[i].code()) { PERFINFO_AUTO_STOP(); return; } }'))
        self.assertRegex(part, r'\+ +\}\n +\}\n \n +switch\( winDefs\[i\]\.loc\.mode \)')

    def test_immediate_quit_is_announced(self):
        part = hunks(PATCH.read_text(), 'Game/src/clientcomm/clientcomm.c')
        self.assertIn('void commSendQuitGame(int abort_quit)', part)
        added = [line[1:].strip() for line in part.splitlines() if line.startswith('+') and not line.startswith('+++')]
        self.assertEqual([line for line in added if not line.startswith('//')], [
            'printf("ARMPORT_QUIT_V1 immediate=1 abort=%d connected=%d seconds_since_receive=%d\\n",',
            'abort_quit, commConnected(), commTimeSinceLastReceive());'])
        # In the branch taken without CS_CONNECTED, before the stock choice between exit and login.
        self.assertRegex(part, r' +else\n +\{\n(\+[^\n]*\n){4} +if\( !playerPtr\(\) \|\| !playerPtr\(\)->logout_login \)')
        header = (ROOT / 'upstream/ouroboros/Game/src/clientcomm/clientcomm.h')
        if header.is_file():      # not in every sparse checkout
            for name in ('int commConnected(void);', 'int commTimeSinceLastReceive(void);'):
                self.assertIn(name, header.read_text(errors='replace'))

    def test_summary_names_an_immediate_quit(self):
        quiet = interactive_host.client_logout_keys('ARMPORT_LOGOUT_KEY_V1 key=28 pressed_ms_before_quit=4 logout_kept=1\n')
        self.assertNotIn('immediate_quit', quiet)
        seen = interactive_host.client_logout_keys(
            'ARMPORT_QUIT_V1 immediate=1 abort=0 connected=1 seconds_since_receive=6\n'
            'ARMPORT_WINDOWS_V1 window=12 player_gone=1 rest_skipped=1\n')
        self.assertEqual(seen['immediate_quit'], ['ARMPORT_QUIT_V1 immediate=1 abort=0 connected=1 seconds_since_receive=6',
                                                  'ARMPORT_WINDOWS_V1 window=12 player_gone=1 rest_skipped=1'])
        self.assertEqual((seen['kept'], seen['aborted']), (0, 0))


if __name__ == '__main__':
    unittest.main()
