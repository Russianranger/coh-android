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
        self.assertIn('"COH_CLIENT_SCREEN="+clientScreen(context),', runtime)
        self.assertIn('.getString("client-screen", null));', runtime)
        self.assertIn('.edit().putString("client-screen", ClientInput.screen(size)).apply();', runtime)
        # A size is saved only while nothing runs (the setter and the spinner both say so).
        setter = runtime[runtime.index('public static synchronized void setClientScreen('):]
        self.assertTrue(setter.split('\n')[1].strip().startswith('if(operationInProgress())return;'))
        self.assertIn('controls.addView(text("Game screen size for next launch",12,true));', activity)
        self.assertIn('if(clientScreen.isEnabled()&&position>=0&&position<ClientInput.SCREENS.length)', activity)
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
        self.assertEqual((len(series), series[-1]), (144, PATCH.name))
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
