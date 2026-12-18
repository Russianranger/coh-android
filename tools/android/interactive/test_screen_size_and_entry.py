#!/usr/bin/env python3
"""14.0.1: the game's screen size (guest, launcher and app agree) and what the game does when a hero enters.

Thor 0.13.100, export 20261207-060612: the owner chose 1280x720 in the game's options and the session ended
with "RFB framebuffer size exceeds bounds: 1280x720"; the launcher always asked for 800x600. And the binds
and the mouse look came seconds after the hero stood in the world, typed by the app. Client patch 0144 does
both inside the game. No CI job starts the game at another size than 800x600: these are the checks there are.
"""
from pathlib import Path
import importlib.util
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

ROOT = Path(__file__).resolve().parents[3]
JAVA = ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'
LAUNCHER = ROOT / 'android/native/client-launcher.c'
PATCH = ROOT / 'armport/patches/0144-armport-hud-entry-binds-look-and-side.patch'
sys.path.insert(0, str(ROOT / 'android/guest'))
sys.path.insert(0, str(ROOT / 'armport/app'))
import diagnostic as base  # noqa: E402

SIZES = ((800, 600), (1024, 768), (1280, 720), (1280, 960), (1600, 900), (1920, 1080))
BAD = ('', 'x', '1280', '1280x', 'x720', '1280x721', '1280X720', '1280x720 ', ' 1280x720', '640x480', '2560x1440',
       '800x600x1', '12800x720', '0800x600', '1280x0720', '-800x600', '1e3x600', '99999999999x1')


def java(name):
    return (JAVA / (name + '.java')).read_text()


class ScreenSizes(unittest.TestCase):
    def test_guest_launcher_and_app_offer_the_same_sizes(self):
        self.assertEqual(base.CLIENT_SCREENS, SIZES)
        launcher = re.search(r'static const int client_screens\[\]\[2\]=\{(.*?)\};', LAUNCHER.read_text())[1]
        self.assertEqual(tuple(tuple(map(int, pair)) for pair in re.findall(r'\{(\d+),(\d+)\}', launcher)), SIZES)
        app = re.search(r'public static final int\[\]\[\] SCREENS = \{(.*?)\};', java('ClientInput'))[1]
        self.assertEqual(tuple(tuple(map(int, pair)) for pair in re.findall(r'\{(\d+),(\d+)\}', app)), SIZES)
        # Every offered size fits the display receiver and the frames the app accepts.
        receiver = java('InteractiveRfbClient')
        limit = (int(re.search(r'MAX_WIDTH = (\d+);', receiver)[1]), int(re.search(r'MAX_HEIGHT = (\d+);', receiver)[1]))
        self.assertEqual(limit, (1920, 1200))
        self.assertIn('MAX_FRAME_WIDTH = 1920, MAX_FRAME_HEIGHT = 1200', java('ClientInput'))
        self.assertTrue(all(width <= limit[0] and height <= limit[1] for width, height in SIZES))

    def test_the_guest_takes_only_an_offered_size(self):
        for width, height in SIZES:
            self.assertEqual(base.client_screen({base.CLIENT_SCREEN_ENV: '%dx%d' % (width, height)}), (width, height))
        for bad in BAD + (None, 1280, b'1280x720'):
            with self.subTest(bad=bad):
                self.assertEqual(base.client_screen({base.CLIENT_SCREEN_ENV: bad}), (800, 600))
        self.assertEqual(base.client_screen({}), (800, 600))
        self.assertEqual(base.CLIENT_SCREEN_ENV, 'COH_CLIENT_SCREEN')

    @unittest.skipUnless(shutil.which('gcc'), 'needs gcc')
    def test_the_launcher_takes_only_an_offered_size(self):
        source = LAUNCHER.read_text()
        start = source.index('static const int client_screens[][2]=')
        end = source.index('static int lifetime_expired(')
        function = source[start:end]
        self.assertIn('static void client_screen(const char *value, int *width, int *height) {', function)
        harness = ('#include <stdio.h>\n#include <stddef.h>\n' + function +
                   'int main(int argc, char **argv) { int w, h, i; client_screen(NULL,&w,&h); printf("%dx%d\\n",w,h);\n'
                   '  for(i=1;i<argc;i++) { client_screen(argv[i],&w,&h); printf("%dx%d\\n",w,h); } return 0; }\n')
        with tempfile.TemporaryDirectory() as temporary:
            (Path(temporary) / 'screen.c').write_text(harness)
            subprocess.run(['gcc', '-std=c99', '-Wall', '-Wextra', '-Werror', '-o', temporary + '/screen', temporary + '/screen.c'], check=True)
            good = ['%dx%d' % size for size in SIZES]
            out = subprocess.run([temporary + '/screen'] + good + list(BAD), check=True, capture_output=True, text=True).stdout.split()
        self.assertEqual(out, ['800x600'] + good + ['800x600'] * len(BAD))
        # The size goes to the game as its own "-screen W H", and nothing else of the command changed.
        self.assertIn('client_screen(getenv("COH_CLIENT_SCREEN"),&screen_width,&screen_height);', source)
        self.assertIn('" -nogui 1 -fullscreen 1 -screen %d %d -noaudio 1 -auth 127.0.0.1 -db 127.0.0.1 -quicklogin 0', source)
        self.assertNotIn('-screen 800 600', source)
        self.assertIn('>=(int)sizeof(client_flags)) return 64;', source)
        # 14.0.2, the cause of the picture in a corner (Thor 14.0.1, both ways; CI run 48003530049): the launcher
        # keeps the game's window at a size, and that size was 800x600 whatever the launch asked for.
        self.assertIn('static int owned_width=800, owned_height=600;', source)
        self.assertIn('owned_width=screen_width; owned_height=screen_height;', source)
        guard = source[source.index('static BOOL CALLBACK position_owned_window('):source.index('static void console_capture(')]
        self.assertIn('(rect.left || rect.top || rect.right!=owned_width || rect.bottom!=owned_height)', guard)
        self.assertIn('SetWindowPos(window,NULL,0,0,owned_width,owned_height,SWP_NOZORDER|SWP_NOACTIVATE|SWP_ASYNCWINDOWPOS);', guard)
        self.assertNotIn('800', guard)
        self.assertNotIn('600', guard)
        self.assertLess(source.index('owned_width=screen_width;'), source.index('EnumWindows(position_owned_window,0)'))

    def test_the_display_and_the_game_start_at_the_chosen_size(self):
        presentation = (ROOT / 'android/guest/presentation_diagnostic.py').read_text()
        self.assertIn("'-geometry', '%dx%d' % (width, height), '-depth', '24'", presentation)
        self.assertNotIn("'-geometry', '800x600'", presentation)
        self.assertIn('return base.CLIENT_SCREENS[0]', presentation)                  # the presentation probe itself stays 800x600
        startup = (ROOT / 'android/guest/client_startup_diagnostic.py').read_text()
        self.assertIn('    def screen_size(self):\n        """14.0.1: the game\'s screen size the app chose for this launch (800x600 unless it asked)."""\n'
                      '        return base.client_screen()\n', startup)
        # The evidence picture never asks X for more than the desktop holds, and never for more than 800x600.
        self.assertIn('if 0 < attributes.width < width: width = attributes.width', startup)
        self.assertIn('image = self.lib.XGetImage(self.display, self.root, 0, 0, width, height, C.c_ulong(-1).value, 2)', startup)
        self.assertNotIn('0, 0, 800, 600, C.c_ulong', startup)
        interactive = (ROOT / 'android/guest/client_interactive_diagnostic.py').read_text()
        self.assertIn("environment[base.CLIENT_SCREEN_ENV] = '%dx%d' % self.screen_size()", interactive)
        self.assertNotIn('width=800, height=600', interactive + startup)
        armport = (ROOT / 'armport/app/armport_interactive.py').read_text()
        self.assertIn("width, height = base.client_screen()", armport)
        self.assertIn("self.ctx.report['client_screen'] = {'format': 1, 'width': width, 'height': height,", armport)

    def test_the_app_offers_the_size_for_the_next_launch_and_accepts_what_the_game_shows(self):
        runtime, activity = java('ClientRuntime'), java('ClientActivity')
        # 14.0.2: only the ARM64 client's launcher takes a size; the x86 fallback's still passes 800x600.
        self.assertIn('"COH_CLIENT_SCREEN="+("arm64".equals(clientArchitecture(context))?clientScreen(context):"800x600"),', runtime)
        self.assertIn('.getString("client-screen", null));', runtime)
        self.assertIn('.edit().putString("client-screen", ClientInput.screen(size)).apply();', runtime)
        # A size is saved only while nothing runs (the setter and the spinner both say so).
        setter = runtime[runtime.index('public static synchronized void setClientScreen('):]
        self.assertTrue(setter.split('\n')[1].strip().startswith('if(operationInProgress())return;'))
        self.assertIn('controls.addView(text("Game screen size for next launch",12,true));', activity)
        self.assertIn('if(clientScreen.isEnabled()&&position>=0&&position<ClientInput.SCREENS.length){', activity)
        self.assertRegex(activity, r'clientScreen\.setEnabled\(idle\)')
        # The display's first size and every later one are judged by the same bounds, not by 800x600.
        self.assertIn('ClientInput.frameSize(event.optInt("width", -1), event.optInt("height", -1))', runtime)
        self.assertIn('capture.optInt("width") < 320', runtime)
        acceptance = java('ClientAcceptance')
        self.assertIn('!frameSize(sample.get("source_width"), sample.get("source_height"))', acceptance)
        self.assertIn('((Number) width).longValue() <= 1920 && ((Number) height).longValue() <= 1200', acceptance)


class HeroEntry(unittest.TestCase):
    def test_patch_0144_loads_the_binds_and_starts_the_look_inside_the_game(self):
        patch = PATCH.read_text()
        series = (ROOT / 'armport/patches/series').read_text().split()
        self.assertEqual(series[143], PATCH.name)                 # the 144th patch; 0145 follows
        added = '\n'.join(line[1:] for line in patch.splitlines() if line.startswith('+') and not line.startswith('+++'))
        for text in ('const char *value = getenv("ARMPORT_HUD_ENTRY");',
                     'armport_hud.entry_look = n <= 0 ? 0 : n < 30 ? 30 : n > 720 ? 720 : n;',
                     'printf("ARMPORT_HUD_ENTRY_V1 on=1 look=%d\\n", armport_hud.entry_look);',
                     # Once for each hero that enters (also after the game's own return to the hero list).
                     'if (armport_hud.entry && in_game && e->db_id > 0 && e->db_id != armport_hud.entry_hero) {',
                     'bindListLoad(NULL, 1);',
                     'inpArmportStickLookEntry(armport_hud.entry_look);',
                     'printf("ARMPORT_HUD_ENTRY_V1 hero=%d binds=1 look=%d\\n", e->db_id, armport_hud.entry_look);',
                     'armportHudAppend(b, size, &at, "\\nbinds ");',
                     'armportHudInt(b, size, &at, armport_hud.entry ? armport_hud.entry_hero : 0);',
                     'armportHudAppend(b, size, &at, "\\nside ");',
                     'armportHudInt(b, size, &at, !in_game ? 0 : ENT_IS_IN_PRAETORIA(e) ? 2 : ENT_IS_VILLAIN(e) ? 1 : 0);',
                     '#define ARMPORT_STICK_LOOK_ENTRY 4000',
                     'void inpArmportStickLookEntry(int degrees_per_second)',
                     'printf("ARMPORT_STICK_LOOK_V1 entry=1 speed=%d grace_ms=%d\\n", armport_stick_look.speed, ARMPORT_STICK_LOOK_ENTRY);'):
            with self.subTest(text=text):
                self.assertIn(text, added)
        # The bind load comes before the look, and both before the state line that reports them.
        self.assertLess(added.index('bindListLoad(NULL, 1);'), added.index('inpArmportStickLookEntry(armport_hud.entry_look);'))
        self.assertLess(added.index('inpArmportStickLookEntry(armport_hud.entry_look);'), added.index('"\\nbinds "'))
        self.assertNotIn('atoi(', added)
        self.assertEqual(sorted(set(re.findall(r'^\+\+\+ b/(\S+)', patch, re.M))),
                         ['Game/src/UI/uiTray.c', 'Game/src/win/input.c', 'Game/src/win/input.h'])

    def test_the_guest_asks_for_it_only_with_the_controller_hud_and_counts_what_the_client_printed(self):
        import armport_interactive as armport
        for value, expected in (('0', 0), ('60', 60), ('180', 180), ('360', 360), ('59', None), ('361', None), ('', None),
                                ('180 ', None), ('0180', None), ('-1', None), ('1e2', None), (None, None), (180, None)):
            with self.subTest(value=value):
                self.assertEqual(armport.controller_entry_look({} if value is None else {'COH_CONSOLEPORT_LOOK': value}), expected)
        self.assertEqual(armport.controller_entry_look({}), None)
        source = (ROOT / 'armport/app/armport_interactive.py').read_text()
        self.assertIn("environment['ARMPORT_HUD_ENTRY'] = str(entry)", source)
        self.assertIn("record['entry_look'] = entry", source)
        captured = (b'ARMPORT_HUD_ENTRY_V1 on=1 look=180\r\nARMPORT_HUD_ENTRY_V1 hero=7 binds=1 look=180\r\n'
                    b'ARMPORT_STICK_LOOK_V1 entry=1 speed=180 grace_ms=4000\r\nARMPORT_STICK_LOOK_V1 on=1 speed=180\r\n'
                    b'ARMPORT_HUD_ENTRY_V1 hero=9 binds=1 look=180\r\nARMPORT_STICK_LOOK_V1 entry=1 speed=180 grace_ms=4000\r\n')
        counts = armport.client_line_counts(captured, armport.CONTROLLER_LINES)
        self.assertEqual((counts['entry_on'], counts['entry_binds'], counts['entry_looks'], counts['look_on']), (1, 2, 2, 1))
        patch = PATCH.read_text()
        for name in ('entry_on', 'entry_binds', 'entry_looks'):
            self.assertIn(armport.CONTROLLER_LINES[name].decode(), patch)

    def test_the_app_sends_its_look_setting_and_reads_the_two_new_state_lines(self):
        runtime, state, controller = java('ClientRuntime'), java('CpHudState'), java('CpController')
        self.assertIn('"COH_CONSOLEPORT_LOOK="+consolePortEntryLook(context),', runtime)
        self.assertIn('return speed >= 60 && speed <= 360 ? Integer.toString(speed) : "0";', runtime)
        self.assertIn('.getInt("consoleport-entry-look", 180);', runtime)
        self.assertIn('case "binds":if(f.length==2){int id=Integer.parseInt(f[1]);if(id>=0)bindsHero=id;}break;', state)
        self.assertIn('case "side":if(f.length==2&&f[1].matches("[012]")){sideKnown=true;side=Integer.parseInt(f[1]);}break;', state)
        self.assertIn('void entryLook(int', controller.replace('  ', ' '))
        self.assertIn('next.bindsHero>0&&next.bindsHero==heroId', controller)
        activity = java('ClientActivity')
        self.assertIn('ClientRuntime.setConsolePortEntryLook(', activity)
        self.assertIn('controls.addView(button("Arrange the controller HUD (on the game)",()->{', activity)
        self.assertIn('consolePort.showEditor();', activity)
        # CI's host plays the app: the same setting, the default speed.
        host = (ROOT / 'armport/app/interactive_host.py').read_text()
        self.assertIn("command.insert(command.index('/usr/bin/python3'), 'COH_CONSOLEPORT_LOOK=%d' % reopen.LOOK_SPEED)", host)
        self.assertIn('\nLOOK_SPEED = 180', (ROOT / 'tools/android/interactive/character_reopen_host_smoke.py').read_text())


class SizeStaysWhileTheGameRuns(unittest.TestCase):
    """14.0.2. Thor 14.0.1 (export 20261207-232545, screenshot 17:23): the launch was at 800x600, 1280x720 was
    chosen in the game's options, the display became 1280x720 and the game's X window stayed 800x600 (the
    guest listed it at that size when the session ended): the picture sat in a corner. The launcher had put
    the window back to 800x600 (ScreenSizes above pins the launcher's guard at the launch's size).
    Client patch 0145 keeps the launch's size; the choice goes to the app for the next launch."""
    FIXED = ROOT / 'armport/patches/0145-armport-screen-size-owned-by-the-launcher.patch'

    def test_patch_0145_undoes_a_size_change_and_says_so(self):
        patch = self.FIXED.read_text()
        self.assertEqual((ROOT / 'armport/patches/series').read_text().split()[144], self.FIXED.name)
        added = '\n'.join(line[1:] for line in patch.splitlines() if line.startswith('+') and not line.startswith('+++'))
        for text in ('const char *value = getenv("ARMPORT_SCREEN_FIXED");',
                     'printf("ARMPORT_SCREEN_V1 fixed=1 size=%dx%d\\n", fixed_w, fixed_h);',
                     'printf("ARMPORT_SCREEN_V1 asked=%dx%d kept=%dx%d mode=%d\\n", asked_x, asked_y, cur_screenX, cur_screenY, mode);',
                     'int size = (asked_x != cur_screenX || asked_y != cur_screenY) && (asked_x != fixed_w || asked_y != fixed_h);',
                     'const char *sizes = getenv("ARMPORT_SCREEN_SIZES");',
                     'dialogStd(DIALOG_OK, message, NULL, NULL, NULL, NULL, DLGFLAG_NO_TRANSLATE);',
                     # The chat command moves the window only to the launch's size.
                     'extern int armportScreenFixedRefuses(int width, int height);',
                     'if (!armportScreenFixedRefuses(game_state.screen_x, game_state.screen_y))'):
            with self.subTest(text=text):
                self.assertIn(text, added)
        self.assertNotIn('windowResizeToggle', added)
        self.assertEqual(sorted(set(re.findall(r'^\+\+\+ b/(\S+)', patch, re.M))),
                         ['Game/src/cmdparse/cmdgame.c', 'Game/src/game.c', 'Game/src/win/win_init.c'])
        # Thor, 2026-12-07 20:15 (14.0.1, "1280 x 720 (wide)" chosen in the app's Options list before Play): the
        # display was 1280x720 and the picture 800x600 in its corner, as after a change in the running game.
        # The picture kept the size the window was created at. The window is created at the launch's size.
        for text in ('extern int armportScreenFixedSize(int *width, int *height);',
                     'const char *create = getenv("ARMPORT_SCREEN_CREATE");',
                     "if (armportScreenFixedSize(&fixed_w, &fixed_h) && !(create && create[0] == '0' && !create[1]))",
                     'hwnd = CreateWindowA(className, windowName, WS_CLIPSIBLINGS | WS_CLIPCHILDREN | WS_POPUP,',
                     '0, 0, fixed_w, fixed_h, NULL, NULL, wc.hInstance, NULL);',
                     'printf("ARMPORT_SCREEN_V1 created=%dx%d window=%d\\n", fixed_w, fixed_h, hwnd != 0);'):
            with self.subTest(text=text):
                self.assertIn(text, added)
        # The old creation stays as the other branch, unchanged (its lines are the patch's context or re-added whole).
        self.assertIn('+        else\n+            hwnd = CreateWindowA(className,\n                          windowName,\n', patch)

    # The game's own function around the patch (upstream game.c, unchanged since the import), with the
    # patch's added lines put where the patch puts them, and stand-ins for what it calls.
    HARNESS_HEAD = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int bool;
enum { false, true, DIALOG_OK = 1, DLGFLAG_NO_TRANSLATE = 8 };
static struct { int fullscreen, fullscreen_toggle, screen_x, screen_y, refresh_rate, screen_x_pos, screen_y_pos; } game_state;
static int resizes, dialogs;
static void windowResizeToggle(int *w, int *h, int *r, int x, int y, int fullscreen, int old) {
    (void)r; (void)x; (void)y; resizes++; printf("RESIZE %dx%d fullscreen=%d old=%d\n", *w, *h, fullscreen, old); }
static void gfxWindowReshape(void) {}
static void dialogStd(int type, const char *text, const char *a, const char *b, void *c, void *d, int flags) {
    (void)a; (void)b; (void)c; (void)d; dialogs++; printf("DIALOG %d %d %s\n", type, flags, text); }
#define PERFINFO_AUTO_START(a, b)
#define PERFINFO_AUTO_STOP_START(a, b)
#define PERFINFO_AUTO_STOP()
"""
    HARNESS_FUNCTION = r"""
void checkFullScreenToggle(void)
{
    static bool init = false;
    static int cur_fullscreen;
    static int cur_screenX;
    static int cur_screenY;
    static int cur_refreshRate;
    bool doResize = false;

    if (!init) {
        game_state.fullscreen_toggle = game_state.fullscreen;
        cur_fullscreen = game_state.fullscreen;
        cur_screenX = game_state.screen_x;
        cur_screenY = game_state.screen_y;
        cur_refreshRate = game_state.refresh_rate;
        init = true;
    }
@@ADDED@@
    if (cur_fullscreen != game_state.fullscreen) {
        // User changed fullscreen (via options, etc)
        game_state.fullscreen_toggle = cur_fullscreen = game_state.fullscreen;
    }

    if (game_state.fullscreen != game_state.fullscreen_toggle)
        doResize = true;

    if (game_state.fullscreen_toggle && (game_state.refresh_rate != cur_refreshRate ||
                                         game_state.screen_x != cur_screenX ||
                                         game_state.screen_y != cur_screenY))
        doResize = true;

    if (doResize)
    {
        PERFINFO_AUTO_START("windowResizeToggle", 1);
        windowResizeToggle(&game_state.screen_x,&game_state.screen_y,&game_state.refresh_rate,game_state.screen_x_pos,game_state.screen_y_pos, game_state.fullscreen_toggle, game_state.fullscreen);
        PERFINFO_AUTO_STOP_START("gfxWindowReshape", 1);
        gfxWindowReshape();
        PERFINFO_AUTO_STOP();
        cur_fullscreen = game_state.fullscreen = game_state.fullscreen_toggle;
        cur_screenX = game_state.screen_x;
        cur_screenY = game_state.screen_y;
        cur_refreshRate = game_state.refresh_rate;
    }
}
/* One step of a scenario: "set W H F T R" writes the game's state as the settings code does (F full screen,
   T its toggle), "check" is one call, "refuses W H" asks as the chat command does. */
int main(int argc, char **argv) {
    int i;
    for (i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "set")) {
            game_state.screen_x = atoi(argv[i + 1]); game_state.screen_y = atoi(argv[i + 2]); game_state.fullscreen = atoi(argv[i + 3]);
            game_state.fullscreen_toggle = atoi(argv[i + 4]); game_state.refresh_rate = atoi(argv[i + 5]); i += 5;
        } else if (!strcmp(argv[i], "ask")) {            /* gfxApplySettings: the toggle, the size and the rate */
            game_state.screen_x = atoi(argv[i + 1]); game_state.screen_y = atoi(argv[i + 2]);
            game_state.fullscreen_toggle = atoi(argv[i + 3]); game_state.refresh_rate = atoi(argv[i + 4]); i += 4;
        } else if (!strcmp(argv[i], "check")) {
            checkFullScreenToggle();
            printf("STATE %dx%d fullscreen=%d toggle=%d rate=%d\n", game_state.screen_x, game_state.screen_y, game_state.fullscreen,
                   game_state.fullscreen_toggle, game_state.refresh_rate);
        } else if (!strcmp(argv[i], "refuses")) {
            printf("REFUSES %d\n", armportScreenFixedRefuses(atoi(argv[i + 1]), atoi(argv[i + 2]))); i += 2;
        }
    }
    return 0;
}
"""

    @classmethod
    def build_harness(cls, folder):
        patch = cls.FIXED.read_text()
        game = patch[patch.index('+++ b/Game/src/game.c'):]
        game = game[:game.index('\ndiff --git ')]                  # win_init.c follows
        hunks = re.split(r'^@@[^\n]*\n', game, flags=re.M)[1:]
        added = ['\n'.join(line[1:] for line in hunk.splitlines() if line.startswith('+')) for hunk in hunks]
        assert len(added) == 2 and 'static int armportScreenFixed(' in added[0] and 'int size = ' in added[1], len(added)
        # The patch's second hunk follows the function's "init" block, as HARNESS_FUNCTION's mark does.
        assert hunks[1].lstrip('\n').startswith('         cur_refreshRate = game_state.refresh_rate;\n         init = true;\n     }\n')
        source = cls.HARNESS_HEAD + added[0] + cls.HARNESS_FUNCTION.replace('@@ADDED@@', added[1])
        (Path(folder) / 'toggle.c').write_text(source)
        subprocess.run(['gcc', '-std=c99', '-Wall', '-Wextra', '-Werror', '-o', folder + '/toggle', folder + '/toggle.c'], check=True)
        offered = ','.join('%dx%d' % size for size in SIZES)
        def run(fixed, *steps):
            environment = {'ARMPORT_SCREEN_SIZES': offered}
            if fixed is not None: environment['ARMPORT_SCREEN_FIXED'] = fixed
            out = subprocess.run([folder + '/toggle'] + [str(step) for step in steps], env=environment, check=True,
                                 capture_output=True, text=True).stdout.splitlines()
            return out
        return run

    @unittest.skipUnless(shutil.which('gcc'), 'needs gcc')
    def test_the_start_up_reaches_the_launch_size_and_every_other_request_is_undone(self):
        with tempfile.TemporaryDirectory() as temporary:
            run = self.build_harness(temporary)
            started = 'ARMPORT_SCREEN_V1 fixed=1 size=800x600'
            # A new profile (CI's first session, run 47964948506, where the first version of this patch held the
            # game at the settings' default): the settings say 1024x768, then the command line says 800x600.
            out = run('800x600', 'set', 1024, 768, 1, 1, 0, 'check', 'set', 800, 600, 1, 1, 0, 'check', 'check')
            self.assertEqual(out, [started, 'STATE 1024x768 fullscreen=1 toggle=1 rate=0',
                                   'RESIZE 800x600 fullscreen=1 old=1', 'STATE 800x600 fullscreen=1 toggle=1 rate=0',
                                   'STATE 800x600 fullscreen=1 toggle=1 rate=0'])
            # The Thor after 14.0.1: the game's saved settings say 1280x720, the launch is 800x600.
            out = run('800x600', 'set', 1280, 720, 1, 1, 60, 'check', 'set', 800, 600, 1, 1, 60, 'check')
            self.assertEqual(out[1:], ['STATE 1280x720 fullscreen=1 toggle=1 rate=60', 'RESIZE 800x600 fullscreen=1 old=1',
                                       'STATE 800x600 fullscreen=1 toggle=1 rate=60'])
            # A launch at 1280x720 with 800x600 in the saved settings (the app's Options list was used), and the
            # saved settings of a window (full screen off) before the command line's full screen.
            out = run('1280x720', 'set', 800, 600, 1, 1, 60, 'check', 'set', 1280, 720, 1, 1, 60, 'check')
            self.assertEqual(out, ['ARMPORT_SCREEN_V1 fixed=1 size=1280x720', 'STATE 800x600 fullscreen=1 toggle=1 rate=60',
                                   'RESIZE 1280x720 fullscreen=1 old=1', 'STATE 1280x720 fullscreen=1 toggle=1 rate=60'])
            out = run('800x600', 'set', 1024, 768, 0, 0, 0, 'check', 'set', 800, 600, 1, 1, 0, 'check')
            self.assertEqual(out[1:], ['STATE 1024x768 fullscreen=0 toggle=0 rate=0', 'RESIZE 800x600 fullscreen=1 old=1',
                                       'STATE 800x600 fullscreen=1 toggle=1 rate=0'])
            start = ('set', 800, 600, 1, 1, 60, 'check')
            # The options window asks for 1280x720 (the Thor's case): nothing is resized, the size is put back,
            # one line and one dialog; the next frames are quiet.
            out = run('800x600', *start, 'ask', 1280, 720, 1, 60, 'check', 'check')
            self.assertEqual(out[2:], ['ARMPORT_SCREEN_V1 asked=1280x720 kept=800x600 mode=0',
                                       'DIALOG 1 8 The screen size is set when the game starts. The next launch will use 1280 x 720.',
                                       'STATE 800x600 fullscreen=1 toggle=1 rate=60', 'STATE 800x600 fullscreen=1 toggle=1 rate=60'])
            # A size the launcher does not offer; a size together with another refresh rate.
            out = run('800x600', *start, 'ask', 1366, 768, 1, 75, 'check')
            self.assertEqual(out[2:], ['ARMPORT_SCREEN_V1 asked=1366x768 kept=800x600 mode=0',
                'DIALOG 1 8 The screen size is set when the game starts. The launcher does not offer 1366 x 768. Choose a size on its Options tab.',
                'STATE 800x600 fullscreen=1 toggle=1 rate=60'])
            # Window mode asked for: undone with its own words. Another refresh rate alone: undone without a word.
            out = run('800x600', *start, 'ask', 800, 600, 0, 60, 'check', 'ask', 800, 600, 1, 75, 'check')
            self.assertEqual(out[2:], ['ARMPORT_SCREEN_V1 asked=800x600 kept=800x600 mode=1',
                                       'DIALOG 1 8 Full screen and window mode are set by the launcher.',
                                       'STATE 800x600 fullscreen=1 toggle=1 rate=60', 'STATE 800x600 fullscreen=1 toggle=1 rate=60'])
            self.assertFalse(any(line.startswith('RESIZE') for line in out[2:]))
            # At a launch of 1280x720 a request for 800x600 is a request like any other.
            out = run('1280x720', 'set', 1280, 720, 1, 1, 60, 'check', 'ask', 800, 600, 1, 60, 'check')
            self.assertEqual(out[2:4], ['ARMPORT_SCREEN_V1 asked=800x600 kept=1280x720 mode=0',
                                        'DIALOG 1 8 The screen size is set when the game starts. The next launch will use 800 x 600.'])
            # The chat command: only the launch's size may move the window.
            self.assertEqual(run('800x600', 'refuses', 1280, 720, 'refuses', 800, 600)[1:], ['REFUSES 1', 'REFUSES 0'])
            # Without the switch, or with a value that is no size, the game is as it was: it resizes.
            for value in (None, '', '1', '800', '800x', 'x600', '800x600x', '80x60', '800X600', ' 800x600'):
                with self.subTest(value=value):
                    out = run(value, *start, 'ask', 1280, 720, 1, 60, 'check', 'refuses', 1280, 720)
                    self.assertEqual(out, ['STATE 800x600 fullscreen=1 toggle=1 rate=60', 'RESIZE 1280x720 fullscreen=1 old=1',
                                           'STATE 1280x720 fullscreen=1 toggle=1 rate=60', 'REFUSES 0'])

    def test_the_guest_switches_it_on_and_reports_what_the_game_was_asked_for(self):
        import armport_interactive as armport
        source = (ROOT / 'armport/app/armport_interactive.py').read_text()
        self.assertIn("environment['ARMPORT_SCREEN_FIXED'] = '%dx%d' % (width, height)", source)
        self.assertIn("environment['ARMPORT_SCREEN_SIZES'] = ','.join('%dx%d' % size for size in base.CLIENT_SCREENS)", source)
        self.assertIn("screen['game'] = client_screen_record(captured)", source)
        record = armport.client_screen_record
        self.assertEqual(record(b''), {'fixed': 0, 'asks': 0, 'last': None, 'offered': False, 'created': None})
        self.assertEqual(record(b'ARMPORT_SCREEN_V1 created=1280x720 window=1\r\nARMPORT_SCREEN_V1 fixed=1 size=1280x720\r\n'),
                         {'fixed': 1, 'asks': 0, 'last': None, 'offered': False, 'created': '1280x720'})
        self.assertEqual(record(b'ARMPORT_SCREEN_V1 created=1280x720 window=0\r\n')['created'], None)
        self.assertNotIn('COH_SCREEN_CREATE', source)
        told = (b'ARMPORT_SCREEN_V1 fixed=1 size=800x600 fullscreen=1\r\nARMPORT_SCREEN_V1 asked=1024x768 kept=800x600 mode=0\r\n'
                b'ARMPORT_SCREEN_V1 asked=1280x720 kept=800x600 mode=0\r\n')
        self.assertEqual(record(told), {'fixed': 1, 'asks': 2, 'last': '1280x720', 'offered': True, 'created': None})
        # A size the app does not offer is reported and not offered; a full-screen toggle alone asks for no size.
        self.assertEqual(record(told + b'ARMPORT_SCREEN_V1 asked=1366x768 kept=800x600 mode=0\r\n'),
                         {'fixed': 1, 'asks': 3, 'last': '1366x768', 'offered': False, 'created': None})
        self.assertEqual(record(b'ARMPORT_SCREEN_V1 asked=800x600 kept=800x600 mode=1\r\n'),
                         {'fixed': 0, 'asks': 1, 'last': None, 'offered': False, 'created': None})
        self.assertEqual(record(b'ARMPORT_SCREEN_V1 asked=1280x720 kept=800x600 mode=0\r\nARMPORT_SCREEN_V1 asked=800x600 kept=800x600 mode=1\r\n')['last'], '1280x720')
        patch = self.FIXED.read_text()
        self.assertIn(armport.SCREEN_FIXED_LINE.decode(), patch)
        self.assertRegex(b'ARMPORT_SCREEN_V1 asked=1280x720 kept=800x600 mode=0', armport.SCREEN_ASK_LINE)

    def test_the_app_keeps_an_offered_size_for_the_next_launch(self):
        runtime, activity, inputs = java('ClientRuntime'), java('ClientActivity'), java('ClientInput')
        self.assertIn('public static String offeredScreen(String value) {', inputs)
        body = runtime[runtime.index('static String adoptGameScreen(Context context, JSONObject guest) {'):]
        body = body[:body.index('public static synchronized void setClientScreen(')]
        for text in ('guest.optJSONObject("client_screen")', 'screen.optJSONObject("game")', 'game.optString("last", null)',
                     'String offered = ClientInput.offeredScreen(asked);',
                     'if (offered == null || !"arm64".equals(clientArchitecture(context))) return null;',
                     '.edit().putString("client-screen", offered).apply();'):
            self.assertIn(text, body)
        self.assertIn('String adoptedScreen = adoptGameScreen(context, guest);', runtime)
        self.assertIn('wrapper.put("game_screen_adopted", adoptedScreen == null ? JSONObject.NULL : adoptedScreen);', runtime)
        # The Options list shows the saved size again when a session changed it, and only then.
        self.assertIn('syncClientScreen(idle);', activity)
        self.assertIn('if(saved.equals(screenShown))return;', activity)
        self.assertIn("A size picked in the game's own options is kept here for the next launch.", activity)


class LaunchAtAnotherSizeInCi(unittest.TestCase):
    """14.0.2: CI starts the client once at 1280x720 and measures where its picture is (interactive_host)."""
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('interactive_host_for_screen', ROOT / 'armport/app/interactive_host.py')
        cls.host = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.host)

    @staticmethod
    def frame(width, height, lit):
        pixels = bytearray(width * height * 4)
        for left, top, right, bottom in lit:
            for y in range(top, bottom + 1):
                pixels[(y * width + left) * 4:(y * width + right + 1) * 4] = b'\x40\x80\xc0\x00' * (right - left + 1)
        return pixels

    def test_the_box_tells_a_full_picture_from_one_in_a_corner(self):
        box = self.host.content_box
        self.assertEqual(box(self.frame(1280, 720, []), 1280, 720), {'box': None, 'beyond_800': 0, 'below_600': 0})
        # 14.0.1 on the Thor: the game's 800x600 in the corner of 1280x720.
        self.assertEqual(box(self.frame(1280, 720, [(0, 0, 799, 599)]), 1280, 720), {'box': [0, 0, 799, 599], 'beyond_800': 0, 'below_600': 0})
        # The login screen at 1280x720: its 4:3 picture in the middle.
        self.assertEqual(box(self.frame(1280, 720, [(160, 0, 1119, 719)]), 1280, 720),
                         {'box': [160, 0, 1119, 719], 'beyond_800': 320 * 720, 'below_600': 960 * 120})
        self.assertEqual(box(self.frame(800, 600, [(3, 5, 10, 9)]), 800, 600), {'box': [3, 5, 10, 9], 'beyond_800': 0, 'below_600': 0})
        dim = bytearray(b'\x10\x10\x10\x00' * (64 * 8))                            # nearly black is black
        self.assertEqual(box(dim, 64, 8)['box'], None)
        with self.assertRaises(Exception):
            box(bytearray(8), 4, 4)

    def serve(self, server, width, height, lit, ready_line, log, resize=None):
        import struct
        def read(size):
            data = b''
            while len(data) < size:
                block = server.recv(size - len(data))
                if not block: raise EOFError
                data += block
            return data
        try:
            server.sendall(b'RFB 003.008\n'); read(12)
            server.sendall(b'\x01\x01'); read(1); server.sendall(b'\0' * 4)
            read(1)
            server.sendall(struct.pack('!HH', width, height) + b'\0' * 16 + struct.pack('!I', 4) + b'test')
            read(20)                                            # pixel format
            header = read(4); read(4 * struct.unpack('!H', header[2:])[0])
            pixels, sent = self.frame(width, height, lit), 0
            while True:
                request = read(10)
                if resize and sent == 1:
                    width, height = resize
                    pixels = self.frame(width, height, [(0, 0, width - 1, height - 1)])
                    server.sendall(struct.pack('!BxH', 0, 1) + struct.pack('!HHHHi', 0, 0, width, height, -223))
                else:
                    server.sendall(struct.pack('!BxH', 0, 1) + struct.pack('!HHHHi', 0, 0, width, height, 0) + bytes(pixels))
                sent += 1
                if sent == 2:
                    with log.open('ab') as output: output.write(ready_line)
        except (EOFError, OSError):
            pass

    def measure(self, width, height, lit, resize=None):
        import socket, threading
        host = self.host
        with tempfile.TemporaryDirectory() as temporary:
            evidence = Path(temporary)
            log = evidence / 'host-client.log'
            log.write_bytes(b'{"type": "stage"}\nnoise\n')
            session = 'ab' * 16
            ready = ('{"type": "client_interaction_ready", "session_id": "%s"}\n' % session).encode()
            client, server = socket.socketpair()
            thread = threading.Thread(target=self.serve, args=(server, width, height, lit, ready, log, resize), daemon=True)
            thread.start()
            class Running:
                def poll(self): return None
            client.settimeout(5)
            import time
            with unittest.mock.patch.object(host, 'SCREEN_LAUNCH_SETTLE_SECONDS', .5):
                record = host.measure_launch_screen(client, Running(), time.monotonic() + 30, evidence, log, session)
            client.close(); server.close(); thread.join(5)
            self.assertTrue((evidence / (evidence.name + '.png')).read_bytes().startswith(b'\x89PNG'))
            return record

    def test_a_display_of_the_asked_size_is_read_and_measured(self):
        record = self.measure(1280, 720, [(160, 0, 1119, 719)])
        self.assertEqual((record['desktop'], record['frame'], record['sizes'], record['box']),
                         ([1280, 720], [1280, 720], [[1280, 720]], [160, 0, 1119, 719]))
        self.assertGreaterEqual(record['updates'], 2)
        self.assertIn('seconds_to_ready', record)
        corner = self.measure(1280, 720, [(0, 0, 799, 599)])
        self.assertEqual((corner['box'], corner['beyond_800'], corner['below_600']), ([0, 0, 799, 599], 0, 0))
        # A display that changes its size on the way is followed, and its sizes are kept.
        changed = self.measure(800, 600, [(0, 0, 799, 599)], resize=(1024, 768))
        self.assertEqual((changed['desktop'], changed['frame'], changed['sizes']), ([800, 600], [1024, 768], [[800, 600], [1024, 768]]))

    def test_the_probe_runs_with_the_controller_probe_and_its_checks_refuse_a_corner(self):
        host = self.host
        source = (ROOT / 'armport/app/interactive_host.py').read_text()
        self.assertEqual(host.SCREEN_LAUNCH, (1280, 720))
        self.assertIn("probe.insert(probe.index('/usr/bin/python3'), 'COH_CLIENT_SCREEN=%dx%d' % SCREEN_LAUNCH)", source)
        # The launch comes right after the creation session (it needs only the saved hero), records the X
        # windows as the guest sees them, and must fill the display.
        self.assertIn("screens, stopped = screen_launches(command, first, first, args)", source)
        self.assertIn("options=('COH_SCREEN_PROBE_MODE=tree',)", source)
        self.assertIn("require(screens['screen_launch'].get('fills') is True,", source)
        self.assertLess(source.index("screens, stopped = screen_launches(command, first, first, args)"),
                        source.index("reopened = run_session(next_command, args.work, args.evidence / 'reopen'"))
        self.assertIn("box[2] >= 1000 and box[3] >= 700", source)
        with unittest.mock.patch.dict(host.os.environ, {'COH_CONTROLLER_PROBE': '1'}, clear=False):
            host.os.environ.pop(host.SCREEN_LAUNCH_ENV, None)
            self.assertTrue(host.screen_launch_requested())
            with unittest.mock.patch.dict(host.os.environ, {host.SCREEN_LAUNCH_ENV: '0'}):
                self.assertFalse(host.screen_launch_requested())
        with unittest.mock.patch.dict(host.os.environ, {'COH_CONTROLLER_PROBE': '', host.SCREEN_LAUNCH_ENV: ''}):
            self.assertFalse(host.screen_launch_requested())
        # The CI host's own receiver takes the size too (it was bounded like the old Android receiver).
        self.assertIn('MAX_WIDTH,MAX_HEIGHT=1920,1200', (ROOT / 'tools/android/interactive/host_smoke.py').read_text())


class AtlasReadyLine(unittest.TestCase):
    def test_atlas_park_takes_the_zone_servers_own_ready_line_before_the_late_entity_log(self):
        # Thor 0.13.100 (20261207): the client was connected 06:02:19 and the guest saw the hero 06:03:26,
        # because for map 1 it read the entity log, which the server writes late. The server's console said
        # ARMPORT_CLIENT_READY_V1 at once; every other zone already used it.
        source = (ROOT / 'android/guest/character_zoning.py').read_text()
        body = source[source.index('    def native_ready_record('):]
        body = body[:body.index('\n    def ', 10)]
        self.assertIn('self.owned_console_ready(1, self.ready_floor_ms, now_ms)', body)
        self.assertLess(body.index('self.owned_console_ready(1, self.ready_floor_ms, now_ms)'), body.rindex('legacy_ready'))
        self.assertIn('    def owned_console_ready(self, map_id, minimum_ms, now_ms):', source)


if __name__ == '__main__':
    unittest.main()
