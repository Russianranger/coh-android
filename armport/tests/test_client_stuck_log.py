"""Client patch 0154: where the game's main thread is when a frame does not end.

CI, 14.0.22: a saved hero's session lost its connection after single frames of 177 s and of 220 s in
which the client used a whole processor (runs 52787763885 and 52802618027), and nothing said what
those frames did. The client now keeps the names of the timer marks its main thread is inside, and a
thread that only sleeps writes them when no frame was counted for ten seconds (ARMPORT_STUCK_V1).
"""
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'armport/app'), str(ROOT / 'android/guest')]
import interactive_host as host  # noqa: E402

PATCH = ROOT / 'armport/patches/0154-armport-stuck-frame-log.patch'
HEADER = 'Game/src/graphics/armport_frame_rate_log.h'
TIMING = 'libs/UtilitiesLib/include/utilitieslib/utils/timing.h'


def sections(text):
    parts = {}
    for part in text.split('\ndiff --git ')[1:] if not text.startswith('diff --git ') else ('\n' + text).split('\ndiff --git ')[1:]:
        parts[re.search(r'^\+\+\+ b/(\S+)$', part, re.M).group(1)] = part
    return parts


def added(part):
    return '\n'.join(line[1:] for line in part.splitlines() if line.startswith('+') and not line.startswith('+++')) + '\n'


STAND_INS = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>
typedef unsigned long DWORD;
typedef void *LPVOID;
typedef void *HANDLE;
#define WINAPI
static DWORD fake_thread = 7;
static int sleeps, threads;
static DWORD GetCurrentThreadId(void) { return fake_thread; }
static void fake_second(void);
static void Sleep(DWORD ms) { assert(ms == 1000); sleeps++; fake_second(); }
static HANDLE CreateThread(void *a, size_t b, DWORD (*f)(LPVOID), LPVOID p, DWORD c, DWORD *d) { threads++; return (HANDLE)1; }
static int CloseHandle(HANDLE h) { return 1; }
/* As the game's headers leave the two names for a file that has not included utils.h (stdtypes.h,
 * wininclude.h) and in a debug build: the header must take the plain Win32 ones for its region. */
#define CreateThread include_utils_h_for_threads
#define Sleep(x) {static int *piStatic; timed_Sleep(x, "Sleep(" #x ")", &piStatic);}
'''

SCENES = r'''
/* the watchdog's seconds: 25 without a frame, one frame, 12 without, a frame, then the launch ends */
static void fake_second(void)
{
    if (sleeps == 26 || sleeps == 39) armport_phase_frames++;
    if (sleeps == 40) armport_phase_on = 0;
}
int main(int argc, char **argv)
{
    char line[784], small[100];
    int i, n;
    if (argc > 1) setenv("ARMPORT_STUCK_LOG", argv[1], 1);
    assert(armport_phase_on == 0);
    armportPhasePush("before the switch");          /* without the launch's word nothing is kept */
    armportStuckFrame();
    armportStuckFrame();
    assert(armport_phase_frames == 2);
    if (argc < 2 || strcmp(argv[1], "1")) {
        assert(armport_phase_on == 0 && threads == 0 && armport_phase_depth == 0);
        puts("off");
        return 0;
    }
    assert(armport_phase_on == 1 && threads == 1 && armport_phase_thread == 7 && armport_phase_depth == 0);
    n = armportStuckLine(line, sizeof(line), 10);
    assert(n > 0 && !strcmp(line, "ARMPORT_STUCK_V1 seconds=10 depth=0 skipped=0 phases=-\n"));
    armportPhasePush("engine_update");
    armportPhasePush("engine_update_net");
    armportPhasePush("commCheck");
    armportPhasePush("SERVER UPDATE (odd name)");
    armportPhasePush(NULL);
    armportStuckLine(line, sizeof(line), 20);
    assert(!strcmp(line, "ARMPORT_STUCK_V1 seconds=20 depth=5 skipped=0 phases=engine_update/engine_update_net/commCheck/SERVER_UPDATE__odd_name_/?\n"));
    fake_thread = 9;                                /* another thread's marks are not the main thread's */
    armportPhasePush("worker"); armportPhasePop(); armportPhasePop(); armportPhaseTop();
    fake_thread = 7;
    assert(armport_phase_depth == 5);
    armportPhasePop(); armportPhasePop();
    armportStuckLine(line, sizeof(line), 30);
    assert(!strcmp(line, "ARMPORT_STUCK_V1 seconds=30 depth=3 skipped=0 phases=engine_update/engine_update_net/commCheck\n"));
    for (i = 0; i < 9; i++) armportPhasePop();       /* more stops than marks end at none */
    assert(armport_phase_depth == 0);
    for (i = 0; i < 40; i++) armportPhasePush("abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMNOP");
    n = armportStuckLine(line, sizeof(line), 40);    /* the sixteen innermost that were kept, each cut at forty */
    assert(n > 0 && n < (int)sizeof(line) && strstr(line, "depth=40 skipped=16 phases=abcdefghijklmnopqrstuvwxyz0123456789ABCD/"));
    assert(strlen(line) == strlen("ARMPORT_STUCK_V1 seconds=40 depth=40 skipped=16 phases=") + 16 * 40 + 15 + 1);
    armportPhaseTop();                               /* the top of a frame: no mark is open */
    assert(armport_phase_depth == 0);
    for (i = 0; i < 20; i++) armportPhasePush("abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMNOP");
    memset(small, 'x', sizeof(small));
    n = armportStuckLine(small, 90, 50);             /* a short buffer is never overrun */
    assert(n > 0 && n < 90 && small[n] == 0 && small[95] == 'x');
    assert(armportStuckLine(small, 20, 50) == 0);
    armportPhaseTop();
    armportPhasePush("engine_update");
    armportPhasePush("entClientProcess");
    sleeps = 0;
    fflush(stdout);
    assert(armportStuckWatch(NULL) == 0 && sleeps == 40);
    puts("done");
    return 0;
}
'''


class TheMarks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = PATCH.read_text()
        cls.parts = sections(cls.text)

    def test_the_patch_is_the_last_of_the_series_and_touches_nine_files(self):
        series = (ROOT / 'armport/patches/series').read_text().split()
        self.assertEqual((len(series), series[-1]), (154, PATCH.name))
        self.assertEqual(sorted(self.parts), ['Game/CMakeLists.txt', 'Game/src/UI/uiWindows.c', 'Game/src/clientcomm/clientcomm.c',
                                              'Game/src/game.c', HEADER, 'Game/src/graphics/gfx.c', 'Game/src/player/player.c',
                                              'Game/src/sound/sound_sys.c', TIMING])
        # Nothing of the game is taken away, but the line of the definitions that gains a word.
        removed = {name: [line for line in part.splitlines() if line.startswith('-') and not line.startswith('---')]
                   for name, part in self.parts.items()}
        self.assertEqual({name: lines for name, lines in removed.items() if lines},
                         {'Game/CMakeLists.txt': ['-\t_CRT_SECURE_NO_DEPRECATE)']})

    def test_only_the_game_clients_own_files_mark_and_a_mark_costs_one_test_without_the_switch(self):
        timing = added(self.parts[TIMING])
        self.assertIn('#if defined(ARMPORT_PHASE_MARKS)\n    extern int armport_phase_on;\n    void armportPhasePush(const char *name);\n'
                      '    void armportPhasePop(void);\n    void armportPhaseTop(void);\n'
                      '    #define ARMPORT_PHASE_PUSH(name) { if(armport_phase_on) armportPhasePush(name); }\n'
                      '    #define ARMPORT_PHASE_POP() { if(armport_phase_on) armportPhasePop(); }\n'
                      '    #define ARMPORT_PHASE_TOP() { if(armport_phase_on) armportPhaseTop(); }\n'
                      '#else\n    #define ARMPORT_PHASE_PUSH(name)\n    #define ARMPORT_PHASE_POP()\n    #define ARMPORT_PHASE_TOP()\n#endif\n', timing)
        # The definition is the game client's own (libraries and tools are built without it).
        self.assertEqual(added(self.parts['Game/CMakeLists.txt']), '\t_CRT_SECURE_NO_DEPRECATE\n\tARMPORT_PHASE_MARKS)\n')
        self.assertEqual(self.text.count('ARMPORT_PHASE_MARKS'), 3)
        # The declarations stand inside the header's C linkage block, before the macros that use them.
        part = self.parts[TIMING]
        self.assertLess(part.index(' C_DECLARATIONS_BEGIN'), part.index('+#if defined(ARMPORT_PHASE_MARKS)'))

    def test_the_games_start_mark_and_its_two_stops_keep_the_names(self):
        part = self.parts[TIMING]
        # One added line in each of the three macros, outside the game's own condition (which is empty in a release build).
        self.assertIn(' #define PERFINFO_AUTO_START_STATIC(locNameStatic,rootStatic,inc){                        \\\n'
                      '+    ARMPORT_PHASE_PUSH(locNameStatic)                                                    \\\n'
                      '     PERFINFO_RUN(', part)
        self.assertIn(' #define PERFINFO_AUTO_STOP(){                                                            \\\n'
                      '+    ARMPORT_PHASE_POP()                                                                    \\\n'
                      '     PERFINFO_RUN(', part)
        self.assertIn(' #define PERFINFO_AUTO_STOP_CHECKED(locNameParam){                                        \\\n'
                      '     const char* locName = locNameParam;                                                    \\\n'
                      '+    ARMPORT_PHASE_POP()                                                                    \\\n'
                      '     PERFINFO_RUN(', part)
        self.assertEqual((part.count('+    ARMPORT_PHASE_PUSH('), part.count('+    ARMPORT_PHASE_POP()')), (1, 2))

    def test_a_start_the_game_wraps_in_its_profilers_condition_still_has_its_mark(self):
        # Five starts run only with the game's profiler (PERFINFO_RUN around them) while their stops
        # always run. Where the wrapped start does not run, a stand-in keeps the name, so every stop
        # takes away the mark it belongs to: the window whose code runs is one of them.
        timing = added(self.parts[TIMING])
        self.assertIn('#define ARMPORT_PHASE_PUSH_UNPROFILED(name) { if(!(PERFINFO_RUN_CONDITIONS)) { ARMPORT_PHASE_PUSH(name) } }\n', timing)
        # It stands after the game's own condition is defined (the end of PERFINFO_RUN's definition).
        self.assertIn(' }\n #endif\n \n+// ArmPort (patch 0154): a start mark the game wraps in PERFINFO_RUN', self.parts[TIMING])
        windows = self.parts['Game/src/UI/uiWindows.c']
        self.assertIn('                     PERFINFO_AUTO_START("displayChild1", 1);\n'
                      '                 startWindowTimer(gCurrentWindefIndex);\n                 )\n'
                      '+                ARMPORT_PHASE_PUSH_UNPROFILED("displayChild1");                                 // ArmPort (patch 0154)\n'
                      '+                ARMPORT_PHASE_PUSH_UNPROFILED(windows_GetNameByNumber(gCurrentWindefIndex));\n', windows)
        self.assertIn('                     PERFINFO_AUTO_START("displayChild2", 1);\n'
                      '                 startWindowTimer(childID);\n                 )\n'
                      '+                ARMPORT_PHASE_PUSH_UNPROFILED("displayChild2");                                 // ArmPort (patch 0154)\n'
                      '+                ARMPORT_PHASE_PUSH_UNPROFILED(windows_GetNameByNumber(childID));\n', windows)
        self.assertIn('         PERFINFO_RUN(startWindowTimer(i);)\n'
                      '+        ARMPORT_PHASE_PUSH_UNPROFILED(windows_GetNameByNumber(i));', windows)
        self.assertIn('                 PERFINFO_AUTO_START("repredict > 1000", 1);\n             }\n         );\n'
                      '+        ARMPORT_PHASE_PUSH_UNPROFILED("repredict");', self.parts['Game/src/player/player.c'])
        self.assertIn('         PERFINFO_AUTO_START_STATIC(channelTimers->names[channel], &channelTimers->timers[channel], 1);\n     )\n'
                      '+    ARMPORT_PHASE_PUSH_UNPROFILED("playStream channel");', self.parts['Game/src/sound/sound_sys.c'])
        self.assertEqual(self.text.count('+') and sum(part.count('ARMPORT_PHASE_PUSH_UNPROFILED(') for name, part in self.parts.items()
                                                      if name != TIMING), 7)

    def test_the_server_command_a_packet_is_at_is_a_mark(self):
        # The game's own mark of a command is compiled only with its profiler; the client that ships has none.
        part = self.parts['Game/src/clientcomm/clientcomm.c']
        self.assertIn('         logPacketInfo("SGC: %d, %s", cmd, getServerCmdName(cmd));\n', part)
        self.assertIn('+        ARMPORT_PHASE_PUSH(getServerCmdName(cmd));\n         switch(cmd)\n', part)
        self.assertIn('+        ARMPORT_PHASE_POP();\n+\n         PERFINFO_RUN(\n             if(timer_started)\n', part)
        self.assertEqual((part.count('+        ARMPORT_PHASE_PUSH('), part.count('+        ARMPORT_PHASE_POP();')), (1, 1))

    def test_a_frame_starts_with_no_mark_and_is_counted_once(self):
        self.assertEqual(added(self.parts['Game/src/game.c']),
                         '        // ArmPort (patch 0154): no mark is open here, whatever an earlier frame left behind.\n        ARMPORT_PHASE_TOP();\n\n')
        self.assertIn('         autoTimerTickBegin();\n \n+        // ArmPort (patch 0154)', self.parts['Game/src/game.c'])
        self.assertEqual(added(self.parts['Game/src/graphics/gfx.c']),
                         "    armportStuckFrame();    // ArmPort (patch 0154): the watchdog's frame count (armport_frame_rate_log.h)\n")
        self.assertIn('     frame_count++;\n+    armportStuckFrame();', self.parts['Game/src/graphics/gfx.c'])
        # The watchdog and the three functions the marks call are in the one header that owns the real
        # CRT stream, which one file of the client includes.
        header = added(self.parts[HEADER])
        for name in ('int armport_phase_on;', 'void armportPhasePush(const char *name)', 'void armportPhasePop(void)',
                     'void armportPhaseTop(void)', 'static DWORD WINAPI armportStuckWatch(LPVOID unused)',
                     'static void armportStuckFrame(void)'):
            self.assertEqual(header.count('\n' + name + '\n'), 1, name)
        self.assertIn(' #pragma pop_macro("FILE")', self.parts[HEADER].split('+static void armportStuckFrame(void)')[1])
        # The watchdog is a plain Win32 thread: the game's own words for CreateThread and Sleep are set
        # aside for the header's region and put back after it (the fifth build's first try, run
        # 52816966297, stopped at the build's check of this header: CreateThread was the game's word
        # "include_utils_h_for_threads").
        part = self.parts[HEADER]
        self.assertIn('+#pragma push_macro("CreateThread")\n+#pragma push_macro("Sleep")\n #undef printf\n', part)
        self.assertIn('+#undef CreateThread\n+#undef Sleep\n', part)
        self.assertIn('+#pragma pop_macro("Sleep")\n+#pragma pop_macro("CreateThread")\n #pragma pop_macro("FILE")\n', part)
        self.assertLess(part.index('+#undef Sleep\n'), part.index('+static DWORD WINAPI armportStuckWatch(LPVOID unused)'))
        self.assertLess(part.index('thread = CreateThread(NULL, 0, armportStuckWatch, NULL, 0, NULL);'), part.index('+#pragma pop_macro("Sleep")'))
        # ARMPORT_STUCK_LOG is read once, exactly "1".
        self.assertEqual(header.count('getenv('), 1)
        self.assertIn('        const char *value = getenv("ARMPORT_STUCK_LOG");\n        checked = 1;\n'
                      "        if (value && value[0] == '1' && value[1] == 0) {\n", header)


@unittest.skipUnless(shutil.which('cc'), 'no C compiler here')
class TheWatchdog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        source = Path(cls.folder.name) / 'stuck.c'
        source.write_text(STAND_INS + added(sections(PATCH.read_text())[HEADER]) + SCENES)
        cls.binary = Path(cls.folder.name) / 'stuck'
        cls.build = subprocess.run(['cc', '-std=gnu99', '-Wall', '-Wextra', '-Werror=implicit-function-declaration', '-Werror=return-type',
                                    '-Wno-unused-parameter', '-Wno-unused-function', '-g', '-fsanitize=address,undefined',
                                    str(source), '-o', str(cls.binary)], capture_output=True, text=True)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def run_it(self, *words):
        result = subprocess.run([str(self.binary), *words], capture_output=True, text=True, timeout=60,
                                env={'PATH': '/usr/bin:/bin', 'ASAN_OPTIONS': 'detect_leaks=0'})
        self.assertEqual((result.returncode, result.stderr), (0, ''))
        return result.stdout.splitlines()

    def test_the_block_compiles_without_a_warning(self):
        self.assertEqual((self.build.returncode, self.build.stderr), (0, ''))

    def test_without_the_launchs_word_nothing_is_kept_and_no_thread_is_made(self):
        self.assertEqual(self.run_it(), ['off'])
        self.assertEqual(self.run_it('0'), ['off'])
        self.assertEqual(self.run_it('11'), ['off'])

    def test_marks_are_kept_for_the_main_thread_and_said_after_ten_seconds_without_a_frame(self):
        self.assertEqual(self.run_it('1'), [
            'ARMPORT_STUCK_V1 on=1',
            # 25 seconds without a frame: a line at 10 and at 20, and one when a frame is counted again.
            'ARMPORT_STUCK_V1 seconds=10 depth=2 skipped=0 phases=engine_update/entClientProcess',
            'ARMPORT_STUCK_V1 seconds=20 depth=2 skipped=0 phases=engine_update/entClientProcess',
            'ARMPORT_STUCK_V1 ended seconds=25',
            # 12 seconds without a frame.
            'ARMPORT_STUCK_V1 seconds=10 depth=2 skipped=0 phases=engine_update/entClientProcess',
            'ARMPORT_STUCK_V1 ended seconds=12',
            'done'])

    def test_the_hosts_reading_takes_the_clients_lines(self):
        lines = self.run_it('1')
        self.assertEqual(host.client_stuck('\n'.join(lines)), {'format': 1, 'asked': True, 'episodes': 2, 'longest_seconds': 25, 'first': [
            {'seconds': 25, 'lines': 2, 'depth': 2, 'phases': 'engine_update/entClientProcess', 'ended': True},
            {'seconds': 12, 'lines': 1, 'depth': 2, 'phases': 'engine_update/entClientProcess', 'ended': True}]})


class TheLaunch(unittest.TestCase):
    def test_ci_asks_in_both_sessions_and_the_guest_gives_the_client_its_word_only_then(self):
        self.assertEqual(host.BOTH_SESSION_OPTIONS, ('COH_PHYSX_CACHE=1', 'COH_STUCK_LOG=1'))
        source = (ROOT / 'armport/app/interactive_host.py').read_text()
        self.assertIn("        for option in BOTH_SESSION_OPTIONS:\n            command.insert(command.index('/usr/bin/python3'), option)\n", source)
        guest = (ROOT / 'armport/app/armport_interactive.py').read_text()
        self.assertIn("        if os.environ.get('COH_STUCK_LOG') == '1':\n", guest)
        self.assertEqual(guest.count("environment['ARMPORT_STUCK_LOG'] = '1'"), 1)
        self.assertEqual(guest.count('ARMPORT_STUCK_LOG'), 1)
        # The app does not ask (every timer mark of the client would cost a call on the device).
        for path in (ROOT / 'android').rglob('*.java'):
            self.assertNotIn('STUCK_LOG', path.read_text(errors='replace'), path.name)
        # A failed session's details and every session's notices carry the lines.
        self.assertIn("                            'client_stuck', 'client_stdio_in_slow_windows'):\n", source)
        self.assertIn("                    result['client_stuck'] = client_stuck(stdio)     # 14.0.22\n", source)


if __name__ == '__main__':
    unittest.main()
