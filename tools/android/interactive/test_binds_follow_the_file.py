"""14.0.3: the game follows the controller layer's bind file by itself, and says which one it has.

Owner, 2026-12-08, 14.0.2 on the Thor: "The resolution is working, no issues there. When attempting
to edit the consoleport ui, the movement worka, but after saving it the controls mess up, the mouse
doesnt engage mouse look, the chat box continuously gets typed into, its like thw controls shift".

Export 20261208-193224: the arranger was opened 62.6 s after the hero's entry; 212.3 s after it the
app typed /bind_load once (game_command_submitted, 3.2 s for its twelve keys: Save); the game's own
record has one stick look, the one it started at entry, and none after (look_on 1, look_off 1), so
the look chord the app presses once the binds are "loaded" never ran as a bind; the hero did not
move again. The export does not show which key went wrong. What it shows is the design: a scheme's
commands get their chords in the layout's order (CpBindFile), Save switched the app to the new
chords at once, and the game was to follow by a line typed into its chat, unverified.

Here: the client patch (0146) and that its sum of the file is the app's, the guest's record, CI's
step and check, and the app's wiring. CpFollow, CpInput and CpHudState run in
test_consoleport_java.py (case "follow").
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
JAVA = ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'
PATCH = ROOT / 'armport/patches/0146-armport-hud-binds-follow-the-file.patch'
sys.path[:0] = [str(Path(__file__).parent), str(ROOT / 'armport/app'), str(ROOT / 'android/guest')]

# The patch's own two functions, compiled here over stand-ins for the five Win32 names they use.
C_HEAD = r'''
#include <stdio.h>
#include <string.h>
typedef unsigned DWORD; typedef FILE *HANDLE;
#define INVALID_HANDLE_VALUE ((HANDLE)0)
#define GENERIC_READ 1
#define FILE_SHARE_READ 1
#define FILE_SHARE_WRITE 2
#define FILE_SHARE_DELETE 4
#define OPEN_EXISTING 3
#define FILE_ATTRIBUTE_NORMAL 0
static const char *folder;
static char *getExecutableDir(char *buf) { strcpy(buf, folder); return buf; }
static HANDLE CreateFileA(const char *path, int access, int share, void *security, int how, int flags, void *model)
{ (void)access; (void)security; (void)how; (void)flags; (void)model; return share == 7 ? fopen(path, "rb") : NULL; }
static int ReadFile(HANDLE file, void *data, DWORD size, DWORD *got, void *overlapped) { (void)overlapped; *got = (DWORD)fread(data, 1, size, file); return 1; }
static void CloseHandle(HANDLE file) { fclose(file); }
static void armportHudAppend(char *buffer, int size, int *at, const char *s)
{
    while (s && *s && *at < size - 1)
        buffer[(*at)++] = *s++;
}
'''
C_MAIN = r'''
int main(int argc, char **argv)
{
    char text[16]; int at = 0;
    folder = argc > 1 ? argv[1] : ".";
    armportHudHex(text, sizeof(text), &at, armportHudBindsHash());
    text[at] = 0;
    puts(text);
    return 0;
}
'''


def added(patch):
    return '\n'.join(line[1:] for line in patch.read_text(errors='replace').splitlines() if line.startswith('+') and not line.startswith('+++'))


def after(patch):
    """The patched lines with their context, as they stand in the file afterwards."""
    return '\n'.join(line[1:] for line in patch.read_text(errors='replace').splitlines()
                     if line[:1] in ('+', ' ') and not line.startswith('+++'))


def function(text, head):
    start = text.index(head)
    return text[start:text.index('\n}\n', start) + 3]


class ClientPatch(unittest.TestCase):
    def test_series_and_what_the_client_does(self):
        series = (ROOT / 'armport/patches/series').read_text().split()
        self.assertEqual(series[145], PATCH.name)       # the 146th patch; later ones follow it
        self.assertEqual(series[144], '0145-armport-screen-size-owned-by-the-launcher.patch')
        text = after(PATCH)
        self.assertEqual(re.findall(r'^\+\+\+ b/(\S+)', PATCH.read_text(errors='replace'), re.M), ['Game/src/UI/uiTray.c'])
        # At the hero's entry the file is summed and loaded; afterwards, every second poll, loaded again when its sum changed.
        self.assertIn('armport_hud.binds_hash = armportHudBindsHash();\n        armport_hud.binds_polls = 0;\n        bindListLoad(NULL, 1);', text)
        self.assertIn('} else if (armport_hud.entry && in_game && e->db_id > 0 && e->db_id == armport_hud.entry_hero\n'
                      '               && ++armport_hud.binds_polls >= 2) {', text)
        self.assertIn('if (hash && hash != armport_hud.binds_hash) {\n            armport_hud.binds_hash = hash;\n            bindListLoad(NULL, 1);\n'
                      '            armport_hud.binds_reloads++;', text)
        self.assertEqual(text.count('printf("ARMPORT_HUD_BINDS_V1 hero=%d hash=%08x reloads=%d\\n"'), 2)
        # The state's two lines, after "side".
        self.assertIn('armportHudAppend(b, size, &at, "\\nbindsfile ");\n    armportHudHex(b, size, &at, armport_hud.entry ? armport_hud.binds_hash : 0);\n'
                      '    armportHudAppend(b, size, &at, "\\nchat ");\n    armportHudInt(b, size, &at, in_game && chat_mode() ? 1 : 0);', text)
        # The app replaces the file by a rename while the game may be reading it.
        self.assertIn('FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE', text)

    @unittest.skipUnless(shutil.which('gcc'), 'no C compiler here')
    def test_the_clients_sum_of_the_file_is_the_apps(self):
        import character_reopen_host_smoke as reopen
        text = added(PATCH)
        source = C_HEAD + function(text, 'static unsigned armportHudBindsHash(void)') + function(text, 'static void armportHudHex(') + C_MAIN
        with tempfile.TemporaryDirectory(prefix='coh-binds-sum-') as work:
            work = Path(work)
            (work / 'sum.c').write_text(source)
            built = subprocess.run(['gcc', '-std=c99', '-Wall', '-Wextra', '-Werror', '-o', str(work / 'sum'), str(work / 'sum.c')],
                                   capture_output=True, text=True, timeout=120)
            self.assertEqual(built.returncode, 0, built.stderr)
            def client_sum(data):
                game = work / 'game'
                shutil.rmtree(game, ignore_errors=True)
                game.mkdir()
                if data is not None:
                    (game / 'keybinds.txt').write_bytes(data)
                done = subprocess.run([str(work / 'sum'), str(game)], capture_output=True, text=True, timeout=30)
                self.assertEqual(done.returncode, 0, done.stderr)
                return done.stdout.strip()
            first, second = reopen.controller_probe_binds().encode(), reopen.controller_follow_binds().encode()
            self.assertEqual(client_sum(first), reopen.binds_sum(first))
            self.assertEqual(client_sum(second), reopen.binds_sum(second))
            self.assertNotEqual(client_sum(first), client_sum(second))
            self.assertEqual(client_sum(b'a'), 'e40c292c')
            # No file, an empty one, or one larger than any bind file: "none", and nothing is loaded for it.
            self.assertEqual(client_sum(None), '00000000')
            self.assertEqual(client_sum(b''), '00000000')
            self.assertEqual(client_sum(b'x' * 32768), '00000000')
            self.assertNotEqual(client_sum(b'x' * 32767), '00000000')

    def test_the_app_makes_the_same_sum_and_reads_the_two_lines(self):
        bind_file = (JAVA / 'CpBindFile.java').read_text()
        self.assertIn('int h=0x811c9dc5;\n        for(byte b:data){h^=b&0xff;h*=16777619;}\n        return h==0?1:h;', bind_file)
        text = added(PATCH)
        self.assertIn('unsigned hash = 2166136261u;', text)
        self.assertIn('hash ^= data[n];\n        hash *= 16777619u;', text)
        self.assertIn('return hash ? hash : 1;', text)
        self.assertEqual(0x811c9dc5, 2166136261)
        state = (JAVA / 'CpHudState.java').read_text()
        self.assertIn('case "bindsfile":if(f.length==2&&f[1].matches("[0-9a-f]{8}")){bindsFileKnown=true;bindsFile=(int)Long.parseLong(f[1],16);}break;', state)
        self.assertIn('case "chat":if(f.length==2)chat=f[1].equals("1");break;', state)


class GuestRecord(unittest.TestCase):
    def test_the_guest_lists_the_bind_files_the_client_loaded(self):
        import armport_interactive as armport
        captured = (b'ARMPORT_HUD_ENTRY_V1 hero=2 binds=1 look=180\r\n'
                    b'ARMPORT_HUD_BINDS_V1 hero=2 hash=81c5a2f0 reloads=0\r\n'
                    b'ARMPORT_HUD_BINDS_V1 hero=2 hash=00c0ffee reloads=1\n'
                    b'ARMPORT_HUD_BINDS_V1 hero=2 hash=XYZ reloads=2\n')
        record = armport.controller_client_record(captured)
        self.assertEqual(record['binds_files'], [{'hero': 2, 'sum': '81c5a2f0', 'reloads': 0}, {'hero': 2, 'sum': '00c0ffee', 'reloads': 1}])
        self.assertEqual(record['entry_binds'], 1)
        many = b''.join(b'ARMPORT_HUD_BINDS_V1 hero=2 hash=%08x reloads=%d\n' % (n, n) for n in range(20))
        self.assertEqual([item['reloads'] for item in armport.controller_client_record(many)['binds_files']], list(range(12, 20)))


class CiStep(unittest.TestCase):
    def test_the_second_file_moves_one_command_as_a_save_does(self):
        import character_reopen_host_smoke as reopen
        first, second = reopen.controller_probe_binds().splitlines(), reopen.controller_follow_binds().splitlines()
        changed = [(a, b) for a, b in zip(first, second) if a != b]
        self.assertEqual(changed, [('CTRL+F3 "interact_nearest"', 'CTRL+F3 "nop"'), ('CTRL+F5 "target_enemy_prev"', 'CTRL+F5 "interact_nearest"')])
        self.assertEqual(len(first), len(second))
        self.assertEqual(reopen.binds_sum(b'a'), 'e40c292c')
        self.assertEqual(reopen.binds_sum(b'foobar'), 'bf9cf968')
        self.assertEqual([(label, hex(key)) for label, _, _, key in reopen.FOLLOW_CHORDS], [('moved_ctrl_f5', '0xffc2'), ('old_ctrl_f3', '0xffc0')])
        # Nothing is typed for it: one action replaces the file and waits for the game's word.
        actions = reopen.controller_probe_actions()
        names = [action[2] for action in actions]
        at = names.index('second_bind_file_followed')
        self.assertEqual(actions[at][0], 'binds_follow')
        self.assertEqual([action[0] for action in actions[at + 1:at + 5]], ['follow_chord', 'pause', 'follow_chord', 'pause'])
        self.assertFalse([action for action in actions if action[0] == 'command' and action[1] == '/bind_load'])
        source = Path(reopen.__file__).read_text()
        self.assertIn("temporary.write_bytes(text)\n            os.replace(temporary, folder / CONTROLLER_BINDS_NAME)", source)

    def test_the_state_summary_has_the_sum_and_the_chat_line(self):
        import character_reopen_host_smoke as reopen
        with tempfile.TemporaryDirectory(prefix='coh-hud-state-') as work:
            path = Path(work) / reopen.CONTROLLER_HUD_NAME
            path.write_text('COHHUD 1\nseq 4\ngame 1 1\nui 0\nlook 0\nbinds 1\nside 0\nbindsfile 81c5a2f0\nchat 1\nend\n')
            state = reopen.read_controller_state(path)
            self.assertEqual((state['bindsfile'], state['chat'], state['binds']), ('81c5a2f0', '1', 1))
            path.write_text('COHHUD 1\nseq 4\ngame 1 1\nui 0\nend\n')
            state = reopen.read_controller_state(path)
            self.assertEqual((state['bindsfile'], state['chat']), (None, None))

    def test_the_host_requires_the_file_followed_the_moved_chord_and_the_chat_line(self):
        import interactive_host as host
        from test_consoleport_look_and_pictures import HostCheck
        probe = HostCheck().probe
        def check(**changes):
            with mock.patch.dict(os.environ, {host.reopen.CONTROLLER_PROBE_ENV: '1'}), mock.patch('builtins.print'):
                host.require_controller_probe(*probe(**changes))
        check()
        refused = {
            'the game kept the first file': {'script.follow': {'before': 'aaaa0001', 'written': 'bbbb0002', 'reported': 'aaaa0001', 'seconds': 30.0},
                                             'state.bindsfile': 'aaaa0001'},
            'no state line at all': {'script.follow': {'before': None, 'written': 'bbbb0002', 'reported': None, 'seconds': 30.0}},
            'the moved chord did not answer': {'client.interact_nothing': 5},
            'the old chord still answered': {'client.interact_nothing': 7},
            'the second file was never loaded': {'client.binds_files': [{'hero': 1, 'sum': 'aaaa0001', 'reloads': 0}]},
            'loaded twice': {'client.binds_files': [{'hero': 1, 'sum': 'aaaa0001', 'reloads': 0}, {'hero': 1, 'sum': 'bbbb0002', 'reloads': 1},
                                                    {'hero': 1, 'sum': 'bbbb0002', 'reloads': 2}]},
            'the open chat line was not reported': {'script.chat_open': {'chat': '0'}},
            'the chat line stayed reported': {'state.chat': '1'},
            'a follow chord was not pressed': {'script.follow_chords': [{}]},
        }
        for why, changes in refused.items():
            with self.subTest(why), self.assertRaises(ValueError):
                check(**changes)


class AppWiring(unittest.TestCase):
    def test_the_controller_types_nothing_for_a_game_that_follows(self):
        controller = (JAVA / 'CpController.java').read_text()
        self.assertIn('follow.step(enabled&&inGame&&!session.isEmpty()&&game.bindsFileKnown&&game.bindsHero>0&&game.bindsHero==heroId,hero,'
                      'game.bindsFile,input.binds().hash(),live,uptime);', controller)
        self.assertIn('input.setBindsReady(!follows||matched);', controller)
        self.assertIn('input.setChatOpen(enabled&&inGame&&game.chat);', controller)
        # The typed line is behind the game's word: only a game that does not say, or one given up on, gets it.
        self.assertIn('if(!enabled||session.isEmpty()||!commandReady||!inGame||follows)return;', controller)
        self.assertLess(controller.index('||follows)return;'), controller.index('if(host.loadBinds())'))
        self.assertIn('if(follow.gaveUpNow){bindsDirty=true;nextLoadAttempt=0;}', controller)
        self.assertIn('bindsSeenFor="";follow.reset();', controller)
        # Save still replaces the bind file in one rename, at once.
        self.assertIn('if(writeBinds())bindsWrittenFor=seenSession;', controller)
        self.assertIn('CpScheme.writeAtomic(new File(socketDir,CpBindFile.FILE_NAME),input.binds().bytes());', controller)

    def test_the_build_lists_the_new_source_and_the_version(self):
        import build_thor_apk
        self.assertIn('android/interactive/src/main/java/io/github/russianranger/cohclientinteractive/CpFollow.java', build_thor_apk.ADDED_JAVA_SOURCES)
        self.assertEqual((build_thor_apk.VERSION_NAME, build_thor_apk.VERSION_CODE, build_thor_apk.APK_NAME), ('14.0.3', 118, 'COH-Atlas-Gameplay-14.0.3.apk'))
        workflow = (ROOT / '.github/workflows/armport-thor-apk.yml').read_text()
        self.assertIn('gh release create "coh-atlas-gameplay-v14.0.3"', workflow)
        self.assertIn('--latest --title "COH Atlas Gameplay 14.0.3"', workflow)
        self.assertNotIn('--prerelease', workflow[workflow.index('gh release create'):])


if __name__ == '__main__':
    unittest.main()
